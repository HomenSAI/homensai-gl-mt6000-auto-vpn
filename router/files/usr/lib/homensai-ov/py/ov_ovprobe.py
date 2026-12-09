#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 ovprobe (owner 01.12 ~08:45 «встроить в -111»): the liveness PROBE of an OpenVPN host WITHOUT a login.
Design and the docker proof (OpenVPN 2.4 / 2.5 / 2.6, tls-auth + tls-crypt, UDP + TCP, no login line in the server logs):
the ovprobe design, its results and the reference prober (the packet code here comes from it; kept outside the package).

Two parts in one stdlib-only file:
1. The SCHEDULER (pure functions, no I/O; Lua twin: lua/ov_ovprobe.lua, tests/test_ov_ovprobe111.py replays the cases on both): which
   OpenVPN hosts are probed now (the background liveness every EVERY s per host, the controller's requests facts['ovprobe_req'], the key
   calibration after a real login), what the answers mean, and the FACTS the controller reads (contract, coordinator 01.12):
     facts['ovprobe']     = {ipv4: {'alive': bool, 'at': uptime s of the answer / the timeout, 'rtt_ms': int | None, 'proto', 'port'}}
                            missing key = unknown (no probe / an error / a closed TCP / the profile's calibration failed)
     facts['ovprobe_on']  = the setting ovpn_probe is on AND at least one OpenVPN profile is not calibrated «bad»
     facts['ovprobe_cal'] = {tunnel: 'ok' | 'bad'} (absent = not calibrated yet)
     facts['ovprobe_req'] = a FRESH list per tick: the controller appends the IPv4s it wants probed; the daemon probes them next tick
   The golden rule: a probe answer is NEVER an attempt of a host (only a real login, VPN-OWN-290, is one) - nothing here marks a host tried.
2. The HELPER process (`python3 ov_ovprobe.py --spec <0600 json in the 0700 RAM dir>`; the Lua daemon only schedules and reads the
   result, no crypto in Lua): one P_CONTROL_HARD_RESET_CLIENT_V2 per host wrapped with the profile's static key (tls-auth HMAC with the
   key direction / tls-crypt HMAC-SHA256 + AES-256-CTR), UDP (2 tries) or TCP (2-byte length); a verified P_CONTROL_HARD_RESET_SERVER_V2
   that ACKs our session = alive. The spec carries the static key (the secrets' 'tls' field ONLY - never the login / password), is read
   and REMOVED at once; the key is never in argv, a log line, the output or the status. Limits: at most CONC probes at once, PPS packets
   per second for the whole router, TIMEOUT s per UDP probe (TCP_TIMEOUT with the connect); one line of JSON per host on stdout.

States: alive (verified answer) | unverified (an answer that does not verify: the server runs) | dead (no answer) | refused (ICMP port
unreachable / TCP RST) | closed (TCP: connected, the server closed - a foreign key on the docker stand) | error (a local socket error).
For the facts: alive / unverified -> alive True; dead / refused -> alive False; closed / error -> unknown (left out).

API (Python = Lua): settings_ok(key, v); cfg_of(settings); entries(model); targets(model); plan(ps, tg, req, busy, now, cfg, bg) -> (jobs, ps);
absorb(ps, res, t0, now) -> (ps, summary); facts_of(ps, tg, cfg) -> (map, on, cal); cal_ask(ps, tid, addr) -> ps;
failed(ps, now) -> (ps, first); view(ps, tg, now, cfg) -> the status rows; spec_of(jobs, model, secrets, cfg) -> (spec, missing)."""
import hashlib
import hmac
import json
import math
import os
import re
import socket
import struct
import sys
import threading
import time

# -- the settings (ov_main.SETTINGS via PROV_KEYS; page «Настройки › Свой VPN»; whole numbers, set:<key>) ------------------------------
# ovpn_probe 1 = on (default, owner 01.12: it only saves logins, a failed calibration falls back to today's walk by itself);
# ovpn_probe_fresh = s the walk trusts a probe answer (coordinator 01.12: 600 s; the outage guard has its own 900 s, ov_ctl ovprobe_guard)
# ovpn_probe_every = s between two background probes of one host (owner 01.12 ~12:25: once per MINUTE, 60..1800; 30 hosts a minute stay
# inside HOST_GAP / CONC / PPS)
SETTINGS = {'ovpn_probe': 1, 'ovpn_probe_fresh': 600, 'ovpn_probe_every': 60}
BOUNDS = {'ovpn_probe': (0, 1), 'ovpn_probe_fresh': (120, 1800), 'ovpn_probe_every': (60, 1800)}
KEYS = ('ovpn_probe', 'ovpn_probe_fresh', 'ovpn_probe_every')

EVERY = 60  # s: the default of ovpn_probe_every - the background liveness of one host (owner 01.12 ~12:25: was 600)
HOST_GAP = 60  # s: never two probes of one host closer than this (a request of the walk; the calibration is exempt)
BATCH = 16  # hosts per helper run (one python3 start ~0.3 s on the MT3000: probes go in batches)
CONC = 4  # probes at once inside the helper
PPS = 5  # packets per second for the whole router
TIMEOUT = 3  # s per UDP probe (2 packets, the second after TIMEOUT / 2)
TCP_TIMEOUT = 4  # s per TCP probe including the connect
RUN_MAX = 60  # s: a helper still running after this is killed (VPN-OWN-667 why=timeout)
FAIL_PAUSE = 600  # s without a new batch after a helper failure (the walk goes on as today meanwhile)
ALIVE_ST = ('alive', 'unverified')
DEAD_ST = ('dead', 'refused')
DEAD_N = 2  # R2 critic M-2: a host is «dead» for the walk only after this many silent probes in a row (>= HOST_GAP apart) - or refused
STATES = ('alive', 'unverified', 'dead', 'refused', 'closed', 'error')
IPV4 = re.compile(r'(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])(?:\.(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])){3}\Z')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    return _num(v) and v == math.floor(v)


def settings_ok(key, v):
    """A page value of an ovprobe setting is a whole number inside its bounds."""
    b = BOUNDS.get(key)
    return b is not None and _int(v) and b[0] <= v <= b[1]


def cfg_of(settings):
    """The ovprobe settings (module settings over SETTINGS; a bad value = the default)."""
    s = settings if isinstance(settings, dict) else {}
    return {k: (int(s[k]) if settings_ok(k, s.get(k)) else SETTINGS[k]) for k in KEYS}


def _on(rec):
    """= ov_ovprof.on: the owner's switch of a server record (off / removed = never probed)."""
    return isinstance(rec, dict) and rec.get('enabled') is not False and rec.get('del') is not True


def entries(model):
    """The OpenVPN entries of a model: the section 'openvpn' (where ov_import / ov_model keep them - the model the daemon hands over),
    then any kind 'ovpn' item of 'tunnels' (an older / test shape); each id once, the first wins."""
    out, seen = [], set()
    if not isinstance(model, dict):
        return out
    for sec in ('openvpn', 'tunnels'):
        for t in model.get(sec) if isinstance(model.get(sec), list) else []:
            if isinstance(t, dict) and t.get('kind') == 'ovpn' and isinstance(t.get('id'), str) and t['id'] not in seen:
                seen.add(t['id'])
                out.append(t)
    return out


def targets(model):
    """The probe targets of the model: every host (IPv4 literal, switched on) of every OpenVPN tunnel with a static key (tls-auth /
    tls-crypt; a profile without one is never probed - today's walk) -> [{'ip', 'port', 'proto', 'tunnel'}], one per IPv4 (the golden
    rule's distinct-IP unit; the first tunnel in the model order wins)."""
    out, seen = [], set()
    for t in entries(model):
        if t.get('tls') not in ('auth', 'crypt'):
            continue
        for s in t.get('servers') if isinstance(t.get('servers'), list) else []:
            if not _on(s) or not isinstance(s.get('host'), str) or not IPV4.match(s['host']) or s['host'] in seen:
                continue
            port = s.get('port') if _int(s.get('port')) and 0 < s['port'] < 65536 else 1194
            seen.add(s['host'])
            out.append({'ip': s['host'], 'port': int(port), 'proto': 'tcp' if str(s.get('proto') or 'udp').startswith('tcp') else 'udp',
                        'tunnel': t['id']})
    return out


def _ps(ps):
    """The scheduler state (RAM, the daemon): hosts {ip: last answer}, sent {ip: when planned}, cal {tunnel: ok|bad},
    calq {tunnel: {ip, port, proto}} (a calibration waiting), fail {n, until} (the helper's failures)."""
    ps = ps if isinstance(ps, dict) else {}
    out = {}
    for k in ('hosts', 'sent', 'cal', 'calq', 'fail'):
        out[k] = dict(ps[k]) if isinstance(ps.get(k), dict) else {}
    return out


def plan(ps, tg, req, busy, now, cfg, bg=True):
    """The batch to probe NOW -> (jobs [{'ip', 'port', 'proto', 'tunnel', 'why'}], ps with the planned hosts stamped 'sent').
    Order: the calibrations (why 'cal', exempt from HOST_GAP), the controller's requests (why 'req', HOST_GAP per host), the background
    (why 'bg', only with bg: a host not planned for ovpn_probe_every s (default EVERY), the oldest first; never a host of a running process -
    `busy`); at most BATCH.
    Nothing while the setting is off or within FAIL_PAUSE after a helper failure; a profile calibrated «bad» gets no request / background."""
    ps = _ps(ps)
    c = cfg_of(cfg)
    if c['ovpn_probe'] != 1:
        return [], ps
    until = ps['fail'].get('until')
    if _num(until) and now < until:
        return [], ps
    by_ip = {}
    for t in tg:
        by_ip[t['ip']] = t
    jobs, seen = [], set()

    def add(t, why):
        if len(jobs) < BATCH and t['ip'] not in seen:
            seen.add(t['ip'])
            jobs.append({'ip': t['ip'], 'port': t['port'], 'proto': t['proto'], 'tunnel': t['tunnel'], 'why': why})

    for tid in sorted(ps['calq']):
        q = ps['calq'][tid]
        if isinstance(q, dict) and isinstance(q.get('ip'), str) and IPV4.match(q['ip']):
            add({'ip': q['ip'], 'port': q.get('port') if _int(q.get('port')) else 1194, 'proto': q.get('proto') or 'udp', 'tunnel': tid}, 'cal')

    def last(ip):
        v = ps['sent'].get(ip)
        return v if _num(v) else None

    for ip in req if isinstance(req, list) else []:
        t = by_ip.get(ip) if isinstance(ip, str) else None
        if t is None or ps['cal'].get(t['tunnel']) == 'bad':
            continue
        lt = last(ip)
        if lt is None or now - lt >= HOST_GAP:
            add(t, 'req')
    if bg:
        due = [t for t in tg if t['ip'] not in (busy or []) and ps['cal'].get(t['tunnel']) != 'bad'
               and (last(t['ip']) is None or now - last(t['ip']) >= c['ovpn_probe_every'])]
        due.sort(key=lambda t: (-1 if last(t['ip']) is None else last(t['ip']), t['ip']))
        for t in due:
            add(t, 'bg')
    for j in jobs:
        ps['sent'][j['ip']] = now
    return jobs, ps


def _ms(v):
    return int(math.floor(v + 0.5)) if _num(v) and v >= 0 else None


def absorb(ps, res, t0, now):
    """The helper's lines -> (ps, summary {'n', 'alive', 'dead', 'refused', 'other', 'cal_ok': [tunnel], 'cal_bad': [tunnel]}).
    A line = a job + 'state' + 'rtt_ms' + 'dt' (s after the helper's start: at = t0 + dt, never later than now). A calibration ('cal')
    answered alive / unverified = the key, its direction and auth are right ('ok'); silent / refused / closed while the session runs =
    'bad' (the probe is off for that profile until the next successful login); an 'error' (local) decides nothing."""
    ps = _ps(ps)
    sm = {'n': 0, 'alive': 0, 'dead': 0, 'refused': 0, 'other': 0, 'cal_ok': [], 'cal_bad': []}
    for r in res if isinstance(res, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get('ip'), str) or r.get('state') not in STATES:
            continue
        st = r['state']
        dt = r.get('dt')
        at = min(now, t0 + dt) if _num(dt) and dt >= 0 and _num(t0) else now
        sm['n'] += 1
        k = 'alive' if st in ALIVE_ST else st if st in DEAD_ST else 'other'
        sm[k] += 1
        h = {'state': st, 'at': at, 'proto': r.get('proto') if r.get('proto') in ('udp', 'tcp') else 'udp',
             'port': r['port'] if _int(r.get('port')) else 1194, 'tunnel': r.get('tunnel')}
        if st == 'dead':  # R2 critic M-2: silent probes in a row (one lost UDP exchange never drops a live host from the walk)
            old = ps['hosts'].get(r['ip'])
            h['dead_n'] = (old['dead_n'] if isinstance(old, dict) and old.get('state') == 'dead' and _int(old.get('dead_n')) else 0) + 1
        rtt = _ms(r.get('rtt_ms'))
        if rtt is not None:
            h['rtt_ms'] = rtt
        ps['hosts'][r['ip']] = h
        tid = r.get('tunnel')
        if r.get('why') == 'cal' and isinstance(tid, str) and st != 'error':
            q = ps['calq'].get(tid)
            if isinstance(q, dict) and q.get('ip') == r['ip']:
                ps['calq'].pop(tid)
            ok = st in ALIVE_ST
            ps['cal'][tid] = 'ok' if ok else 'bad'
            sm['cal_ok' if ok else 'cal_bad'].append(tid)
    return ps, sm


def facts_of(ps, tg, cfg):
    """-> (facts['ovprobe'] map, facts['ovprobe_on'], facts['ovprobe_cal']) - see the header. Off = an empty map (the walk as today)."""
    ps = _ps(ps)
    c = cfg_of(cfg)
    cal = {k: v for k, v in ps['cal'].items() if v in ('ok', 'bad')}
    if c['ovpn_probe'] != 1:
        return {}, False, cal
    owner = {}
    for t in tg:
        owner[t['ip']] = t['tunnel']
    out = {}
    for ip in sorted(ps['hosts']):
        h = ps['hosts'][ip]
        if ip not in owner or cal.get(owner[ip]) == 'bad' or not isinstance(h, dict) or h.get('state') not in ALIVE_ST + DEAD_ST:
            continue
        if h['state'] == 'dead' and not (_int(h.get('dead_n')) and h['dead_n'] >= DEAD_N):
            continue  # R2 critic M-2: one silent probe = unknown (asked again after HOST_GAP); refused (port closed) counts at once
        out[ip] = {'alive': h['state'] in ALIVE_ST, 'at': h.get('at'), 'rtt_ms': h.get('rtt_ms'), 'proto': h.get('proto'), 'port': h.get('port')}
    on = any(cal.get(t['tunnel']) != 'bad' for t in tg)
    return out, on, cal


def cal_ask(ps, tid, addr):
    """A real login of tunnel `tid` succeeded (VPN-OWN-290 ok=true, addr 'ip:port/proto') -> the next batch probes that host with that
    profile's key (the calibration, design §5). Every successful login asks again (a «bad» profile gets its chance back)."""
    ps = _ps(ps)
    m = re.match(r'([0-9.]+):([0-9]{1,5})/([A-Za-z0-9-]+)\Z', addr) if isinstance(addr, str) else None
    if not isinstance(tid, str) or m is None or not IPV4.match(m.group(1)):
        return ps
    ps['calq'][tid] = {'ip': m.group(1), 'port': int(m.group(2)), 'proto': 'tcp' if m.group(3).startswith('tcp') else 'udp'}
    return ps


def failed(ps, now):
    """The helper failed (no python3, a crash, killed after RUN_MAX) -> (ps with FAIL_PAUSE, first of a streak: say VPN-OWN-667)."""
    ps = _ps(ps)
    n = ps['fail'].get('n') if _int(ps['fail'].get('n')) else 0
    ps['fail'] = {'n': n + 1, 'until': now + FAIL_PAUSE}
    return ps, n == 0


def view(ps, tg, now, cfg):
    """The status page rows (read only): {'on', 'cal', 'hosts': [{'ip', 'tunnel', 'state', 'ago', 'rtt_ms'}]} in the model's order; a host
    never probed has no 'state'. The lamp says «answers / silent» - never «works» (only a real login proves that)."""
    ps = _ps(ps)
    _m, on, cal = facts_of(ps, tg, cfg)
    rows = []
    for t in tg:
        h = ps['hosts'].get(t['ip'])
        r = {'ip': t['ip'], 'tunnel': t['tunnel']}
        if isinstance(h, dict) and h.get('state') in STATES:
            r['state'] = h['state']
            r['ago'] = max(0, int(math.floor(now - h['at'] + 0.5))) if _num(h.get('at')) else None
            r['rtt_ms'] = h.get('rtt_ms')
        rows.append(r)
    return {'on': on, 'enabled': cfg_of(cfg)['ovpn_probe'] == 1, 'cal': cal, 'hosts': rows}


def spec_of(jobs, model, secrets, settings=None):
    """The helper's spec (the daemon writes it 0600 into the 0700 RAM dir) -> (spec, [tunnels without a usable key]). Only the 'tls'
    field of the secrets is read - never the login / password; a job of a tunnel without a key is dropped."""
    tun = {}
    for t in entries(model):
        tun[t['id']] = t
    keys, out, missing = {}, [], []
    for j in jobs:
        tid = j.get('tunnel')
        t = tun.get(tid)
        if tid not in keys and tid not in missing:
            sec = secrets.get('ovpn:' + tid) if isinstance(secrets, dict) and isinstance(tid, str) else None
            blob = sec.get('tls') if isinstance(sec, dict) else None
            if t is None or t.get('tls') not in ('auth', 'crypt') or not isinstance(blob, str) or 'OpenVPN Static key V1' not in blob:
                missing.append(tid)
            else:
                kd = t.get('key_direction')
                keys[tid] = {'tls': t['tls'], 'auth': t.get('auth') or 'SHA1', 'kd': 1 if kd is None else kd, 'key': blob}
        if tid in keys:
            out.append(j)
    return {'v': 1, 'timeout': TIMEOUT, 'tcp_timeout': TCP_TIMEOUT, 'workers': CONC, 'pps': PPS, 'keys': keys, 'jobs': out}, missing


# ======================================================================================================== the helper (python3 only)
OP_RESET_CLIENT_V2 = 7
OP_RESET_SERVER_V2 = 8
OP_SHIFT = 3
TAG = 32
_SBOX = []


def _init_sbox():
    p = q = 1
    sbox = [0] * 256
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4))
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    _SBOX.extend(sbox)


