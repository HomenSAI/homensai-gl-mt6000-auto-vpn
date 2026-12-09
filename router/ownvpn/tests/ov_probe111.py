# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 OpenVPN pre-auth liveness probe (owner 01.12 ~07:20; design private/fix-a1270/ovprobe/DESIGN.ru.md), part D:
the TEST harness of the probe. Tests only - the product parts are A (feat/a12-111-ovprobe: the helper, the daemon's facts, calibration,
codes 664-667), B (feat/a12-111-probewalk: the walk skips fresh-dead hosts) and C (feat/a12-111-probeguard: the outage guard may take an
OpenVPN host probed alive).

THE CONTRACT (fixed by the coordinator 01.12; what this harness feeds and judges):
  facts['ovprobe']      {"<ipv4>": {"alive": bool, "at": uptime_s, "rtt_ms": int|None, "proto", "port"}} - a missing IP = unknown;
                        alive=false only for dead / refused (closed / error / unverified are absent = unknown); the IPs of a tunnel whose
                        calibration is 'bad' are absent (= the behaviour of today)
  facts['ovprobe_on']   the probe is on (setting ovpn_probe) and its helper runs
  facts['ovprobe_cal']  {tid: 'ok' | 'bad'} (absent = not calibrated yet); calibration = one probe of the host right after a successful
                        REAL login of the tunnel: it answers -> 'ok', it stays silent -> 'bad' (VPN-OWN-666)
  facts['ovprobe_req']  a fresh list every tick; the controller appends IPv4 strings IN PLACE; the daemon probes them the next tick
                        (<= 1 probe per host per 60 s, <= 4 at once)
  setting ovpn_probe_fresh = 600 s (a dead answer younger than that = «fresh-dead»); the guard trusts an alive answer up to 900 s
  the walk skips a fresh-dead OpenVPN host WITHOUT a login and WITHOUT marking it tried; a probe answer is NEVER a try; the outage guard
  may take an OpenVPN host probed alive within 900 s; every host dead -> probe rounds, a real login only on the first answering host;
  VPN-OWN-203 gets the field `probed`; codes VPN-OWN-664 OWN-OVPN-PROBE, 665 OWN-OVPN-PROBE-SKIP, 666 OWN-OVPN-PROBE-CAL-BAD,
  667 OWN-OVPN-PROBE-HELPER.

