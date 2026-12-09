# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-119 (owner 03.12; MT6000 test: the first Proton server had 40 % loss and the move to the reserve was rolled back): the reserve
WireGuard tunnel waits on its best MEASURED server. ov_prov.best_start / attach_reserve(rank) - py, and the Lua twin where lua5.1 exists.
- not measured / loss under 20 %: the kept server stays (no flapping);
- loss >= 20 %: the measured server with the least loss (< 5 %), then the least rtt, then the id; none good = the kept one;
- a NEW reserve tunnel starts on the best measured server (not the first by id); the tunnel's identity follows its server (Proton: one key per .conf)."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_prov  # noqa: E402

LIBLUA = (PKG / 'lua').resolve()
LUA = shutil.which('lua5.1')


def model(with_tunnel):
    ws, ps = ['w1', 'w2', 'w3'], ['p1', 'p2', 'p3', 'p4']
    servers = [{'id': x, 'host': '10.9.0.%d' % (i + 1), 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1', 'pub': 'N%d' % i,
                'keepalive': 25, 'psk': None, 'name': 'de%d.nordvpn.com' % (1000 + i), 'provider': 'nordvpn'} for i, x in enumerate(ws)]
    servers += [{'id': x, 'host': '10.7.0.%d' % (i + 1), 'port': 51820, 'usable': True, 'country': 'us', 'identity': 'i%d' % (3 + i), 'pub': 'R%d' % i,
                 'keepalive': 25, 'psk': None, 'name': 'US-FREE#%d' % (100 + i), 'provider': 'proton'} for i, x in enumerate(ps)]
    tun = [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'servers': list(ws), 'active': 'w1', 'identity': 'i1', 'countries': ['de']}]
    if with_tunnel:
        tun.append({'id': 't3', 'dev': 'ovw2', 'kind': 'wg', 'servers': list(ps), 'active': 'p1', 'identity': 'i3', 'countries': []})
    return {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'}] +
                          [{'id': 'i%d' % (3 + i), 'address': ['10.2.0.2/32'], 'mtu': 1420, 'provider': 'proton'} for i in range(4)],
            'servers': servers, 'tunnels': tun, 'openvpn': [],
            'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1'], 'active': 't1', 'primary': 't1', 'prio': 5290, 'table': 5201}],
            'providers': [{'name': 'proton', 'role': 'reserve', 'plan': 1}]}


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_rank119.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout)


def reserve_tunnel(m):
    c = next(x for x in m['channels'] if x['role'] == 'pair')
    t = next(x for x in m['tunnels'] if x['id'] == c['reserve']['primary'])
    return {'id': t['id'], 'active': t['active'], 'identity': t['identity']}


WG = ['p1', 'p2', 'p3', 'p4']
CASES = [  # (active, rank, expected)
    ('p1', None, 'p1'),                                              # no measurements
    ('p1', {}, 'p1'),
    ('p1', {'p1': [40, 185], 'p2': [2, 90], 'p3': [0, 120], 'p4': [10, 50]}, 'p3'),   # 40 % loss: the least loss (< 5 %) wins
    ('p1', {'p1': [40, 185], 'p2': [0, 90], 'p3': [0, 120]}, 'p2'),                   # equal loss: the least rtt
    ('p1', {'p1': [40, 185], 'p2': [0, -1], 'p3': [0, 120]}, 'p3'),                   # no rtt = last
    ('p1', {'p1': [19, 185], 'p2': [0, 90]}, 'p1'),                  # under 20 %: stays
    ('p1', {'p1': [40, 185], 'p2': [7, 90], 'p3': [9, 60]}, 'p1'),   # nothing under 5 %: stays
    ('p1', {'p2': [0, 90]}, 'p1'),                                   # the kept one is not measured: stays
    ('p2', {'p2': [30, 90], 'p4': [3, 70], 'w1': [0, 5]}, 'p4'),     # a server of another provider is never taken
    ('p9', {'p9': [90, 1], 'p2': [0, 1]}, 'p9'),                     # not in the list: unchanged
]


class ReserveRank(unittest.TestCase):
    def test_best_start_py(self):
        for active, rank, want in CASES:
            self.assertEqual(ov_prov.best_start(WG, active, rank), want, (active, rank))

    def test_best_start_lua(self):
        if LUA is None:
            self.skipTest('no lua5.1')
        for active, rank, want in CASES:
            self.assertEqual(run_lua({'op': 'best', 'wg': WG, 'active': active, 'rank': rank})[0], want, (active, rank))

    def test_attach_existing_tunnel(self):
        rank = {'p1': [40, 185], 'p2': [2, 90], 'p3': [0, 120]}
        m = model(True)
        base = ov_prov.attach_reserve(copy.deepcopy(m), 0, 1)
        self.assertEqual(reserve_tunnel(base)['active'], 'p1')
        got = reserve_tunnel(ov_prov.attach_reserve(copy.deepcopy(m), 0, 1, rank))
        self.assertEqual(got, {'id': 't3', 'active': 'p3', 'identity': 'i5'})  # the identity follows the server
        self.assertEqual(m['tunnels'][1]['active'], 'p1')                      # the input model is never changed
        if LUA is not None:
            self.assertEqual(run_lua({'op': 'attach', 'model': m, 'rank': rank}), got)

    def test_attach_new_tunnel_starts_on_the_best(self):
        # a new tunnel starts on wg[0] = the first usable server; here p1 is measured bad
        rank = {'p1': [40, 185], 'p2': [0, 90]}
        m = model(False)
        base = reserve_tunnel(ov_prov.attach_reserve(copy.deepcopy(m), 0, 1))
        self.assertEqual(base['active'], 'p1')
        got = reserve_tunnel(ov_prov.attach_reserve(copy.deepcopy(m), 0, 1, rank))
        self.assertEqual(got['active'], 'p2')
        if LUA is not None:
            self.assertEqual(run_lua({'op': 'attach', 'model': m, 'rank': rank})['active'], 'p2')


if __name__ == '__main__':
    unittest.main()