_init_sbox()


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _expand(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= rcon
            rcon = _xt(rcon)
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(nr + 1)]


def aes_encrypt_block(rk, block):
    """One AES block (encrypt direction only - CTR needs no decrypt); FIPS-197 checked by the tests."""
    s = [b ^ k for b, k in zip(block, rk[0])]
    nr = len(rk) - 1
    for rnd in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]  # ShiftRows (column-major state: s[r + 4c])
        if rnd != nr:
            o = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                t = a0 ^ a1 ^ a2 ^ a3
                o += [a0 ^ t ^ _xt(a0 ^ a1), a1 ^ t ^ _xt(a1 ^ a2), a2 ^ t ^ _xt(a2 ^ a3), a3 ^ t ^ _xt(a3 ^ a0)]
            s = o
        s = [b ^ k for b, k in zip(s, rk[rnd])]
    return bytes(s)


def aes_ctr(key, iv, data):
    rk = _expand(key)
    ctr = int.from_bytes(iv, 'big')
    out = bytearray()
    for i in range(0, len(data), 16):
        ks = aes_encrypt_block(rk, list(ctr.to_bytes(16, 'big')))
        ctr = (ctr + 1) % (1 << 128)
        out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
    return bytes(out)


def parse_static_key(text):
    m = re.search(r'-----BEGIN OpenVPN Static key V1-----(.*?)-----END OpenVPN Static key V1-----', text, re.S)
    if not m:
        raise ValueError('no OpenVPN static key block')
    hexs = ''.join(ln.strip() for ln in m.group(1).splitlines() if ln.strip() and not ln.strip().startswith('#'))
    raw = bytes.fromhex(hexs)
    if len(raw) != 256:
        raise ValueError('static key is not 256 bytes')
    return raw