THE FAKE HELPER (World): every OpenVPN host has a server truth per tick - alive (answers the probe, the login works), dead (silent, the
login fails), auth (answers the probe, the login is refused: AUTH_FAILED - the harness' `refused`), and the provider may drop every probe
(`drops`: the host is alive for a login but silent for the probe - calibration must switch the probe off). A probe asked in tick T is sent
at the start of the next tick (<= 4 in flight, <= 1 per host per 60 s on the uptime clock: an earlier one is dropped, the controller asks
again); an answer lands rtt later (the next tick), a silent host after the UDP timeout (3 s). The RAM of the daemon (answers, calibration,
rate memory) is lost at a power cut.

MERGE POINTS (the contract does not name them; adapt HERE only, never in the tests): how the daemon hands the probe answers to the
executor's walk (ov_ovprof.pick facts: 'ovprobe', 'ovprobe_on', 'ovpn_probe_fresh' - _pick_facts) and how the guard names the OpenVPN host
it takes (act 'host' or 'addr' - _guard_idx).

INVARIANTS (judge_probe; the harness' own I-NODIRECT / I-GONE / I-ROUND / I-ONCE / I-OUTAGE and trace_conform stay on):
  I-PROBE-NOT-TRY  a probe never counts as a try: no executor failure record (ov_ovpn soft) and no controller walk memory for a host that
                   never had a real login (or carried); no VPN-OWN-203 with more tried_ovpn than VPN-OWN-290 lines in its interval
  I-PROBE-SKIP     no real login to a host whose answer in this tick's facts is alive=false and younger than ovpn_probe_fresh (the
                   calibration not 'bad'); the only exception = the safety fallback of the design: the tunnel is NOT calibrated and every
                   host of it is fresh-dead (old walk)
  I-PROBE-RATE     the fake helper itself: <= 1 probe per host per 60 s, <= 4 in flight; I-PROBE-REQ every requested IP is an IPv4 of an
                   OpenVPN host of the model (never a WireGuard server, never a name)
  I-OV             no repeated IP in one failure episode while a LIVE host (answers, not fresh-dead) of it is still untried
  G1-PROBE         the walk end VPN-OWN-159 tunnel=v1 why=... only after every host that answered the probe for the WHOLE episode had its
                   real login in it (fresh-dead hosts are not live)
  I-GUARD-FRESH    an outage guard (VPN-OWN-543) that takes an OpenVPN member names a host probed alive within 900 s
  LIVENESS         (compare(): the same spec with the probe on and off) the probe never spends MORE OpenVPN logins, and the first working
                   OpenVPN carrier after the death is not later than without it + PROBE_SLACK s (a probe's own round trip)"""
import copy
import json
import os
import random
import re
import subprocess
import tempfile
import unittest

import ov_stateful110 as S  # noqa: E402  (puts the module's py/ on the path)
import ov_stateful111 as S1
import ov_codes
import ov_main
import ov_ovpn as O
import ov_ovprof as P

C = ov_codes.code
NIGHTLY = S.NIGHTLY
LUA = S.LUA
PROBE_FRESH = 600  # contract: setting ovpn_probe_fresh
GUARD_FRESH = 900  # contract: the guard trusts an alive answer this long
RATE_GAP, MAX_CONC, TIMEOUT_UDP = 60, 4, 3  # design 6
PROBE_SLACK = TIMEOUT_UDP + 2  # the probe's own cost before the first login: the request tick + the answer (time-to-carrier compare)
IPV4 = re.compile(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$')
CODES_PROBE = ('OWN-OVPN-PROBE', 'OWN-OVPN-PROBE-SKIP', 'OWN-OVPN-PROBE-CAL-BAD', 'OWN-OVPN-PROBE-HELPER')


def code_or_none(key):
    return ov_codes.BY_KEY.get(key)


# -- which product parts are in this tree (the tests that need a missing part are expectedFailure with the reason) ----------------------
PRODUCT = {}  # the merge may pin a part here: {'A': True, 'B': True, 'C': True, 'R': True}; HS_PROBE_PARTS='ABCR' overrides everything


def _src(name):
    try:
        with open(str(S.PKG / 'py' / name), encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def _fn_body(text, name):
    i = text.find('def %s(' % name)
    if i < 0:
        return ''
    j = text.find('\n    def ', i + 10)
    return text[i:j if j > 0 else len(text)]


def parts():
    """A = the helper + facts + codes 664-667 (feat/a12-111-ovprobe); R = the controller asks (ovprobe_req in ov_ctl); B = the walk skips
    (the executor's pick reads the probe: ov_ovprof); C = the outage guard reads the probe (ov_ctl guard_live)"""
    env = os.environ.get('HS_PROBE_PARTS')
    if env is not None:
        return set(env.upper())
    ctl = _src('ov_ctl.py')
    out = set()
    if all(code_or_none(k) for k in CODES_PROBE):
        out.add('A')
    if 'ovprobe_req' in ctl:
        out.add('R')
    if 'ovprobe' in _src('ov_ovprof.py'):
        out.add('B')
    if 'ovprobe' in _fn_body(ctl, 'guard_live'):
        out.add('C')
    for k, v in PRODUCT.items():
        (out.add if v else out.discard)(k)
    return out


PARTS = parts()


def pending(need, why):
    """a test that needs product part(s) `need` (a string of A/B/C/R): expectedFailure (with `why`) while one is missing - the merge of the
    product branches turns it into a normal test by itself (an unexpected success fails the gate: then pin PRODUCT / check the detection)"""
    def deco(fn):
        miss = sorted(set(need) - parts())
        if not miss:
            return fn
        fn.__doc__ = (fn.__doc__ or '') + '\nEXPECTED FAILURE until product part(s) %s land: %s' % (','.join(miss), why)
        return unittest.expectedFailure(fn)
    return deco


# -- the fake probe helper --------------------------------------------------------------------------------------------------------------
class World:
    """the daemon's probe side (see the header): answers, calibration, rate limits, the requests of the controller"""

    def __init__(self, hosts, opt):
        self.hosts = hosts  # {tid: [{'host', 'port', 'proto'}]}
        self.on = opt.get('on', True)
        self.drops = set(opt.get('drops') or [])  # the tunnels whose provider drops every probe
        self.rtt = int(opt.get('rtt', 40))
        self.reset()
        self.log, self.reqs, self.bad = [], [], []  # sent (abs, up, ip, answered, kind, boot); (abs, [ips]); I-PROBE-RATE / -REQ findings

    def reset(self):
        """a boot: the daemon's RAM is gone"""
        self.boot = getattr(self, 'boot', -1) + 1
        self.res, self.cal, self.last, self.flight, self.queue = {}, {}, {}, [], []

    def tid_of(self, ip):
        return next((tid for tid, hs in self.hosts.items() if any(h['host'] == ip for h in hs)), None)

    def spec_of(self, ip):
        tid = self.tid_of(ip)
        return next((h for h in self.hosts.get(tid) or [] if h['host'] == ip), None)

    def _answers(self, ip, truth):
        return self.tid_of(ip) not in self.drops and truth(ip)

    def _send(self, ip, up, now_abs, truth):
        if self.last.get(ip) is not None and 0 <= up - self.last[ip] < RATE_GAP:
            return False
        if len(self.flight) >= MAX_CONC:
            return False
        self.last[ip] = up
        a = self._answers(ip, truth)
        self.flight.append((up + (1 if a else TIMEOUT_UDP), ip, a))
        self.log.append((now_abs, up, ip, a, 'walk', self.boot))
        self.maxconc = max(getattr(self, 'maxconc', 0), len(self.flight))
        return True

    def tick(self, up, now_abs, truth):
        """the start of a tick: send what was asked (limits), land what is due -> the landed answers"""
        keep = []
        for ip in self.queue:
            if not self._send(ip, up, now_abs, truth) and len(self.flight) >= MAX_CONC:
                keep.append(ip)  # only the concurrency limit defers; a rate-limited ask is dropped (the controller asks again)
        self.queue = keep
        landed, fl = [], []
        for x in self.flight:
            (landed if x[0] <= up else fl).append(x)
        self.flight = fl
        for due, ip, a in landed:
            h = self.spec_of(ip) or {}
            self.res[ip] = {'alive': bool(a), 'at': due, 'rtt_ms': self.rtt if a else None, 'proto': h.get('proto', 'udp'),
                            'port': h.get('port', 1194)}
        return landed

    def calibrate(self, tid, ip, up, now_abs, truth):
        """right after a successful real login: one probe of that host, answered at once (the session is up)"""
        a = self._answers(ip, truth)
        self.last[ip] = up
        self.log.append((now_abs, up, ip, a, 'cal', self.boot))
        h = self.spec_of(ip) or {}
        self.res[ip] = {'alive': bool(a), 'at': up, 'rtt_ms': self.rtt if a else None, 'proto': h.get('proto', 'udp'), 'port': h.get('port', 1194)}
        old = self.cal.get(tid)
        self.cal[tid] = 'ok' if a else 'bad'
        return old != 'bad' and self.cal[tid] == 'bad'

    def view(self, tid=None):
        """facts['ovprobe'] (of one tunnel when tid): the answers of the calibrated-or-unknown tunnels only"""
        out = {}
        for ip, r in self.res.items():
            t = self.tid_of(ip)
            if self.cal.get(t) == 'bad' or (tid is not None and t != tid):
                continue
            out[ip] = dict(r)
        return out

    def facts(self, facts):
        if not self.on:
            return facts
        facts['ovprobe'] = self.view()
        facts['ovprobe_on'] = True
        facts['ovprobe_cal'] = dict(self.cal)
        facts['ovprobe_fresh'] = PROBE_FRESH
        facts['ovprobe_req'] = []
        return facts

    def pop_cal_bad(self):
        return []

    def asked(self, facts, now_abs, model_hosts, wg_hosts, up=None, truth=None, wan=True, busy=()):
        req = facts.get('ovprobe_req') if isinstance(facts, dict) else None
        if not isinstance(req, list) or not req:
            return []
        self.reqs.append((now_abs, list(req)))
        for ip in req:
            m = IPV4.match(ip) if isinstance(ip, str) else None
            if m is None or any(int(g) > 255 for g in m.groups()):
                self.bad.append(('I-PROBE-REQ', now_abs, 'ovprobe_req holds %r (not an IPv4 address)' % (ip,)))
            elif ip in wg_hosts or ip not in model_hosts:
                self.bad.append(('I-PROBE-REQ', now_abs, 'ovprobe_req holds %s - not an OpenVPN host of the model' % ip))
            elif ip not in self.queue:
                self.queue.append(ip)
        return req

    def fresh_dead(self, ip, up):
        r = self.view().get(ip)
        return r is not None and r['alive'] is False and 0 <= up - r['at'] < PROBE_FRESH

    def fresh_alive(self, ip, up, age):
        r = self.view().get(ip)
        return r is not None and r['alive'] is True and 0 <= up - r['at'] < age


try:  # the producer's pure scheduler (feat/a12-111-ovprobe, part A); absent on a tree without it -> the model World above
    import ov_ovprobe as OP
except ImportError:  # pragma: no cover - the tree before part A
    OP = None


class RealWorld(World):
    """the REAL daemon scheduler of part A (ov_ovprobe.targets / plan / absorb / facts_of / cal_ask - the pure functions ov_ovprobed
    drives) with the FAKE helper process: the helper's lines come from the scenario's truth (alive / dead; the provider's drops), CONC
    probes at once inside one helper run, a silent host after TIMEOUT s, one helper at a time (a new batch only after the last one was
    reaped) - like ov_ovprobed.facts (before decide: reap + facts) and .step (after decide: the requests + the next batch). `model` = the
    model the daemon hands to the controller (ov_main passes the same one to ov_ovprobed)"""

    def __init__(self, hosts, opt, model):
        self.model = model
        World.__init__(self, hosts, opt)

    def reset(self):
        World.reset(self)
        self.ps, self.run, self.req, self.cal_new = {}, None, [], []

    @property
    def cal(self):
        return dict((self.ps or {}).get('cal') or {})

    @cal.setter
    def cal(self, v):  # World.reset assigns it; the scheduler state owns it here
        pass

    def settings(self):
        return {'ovpn_probe': 1 if self.on else 0, 'ovpn_probe_fresh': PROBE_FRESH}

    def tg(self):
        return OP.targets(self.model)

    def tick(self, up, now_abs, truth):
        if self.run is None or up < self.run['end']:
            return []
        run, self.run = self.run, None
        self.ps, sm = OP.absorb(self.ps, run['lines'], run['t0'], up)
        self.cal_new += list(sm.get('cal_bad') or [])
        return [(run['t0'] + x['dt'], x['ip'], x['state'] == 'alive') for x in run['lines'] if x.get('why') != 'cal']

    def pop_cal_bad(self):
        out, self.cal_new = self.cal_new, []
        return out

    def calibrate(self, tid, ip, up, now_abs, truth):
        h = self.spec_of(ip) or {}
        self.ps = OP.cal_ask(self.ps, tid, '%s:%s/%s' % (ip, h.get('port', 1194), h.get('proto', 'udp')))
        return False  # the verdict lands with the next helper run (VPN-OWN-666 then)

    def view(self, tid=None):
        f, _on, _cal = OP.facts_of(self.ps, self.tg(), self.settings())
        return {ip: dict(r) for ip, r in f.items() if tid is None or self.tid_of(ip) == tid}

    def facts(self, facts):
        f, on, cal = OP.facts_of(self.ps, self.tg(), self.settings())
        facts.update(ovprobe=f, ovprobe_on=on, ovprobe_cal=cal, ovprobe_fresh=PROBE_FRESH, ovprobe_req=[])
        return facts

    def asked(self, facts, now_abs, model_hosts, wg_hosts, up=None, truth=None, wan=True, busy=()):
        World.asked(self, facts, now_abs, model_hosts, wg_hosts)
        known = {t['ip'] for t in self.tg()}
        for ip in self.queue:
            if ip in known and ip not in self.req:
                self.req.append(ip)
        self.queue = []
        if self.run is not None or not wan or up is None:
            return
        jobs, ps = OP.plan(self.ps, self.tg(), self.req, list(busy), up, self.settings(), True)
        if not jobs:
            return
        self.ps = ps
        planned = {j['ip'] for j in jobs}
        self.req = [ip for ip in self.req if ip not in planned]
        lines = []
        for k, j in enumerate(jobs):
            a = self._answers(j['ip'], truth)
            dt = (k // MAX_CONC) * TIMEOUT_UDP + (self.rtt / 1000.0 if a else TIMEOUT_UDP)
            lines.append(dict(j, state='alive' if a else 'dead', rtt_ms=self.rtt if a else None, dt=dt))
            self.log.append((now_abs, up, j['ip'], a, j['why'], self.boot))
        self.maxconc = max(getattr(self, 'maxconc', 0), min(len(jobs), MAX_CONC))
        self.run = {'t0': up, 'lines': lines, 'end': up + int(max(x['dt'] for x in lines)) + 1}


def make_world(hosts, opt, model):
    """the real scheduler when part A is in the tree (opt 'real': False = the model World), else the model World"""
    if OP is not None and opt.get('real', True):
        return RealWorld(hosts, opt, model)
    return World(hosts, opt)


def _pick_facts(world, t, tid):
    """MERGE POINT (integ -111, part B in): the executor's pick facts exactly as the daemon gives them - ov_main._ovpn_epf(t), whose
    'probe' is t.probe set by App.ovpn_probe_in in _probe_in (the probe off / a bad calibration / nothing fresh: no 'probe')"""
    return ov_main._ovpn_epf(t)


class _ProbeApp:
    """the part of ov_main.App that App.ovpn_probe_in reads: the executors and the settings"""

    def __init__(self, ex):
        self._ov, self.settings = ex, {}


def _probe_in(ex, facts, up):
    """MERGE POINT (integ -111, part B in): like ov_main (ov_ovprobed.facts, then App.ovpn_probe_in BEFORE the executors' facts) - every
    executor gets t.probe and the controller's facts ovpn_pdead / ovpn_ahead; the caller then re-reads ovpn_next / ovpn_waits /
    ovpn_untried (they read t.probe)"""
    ov_main.App.ovpn_probe_in(_ProbeApp(ex), facts, up)


def _may_host(t, host, now, probed=False):
    """MERGE POINT (reconcile -111, part C in): the executor double of ov_stateful110 / ov_stateful111 (_T) gets the check the real one
    has (ov_ovrun.Tunnel.may_host): its own hold, the account's gap / pace / pause, the member's episode; `probed` = a login on a probe
    answer after the host's last failure (its own soft hold skipped, like the continuous test). Without it ov_main.ovpn_try said «no host
    may be taken on a probe» for every host (a test double) - the guard and the all-dead rounds of part C never ran in this harness"""
    f = {'single': P.single_host(t.entry)}
    if t.ep is not None:
        f['ep'] = t.ep
    if probed:
        f['testing'] = True
    return O.may_try(t.st, host, now, t.cfg, f)


S._T.may_host = _may_host
S1._T.may_host = _may_host


def _guard_idx(ent, act):
    """MERGE POINT: the host the guard (or the all-dead probe round) named for the OpenVPN member, as an index of the entry"""
    a = act.get('host') or act.get('addr') if isinstance(act, dict) else None
    if not isinstance(a, str):
        return None
    a = a.split(':')[0]
    return next((i for i, h in enumerate(ent.get('servers') or []) if h['host'] == a), None)


def need_hooks(cls, name):
    """the probe harness drives ov_stateful110 / ov_stateful111 through their probe hooks (_pick / _facts / _decided / _logged, and
    _model for the pair) - committed on test/a12-111-probe 0be3d469f. A tree that has these test files but the OLD harness would run
    without any probe (world None, AttributeError far away): fail here, at once, with the reason"""
    miss = [h for h in ('_pick', '_facts', '_decided', '_logged') + (('_model',) if name == 'ov_stateful110.py' else ()) if not hasattr(cls, h)]
    if miss:
        raise AssertionError('%s has no probe hooks %s: run the probe tests on the tree of test/a12-111-probe (0be3d469f or later), '
                             'not with the test files copied onto an older harness' % (name, miss))


class _Judge:
    """the probe invariants shared by the pair and the provider run (per OpenVPN tunnel)"""

    def _probe_init(self, popt):
        self.popt = dict(popt or {})
        self.world = None
        self.touched = set()  # hosts that had a real login or carried
        self.ovlog = []  # (abs, up, tid, host, ok, ep_key)
        self.ptl = []  # (abs, {answering hosts}) per tick: the truth of the probe
        self.picks = []  # pick calls for the Lua twin
        self.cur = {}
        self.guard_bad = []

    def _check_login(self, tid, h, up, now_abs, ep_key):
        w = self.world
        # I-PROBE-SKIP is the rule of the walk (part B): with only the producer (A) in the tree the facts carry answers that nothing reads yet
        if 'B' in PARTS and w is not None and w.on and w.cal.get(tid) != 'bad' and w.fresh_dead(h, up):
            alld = all(w.fresh_dead(x['host'], up) for x in w.hosts[tid])
            if not (w.cal.get(tid) is None and alld):
                self.problems.append(('I-PROBE-SKIP', now_abs, 'a real login of %s to %s, probed dead %.0f s ago (fresh %d, cal %s)' % (
                    tid, h, up - w.view()[h]['at'], PROBE_FRESH, w.cal.get(tid))))
        # I-OV: no repeated IP in an episode while a live host of it is untried
        mine = [x for x in self.ovlog if x[2] == tid and x[5] == ep_key and ep_key is not None]
        if any(x[3] == h for x in mine):
            done = {x[3] for x in mine}
            ans = self.ptl[-1][1] if self.ptl else set()
            live = [x['host'] for x in (w.hosts[tid] if w is not None else self._hosts_of(tid))
                    if x['host'] in ans and x['host'] not in done and not (w is not None and w.on and w.fresh_dead(x['host'], up))]
            if live:
                self.problems.append(('I-OV', now_abs, '%s logs in to %s again in its episode while %s answer and are untried' % (tid, h, live)))

    def _pskip(self, t, tid, up, now_abs):
        """MERGE POINT (reconcile -111, part B in): VPN-OWN-665 the way the executor says it (ov_ovrun.Tunnel._say_pskip, at the switch
        that reads t.probe): once per untried host skipped by a fresh probe «dead» and failure episode - tunnel, server (the row id), state,
        n. Before: the harness looked for 665 in pick's why list, where part B never puts it (no 665, no 203 probed in any run)"""
        k = code_or_none('OWN-OVPN-PROBE-SKIP')
        pr = getattr(t, 'probe', None)
        if not k or not isinstance(pr, dict):
            return
        srv = t.entry.get('servers') or []
        pd = sorted(i for i in (pr.get('dead') or []) if isinstance(i, int) and 0 <= i < len(srv))
        hs = []
        for i in pd:
            if srv[i]['host'] not in hs and not O.tried(t.st, srv[i]['host'], up, t.ep):
                hs.append(srv[i]['host'])
        ek = t.ep if t.ep is not None else 0
        old = getattr(t, 'pskip', None) or {}
        said = {h: old[h] for h in hs if h in old}
        for i in pd:
            h = srv[i]['host']
            if h in hs and said.get(h) != ek:
                said[h] = ek
                kv = [('tunnel', tid), ('server', srv[i].get('id') or 'h%d' % (i + 1)), ('state', 'dead'), ('n', len(hs))]
                if isinstance(self, S.Run):
                    self.say(now_abs, k, kv)
                else:  # ov_stateful111.Run.say(t, code, **fields)
                    self.say(now_abs, k, **dict(kv))
        t.pskip = said

    def _check_memory(self, tid, t, st, now_abs):
        """I-PROBE-NOT-TRY on the executor's memory and the controller's walk memory"""
        for h in [x['host'] for x in t.entry.get('servers') or []] if hasattr(t, 'entry') else []:
            if h not in self.touched and O.has_failed(t.st, h):
                self.problems.append(('I-PROBE-NOT-TRY', now_abs, 'the executor of %s holds a failure record of %s that never had a login' % (tid, h)))
                self.touched.add(h)  # once
        for sec in ('failed_at', 'tried', 'blocked'):
            d = st.get(sec) if isinstance(st, dict) else None
            for k, v in (d or {}).items() if isinstance(d, dict) else []:
                keys = list(v.keys()) if isinstance(v, dict) else [k]
                for x in keys:
                    if isinstance(x, str) and IPV4.match(x) and x not in self.touched and self.world is not None and self.world.tid_of(x):
                        self.problems.append(('I-PROBE-NOT-TRY', now_abs, 'the controller keeps %s in %s without a login' % (x, sec)))
                        self.touched.add(x)


# -- the pair run with the probe ---------------------------------------------------------------------------------------------------------
class ProbeRun(S.Run, _Judge):
    """ov_stateful110.Run + the fake probe helper; spec['probe'] = {'on': bool, 'drops': ['v1'], 'rtt': ms} (absent = the run of today)"""

    def __init__(self, spec, ids=None, record=False):
        need_hooks(S.Run, 'ov_stateful110.py')
        S.Run.__init__(self, spec, ids, record)
        self._probe_init(spec.get('probe'))
        self.first = True

    def _hosts_of(self, tid):
        return self.ent['servers']

    def _model(self, model, ent):
        model = copy.deepcopy(model)
        model['openvpn'][0]['servers'] = ent['servers']  # the daemon's model names the hosts (the controller maps them to IPs)
        for e in model['openvpn']:
            e.setdefault('tls', 'auth')  # a profile with a static key (tls-auth): the probe applies (ov_ovprobe.targets)
        self.world = make_world({'v1': ent['servers']}, self.popt, model) if self.spec.get('probe') else None
        self.wg_hosts = {s['host'] for s in model['servers']}
        return model

    def _truth(self, ip):
        return bool(self.wan_now) and ip in self.ov_alive_now  # alive or auth (a refused host answers the probe)

    def _facts(self, facts, up, now_abs, app, t, ent, cfg):
        self._t = t
        self.ptl.append((now_abs, {h['host'] for h in ent['servers'] if self._truth(h['host'])}))
        if self.carrying_now and t.idx is not None:
            self.touched.add(ent['servers'][t.idx]['host'])
        w = self.world
        if w is None:
            return facts
        if self.first and self.carrying_now and t.idx is not None and self._truth(ent['servers'][t.idx]['host']):
            self._calibrate('v1', ent['servers'][t.idx]['host'], up, now_abs)  # the process stood on it before the run: its login
        self.first = False
        landed = w.tick(up, now_abs, self._truth)
        a = code_or_none('OWN-OVPN-PROBE')
        if landed and a:
            self.say(now_abs, a, [('tunnel', 'v1'), ('n', len(landed)), ('alive', sum(1 for x in landed if x[2])),
                                  ('dead', sum(1 for x in landed if not x[2]))])
        for tid in w.pop_cal_bad():
            c = code_or_none('OWN-OVPN-PROBE-CAL-BAD')
            if c:
                self.say(now_abs, c, [('tunnel', tid)])
        self.cur = w.facts(facts)
        _probe_in(app._ov, self.cur, up)  # integ -111: the daemon's order - the probe's answers first, then the executors' facts
        nxt = self._pick(ent, t, up, None, now_abs)[0]
        wt, fr = app.ovpn_waits(up)
        self.cur.update(ovpn_next={'v1': nxt is not None}, ovpn_wait=wt, ovpn_fresh=fr, ovpn_untried=app.ovpn_untried(up))
        self.cur['ovpn_try'] = app.ovpn_try(up)  # reconcile -111: the daemon's facts ovpn_try (ov_main, part C) - the guard / rounds read them
        return self.cur

    def _calibrate(self, tid, ip, up, now_abs):
        if self.world.calibrate(tid, ip, up, now_abs, self._truth):
            c = code_or_none('OWN-OVPN-PROBE-CAL-BAD')
            if c:
                self.say(now_abs, c, [('tunnel', tid)])

    def _decided(self, act, st, facts, up, now_abs):
        self._check_memory('v1', self._t, st, now_abs)
        if self.world is not None:
            t = self._t
            busy = [self.ent['servers'][t.idx]['host']] if self.carrying_now and t.idx is not None else []
            self.world.asked(facts, now_abs, {h['host'] for h in self.ent['servers']}, self.wg_hosts, up, self._truth, self.wan_now, busy)
            if self.record and self.calls and self.calls[-1].get('fn') == 'decide':
                self.calls[-1]['out'] = list(self.calls[-1]['out']) + [json.loads(json.dumps(facts.get('ovprobe_req') or []))]
        for e in st.get('ev') or []:
            if e.get('code') == C('OWN-OUTAGE-GUARD') and e.get('tunnel') == 'v1':
                self._guard_v1 = True
        if act.get('guard') and act.get('tunnel') == 'v1':
            self._guard_v1 = act

    def _pick(self, ent, t, up, act, now_abs):
        f = _pick_facts(self.world, t, 'v1')
        if act is not None and act.get('tunnel') == 'v1' and (act.get('guard') or _guard_idx(ent, act) is not None):
            gi = _guard_idx(ent, act)
            if act.get('guard'):
                h = ent['servers'][gi]['host'] if gi is not None else None
                if h is None or self.world is None or not self.world.fresh_alive(h, up, GUARD_FRESH):
                    self.problems.append(('I-GUARD-FRESH', now_abs, 'the outage guard takes v1 on %s - not probed alive within %d s' % (h, GUARD_FRESH)))
            if gi is not None:
                return gi, None, []
        args = json.loads(json.dumps([ent, t.idx, t.st, up, t.cfg, f])) if self.record else None  # the inputs BEFORE the call
        out = P.pick(ent, t.idx, t.st, up, t.cfg, f)
        if self.record:
            self.calls.append({'fn': 'pick', 'args': args, 'out': json.loads(json.dumps(list(out)))})
        if act is not None:
            self._pskip(t, 'v1', up, now_abs)
        return out

    def _logged(self, t, h, ok, up, now_abs):
        ep_key = (self.boot, t.ep) if t.ep is not None else None
        self._check_login('v1', h, up, now_abs, ep_key)
        self.touched.add(h)
        self.ovlog.append((now_abs, up, 'v1', h, ok, ep_key))
        if ok and self.world is not None:
            self._calibrate('v1', h, up + S.ATTEMPT, now_abs)

    def _powercut(self, st, app, t, up, cfg):
        out = S.Run._powercut(self, st, app, t, up, cfg)
        if self.world is not None:
            self.world.reset()
        return out


def _walk_ends(run):
    out = []
    for ln in run.journal:
        p = ln.split()
        # only the walk end «every host tried» (why=tried); an account stop (why=VPN-OWN-111 / 113 ...) is no claim about the hosts
        if len(p) > 2 and p[1] == C('OWN-WALK-DONE') and 'tunnel=v1' in ln and ' why=tried' in ln and 'bridge=' not in ln:
            out.append(float(p[0]))
    return out


def judge_probe(run):
    """-> the probe findings of a run (see the header) + the harness' own problems + trace_conform"""
    out = [{'rule': p[0], 'sev': 'product', 't': p[1], 'msg': p[2]} for p in run.problems]
    w = run.world
    if w is not None:
        out += [{'rule': p[0], 'sev': 'product', 't': p[1], 'msg': p[2]} for p in w.bad]
        seen = {}
        for a, up, ip, _ans, kind, boot in w.log:
            if kind not in ('walk', 'req', 'bg'):  # a calibration is exempt from the host gap (design 5, ov_ovprobe.plan)
                continue
            if (ip, boot) in seen and 0 <= up - seen[(ip, boot)] < RATE_GAP:
                out.append({'rule': 'I-PROBE-RATE', 'sev': 'harness', 't': a, 'msg': '%s probed twice within %d s' % (ip, RATE_GAP)})
            seen[(ip, boot)] = up
        if getattr(w, 'maxconc', 0) > MAX_CONC:
            out.append({'rule': 'I-PROBE-RATE', 'sev': 'harness', 't': 0, 'msg': '%d probes in flight' % w.maxconc})
    # I-PROBE-NOT-TRY on the 203 records: tried_ovpn never above the real logins (290) of its boot so far (a record may carry the counts of
    # the whole episode - owner 30.11 - so the bound is the boot's; the exact count is pinned by the ov_trans unit test PB-TRANS)
    n290 = 0
    for ln in run.journal:
        if ln.startswith('# hs-trace: boot='):
            n290 = 0
        elif ' %s ' % C('OWN-OVPN-HOST-TRY') in ln:
            n290 += 1
        elif ' %s ' % C('OWN-TRANSITION') in ln:
            f = dict(x.split('=', 1) for x in ln.split()[2:] if '=' in x)
            try:
                tov = int(f.get('tried_ovpn') or 0)
            except ValueError:
                continue
            if tov > n290:
                out.append({'rule': 'I-PROBE-NOT-TRY', 'sev': 'product', 't': float(ln.split()[0]),
                            'msg': '203 tried_ovpn=%d with %d real logins (290) in the boot' % (tov, n290)})
    # G1-PROBE: the walk end of v1 only after every host answering for the whole episode had its login
    for te in _walk_ends(run):
        eps = [x for x in run.ovlog if x[0] <= te and x[5] is not None]
        if not eps:
            continue
        ep = eps[-1][5]
        start = min(x[0] for x in eps if x[5] == ep)
        done = {x[3] for x in eps if x[5] == ep}
        win = [s for (a, s) in run.ptl if start <= a <= te]
        if not win:
            continue
        always = set.intersection(*win)
        miss = sorted(always - done)
        if miss:
            out.append({'rule': 'G1-PROBE', 'sev': 'product', 't': te, 'msg': 'VPN-OWN-159 v1 with %s answering the whole episode and never logged in' % miss})
    found, _ = S.trace_conform.check_lines('probe111-%s' % run.spec.get('seed'), [ln for ln in run.journal if not _probe_line(ln)],
                                           hints={'bridge': run.spec['bridge']})
    return out + found


def _probe_line(ln):
    p = ln.split()
    return len(p) > 1 and p[1] in [c for c in (code_or_none(k) for k in CODES_PROBE) if c]


def run_probe(spec, record=False):
    return ProbeRun(spec, record=record).run()


def with_probe(spec, on=True, **opt):
    sp = copy.deepcopy(spec)
    sp['probe'] = dict({'on': on}, **opt)
    sp['cfg'] = dict(sp.get('cfg') or {}, ovpn_probe='on' if on else 'off', ovpn_probe_fresh=PROBE_FRESH)
    return sp


def without_probe(spec):
    sp = copy.deepcopy(spec)
    sp.pop('probe', None)
    sp['cfg'] = dict(sp.get('cfg') or {}, ovpn_probe='off', ovpn_probe_fresh=PROBE_FRESH)
    return sp


def ov_logins(run):
    return [x for x in run.attempts if x[1] == 'v1']


def first_ov_ok(run, t0):
    return next((t for (t, _c, _cok, _wg, ok) in run.timeline if t >= t0 and ok), None)


def death_time(spec):
    ts = [e[0] for e in spec['events'] if e[1] in ('ov_dead', 'ov_all') and (e[1] != 'ov_all' or e[2] == 'dead')]
    return min(ts) if ts else 0


def compare(spec, **opt):
    """LIVENESS: (findings, on-run, off-run) of the same spec with the probe on and without it"""
    on = run_probe(with_probe(spec, **opt))
    off = run_probe(without_probe(spec))
    bad = []
    n_on, n_off = len(ov_logins(on)), len(ov_logins(off))
    if n_on > n_off:
        bad.append(('LIVE-LOGINS', 'the probe spent %d OpenVPN logins, without it %d' % (n_on, n_off)))
    t0 = death_time(spec)
    a, b = first_ov_ok(on, t0), first_ov_ok(off, t0)
    if b is not None and (a is None or a > b + PROBE_SLACK):
        bad.append(('LIVE-TIME', 'the first working OpenVPN carrier at %s with the probe, %s without it (+%d s slack)' % (a, b, PROBE_SLACK)))
    return bad, on, off


def static_spec(seed):
    """a pair scenario whose OpenVPN truth is STATIC after the death (the liveness compare is fair: no host comes back while a probe answer
    is fresh): m hosts, the current one and a random part of the others die at once; maybe every WireGuard server too, an AUTH host, a
    power cut in the middle of the walk"""
    r = random.Random(7000 + seed)
    m = r.randint(3, 8)
    t0 = r.randint(30, 90)
    dead = [1] + [i for i in range(2, m + 1) if r.random() < 0.5]
    if len(dead) == m:
        dead.pop()
    # R2 (critic M-1 / M-2): a part of the other dead hosts is dead long before (silent in the background rounds) - the probe can say
    # «dead» for them right after the failure (one more silence); a host dying with the carrier needs two silences after it (none in time)
    ev = [[t0 if i == 1 or r.random() < 0.5 else 0, 'ov_dead', i] for i in dead]
    alive = [i for i in range(1, m + 1) if i not in dead]
    if r.random() < 0.4:
        ev.append([t0, 'wg_all', 'dead'])
    if r.random() < 0.3 and len(alive) > 1:
        ev.append([max(1, t0 - 10), 'ov_refuse', r.choice(alive)])  # answers the probe, the login is refused
    if r.random() < 0.25:
        ev.append([t0 + r.randint(5, 60), 'powercut', None])
    ev.sort(key=lambda x: (x[0], str(x[1]), str(x[2])))
    return {'seed': 'st%d' % seed, 'n': r.randint(2, 4), 'm': m, 'ticks': 600, 'bridge': r.choice(('on', 'off')),
            'carrier': r.choice(('v1', 'v1', 't1')), 'test': 'off', 'events': ev}


# -- named pair scenarios ---------------------------------------------------------------------------------------------------------------
def scn_half_dead(bridge='off', m=6):
    """half the hosts dead (the current one among them), the rest alive. Reconcile -111: the other dead hosts are dead from the start
    (the boot's background probe round sees them), the current one dies at 40 s. The walk never waits for a probe answer (part B, the
    lesson C1 -110) and the producer probes a host at most once per 60 s (design 6) - hosts that die in the same second as the carrier,
    40 s after the boot round, cannot be known dead before the first login of the walk (that was D's first version: 3 logins either way)"""
    return {'seed': 'half-%s' % bridge, 'n': 3, 'm': m, 'ticks': 400, 'bridge': bridge, 'carrier': 'v1', 'test': 'off',
            'events': [[0, 'ov_dead', i] for i in range(2, m // 2 + 1)] + [[40, 'ov_dead', 1]]}


def scn_half_late(bridge='off', m=6):
    """R2 (critic M-1 / M-2): hosts 2-3 dead from the start (silent in every background round before the failure), the current host 1
    and host 4 die at 120 s - right when the background round (ovpn_probe_every 60 s) may probe again (HOST_GAP 60 s): the failure
    episode asks every host again (an answer from before it never skips a host - M-1): 2-3 silent again = «dead» after the episode began
    -> skipped (665, 203 probed), host 4 (one silence after its answer) unknown, 5-6 answer. The first login (before the answers land)
    follows the older «alive» order and meets the dead host 4. Logins: probe 2 (h4, h5), without 4 (h2, h3, h4, h5)"""
    return {'seed': 'late-%s' % bridge, 'n': 3, 'm': m, 'ticks': 450, 'bridge': bridge, 'carrier': 'v1', 'test': 'off',
            'events': [[0, 'ov_dead', 2], [0, 'ov_dead', 3], [120, 'ov_dead', 1], [120, 'ov_dead', 4]]}


def scn_auth(bridge='off'):
    """host 2 answers the probe but its login is refused (AUTH_FAILED); host 1 (current) dies; hosts 3.. alive"""
    return {'seed': 'auth-%s' % bridge, 'n': 3, 'm': 4, 'ticks': 450, 'bridge': bridge, 'carrier': 'v1', 'test': 'off',
            'events': [[10, 'ov_refuse', 2], [40, 'ov_dead', 1]]}


def scn_powercut(bridge='off'):
    """the power goes in the middle of the OpenVPN walk (5 of 7 hosts dead)"""
    return {'seed': 'cut-%s' % bridge, 'n': 3, 'm': 7, 'ticks': 500, 'bridge': bridge, 'carrier': 'v1', 'test': 'off',
            'events': [[40, 'ov_dead', i] for i in (1, 2, 3, 5, 6)] + [[75, 'powercut', None]]}


def scn_all_dead(bridge='off', back=4, at=250, m=6):
    """every host and every WireGuard server dead, then ONE host answers again at `at`: probe rounds, a login only on it"""
    return {'seed': 'alldead-%s' % bridge, 'n': 3, 'm': m, 'ticks': at + 400, 'bridge': bridge, 'carrier': 'v1', 'test': 'off',
            'events': [[40, 'ov_all', 'dead'], [40, 'wg_all', 'dead'], [at, 'ov_alive', back]]}


# -- the provider run (main NordVPN + reserve Proton) with the probe ---------------------------------------------------------------------
class ProbeProvRun(S1.Run, _Judge):
    """ov_stateful111.Run + the fake probe helper for BOTH providers' OpenVPN members (v1 main, v2 reserve); spec['probe'] as ProbeRun"""

    def __init__(self, spec, record=False):
        need_hooks(S1.Run, "ov_stateful111.py")
        S1.Run.__init__(self, spec, record)
        self._probe_init(spec.get('probe'))
        self.first = True
        self.ex = None

    def _new_app(self):
        self._app = S1.Run._new_app(self)  # integ -111: _facts reads the executors' facts after the probe (ovpn_waits / ovpn_untried)
        return self._app

    def _hosts_of(self, tid):
        return self.ex[tid].entry['servers']

    def _truth(self, ip):
        if not self.wan_now:
            return False
        tid = self.world.tid_of(ip) if self.world is not None else ('v1' if ip.startswith('10.8.') else 'v2')
        return ip in (self.hosts_alive_now.get(tid) or set())

    def _facts(self, facts, t_up, now_abs, ex, cfg):
        self.ex = ex
        if self.first:
            self.wg_hosts = {s['host'] for s in self.model0['servers']}
            if self.spec.get('probe'):
                self.world = make_world({tid: x.entry['servers'] for tid, x in ex.items()}, self.popt, self._pmodel(ex))
        self.ptl.append((now_abs, {h['host'] for x in ex.values() for h in x.entry['servers'] if self._truth(h['host'])}))
        for tid, x in ex.items():
            if x.carrying and x.idx is not None:
                self.touched.add(x.entry['servers'][x.idx]['host'])
        w = self.world
        if w is None:
            self.first = False
            return facts
        if self.first:
            for tid, x in ex.items():
                if x.carrying and x.idx is not None and self._truth(x.entry['servers'][x.idx]['host']):
                    w.calibrate(tid, x.entry['servers'][x.idx]['host'], t_up, now_abs, self._truth)
        self.first = False
        w.tick(t_up, now_abs, self._truth)
        facts = w.facts(facts)
        # integ -111 (part B in): the daemon's order - the probe's answers to the executors first, then their facts (both tiers)
        app = self._app
        _probe_in(ex, facts, t_up)
        nxt = {vid: self._pick(tx, vid, t_up, None, now_abs)[0] is not None for vid, tx in ex.items()}
        wt, fr = app.ovpn_waits(t_up)
        unt = app.ovpn_untried(t_up)
        facts.update(ovpn_next={'v1': nxt['v1']}, ovpn_wait=wt, ovpn_fresh=fr, ovpn_untried=unt)
        facts['ovpn_try'] = app.ovpn_try(t_up)  # reconcile -111: the daemon's facts ovpn_try (ov_main, part C) - the guard / rounds read them
        if isinstance(facts.get('reserve'), dict):
            facts['reserve'].update(ovpn_next={k: v for k, v in nxt.items() if k == 'v2'}, ovpn_wait=wt, ovpn_fresh=fr, ovpn_untried=unt)
        if isinstance(facts.get('reserve'), dict):
            r = facts['reserve']
            r['ovprobe'], r['ovprobe_on'], r['ovprobe_cal'] = facts['ovprobe'], True, facts['ovprobe_cal']
            r['ovprobe_req'] = facts['ovprobe_req']  # ONE list: whatever tier asks, the daemon probes
        self.cur = facts
        return facts

    def _decided(self, act, st, facts, t_up, now_abs):
        if self.world is not None:
            hosts = {h['host'] for x in self.ex.values() for h in x.entry['servers']}
            busy = [x.entry['servers'][x.idx]['host'] for x in self.ex.values() if x.carrying and x.idx is not None]
            self.world.asked(facts, now_abs, hosts, self.wg_hosts, t_up, self._truth, self.wan_now, busy)
        if self.ex is not None:
            for tid, x in self.ex.items():
                self._check_memory(tid, x, st, now_abs)

    def _pmodel(self, ex):
        m = {k: v for k, v in self.model0.items() if k != 'openvpn'}
        m['openvpn'] = [dict(x.entry, tls=x.entry.get('tls') or 'auth') for x in ex.values()]
        return m

    def _pick(self, t, tid, t_up, act, now_abs):
        if act is not None and act.get('tunnel') == tid:
            gi = _guard_idx(t.entry, act)
            if gi is not None:
                return gi, None, []
        out = P.pick(t.entry, t.idx, t.st, t_up, t.cfg, _pick_facts(self.world, t, tid))
        if act is not None:
            self._pskip(t, tid, t_up, now_abs)
        return out

    def _logged(self, t, tid, h, ok, t_up, now_abs):
        ep_key = (self.boot, tid, t.ep) if t.ep is not None else None
        self._check_login(tid, h, t_up, now_abs, ep_key)
        self.touched.add(h)
        self.ovlog.append((now_abs, t_up, tid, h, ok, ep_key))
        if ok and self.world is not None:
            self.world.calibrate(tid, h, t_up + S1.ATTEMPT, now_abs, self._truth)

    def _powercut(self, st, app, ex, t_up, model, up):
        out = S1.Run._powercut(self, st, app, ex, t_up, model, up)
        if self.world is not None:
            self.world.reset()
        return out


def prov_spec(seed):
    """a provider scenario: the main provider's OpenVPN partly dead, then the whole main provider dies (the reserve Proton present with
    its own OpenVPN hosts, some dead); static truth after the deaths (the liveness compare is fair)"""
    r = random.Random(9000 + seed)
    sp = S1.gen_spec(seed, nev=0)
    sp['m'], sp['q'] = r.randint(2, 4), r.randint(1, 3)
    t0 = r.randint(30, 120)
    ev = [[t0, 'host_dead', ['nord', i]] for i in range(1, sp['m'] + 1) if i == 1 or r.random() < 0.5]
    if r.random() < 0.6:
        ev.append([t0 + r.randint(0, 30), 'proto_dead', ['nord', 'wg']])
    if r.random() < 0.4:
        ev += [[t0 + 5, 'host_dead', ['proton', i]] for i in range(1, sp['q'] + 1) if r.random() < 0.5]
    if r.random() < 0.2:
        ev.append([t0 + r.randint(20, 80), 'power_cut', None])
    sp['events'] = sorted(ev, key=lambda x: (x[0], x[1]))
    sp['seed'] = 'pv%d' % seed
    sp['ticks'] = sp['ticks'] if NIGHTLY else 600  # the gate: 10 min of the provider level (nightly: 600..1200 s)
    return sp


def run_prov(spec, record=False):
    return ProbeProvRun(spec, record=record).run()


def compare_prov(spec, **opt):
    on = run_prov(with_probe(spec, **opt))
    off = run_prov(without_probe(spec))
    bad = []
    for tid in ('v1', 'v2'):
        a = len([x for x in on.attempts if x[1] == tid])
        b = len([x for x in off.attempts if x[1] == tid])
        if a > b:
            bad.append(('LIVE-LOGINS', '%s: the probe spent %d logins, without it %d' % (tid, a, b)))
    return bad, on, off


# -- the Lua twin replay of a probe run (decide with its ovprobe_req, the executor's pick with the probe facts) ----------------------------
def lua_replay(run):
    """-> None (the twins agree on every call, the controller's ovprobe_req and the executor's pick included) or the first difference"""
    if LUA is None:
        return 'no lua5.1'
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'calls.json')
        with open(path, 'w') as f:
            json.dump({'calls': run.calls}, f)
        r = subprocess.run([LUA, str(S.HERE / 'ov_driver_probe111.lua'), str(S.LIBLUA), path], capture_output=True, text=True,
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
        py = c['out']
        if c['fn'] == 'decide' and len(py) == 2:
            py = list(py) + [[]]
        if S._norm(py) != S._norm(lo):
            return {'i': i, 'fn': c['fn'], 'py': S._norm(py), 'lua': S._norm(lo)}
    if k != len(outs):
        return {'i': k, 'fn': 'count', 'py': k, 'lua': len(outs)}
    return None
