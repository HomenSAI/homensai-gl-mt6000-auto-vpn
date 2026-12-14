# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 ovprobe (owner 01.12 ~08:45 «встроить в -111»): the liveness probe of an OpenVPN host WITHOUT a login
(py/ov_ovprobe.py = the scheduler + the python3 helper, lua/ov_ovprobe.lua = the scheduler twin, ov_ovprobed = the daemon side, both twins).
  OP-1  the packet: AES-256 FIPS-197, the client reset of tls-auth (SHA512 kd 1, SHA1 no kd, SHA256 kd 0) and tls-crypt byte for byte
        against the reference private/fix-a1270/ovprobe/ovprobe.py, whose layout the docker stand proved on OpenVPN 2.4 / 2.5 / 2.6
        (RESULTS.ru.md: alive on the right key, dead on a foreign key / key direction / auth, no login line in the server logs)
  OP-2  the helper against loopback OpenVPN-like servers (this file's FakeServer answers P_CONTROL_HARD_RESET_SERVER_V2 with the server
        slots of the key): alive UDP / TCP, tls-auth / tls-crypt, a silent server = dead, a foreign key = dead, a closed port = refused;
        `--spec` is removed at once, the key never reaches the output, a bad spec = rc 2
  OP-3  the scheduler, both twins (Twin.call): targets, plan (calibration first, requests with HOST_GAP, the background every EVERY s,
        busy hosts, BATCH, the setting off, FAIL_PAUSE), absorb (the states, the calibration ok / bad / error), facts_of (the contract),
        cal_ask, failed, view, spec_of (the 'tls' field only - never the login / password)
  OP-4  the daemon side, both twins, with the REAL helper and the loopback servers: facts -> step -> the helper -> facts (664), the
        calibration after VPN-OWN-290 ok=true (ok / bad = 666 and the profile's hosts leave the facts), a request of the controller, no WAN,
        the setting off, a helper that fails (667 once per streak, FAIL_PAUSE) or hangs (killed after RUN_MAX), stop
  OP-5  the wiring: ov_main calls the four hooks in both twins, the settings / bounds / page save + reload lists, the codes 664..667 in both
        tables, the page rows of settings_table.js
Python is the reference; the Lua twin must answer alike (skipped without lua5.1, never reported as passed)."""
import json
import os
import re
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
ROUTER = HERE.parent.parent
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ovprobe as OP  # noqa: E402
import ov_ovprobed as OPD  # noqa: E402
from test_ov_srv import Twin  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
HELPER = str(PKG / 'py' / 'ov_ovprobe.py')
KEY = bytes((i * 7 + 3) & 255 for i in range(256))
OTHER = bytes((i * 13 + 5) & 255 for i in range(256))


def pem(raw):
    h = raw.hex()
    return '-----BEGIN OpenVPN Static key V1-----\n' + '\n'.join(h[i:i + 32] for i in range(0, len(h), 32)) + \
        '\n-----END OpenVPN Static key V1-----\n'


# the reference ovprobe.py (docker-verified, RESULTS.ru.md) on: key KEY, sid 01..08, packet id 1, time 1764577000, op 0x38, no ACK
VECTORS = {
    ('auth', 'SHA512', 1): '38010203040506070835f7b1a2cb6a8313dac2d61661a5cc696916d586d6577de9415a779e9c1bed60c6f3fee3101cf5072819cfa211cb4553f0'
                           'd328373a42fb8599dfd2648db1ae1c00000001692d4ee80000000000',
    ('auth', 'SHA1', None): '380102030405060708b985b7c49a96bd553eaf5b9d5d00b0760c5a1d0200000001692d4ee80000000000',
    ('crypt', 'SHA256', None): '38010203040506070800000001692d4ee892f738bbd00235175f96df17787aae094d0ac2bca922b051f285c80748a6cd150bd0f505ad',
    ('auth', 'SHA256', 0): '3801020304050607082ab5580f6cbf91a93765eebc0c499b9fcf03b8f19c8905466a94c5e20bef065300000001692d4ee80000000000'}


def server_wrap(tls, key, auth='SHA512'):
    """The server side of a profile: the client's slots swapped (it sends with slot 0, checks with slot 1)."""
    w = OP.Wrap(tls, key, auth, 1 if tls == 'auth' else None)
    w._ck_tx, w._ck_rx = w._ck_rx, w._ck_tx
    w._hk_tx, w._hk_rx = w._hk_rx, w._hk_tx
    return w


def server_reply(sw, client_sid):
    plain = b'\x01' + struct.pack('>I', 0) + client_sid + struct.pack('>I', 0)
    return sw.wrap(OP.OP_RESET_SERVER_V2 << OP.OP_SHIFT, os.urandom(8), 1, int(time.time()), plain)


class FakeServer:
    """A loopback OpenVPN-like server: it answers a client hard reset that verifies with its key (mode 'answer') or never ('silent')."""

    def __init__(self, ip, proto, tls='auth', key=KEY, mode='answer', auth='SHA512'):
        self.sw = server_wrap(tls, key, auth)
        self.mode, self.proto, self.stop = mode, proto, False
        self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if proto == 'tcp' else socket.SOCK_DGRAM)
        self.s.bind((ip, 0))
        if proto == 'tcp':
            self.s.listen(4)
        self.s.settimeout(0.1)
        self.ip, self.port = ip, self.s.getsockname()[1]
        self.got = 0
        self.t = threading.Thread(target=self.loop, daemon=True)
        self.t.start()

    def answer(self, pkt):
        self.got += 1
        if self.mode != 'answer' or self.sw.unwrap(pkt) is None or pkt[0] >> OP.OP_SHIFT != OP.OP_RESET_CLIENT_V2:
            return None
        return server_reply(self.sw, pkt[1:9])

    def loop(self):
        while not self.stop:
            try:
                if self.proto == 'udp':
                    pkt, peer = self.s.recvfrom(4096)
                    rep = self.answer(pkt)
                    if rep:
                        self.s.sendto(rep, peer)
                    continue
                c, _ = self.s.accept()
            except (socket.timeout, OSError):
                continue
            try:
                c.settimeout(2)
                buf = b''
                while len(buf) < 2 or len(buf) < 2 + struct.unpack('>H', buf[:2])[0]:
                    d = c.recv(4096)
                    if not d:
                        break
                    buf += d
                rep = self.answer(buf[2:]) if len(buf) > 2 else None
                if rep:
                    c.sendall(struct.pack('>H', len(rep)) + rep)
                    time.sleep(0.2)
                elif self.mode == 'answer':
                    pass  # a foreign key: the server closes (the docker stand's «closed»)
                else:
                    time.sleep(1.5)
            except OSError:
                pass
            finally:
                c.close()

    def close(self):
        self.stop = True
        self.t.join(2)
        self.s.close()