def _hname(auth):
    n = str(auth or 'SHA1').upper().replace('-', '')
    return {'SHA1': 'sha1', 'SHA256': 'sha256', 'SHA384': 'sha384', 'SHA512': 'sha512', 'MD5': 'md5'}[n]


class Wrap:
    """The static-key wrapping of one profile (openvpn ssl_pkt.c write_control_auth + swap_hmac, tls_crypt.c tls_crypt_wrap). Slots of the
    2048-bit key: [cipher0 | hmac0 | cipher1 | hmac1]; key-direction 1 (the client; always for tls-crypt) sends with slot 1, checks the
    answer with slot 0. The key is never exposed (repr)."""

    def __init__(self, tls, key, auth='SHA1', kd=None):
        self.tls = tls
        if tls == 'crypt':
            send, recv = 1, 0
            self.h = 'sha256'
        else:
            self.h = _hname(auth)
            send, recv = {None: (0, 0), 0: (0, 1), 1: (1, 0)}[kd]
        hl = hashlib.new(self.h).digest_size
        self._ck_tx = key[128 * send:128 * send + 32]
        self._hk_tx = key[128 * send + 64:128 * send + 64 + hl]
        self._ck_rx = key[128 * recv:128 * recv + 32]
        self._hk_rx = key[128 * recv + 64:128 * recv + 64 + hl]
        self.hl = hl

    def __repr__(self):
        return '<Wrap %s %s>' % (self.tls, self.h)

    def wrap(self, op, sid, pid, ts, plain):
        head = bytes([op]) + sid
        pt = struct.pack('>II', pid, ts)
        if self.tls == 'auth':
            mac = hmac.new(self._hk_tx, pt + head + plain, self.h).digest()
            return head + mac + pt + plain
        tag = hmac.new(self._hk_tx, head + pt + plain, 'sha256').digest()
        return head + pt + tag + aes_ctr(self._ck_tx, tag[:16], plain)

    def unwrap(self, pkt):
        """-> (op, sid, plain) or None when the HMAC / tag does not verify."""
        if len(pkt) < 9:
            return None
        op, sid = pkt[0], pkt[1:9]
        if self.tls == 'auth':
            if len(pkt) < 9 + self.hl + 8:
                return None
            mac, pt, plain = pkt[9:9 + self.hl], pkt[9 + self.hl:17 + self.hl], pkt[17 + self.hl:]
            if not hmac.compare_digest(mac, hmac.new(self._hk_rx, pt + pkt[:9] + plain, self.h).digest()):
                return None
            return op, sid, plain
        if len(pkt) < 17 + TAG:
            return None
        head, tag, ct = pkt[:17], pkt[17:17 + TAG], pkt[17 + TAG:]
        plain = aes_ctr(self._ck_rx, tag[:16], ct)
        if not hmac.compare_digest(tag, hmac.new(self._hk_rx, head + plain, 'sha256').digest()):
            return None
        return op, sid, plain