def closed_port(proto='udp'):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if proto == 'udp' else socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ===================================================================================================================== OP-1 the packet
class Packet(unittest.TestCase):
    def test_aes256_fips197(self):
        rk = OP._expand(bytes(range(32)))
        self.assertEqual(OP.aes_encrypt_block(rk, list(bytes.fromhex('00112233445566778899aabbccddeeff'))).hex(),
                         '8ea2b7ca516745bfeafc49904b496089')

    def test_client_reset_vectors_of_the_docker_verified_reference(self):
        for (tls, auth, kd), want in VECTORS.items():
            w = OP.Wrap(tls, KEY, auth, kd)
            got = OP.client_reset(w, bytes(range(1, 9)), 1, 1764577000)
            self.assertEqual(got.hex(), want, (tls, auth, kd))

    def test_server_reply_verifies_only_with_the_right_key_and_session(self):
        for tls in ('auth', 'crypt'):
            w = OP.Wrap(tls, KEY, 'SHA512', 1 if tls == 'auth' else None)
            sid = os.urandom(8)
            rep = server_reply(server_wrap(tls, KEY), sid)
            self.assertEqual(OP.check_reply(w, rep, sid), 'ok', tls)
            self.assertEqual(OP.check_reply(w, rep, os.urandom(8)), 'noack', tls)
            self.assertEqual(OP.check_reply(w, server_reply(server_wrap(tls, OTHER), sid), sid), 'badmac', tls)
            self.assertEqual(OP.check_reply(w, rep[:-1] + bytes([rep[-1] ^ 1]), sid), 'badmac', tls)
        self.assertNotIn(KEY.hex()[:16], repr(OP.Wrap('auth', KEY, 'SHA512', 1)))


# ===================================================================================================================== OP-2 the helper
def spec(jobs, key=KEY, tls='auth', timeout=1.0, tid='v1'):
    return {'v': 1, 'timeout': timeout, 'tcp_timeout': timeout + 0.5, 'workers': 4, 'pps': 50,
            'keys': {tid: {'tls': tls, 'auth': 'SHA512', 'kd': 1, 'key': pem(key)}},
            'jobs': [dict(j, tunnel=j.get('tunnel', tid), why='bg') for j in jobs]}


class Helper(unittest.TestCase):
    def run_spec(self, sp):
        out = []
        OP.run_spec(sp, out.append)
        return {(r['ip'], r['port'], r['proto']): r for r in out}

    def test_loopback_states(self):
        srv = [FakeServer('127.0.0.1', 'udp'), FakeServer('127.0.0.1', 'tcp'), FakeServer('127.0.0.1', 'udp', mode='silent'),
               FakeServer('127.0.0.1', 'tcp', key=OTHER)]
        try:
            cp = closed_port()
            jobs = [{'ip': s.ip, 'port': s.port, 'proto': s.proto} for s in srv] + [{'ip': '127.0.0.1', 'port': cp, 'proto': 'udp'}]
            got = self.run_spec(spec(jobs))
            st = [got[(j['ip'], j['port'], j['proto'])]['state'] for j in jobs]
            self.assertEqual(st[:4], ['alive', 'alive', 'dead', 'closed'])
            self.assertIn(st[4], ('refused', 'dead'))  # Linux / Windows: ICMP port unreachable = refused; some hosts drop it
            self.assertGreaterEqual(srv[2].got, 2)  # UDP: two tries within the timeout, never more
            self.assertLessEqual(srv[2].got, 2)
            for r in got.values():
                self.assertIn('dt', r)
                self.assertEqual(r['why'], 'bg')
            self.assertIsInstance(got[(srv[0].ip, srv[0].port, 'udp')]['rtt_ms'], float)
        finally:
            for s in srv:
                s.close()

    def test_tls_crypt_and_a_foreign_key(self):
        srv = [FakeServer('127.0.0.1', 'udp', tls='crypt'), FakeServer('127.0.0.1', 'udp', tls='crypt', key=OTHER),
               FakeServer('127.0.0.1', 'tcp', tls='crypt')]
        try:
            jobs = [{'ip': s.ip, 'port': s.port, 'proto': s.proto} for s in srv]
            got = self.run_spec(spec(jobs, tls='crypt'))
            self.assertEqual([got[(j['ip'], j['port'], j['proto'])]['state'] for j in jobs], ['alive', 'dead', 'alive'])
        finally:
            for s in srv:
                s.close()

    def test_a_job_without_a_usable_key_is_an_error_never_a_verdict(self):
        sp = spec([{'ip': '127.0.0.1', 'port': 1, 'proto': 'udp'}])
        sp['keys']['v1']['key'] = 'not a key'
        self.assertEqual([r['state'] for r in self.run_spec(sp).values()], ['error'])

    def test_main_removes_the_spec_and_never_prints_the_key(self):
        s = FakeServer('127.0.0.1', 'udp')
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, 'spec.json')
            with open(path, 'w') as f:
                json.dump(spec([{'ip': s.ip, 'port': s.port, 'proto': 'udp'}]), f)
            r = subprocess.run([sys.executable, HELPER, '--spec', path], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(os.path.exists(path))
            lines = [json.loads(x) for x in r.stdout.splitlines()]
            self.assertEqual(lines[-1], {'done': 1})
            self.assertEqual(lines[0]['state'], 'alive')
            for chunk in (KEY.hex()[:32], KEY.hex()[100:132], 'Static key'):
                self.assertNotIn(chunk, r.stdout + r.stderr)
            bad = subprocess.run([sys.executable, HELPER, '--spec', os.path.join(d, 'none.json')], capture_output=True, text=True, timeout=30)
            self.assertEqual((bad.returncode, json.loads(bad.stdout)), (2, {'error': 'spec'}))
            use = subprocess.run([sys.executable, HELPER], capture_output=True, text=True, timeout=30)
            self.assertEqual(use.returncode, 2)
        finally:
            s.close()
            shutil.rmtree(d, ignore_errors=True)

    def test_pace_keeps_the_packets_per_second(self):
        p = OP.Pace(5)
        t0 = time.monotonic()
        for _ in range(4):
            p.wait()
        self.assertGreaterEqual(time.monotonic() - t0, 0.55)  # 4 sends at 5/s: the 4th not before 0.6 s (a little slack)


# ================================================================================================================= OP-3 the scheduler
def entry(tid, hosts, tls='auth', **k):
    out = {'id': tid, 'kind': 'ovpn', 'dev': 'ovo' + tid[1:], 'servers': hosts, 'active': 0, 'auth': 'SHA512', 'tls': tls,
           'key_direction': 1, 'secrets': 'ovpn:' + tid}
    out.update(k)
    return out


def host(ip, port=1194, proto='udp', **k):
    return dict({'host': ip, 'port': port, 'proto': proto}, **k)


MODEL = {'tunnels': [
    {'id': 't1', 'kind': 'wg', 'servers': ['s1']},
    entry('v1', [host('10.0.0.1'), host('10.0.0.2', 443, 'tcp'), host('10.0.0.3', enabled=False), host('nord.example'),
                 host('10.0.0.4', **{'del': True}), host('10.0.0.5')]),
    entry('v2', [host('10.0.0.5'), host('10.0.1.1', 1195, 'tcp-client')], tls='crypt'),
    entry('v3', [host('10.0.2.1')], tls=None)]}
SECRETS = {'ovpn:v1': {'ca': 'CA', 'tls': pem(KEY), 'user': 'LOGIN-USER', 'password': 'PASS-WORD'},
           'ovpn:v2': {'ca': 'CA', 'tls': None, 'user': 'u2', 'password': 'p2'}}
CFG = {'ovpn_probe': 1, 'ovpn_probe_fresh': 600, 'ovpn_probe_every': 600}  # integ -111: the scheduler cases keep a 600-s background period


def real_model(ovpn, wg_hosts=4):
    """The shape of a real model.json (ov_import / ov_model): WireGuard tunnels in 'tunnels' with their servers in 'servers', the OpenVPN
    entries in their own section 'openvpn', the channels naming both (PB-14, test agent D 01.12: the daemon hands this model over)."""
    return {'version': 1, 'identities': [{'id': 'i1'}],
            'servers': [{'id': 's%d' % i, 'host': '192.0.2.%d' % i, 'port': 51820, 'pub': 'P' * 43 + '=', 'identity': 'i1'}
                        for i in range(1, wg_hosts + 1)],
            'tunnels': [{'id': 't1', 'kind': 'wg', 'dev': 'ovw1', 'servers': ['s%d' % i for i in range(1, wg_hosts + 1)], 'active': 's1'}],
            'openvpn': ovpn,
            'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1'] + [e['id'] for e in ovpn[:1]], 'active': 't1', 'table': 101}]
            + [{'id': 'c%d' % (i + 2), 'role': 'lane', 'members': [e['id']], 'active': e['id'], 'table': 110 + i,
                'targets': {'set': 'l%d' % i}} for i, e in enumerate(ovpn[1:])]}