def client_reset(w, sid, pid, ts=None):
    """P_CONTROL_HARD_RESET_CLIENT_V2, key id 0: no ACKs, message packet id 0, empty payload."""
    plain = b'\x00' + struct.pack('>I', 0)
    return w.wrap((OP_RESET_CLIENT_V2 << OP_SHIFT) | 0, sid, pid, int(time.time()) if ts is None else ts, plain)


def check_reply(w, pkt, sid):
    """-> 'ok' (a verified server reset that ACKs our session) | 'op<N>' | 'badmac' | 'noack' | 'empty'."""
    if not pkt:
        return 'empty'
    op = pkt[0] >> OP_SHIFT
    r = w.unwrap(pkt)
    if r is None:
        return 'badmac'
    if op != OP_RESET_SERVER_V2:
        return 'op%d' % op
    plain = r[2]
    n = plain[0] if plain else 0
    if n < 1 or len(plain) < 1 + 4 * n + 8:
        return 'noack'
    if plain[1 + 4 * n:1 + 4 * n + 8] != sid:
        return 'noack'
    return 'ok'


class Pace:
    """PPS packets per second for the whole helper (every worker waits its turn before a send)."""

    def __init__(self, pps):
        self.gap = 1.0 / max(1, pps)
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        if at > now:
            time.sleep(at - now)