class Scheduler(Twin):
    maxDiff = None

    def test_settings(self):
        self.assertEqual(OP.SETTINGS, {'ovpn_probe': 1, 'ovpn_probe_fresh': 600, 'ovpn_probe_every': 60})  # owner 01.12 ~12:25: once a minute
        for k, v, want in (('ovpn_probe', 1, True), ('ovpn_probe', 2, False), ('ovpn_probe_fresh', 119, False),
                           ('ovpn_probe_fresh', 1800, True), ('ovpn_probe_fresh', 600.5, False), ('x', 1, False),
                           ('ovpn_probe_every', 59, False), ('ovpn_probe_every', 60, True), ('ovpn_probe_every', 1800, True),
                           ('ovpn_probe_every', 1801, False)):
            self.assertEqual(self.call('ov_ovprobe.settings_ok', k, v), want, (k, v))
        self.assertEqual(self.call('ov_ovprobe.cfg_of', {'ovpn_probe': 0, 'ovpn_probe_fresh': 5}),
                         {'ovpn_probe': 0, 'ovpn_probe_fresh': 600, 'ovpn_probe_every': 60})

    def test_targets_one_per_ipv4_switched_on_static_key_only(self):
        tg = self.call('ov_ovprobe.targets', MODEL)
        self.assertEqual([(t['ip'], t['port'], t['proto'], t['tunnel']) for t in tg],
                         [('10.0.0.1', 1194, 'udp', 'v1'), ('10.0.0.2', 443, 'tcp', 'v1'), ('10.0.0.5', 1194, 'udp', 'v1'),
                          ('10.0.1.1', 1195, 'tcp', 'v2')])
        self.assertEqual(self.call('ov_ovprobe.targets', {'tunnels': 'x'}), [])

    def test_background_once_a_minute_by_default(self):
        # owner 01.12 ~12:25: ovpn_probe_every 60 s by default - a host is probed in the background again after 60 s, never sooner
        tg = OP.targets(MODEL)
        cfg = {'ovpn_probe': 1}
        _jobs, ps = self.call('ov_ovprobe.plan', {}, tg, [], [], 100, cfg, True)
        self.assertEqual(self.call('ov_ovprobe.plan', ps, tg, [], [], 159, cfg, True)[0], [])
        self.assertEqual([j['ip'] for j in self.call('ov_ovprobe.plan', ps, tg, [], [], 160, cfg, True)[0]], [t['ip'] for t in tg])
        self.assertEqual(self.call('ov_ovprobe.plan', ps, tg, [], [], 160, dict(cfg, ovpn_probe_every=120), True)[0], [])

    def test_plan_order_gap_every_busy_batch_off_pause(self):
        tg = OP.targets(MODEL)
        jobs, ps = self.call('ov_ovprobe.plan', {}, tg, [], [], 100, CFG, True)
        self.assertEqual([(j['ip'], j['why']) for j in jobs], [(t['ip'], 'bg') for t in tg])
        self.assertEqual(ps['sent'], {t['ip']: 100 for t in tg})
        jobs, ps2 = self.call('ov_ovprobe.plan', ps, tg, ['10.0.0.2'], [], 140, CFG, True)  # within HOST_GAP: nothing
        self.assertEqual(jobs, [])
        jobs, ps2 = self.call('ov_ovprobe.plan', ps, tg, ['10.0.0.2', '10.9.9.9', '10.0.0.2'], [], 160, CFG, True)
        self.assertEqual([(j['ip'], j['why']) for j in jobs], [('10.0.0.2', 'req')])
        self.assertEqual(ps2['sent']['10.0.0.2'], 160)
        jobs, _ = self.call('ov_ovprobe.plan', ps2, tg, [], ['10.0.0.1'], 700, CFG, True)  # EVERY over; the busy host never in bg
        self.assertEqual([j['ip'] for j in jobs], ['10.0.0.5', '10.0.1.1'])
        jobs, _ = self.call('ov_ovprobe.plan', ps2, tg, [], [], 700, CFG, False)  # no background (a member is connecting)
        self.assertEqual(jobs, [])
        ps3 = OP.cal_ask(ps2, 'v1', '10.0.0.1:1194/udp')
        jobs, _ = self.call('ov_ovprobe.plan', ps3, tg, ['10.0.1.1'], ['10.0.0.1'], 300, CFG, False)  # the calibration: no gap, first
        self.assertEqual([(j['ip'], j['why'], j['tunnel']) for j in jobs], [('10.0.0.1', 'cal', 'v1'), ('10.0.1.1', 'req', 'v2')])
        self.assertEqual(self.call('ov_ovprobe.plan', ps3, tg, ['10.0.1.1'], [], 900, dict(CFG, ovpn_probe=0), True)[0], [])
        psf, first = self.call('ov_ovprobe.failed', ps3, 300)
        self.assertTrue(first)
        self.assertEqual(self.call('ov_ovprobe.plan', psf, tg, ['10.0.1.1'], [], 899, CFG, True)[0], [])  # FAIL_PAUSE
        self.assertEqual(len(self.call('ov_ovprobe.plan', psf, tg, ['10.0.1.1'], [], 900, CFG, True)[0]), 4)
        _, first = self.call('ov_ovprobe.failed', psf, 900)
        self.assertFalse(first)
        big = {'tunnels': [entry('v9', [host('10.1.%d.%d' % (i // 200, i % 200 + 1)) for i in range(40)])]}
        jobs, ps = self.call('ov_ovprobe.plan', {}, OP.targets(big), [], [], 5, CFG, True)
        self.assertEqual(len(jobs), OP.BATCH)
        jobs2, _ = self.call('ov_ovprobe.plan', ps, OP.targets(big), [], [], 6, CFG, True)
        self.assertEqual(len(jobs2), OP.BATCH)
        self.assertFalse({j['ip'] for j in jobs} & {j['ip'] for j in jobs2})

    def test_absorb_states_and_the_calibration(self):
        tg = OP.targets(MODEL)
        ps = OP.cal_ask({}, 'v1', '10.0.0.1:1194/udp')
        ps = OP.cal_ask(ps, 'v2', '10.0.1.1:1195/tcp-client')
        self.assertEqual(ps['calq']['v2'], {'ip': '10.0.1.1', 'port': 1195, 'proto': 'tcp'})
        res = [{'ip': '10.0.0.1', 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'why': 'cal', 'state': 'alive', 'rtt_ms': 23.4, 'dt': 0.5},
               {'ip': '10.0.0.2', 'port': 443, 'proto': 'tcp', 'tunnel': 'v1', 'why': 'bg', 'state': 'refused', 'rtt_ms': None, 'dt': 9},
               {'ip': '10.0.0.5', 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'why': 'req', 'state': 'closed', 'rtt_ms': None},
               {'ip': '10.0.1.1', 'port': 1195, 'proto': 'tcp', 'tunnel': 'v2', 'why': 'cal', 'state': 'dead', 'rtt_ms': None, 'dt': 3},
               {'ip': '10.0.2.1', 'state': 'bogus'}, 'x']
        ps2, sm = self.call('ov_ovprobe.absorb', ps, res, 100, 105)
        self.assertEqual(sm, {'n': 4, 'alive': 1, 'dead': 1, 'refused': 1, 'other': 1, 'cal_ok': ['v1'], 'cal_bad': ['v2']})
        self.assertEqual(ps2['cal'], {'v1': 'ok', 'v2': 'bad'})
        self.assertEqual(ps2['calq'], {})
        self.assertEqual(ps2['hosts']['10.0.0.1']['at'], 100.5)
        self.assertEqual(ps2['hosts']['10.0.0.2']['at'], 105)  # never later than now
        self.assertEqual(ps2['hosts']['10.0.0.1']['rtt_ms'], 23)
        f, on, cal = self.call('ov_ovprobe.facts_of', ps2, tg, CFG)
        self.assertEqual(f, {'10.0.0.1': {'alive': True, 'at': 100.5, 'rtt_ms': 23, 'proto': 'udp', 'port': 1194},
                             '10.0.0.2': {'alive': False, 'at': 105, 'rtt_ms': None, 'proto': 'tcp', 'port': 443}})  # closed = unknown; v2 bad
        self.assertEqual((on, cal), (True, {'v1': 'ok', 'v2': 'bad'}))
        self.assertEqual(self.call('ov_ovprobe.facts_of', ps2, tg, dict(CFG, ovpn_probe=0)), [{}, False, {'v1': 'ok', 'v2': 'bad'}])
        bad = OP.absorb(OP.cal_ask({}, 'v1', '10.0.0.1:1194/udp'), [dict(res[0], state='dead')], 0, 1)[0]
        self.assertEqual(self.call('ov_ovprobe.facts_of', bad, tg, CFG)[:2], [{}, True])  # v2's host still counts (not bad yet)
        bad2 = OP.absorb(bad, [dict(res[3])], 0, 1)[0]
        self.assertEqual(self.call('ov_ovprobe.facts_of', bad2, tg, CFG)[:2], [{}, False])  # every profile bad = off
        err, sm = self.call('ov_ovprobe.absorb', OP.cal_ask({}, 'v1', '10.0.0.1:1194/udp'), [dict(res[0], state='error')], 0, 1)
        self.assertEqual((err['cal'], err['calq'] != {}), ({}, True))  # a local error decides nothing: the calibration waits
        again = OP.absorb(OP.cal_ask(bad2, 'v1', '10.0.0.1:1194/udp'), [res[0]], 0, 2)[0]  # the next login calibrates again
        self.assertEqual(again['cal']['v1'], 'ok')

    def test_targets_and_spec_on_a_real_shaped_model(self):
        """PB-14 (test agent D, 01.12): the OpenVPN entries live in model['openvpn'], never in 'tunnels' - 3 profiles, 30 IPv4 hosts"""
        ov = [entry('v1', [host('10.10.0.%d' % i) for i in range(1, 13)]),
              entry('v2', [host('10.20.0.%d' % i, 443, 'tcp') for i in range(1, 11)], tls='crypt'),
              entry('v3', [host('10.30.0.%d' % i) for i in range(1, 9)] + [host('10.10.0.1')])]
        m = real_model(ov)
        self.assertEqual([e['id'] for e in OP.entries(m)], ['v1', 'v2', 'v3'])
        tg = self.call('ov_ovprobe.targets', m)
        self.assertEqual(len(tg), 30)
        self.assertEqual(len({t['ip'] for t in tg}), 30)
        self.assertEqual({t['tunnel'] for t in tg}, {'v1', 'v2', 'v3'})
        self.assertEqual([t for t in tg if t['ip'] == '10.10.0.1'][0]['tunnel'], 'v1')  # one per IPv4, the first profile wins
        self.assertNotIn('192.0.2.1', [t['ip'] for t in tg])  # the WireGuard servers are never OpenVPN targets
        jobs, ps = self.call('ov_ovprobe.plan', {}, tg, [], [], 10, CFG, True)
        self.assertEqual(len(jobs), OP.BATCH)
        jobs2, _ = self.call('ov_ovprobe.plan', ps, tg, [], [], 11, CFG, True)
        self.assertEqual(len(jobs) + len(jobs2), 30)
        sec = {'ovpn:v1': {'tls': pem(KEY), 'user': 'LOGIN-USER', 'password': 'PASS-WORD'}, 'ovpn:v2': {'tls': pem(OTHER)},
               'ovpn:v3': {'tls': pem(KEY)}}
        sp, missing = self.call('ov_ovprobe.spec_of', jobs + jobs2, m, sec, CFG)
        self.assertEqual((missing, len(sp['jobs']), sorted(sp['keys'])), ([], 30, ['v1', 'v2', 'v3']))
        self.assertEqual(sp['keys']['v2']['tls'], 'crypt')
        res = [dict(j, state='alive' if j['ip'].endswith('.1') else 'dead', rtt_ms=10, dt=1) for j in sp['jobs']]
        ps2, sm = self.call('ov_ovprobe.absorb', ps, res, 10, 15)
        f, on, _cal = self.call('ov_ovprobe.facts_of', ps2, tg, CFG)
        # R2 critic M-2: one silent probe is no verdict - only the 3 answers are facts; the second silence in a row makes the 27 «dead»
        self.assertEqual((len(f), on, sm['alive']), (3, True, 3))
        ps3, _sm = self.call('ov_ovprobe.absorb', ps2, res, 80, 85)
        f, on, _cal = self.call('ov_ovprobe.facts_of', ps3, tg, CFG)
        self.assertEqual((len(f), on), (30, True))
        self.assertEqual(sorted(ip for ip, v in f.items() if v['alive']), ['10.10.0.1', '10.20.0.1', '10.30.0.1'])

    def test_cal_ask_view_and_spec(self):
        for addr in ('10.0.0.1:1194', 'x:1/udp', '10.0.0.1:123456/udp', '300.0.0.1:1/udp', None):
            self.assertEqual(self.call('ov_ovprobe.cal_ask', {}, 'v1', addr)['calq'], {}, addr)
        tg = OP.targets(MODEL)
        ps = OP.absorb({}, [{'ip': '10.0.0.2', 'port': 443, 'proto': 'tcp', 'tunnel': 'v1', 'state': 'dead', 'dt': 1}], 50, 60)[0]
        v = self.call('ov_ovprobe.view', ps, tg, 80, CFG)
        self.assertEqual(v['hosts'][1], {'ip': '10.0.0.2', 'tunnel': 'v1', 'state': 'dead', 'ago': 29, 'rtt_ms': None})
        self.assertEqual((v['on'], v['enabled'], len(v['hosts'])), (True, True, 4))
        jobs = [{'ip': '10.0.0.1', 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'why': 'bg'},
                {'ip': '10.0.1.1', 'port': 1195, 'proto': 'tcp', 'tunnel': 'v2', 'why': 'bg'},
                {'ip': '10.0.2.1', 'port': 1194, 'proto': 'udp', 'tunnel': 'v3', 'why': 'bg'}]
        sp, missing = self.call('ov_ovprobe.spec_of', jobs, MODEL, SECRETS, CFG)
        self.assertEqual(missing, ['v2', 'v3'])
        self.assertEqual([j['tunnel'] for j in sp['jobs']], ['v1'])
        self.assertEqual(sp['keys'], {'v1': {'tls': 'auth', 'auth': 'SHA512', 'kd': 1, 'key': pem(KEY)}})
        text = json.dumps(sp)
        for secret in ('LOGIN-USER', 'PASS-WORD', 'CA'):
            self.assertNotIn(secret, text)  # the 'tls' field only, never the login / password / ca
        self.assertEqual((sp['workers'], sp['pps'], sp['timeout']), (OP.CONC, OP.PPS, OP.TIMEOUT))


# ============================================================================================================ OP-4 the daemon side
class FakeApp:
    def __init__(self, ram, model, secrets, settings=None, cmd=None):
        self.ram, self._model, self._daemon, self._ov = ram, model, True, {}
        self.settings = dict(OPD.SETTINGS, **(settings or {}))
        self.now = 0
        self.ctx = type('Ctx', (), {})()
        self.ctx.secrets = secrets
        self.ctx.clock = lambda: self.now
        self.lines, self.events = [], []
        if cmd:
            self.OVPROBE_CMD = cmd

    def r(self, n):
        return os.path.join(self.ram, n)

    def say(self, code, fields):
        self.lines.append([code, [[k, v] for k, v in fields]])
        return code

    def _event(self, s):
        self.events.append(s)

    def model(self):
        return self._model


def py_run(case):
    """The daemon side (Python) over the ops of a case -> {out, lines} like ov_driver_ovprobe111.lua."""
    app = FakeApp(case['ram'], case['model'], case['secrets'], case.get('settings'), case.get('cmd'))
    out, facts = [], {'ovprobe_req': []}
    for o in case['ops']:
        app.now = o.get('now', app.now)
        if o['op'] == 'facts':
            facts = {}
            OPD.facts(app, case['model'], facts, app.now)
            out.append({'ovprobe': facts['ovprobe'], 'on': facts['ovprobe_on'], 'cal': facts['ovprobe_cal'], 'fresh': facts['ovprobe_fresh']})
            facts['ovprobe_req'].extend(o.get('req') or [])
        elif o['op'] == 'step':
            OPD.step(app, case['model'], facts, o.get('wan', True), app.now)
            run = app._ovprobe['run']
            out.append({'running': run is not None, 'why': run['why'] if run else None})
        elif o['op'] == 'wait':
            run = app._ovprobe['run']
            t0 = time.monotonic()
            while run is not None and run['h'].poll() is None and time.monotonic() - t0 < 20:
                time.sleep(0.1)
            out.append(True)
        elif o['op'] == 'login':
            OPD.login(app, o['code'], o['fields'])
            out.append(app._ovprobe['ps']['calq'])
        elif o['op'] == 'stop':
            OPD.stop(app)
            out.append(True)
        elif o['op'] == 'restart':  # O20: the daemon restarts (its memory is gone, the old helper may still run)
            run = (app._ovprobe or {}).get('run')
            app.old = run['h'] if run else None
            app._ovprobe = None
            out.append(True)
        elif o['op'] == 'old_alive':  # the old daemon's helper after the new daemon's first facts (up to 2 s for the kill)
            t0 = time.monotonic()
            while app.old is not None and app.old.poll() is None and time.monotonic() - t0 < 2:
                time.sleep(0.05)
            out.append(app.old is not None and app.old.poll() is None)
        elif o['op'] == 'files':  # what the probe dir holds (the run ids replaced by '<id>')
            d = os.path.join(case['ram'], 'ovprobe')
            out.append(' '.join(sorted(re.sub(r'\.\d+\.', '.<id>.', n) for n in os.listdir(d))) if os.path.isdir(d) else '')
    return {'out': out, 'lines': app.lines, 'old': getattr(app, 'old', None)}


def lua_run(case):
    case = dict(case, cmd=' '.join(shlex.quote(x) for x in case['cmd']))
    r = subprocess.run([LUA, str(HERE / 'ov_driver_ovprobe111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout)


def shape(res):
    """The comparable part: the facts without the clock / rtt of the real helper, the codes with their stable fields."""
    out = []
    for x in res['out']:
        if isinstance(x, dict) and 'ovprobe' in x:
            x = dict(x, ovprobe={ip: v['alive'] for ip, v in (x['ovprobe'] or {}).items()} if x['ovprobe'] else {})
        out.append(x)
    lines = []
    for code, fields in res['lines']:
        f = {k: v for k, v in fields if k not in ('ms', 'rc')}  # the Lua daemon never knows the helper's exit code
        lines.append([code, f])
    return {'out': out, 'lines': lines}


class Daemon(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.srv = []

    def tearDown(self):
        for s in self.srv:
            s.close()
        shutil.rmtree(self.d, ignore_errors=True)

    def case(self, ops, settings=None, cmd=None, sub='py'):
        # three hosts of one profile on loopback, each on its own 127.0.0.x (the facts are keyed by the IPv4)
        live, silent, tcp = FakeServer('127.0.0.1', 'udp'), FakeServer('127.0.0.2', 'udp', mode='silent'), FakeServer('127.0.0.3', 'tcp')
        self.srv += [live, silent, tcp]
        model = real_model([entry('v1', [host('127.0.0.1', live.port), host('127.0.0.2', silent.port), host('127.0.0.3', tcp.port, 'tcp')])])
        ram = tempfile.mkdtemp(prefix=sub, dir=self.d)
        return {'ram': ram, 'model': model, 'secrets': {'ovpn:v1': {'tls': pem(KEY), 'user': 'LOGIN-USER', 'password': 'PASS-WORD'}},
                'settings': dict({'ovpn_probe': 1}, **(settings or {})), 'cmd': cmd or [sys.executable, HELPER], 'ops': ops}

    def both(self, ops, settings=None, cmd=None):
        c = self.case(ops, settings, cmd)
        py = py_run(c)
        if LUA and os.name != 'nt':
            c2 = dict(c, ram=tempfile.mkdtemp(prefix='lua', dir=self.d))
            self.assertEqual(shape(lua_run(c2)), shape(py))
        return py, c

    def test_background_batch_facts_and_the_calibration(self):
        ops = [{'op': 'facts', 'now': 100}, {'op': 'step'}, {'op': 'wait'}, {'op': 'facts', 'now': 104},
               {'op': 'login', 'code': C('OWN-OVPN-HOST-TRY'), 'fields': {'tunnel': 'v1', 'addr': '127.0.0.1:%d/udp' % 0, 'ok': False}},
               {'op': 'step', 'now': 105}]
        py, c = self.both(ops)
        out = py['out']
        self.assertEqual(out[0], {'ovprobe': {}, 'on': True, 'cal': {}, 'fresh': 600})
        self.assertEqual(out[1], {'running': True, 'why': ['bg']})
        f = out[3]['ovprobe']
        # R2 critic M-2: 127.0.0.2 was silent ONCE - no verdict yet (unknown, asked again after HOST_GAP)
        self.assertEqual({ip: v['alive'] for ip, v in f.items()}, {'127.0.0.1': True, '127.0.0.3': True})
        self.assertEqual(f['127.0.0.3']['proto'], 'tcp')
        self.assertTrue(100 <= f['127.0.0.1']['at'] <= 104)
        self.assertEqual(out[4], {})  # a failed login asks nothing
        self.assertEqual(out[5], {'running': False, 'why': None})  # nothing due: every host was probed at 100
        self.assertEqual(py['lines'][0][0], C('OWN-OVPN-PROBE'))
        self.assertEqual({k: v for k, v in py['lines'][0][1] if k != 'ms'},
                         {'n': 3, 'alive': 2, 'dead': 1, 'refused': 0, 'other': 0, 'why': 'bg'})
        self.assertEqual(os.listdir(os.path.join(c['ram'], 'ovprobe')), [])  # spec.<id>, out.<id>, helper.pid: all gone after the run
        with open(os.path.join(c['ram'], 'ovprobe.json'), encoding='utf-8') as f:
            state = f.read()
        for secret in ('LOGIN-USER', 'PASS-WORD', KEY.hex()[:32]):
            self.assertNotIn(secret, state)

    def test_calibration_ok_and_bad(self):
        ops = [{'op': 'facts', 'now': 100}, {'op': 'step'}, {'op': 'wait'}, {'op': 'facts', 'now': 104},
               {'op': 'login', 'code': C('OWN-OVPN-HOST-TRY'), 'fields': {'tunnel': 'v1', 'addr': '127.0.0.1:LIVE/udp', 'ok': True}},
               {'op': 'step', 'now': 105}, {'op': 'wait'}, {'op': 'facts', 'now': 108},
               {'op': 'login', 'code': C('OWN-OVPN-HOST-TRY'), 'fields': {'tunnel': 'v1', 'addr': '127.0.0.2:SILENT/udp', 'ok': True}},
               {'op': 'step', 'now': 110}, {'op': 'wait'}, {'op': 'facts', 'now': 114}, {'op': 'step', 'now': 900}]
        c = self.case([])
        live, silent = c['model']['openvpn'][0]['servers'][0]['port'], c['model']['openvpn'][0]['servers'][1]['port']
        for o in ops:
            if o['op'] == 'login':
                o['fields']['addr'] = o['fields']['addr'].replace('LIVE', str(live)).replace('SILENT', str(silent))
        c['ops'] = ops
        py = py_run(c)
        if LUA and os.name != 'nt':
            c2 = dict(c, ram=tempfile.mkdtemp(prefix='lua', dir=self.d))
            self.assertEqual(shape(lua_run(c2)), shape(py))
        out = py['out']
        self.assertEqual(out[4], {'v1': {'ip': '127.0.0.1', 'port': live, 'proto': 'udp'}})
        self.assertEqual(out[5], {'running': True, 'why': ['cal']})  # the calibration needs no gap
        self.assertEqual((out[7]['cal'], out[7]['on']), ({'v1': 'ok'}, True))
        self.assertEqual(out[9], {'running': True, 'why': ['cal']})
        self.assertEqual((out[11]['cal'], out[11]['on'], out[11]['ovprobe']), ({'v1': 'bad'}, False, {}))  # bad: the facts say nothing
        self.assertEqual(out[12], {'running': False, 'why': None})  # a «bad» profile gets no background probe
        codes = [x[0] for x in py['lines']]
        self.assertEqual(codes, [C('OWN-OVPN-PROBE'), C('OWN-OVPN-PROBE'), C('OWN-OVPN-PROBE'), C('OWN-OVPN-PROBE-CAL-BAD')])
        self.assertIn(['cal_ok', 'v1'], py['lines'][1][1])
        self.assertEqual(dict(py['lines'][3][1]), {'tunnel': 'v1', 'state': 'dead'})

    def test_request_no_wan_off_and_stop(self):
        ops = [{'op': 'facts', 'now': 100}, {'op': 'step', 'wan': False}, {'op': 'step'}, {'op': 'wait'},
               {'op': 'facts', 'now': 130, 'req': ['127.0.0.2', '8.8.8.8']}, {'op': 'step'},  # within HOST_GAP: kept for later
               {'op': 'facts', 'now': 161}, {'op': 'step'}, {'op': 'wait'}, {'op': 'facts', 'now': 165}, {'op': 'step', 'now': 170},
               {'op': 'stop'}]
        # the background every 600 s here: this case is about the controller's request (with the default 60 s - f2019173e - the background
        # round of 161 s would join the batch: why ['bg', 'req'])
        py, _c = self.both(ops, settings={'ovpn_probe_every': 600})
        out = py['out']
        self.assertEqual(out[1], {'running': False, 'why': None})  # no WAN: no batch
        self.assertEqual(out[5], {'running': False, 'why': None})
        self.assertEqual(out[7], {'running': True, 'why': ['req']})
        self.assertEqual(out[10], {'running': False, 'why': None})
        self.assertEqual([x[0] for x in py['lines']], [C('OWN-OVPN-PROBE')] * 2)
        self.assertIn(['n', 1], py['lines'][1][1])
        off, _c = self.both([{'op': 'facts', 'now': 100}, {'op': 'step'}], settings={'ovpn_probe': 0})
        self.assertEqual(off['out'], [{'ovprobe': {}, 'on': False, 'cal': {}, 'fresh': 600}, {'running': False, 'why': None}])

    def test_a_failing_helper_and_a_hanging_one(self):
        fail = [sys.executable, '-c', 'import sys; sys.exit(3)']
        ops = [{'op': 'facts', 'now': 100}, {'op': 'step'}, {'op': 'wait'}, {'op': 'facts', 'now': 101}, {'op': 'step', 'now': 102},
               {'op': 'facts', 'now': 702}, {'op': 'step'}, {'op': 'wait'}, {'op': 'facts', 'now': 703}]
        py, _c = self.both(ops, cmd=fail)
        self.assertEqual(py['out'][4], {'running': False, 'why': None})  # FAIL_PAUSE
        self.assertEqual(py['out'][6], {'running': True, 'why': ['bg']})  # after the pause: again
        lines = [x for x in py['lines']]
        self.assertEqual(len(lines), 1)  # 667 once per streak
        self.assertEqual(lines[0][0], C('OWN-OVPN-PROBE-HELPER'))
        self.assertEqual(dict(lines[0][1])['why'], 'exit')
        hang = [sys.executable, '-c', 'import time; time.sleep(30)']
        ops = [{'op': 'facts', 'now': 100}, {'op': 'step'}, {'op': 'facts', 'now': 120}, {'op': 'facts', 'now': 100 + OP.RUN_MAX}]
        py, _c = self.both(ops, cmd=hang)
        self.assertEqual([x[0] for x in py['lines']], [C('OWN-OVPN-PROBE-HELPER')])
        self.assertEqual(dict(py['lines'][0][1])['why'], 'timeout')

    def test_a_restarted_daemon_kills_the_old_helper(self):
        # O20 (136 review): the first helper (the old daemon's) writes a line and hangs; the daemon restarts (run=None). The new daemon
        # kills it (helper.pid + its --spec in /proc/<pid>/cmdline), removes its spec/out, and the next run writes its own out.<id>.jsonl
        # (the run of now=100 = id 100000 hangs - decided by its spec name, never by a race with the kill)
        wrap = ('import os,sys,time,runpy\n'
                'if os.path.basename(sys.argv[2])=="spec.100000.json":\n'
                '    print(\'{"ip":"127.0.0.1","port":1,"proto":"udp","why":"bg","state":"dead"}\',flush=True);time.sleep(30)\n'
                'sys.argv=[%r]+sys.argv[1:];runpy.run_path(%r,run_name="__main__")\n') % (HELPER, HELPER)
        ops = [{'op': 'facts', 'now': 100}, {'op': 'step'}, {'op': 'files'}, {'op': 'restart'}, {'op': 'facts', 'now': 101},
               {'op': 'old_alive'}, {'op': 'files'}, {'op': 'facts', 'now': 200}, {'op': 'step'}, {'op': 'files'}, {'op': 'wait'},
               {'op': 'facts', 'now': 205}, {'op': 'files'}]
        c = self.case(ops, cmd=[sys.executable, '-c', wrap])
        py = py_run(c)
        try:
            out = py['out']
            self.assertEqual(out[1], {'running': True, 'why': ['bg']})
            self.assertEqual(out[2], 'helper.pid out.<id>.jsonl spec.<id>.json')
            if os.path.isdir('/proc'):
                self.assertIs(out[5], False)  # killed by the new daemon
                self.assertEqual(out[6], '')  # the old run's files and helper.pid removed
            self.assertEqual(out[8], {'running': True, 'why': ['bg']})
            self.assertEqual(out[9].split()[0], 'helper.pid')
            self.assertEqual({k: v['alive'] for k, v in out[11]['ovprobe'].items()}, {'127.0.0.1': True, '127.0.0.3': True})
            if os.path.isdir('/proc'):
                self.assertEqual(out[12], '')
            self.assertNotIn('helper.pid', out[12].split())
            self.assertEqual([x[0] for x in py['lines']], [C('OWN-OVPN-PROBE')])  # the old helper's line was never absorbed
            self.assertIn(['n', 3], py['lines'][0][1])
        finally:
            if py['old'] is not None and py['old'].poll() is None:  # Windows: no /proc, nothing killed
                py['old'].kill()
                py['old'].wait()
        if LUA and os.name != 'nt':
            c2 = dict(c, ram=tempfile.mkdtemp(prefix='lua', dir=self.d))
            self.assertEqual(shape(lua_run(c2)), shape(py))

    def test_a_tunnel_without_a_key_is_said_once(self):
        c = self.case([{'op': 'facts', 'now': 100}, {'op': 'step'}, {'op': 'step', 'now': 800}])
        c['secrets'] = {'ovpn:v1': {'user': 'u', 'password': 'p'}}
        py = py_run(c)
        self.assertEqual(py['lines'], [[C('OWN-OVPN-PROBE-HELPER'), [['why', 'key'], ['tunnel', 'v1']]]])
        self.assertEqual(py['out'][1:], [{'running': False, 'why': None}, {'running': False, 'why': None}])


# ================================================================================================================== OP-5 the wiring
class Wiring(unittest.TestCase):
    def test_main_calls_the_hooks_in_both_twins(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        for h in ('ov_ovprobed.facts(self, model, facts, now)', 'ov_ovprobed.step(self, model, facts, wan, now)',
                  'ov_ovprobed.login(self, code, fields)', 'ov_ovprobed.stop(self)', 'ov_ovprobed.status(self, st, model)'):
            self.assertEqual(py.count(h), 1, h)
        for h in ('OPD.facts(self,model,facts,now)', 'OPD.step(self,model,facts,wan,now)', 'OPD.login(app,code,fields)', 'OPD.stop(self)',
                  'OPD.status(self,st,model)'):
            self.assertEqual(lua.count(h), 1, h)
        # the facts come before the controller decides, the step after the continuous test (both twins)
        self.assertLess(py.index('ov_ovprobed.facts(self'), py.index('ov_provctl.decide_providers(model, st, probes'))
        self.assertLess(py.index('self.test_step(model, st, act, wan, facts, now, cfg)'), py.index('ov_ovprobed.step(self'))
        self.assertLess(lua.index('OPD.facts(self'), lua.index('PC.decide_providers('))
        self.assertLess(lua.index('st=self:test_step(model,st,act,wan,facts,now,cfg)'), lua.index('OPD.step(self'))

    def test_settings_bounds_and_lists(self):
        import ov_main
        self.assertEqual((ov_main.SETTINGS['ovpn_probe'], ov_main.SETTINGS['ovpn_probe_fresh'], ov_main.SETTINGS['ovpn_probe_every']), (1, 600, 60))
        self.assertEqual((ov_main.MIN_SETTING['ovpn_probe_every'], ov_main.MAX_SETTING['ovpn_probe_every']), (60, 1800))
        self.assertEqual((ov_main.MIN_SETTING['ovpn_probe_fresh'], ov_main.MAX_SETTING['ovpn_probe_fresh']), (120, 1800))
        self.assertEqual(ov_main.MAX_SETTING['ovpn_probe'], 1)
        for k in OP.KEYS:
            self.assertIn(k, ov_main.App.PAGE_SAVE)
            self.assertIn(k, ov_main.App.RELOAD_KEYS)
        lua = (PKG / 'lua' / 'ov_ovprobe.lua').read_text(encoding='utf-8')
        self.assertIn('M.SETTINGS={ovpn_probe=1,ovpn_probe_fresh=600,ovpn_probe_every=60}', lua)
        self.assertIn('M.BOUNDS={ovpn_probe={0,1},ovpn_probe_fresh={120,1800},ovpn_probe_every={60,1800}}', lua)
        for k in ('EVERY', 'HOST_GAP', 'BATCH', 'CONC', 'PPS', 'TIMEOUT', 'TCP_TIMEOUT', 'RUN_MAX', 'FAIL_PAUSE'):
            self.assertIn('M.%s=%s\n' % (k, getattr(OP, k)), lua, k)

    def test_codes_and_page_rows(self):
        for key, num in (('OWN-OVPN-PROBE', '664'), ('OWN-OVPN-PROBE-SKIP', '665'), ('OWN-OVPN-PROBE-CAL-BAD', '666'),
                         ('OWN-OVPN-PROBE-HELPER', '667')):
            self.assertEqual(C(key), 'VPN-OWN-' + num)
        lua = (PKG / 'lua' / 'ov_codes.lua').read_text(encoding='utf-8')
        for num in ('664', '665', '666', '667'):
            self.assertIn('{"VPN-OWN-%s","OWN-OVPN-PROBE' % num, lua)
        page = (ROUTER / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
        for k in OP.KEYS:
            self.assertEqual(len(re.findall(r"\{id:'%s',sec:2,.*action:'set:%s'\}" % (k, k), page)), 1, k)


if __name__ == '__main__':
    unittest.main()