def probe(w, host, port, proto, timeout=3.0, tcp_timeout=4.0, pace=None, attempts=2):
    """One probe -> {'state', 'rtt_ms'} (states: see the header)."""
    sid = os.urandom(8)
    pace = pace or Pace(1000)
    try:
        if proto == 'tcp':
            t0 = time.monotonic()
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(tcp_timeout)
            try:
                s.connect((host, port))
                pkt = client_reset(w, sid, 1)
                pace.wait()
                s.sendall(struct.pack('>H', len(pkt)) + pkt)
                t1 = time.monotonic()
                buf = b''
                while not (len(buf) >= 2 and len(buf) >= 2 + struct.unpack('>H', buf[:2])[0]):
                    left = tcp_timeout - (time.monotonic() - t0)
                    if left <= 0:
                        return {'state': 'dead', 'rtt_ms': None}
                    s.settimeout(left)
                    d = s.recv(4096)
                    if not d:
                        return {'state': 'closed', 'rtt_ms': None}
                    buf += d
                rep = buf[2:2 + struct.unpack('>H', buf[:2])[0]]
                c = check_reply(w, rep, sid)
                return {'state': 'alive' if c == 'ok' else 'unverified', 'rtt_ms': round((time.monotonic() - t1) * 1000.0, 1)}
            finally:
                s.close()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((host, port))
            per = timeout / max(1, attempts)
            for a in range(attempts):
                pkt = client_reset(w, sid, a + 1)
                pace.wait()
                ts = time.monotonic()
                s.send(pkt)
                end = ts + per
                while True:
                    left = end - time.monotonic()
                    if left <= 0:
                        break
                    s.settimeout(left)
                    try:
                        rep = s.recv(4096)
                    except socket.timeout:
                        break
                    c = check_reply(w, rep, sid)
                    return {'state': 'alive' if c == 'ok' else 'unverified', 'rtt_ms': round((time.monotonic() - ts) * 1000.0, 1)}
            return {'state': 'dead', 'rtt_ms': None}
        finally:
            s.close()
    except socket.timeout:
        return {'state': 'dead', 'rtt_ms': None}
    except ConnectionRefusedError:
        return {'state': 'refused', 'rtt_ms': None}
    except ConnectionResetError:
        return {'state': 'refused', 'rtt_ms': None} if proto == 'udp' else {'state': 'closed', 'rtt_ms': None}
    except OSError:
        return {'state': 'error', 'rtt_ms': None}


def run_spec(spec, emit, t0=None):
    """Probe every job of the spec with CONC workers and the PPS pace; emit(line dict) once per job (job fields + state, rtt_ms, dt)."""
    t0 = time.monotonic() if t0 is None else t0
    wraps = {}
    for tid, k in (spec.get('keys') or {}).items():
        try:
            wraps[tid] = Wrap(k['tls'], parse_static_key(k['key']), k.get('auth') or 'SHA1', k.get('kd'))
        except (KeyError, ValueError, TypeError):
            wraps[tid] = None
    jobs = [j for j in spec.get('jobs') or [] if isinstance(j, dict)]
    pace = Pace(int(spec.get('pps') or PPS))
    lock = threading.Lock()
    todo = list(range(len(jobs)))

    def worker():
        while True:
            with lock:
                if not todo:
                    return
                j = jobs[todo.pop(0)]
            w = wraps.get(j.get('tunnel'))
            if w is None:
                r = {'state': 'error', 'rtt_ms': None}
            else:
                r = probe(w, j['ip'], int(j['port']), j.get('proto') or 'udp', float(spec.get('timeout') or TIMEOUT),
                          float(spec.get('tcp_timeout') or TCP_TIMEOUT), pace)
            out = {k: j.get(k) for k in ('ip', 'port', 'proto', 'tunnel', 'why')}
            out.update(r)
            out['dt'] = round(time.monotonic() - t0, 3)
            with lock:
                emit(out)

    n = max(1, min(int(spec.get('workers') or CONC), CONC, len(jobs) or 1))
    ths = [threading.Thread(target=worker) for _ in range(n)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    wraps.clear()
    return len(jobs)


def main(argv=None):
    """python3 ov_ovprobe.py --spec PATH: the spec is read and removed at once (it holds the static key); one JSON line per host on
    stdout, then {"done": n}. Exit 0 = every job answered; 2 = a bad spec. Never prints a key."""
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 2 or a[0] != '--spec':
        print(json.dumps({'error': 'usage'}))
        return 2
    t0 = time.monotonic()
    try:
        with open(a[1], 'rb') as f:
            spec = json.loads(f.read().decode('utf-8'))
    except (OSError, ValueError):
        spec = None
    try:
        os.remove(a[1])
    except OSError:
        pass
    if not isinstance(spec, dict) or spec.get('v') != 1:
        print(json.dumps({'error': 'spec'}))
        return 2

    def emit(line):
        sys.stdout.write(json.dumps(line, sort_keys=True) + '\n')
        sys.stdout.flush()

    n = run_spec(spec, emit, t0)
    spec.clear()
    emit({'done': n})
    return 0


if __name__ == '__main__':
    sys.exit(main())
