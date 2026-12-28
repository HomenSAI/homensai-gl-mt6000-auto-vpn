# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-137 «ЕДИНОЕ ЯДРО ДАННЫХ» (owner 12.12.2026, private/fix-a1270/CORE-STATE-SCHEMA-137.ru.md): ov_state (the ONE snapshot) and the
stable journal cursor of ov_jview.
  K-1  the twins build the SAME state JSON on the fixtures (rich, empty, null, false, missing time, generation change, stale, mode off ...)
  K-2  verdicts by the controller's threshold, never a raw ping: unchecked before the first answer (Opus O6 / Codex 2), one failure below
       fails_needed = checking (O1), fails_needed = dead, the judge's wait = wait_sites, the server changed = unchecked, a lane on the pair's
       OpenVPN carrier follows its verdict (O10), the reserve that does not exist = empty (O16)
  K-3  OpenVPN hosts by the probe of THIS endpoint (O4): one silent probe = checking, DEAD_N = dead, a refusal = dead, another port of the same
       address = unchecked, a stale answer = unchecked; the counts answer / silent / unchecked with the names; none_answered
  K-4  stats24: one sum (vpn_pct = vpn_s / observed_s, O5 / S1), hours aligned to the clock hour (O19), the traffic bins with their minute
       borders (O11), a longest break never above 24 h
  K-5  serve(): age_s, stale by age / boot / daemon -> headline nodata ONCE, lan / wan / protection unknown (O2 / O3); the mode-off answer of
       the rpc is fresh
  K-6  the journal cursor by a stable id: lines of the same wall second all reachable, none twice (O7 / C15), both twins
  K-7  the short drop 669 closed by 676 is marked short in the tail (O14)
  K-8  a13-137 stage 5: the readiness map `ready` (ages and «fresh» at THIS state tick) and servers[].facts.sites (a fact, not a colour)"""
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
import ov_jview as J  # noqa: E402
import ov_state as S  # noqa: E402

LUA = shutil.which('lua5.1')
W = 1800000100
BUCKET = 300


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_core137.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def norm(x):
    """cjson writes an empty Lua table as {}: an empty object and an empty array are the same value here; 1.0 == 1"""
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items()} if x else []
    if isinstance(x, list):
        return [norm(v) for v in x] if x else []
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def rich():
    st = {
        'mode': 'on', 'wan': 'up', 'clock': 1000.0, 'code': 'VPN-OWN-012',
        'settings': {'fails_needed': 2, 'ovpn_probe_fresh': 600, 'bridge': 'on', 'direct_ifaces': []},
        'channels': [{'channel': 'c1', 'role': 'pair', 'tunnel': 't1', 'dev': 'ovw1', 'server': 's1', 'host': '1.1.1.1', 'port': 51820},
                     {'channel': 'c3', 'role': 'lane', 'tunnel': 't2', 'dev': 'ovw2', 'server': 's3', 'host': '2.2.2.2', 'port': 51820}],
        'tunnels': [{'tunnel': 't1', 'dev': 'ovw1', 'server': 's1', 'loss': 0, 'rtt': 23.4, 'fails': 0, 'ok_since': 900.0, 'provider': 'nordvpn'},
                    {'tunnel': 't2', 'dev': 'ovw2', 'server': 's3', 'loss': None, 'rtt': None, 'fails': 1, 'ok_since': None, 'provider': 'nordvpn'}],
        'ovpn': {'v1': {'verdict': 'alive', 'host': '5.5.5.5', 'now': ['h1', 1194, 'udp'], 'dev': 'ovo1', 'connecting': False}, 'held': {}},
        'ctl': {'stats': {'t1': {'ring': '1111', 'rtt': 23, 'ok_since': 900.0}, 'v1': {'ring': '1101', 'ok_since': 950.0}},
                'fails': {'v1': 0, 't2': 1}, 'good': {'t1': 's1'}, 'hold': {}},
        'servers': [{'id': 's1', 'name': 'de-1', 'host': '1.1.1.1', 'country': 'de', 'usable': True, 'tunnel': 't1'},
                    {'id': 's2', 'name': 'de-2', 'host': '1.1.1.2', 'country': 'de', 'usable': True, 'tunnel': 't1'},
                    {'id': 's3', 'name': 'nl-1', 'host': '2.2.2.2', 'country': 'nl', 'usable': True, 'tunnel': 't2'},
                    {'id': 's4', 'name': 'nl-2', 'host': '2.2.2.3', 'country': 'nl', 'usable': False, 'tunnel': 't2'},
                    {'id': 's5', 'name': 'nl-3', 'host': '2.2.2.4', 'country': 'nl', 'usable': True, 'tunnel': 't2'}],
        'warm': {'s2': {'state': 'alive', 'ago': 30, 'fresh': True}, 's5': {'state': 'dead', 'ago': 3000, 'fresh': False}},
        'blocked': {},
        'lanes': [{'channel': 'c3', 'set': 'dst_net1', 'name': 'Netflix', 'enabled': True, 'tunnel': 't2', 'server': 's3', 'country': 'nl',
                   'home': ['nl'], 'domains': 12, 'nets': 0},
                  {'channel': 'c4', 'set': 'dst_net2', 'name': 'off', 'enabled': False, 'tunnel': 't2', 'domains': 3, 'nets': 0},
                  {'channel': 'c5', 'set': 'dst_net3', 'name': 'empty', 'enabled': True, 'tunnel': 't1', 'domains': 0, 'nets': 0},
                  {'channel': 'c6', 'set': 'dst_net4', 'name': 'rides', 'enabled': True, 'tunnel': 't1', 'domains': 2, 'nets': 1,
                   'follow': {'via': 'v1', 'dev': 'ovo1'}}],
        'pending': {},
        'guard': {'nft': True, 'ipt': None, 'ok': True},
        'nets': [{'name': 'lan', 'dev': 'br-lan', 'mode': 'vpn', 'fixed': True}, {'name': 'guest', 'dev': 'br-guest', 'mode': 'vpn'}],
        'providers': {'list': [{'name': 'nordvpn', 'title': 'NordVPN'}], 'state': 'kept'},
        'timeline': {'bucket': BUCKET, 'now': W // BUCKET, 'dn': None,
                     'b': [[W // BUCKET - 10, 0, 0, 0, {'nordvpn|wg|0|0': 300}], [W // BUCKET - 5, 10, 1, 10, {'nordvpn|wg|0|0': 290}],
                           [W // BUCKET, 0, 0, 0, {'nordvpn|ovpn|1|0': 120}], [W // BUCKET - 400, 100, 1, 90000, {'x': 5}]]},
        'traffic': {'now': W // 60, 'dl': 1000, 'ul': 200, 'minutes': 3, 'avg_dl': 0.44, 'avg_ul': 0.1, 'max_dl': 1.33, 'max_ul': 0.2,
                    'bins': [[0, 0], [0.1, 0.02]] * 72},
        'transitions': {'day': {'n': 3, 'sum_ds': 120, 'gap_ds': 30, 'partial': False, 'max_ds': 70}},
        'events': [[990.5, 'VPN-OWN-034', 'tunnel=t1'], [995.0, 'VPN-OWN-012', '']],
        'full_control': {'setting': True}, 'enable': None, 'hold': None,
    }
    return {'st': st,
            'chans': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1', 'v1']}, {'id': 'c3', 'role': 'lane', 'active': 't2', 'members': ['t2']}],
            'ovh': [{'id': 'h1', 'entry': 'v1', 'name': 'nl-ovpn-1', 'host': '5.5.5.5', 'port': 1194, 'proto': 'udp', 'country': 'nl', 'enabled': True},
                    {'id': 'h2', 'entry': 'v1', 'name': 'nl-ovpn-2', 'host': '5.5.5.6', 'port': 1194, 'proto': 'udp', 'country': 'nl', 'enabled': True},
                    {'id': 'h3', 'entry': 'v1', 'name': 'nl-ovpn-3', 'host': '5.5.5.7', 'port': 443, 'proto': 'tcp', 'country': 'nl', 'enabled': True},
                    {'id': 'h4', 'entry': 'v1', 'name': 'nl-ovpn-4', 'host': '5.5.5.8', 'port': 1194, 'proto': 'udp', 'country': 'nl', 'enabled': True},
                    {'id': 'h5', 'entry': 'v1', 'name': 'nl-ovpn-5', 'host': '5.5.5.9', 'port': 443, 'proto': 'tcp', 'country': 'nl', 'enabled': True},
                    {'id': 'h6', 'entry': 'v1', 'name': 'nl-ovpn-6', 'host': '5.5.5.10', 'port': 1194, 'proto': 'udp', 'country': 'nl', 'enabled': True},
                    {'id': 'h7', 'entry': 'v1', 'name': 'off', 'host': '5.5.5.11', 'port': 1194, 'proto': 'udp', 'country': 'nl', 'enabled': False}],
            'probe': {'hosts': {'5.5.5.6': {'state': 'dead', 'at': 950.0, 'dead_n': 2, 'port': 1194, 'proto': 'udp'},
                                '5.5.5.7': {'state': 'refused', 'at': 990.0, 'port': 443, 'proto': 'tcp'},
                                '5.5.5.8': {'state': 'dead', 'at': 990.0, 'dead_n': 1, 'port': 1194, 'proto': 'udp'},
                                '5.5.5.9': {'state': 'alive', 'at': 990.0, 'port': 1194, 'proto': 'udp', 'rtt_ms': 40.2},
                                '5.5.5.10': {'state': 'alive', 'at': 100.0, 'port': 1194, 'proto': 'udp', 'rtt_ms': 40.2}}},
            'loss': {'1.1.1.1': [0, 20.4, 980.0, 1], '1.1.1.2': [60, 30, 980.0, 1], '2.2.2.2': [100, -1, 100.0, 1]}, 'loss_stale': 600,
            'prov': {'t1': 'nordvpn', 't2': 'nordvpn', 'v1': 'nordvpn'},
            'jtail': [[W, 'VPN-OWN-676', 'id=7 s=4', 1, '100.10#0'], [W - 4, 'VPN-OWN-669', 'id=7', 1, '96.00#0'],
                      [W - 10, 'VPN-OWN-664', 'n=3 alive=2', 3, '90.00#0']],
            'cls': {'VPN-OWN-669': 'temp', 'VPN-OWN-676': 'info'},
            'news': {'n': 2, 'on': True, 'channel': 0, 't': W - 100, 'items': [], 'update': None, 'installed': '2.1', 'due': False,
                     'running': False, 'wait': 0, 'src': 'x', 'try': W - 50},
            # a13-137 stage 5: the readiness map (ov_online.view) - the core state's `ready` + servers[].facts.sites
            'ready': {'carrier_s': 5, 'reserve_s': 15, 'sweep_s': 30, 'fresh_s': 120, 'up': 999.0,
                      'items': [{'key': 's:s9', 'tunnel': None, 'server': 's9', 'state': 'no', 'why': 'sites', 'kind': 'full', 'at': 700.0,
                                 'age': 299.0, 'ok': 0, 'asked': 6, 'fresh': False},
                                {'key': 't1', 'tunnel': 't1', 'server': 's1', 'state': 'yes', 'why': 'site', 'kind': 'light', 'at': 996.0,
                                 'age': 3.0, 'ok': 1, 'asked': 1, 'fresh': True},
                                {'key': 't2', 'tunnel': 't2', 'server': 's3', 'state': 'unsure', 'why': 'light-miss', 'kind': 'light',
                                 'at': 990.0, 'age': 9.0, 'ok': 0, 'asked': 1, 'fresh': False},
                                {'key': 'v1', 'tunnel': 'v1', 'server': None, 'state': 'yes', 'why': 'sites', 'kind': 'full', 'at': 870.0,
                                 'age': 129.0, 'ok': 6, 'asked': 6, 'fresh': False},
                                {'key': 'bad', 'state': 'weird'}, 'x']},
            'now': 1000.0, 'wall': float(W), 'synced': True, 'meta': {'seq': 5, 'boot': 'b1', 'pid': 123, 'tick_s': 10}}


def variant(name):
    x = rich()
    st = x['st']
    if name == 'rich':
        pass
    elif name == 'auth141':
        st['ovpn']['v1'].update(verdict='dead', code='VPN-OWN-126', auth_wait_s=900)
        st['transitions']['kinds'] = [{'kind': 'wg', 'n': 11}]
    elif name == 'auth149':  # the login refused in the middle of a session: the pause is the reason, whatever code ended the process
        st['ovpn']['v1'].update(verdict='dead', code='VPN-OWN-120', auth_wait_s=590)
    elif name == 'guard140':
        st['guard'] = {'ok': False}
        st['wan'] = None
    elif name == 'down140':
        x = variant('ovcarrier')
        x['st']['events'].append([999, 'VPN-OWN-714', ''])
        return x
    elif name == 'day140':
        idx = W // 3600 * 12
        st['timeline'] = {'bucket': 300, 'now': idx, 'b': [[idx, 0, 0, 0, {'wg': 300}], [idx - 287, 300, 1, 300, {}], [idx - 288, 300, 1, 300, {}]]}
    elif name == 'age140':
        x['ready']['items'][1]['at'] = x['now'] - 120.4
        x['ready']['items'][3]['at'] = x['now'] + 0.4
    elif name == 'empty':
        return {}
    elif name == 'null':
        return {'st': None, 'chans': None, 'ovh': None, 'probe': None, 'loss': None, 'jtail': None, 'news': None, 'now': None, 'wall': None}
    elif name == 'false':
        return {'st': {'mode': False, 'tunnels': False, 'ovpn': False, 'servers': False, 'lanes': False, 'timeline': False, 'ctl': False},
                'chans': False, 'ovh': False, 'probe': False, 'loss': False, 'synced': False}
    elif name == 'notime':
        x['wall'] = None
        x['synced'] = False
        st['timeline'] = {'bucket': BUCKET, 'now': None, 'b': [], 'dn': None}
        st['traffic'] = {'now': None, 'bins': []}
    elif name == 'unchecked':
        st['tunnels'][0]['ok_since'] = None
        st['ctl']['stats']['t1']['ok_since'] = None
        x['ready']['items'][1]['at'] = 700.0  # no fresh site check of the judge either (a13-143 A)
    elif name in ('judged143', 'judged143x', 'judged143f', 'judged143r', 'judged143p', 'judged143c'):  # a13-143 A: the controller does not probe it, the judge confirmed its sites
        st['tunnels'][0]['ok_since'] = None
        st['ctl']['stats'].pop('t1')
        if name == 'judged143x':
            x['ready']['items'][1]['server'] = 's2'  # the judge's «yes» is for another server
        if name == 'judged143f':
            st['tunnels'][0]['fails'] = 1  # never against a failure
        if name == 'judged143r':  # the reserve tier (ctl.prov.rst) counts the tunnel dead: never hidden by the judge's «yes» (review)
            st['ctl']['prov'] = {'rst': {'fails': {'t1': 2}}}
        if name == 'judged143p':
            st['ctl']['prov'] = {'rst': {'fails': {'t1': 0}, 'pending': {'t1': ['server', 's1', 995.0, 0, 0, False]}}}
        if name == 'judged143c':  # the reserve PROVIDER carries, the pair's other member (the main provider's) is dead
            st['providers']['state'] = 'carrying'
            st['ovpn']['v1'].update(verdict='dead', code='VPN-OWN-126')
    elif name == 'onefail':
        st['tunnels'][0]['fails'] = 1
    elif name == 'dead':
        st['tunnels'][0]['fails'] = 2
        st['ovpn']['v1']['verdict'] = 'dead'
        st['ovpn']['v1']['code'] = 'VPN-OWN-109'
    elif name == 'sites':
        st['tunnels'][0]['fails'] = 1
        st['ctl']['wsite'] = {'t1': 990.0}
    elif name == 'confirmed139':
        st['ctl']['good'] = {'t1': 's2'}
        st['tunnels'][0]['sites_confirmed'] = True
    elif name == 'changed':
        st['ctl']['good'] = {'t1': 's2'}
        x['ready']['items'][1]['at'] = 700.0
    elif name == 'changed143':
        st['ctl']['good'] = {'t1': 's2'}  # the server changed, the judge's fresh «yes» is for the NEW server: alive (a13-143 A)
    elif name == 'bridge':
        st['bridge'] = {'from': 'v1', 'since': 980.0}
        st['events'].append([985.0, 'VPN-OWN-255', ''])
    elif name == 'holdwait':
        st['ctl']['hold'] = {'c1': {'since': 900.0, 'cc': 'de'}}
    elif name == 'off':
        st['mode'] = 'off'
        st['events'].append([999.0, 'VPN-OWN-058', ''])
    elif name == 'restoring':
        st['mode'] = 'restoring'
        st['hold'] = {'since': W - 30, 'devs': ['wgclient1'], 'miss': 'route'}
    elif name == 'nores':
        x['chans'][0]['members'] = ['t1']
    elif name == 'ovcarrier':
        x['chans'][0]['active'] = 'v1'
        st['ovpn']['v1']['verdict'] = 'dead'
    elif name == 'pending':
        st['pending'] = {'t1': ['server', 's2', 995.0, 0, 0, False]}
    elif name == 'wandown':
        st['wan'] = 'down'
    elif name == 'unknownmode':
        st['mode'] = 'unknown'
        st['code'] = 'VPN-OWN-227'
    elif name in ('rstats144', 'rstats144g', 'rstats144f'):
        # a13-144 A2 (MT3000 matrix 19.12 -143: loss / a short ISP drop on the reserve carrier t5 = «Канал ещё не проверен»): the main
        # controller does not probe it, the judge has no fresh «yes» for its server, the RESERVE tier has its answer window
        st['tunnels'][0]['ok_since'] = None
        st['ctl']['stats'].pop('t1')
        x['ready']['items'][1]['at'] = 700.0
        x['ready']['items'][1]['fresh'] = False
        st['ctl']['prov'] = {'rst': {'fails': {'t1': 1 if name == 'rstats144f' else 0}, 'stats': {'t1': {'ring': '1111', 'ok_since': 950.0}},
                                     'good': {'t1': 's2'} if name == 'rstats144g' else []}}
    elif name == 'stats149':
        # a13-149 (owner 22.12 «всю статистику верно»): a lane keeps its own entry v2 of the same OpenVPN hosts; the ONE count of the losses
        # (status.netloss) and the day of the switches per kind
        st['servers'][0]['tunnels'] = ['t1', 't2']  # Codex r6 #13: the server of the pair is on the line's list too
        st['tunnels'].append({'tunnel': 't5', 'dev': 'ovw5', 'server': 's5', 'loss': None, 'rtt': None, 'fails': 0, 'ok_since': None, 'provider': 'proton'})
        st['ctl']['prov'] = {'rst': {'stats': {'t5': {'ring': '1110', 'rtt': 31, 'ok_since': 940.0}}, 'good': {'t5': 's5'}}}
        x['ovh'] += [dict(h, id='g%d' % i, entry='v2') for i, h in enumerate(x['ovh'])]
        st['netloss'] = {'min_s': 10, 'day': 45, 'short': 25, 'longest_ds': 3067, 'lanes': 29, 'week': 207, 'week_part': True}
        st['transitions'] = {'since': W - 500000, 'kinds': [{'kind': 'server-change', 'n': 914, 'avg_ds': 879, 'max_ds': 26354, 'last_ds': 38}],
                             'day': {'n': 33, 'sum_ds': 14130, 'gap_ds': 7416, 'partial': False, 'max_ds': 1720, 'lanes': 17,
                                     'kinds': [{'kind': 'server-change', 'n': 7, 'avg_ds': 229, 'max_ds': 1184}]}}
    elif name in ('wgoff144', 'wgoff144c', 'wgoff144d'):
        # a13-144 E (MT3000 matrix 19.12 -143: every WireGuard server of the main member switched off, the page said «не проверен»)
        for r in st['servers']:
            if r['tunnel'] == 't1':
                r['enabled'] = False
        if name == 'wgoff144c':
            st['providers']['state'] = 'carrying'
        if name == 'wgoff144d':
            st['tunnels'][0]['fails'] = 2
            st['ovpn']['v1']['verdict'] = 'dead'
            st['ovpn']['v1']['code'] = 'VPN-OWN-109'
    return x


VARIANTS = ('auth141', 'auth149', 'guard140', 'day140', 'age140', 'down140', 'rich', 'empty', 'null', 'false', 'notime', 'unchecked', 'judged143', 'judged143x', 'judged143f', 'judged143r', 'judged143p', 'judged143c', 'changed143', 'onefail', 'dead', 'sites', 'changed', 'confirmed139', 'bridge', 'holdwait', 'off',
            'restoring', 'nores', 'ovcarrier', 'pending', 'wandown', 'unknownmode', 'rstats144', 'rstats144g', 'rstats144f', 'wgoff144', 'wgoff144c',
            'wgoff144d', 'stats149')


def by_id(rows, i):
    return next(r for r in rows if r['id'] == i)


class Ready(unittest.TestCase):
    """K-8"""

    def test_core141(self):
        x = S.build(variant('auth141'))
        self.assertEqual(x['pair']['reserve']['auth_wait_s'], 900)
        self.assertEqual((x['headline']['level'], x['internet']['lan']), ('ok', 'up'))
        self.assertIn('backup unavailable', x['headline']['text_en'])
        self.assertIn('lines down: 1', x['headline']['text_en'])
        self.assertIn('next login in 15 min', x['headline']['text_en'])
        self.assertIn('резерв недоступен, вход через 15 мин', x['headline']['text'])
        self.assertEqual(by_id(x['lanes'], 'c6')['auth_wait_s'], 900)
        self.assertEqual(x['stats24']['switch_kinds'], [{'kind': 'wg', 'n': 11}])
        x = variant('ovcarrier')
        self.assertEqual(S.build(x)['pair']['reserve']['ready_for_s'], 116)
        x['ready']['items'][1]['server'] = 's2'
        self.assertIsNone(S.build(x)['pair']['reserve']['ready_for_s'])

    def test_boundaries140(self):
        g = S.build(variant('guard140'))
        self.assertEqual((g['headline']['level'], g['internet']['wan']), ('bad', 'unknown'))
        self.assertIsNone(S.build(variant('down140'))['headline']['code'])
        d = S.build(variant('day140'))['stats24']
        self.assertEqual((d['window']['to'] - d['window']['from'], d['down_s'], d['observed_s']), (86400, 300, 600))
        self.assertEqual(sum(h['observed_s'] for h in d['hours']), 600)
        r = S.build(variant('age140'))['ready']['items']
        self.assertFalse(r[1]['fresh'] or r[3]['fresh'])

    def test_ready_map(self):
        st = S.build(rich())
        r = st['ready']
        self.assertEqual((r['carrier_s'], r['reserve_s'], r['sweep_s'], r['fresh_s']), (5, 15, 30, 120))
        self.assertEqual([x['key'] for x in r['items']], ['s:s9', 't1', 't2', 'v1', 'bad'])
        t1 = r['items'][1]
        self.assertEqual((t1['state'], t1['age'], t1['fresh'], t1['at']), ('yes', 4, True, W - 4))
        self.assertEqual((r['items'][3]['age'], r['items'][3]['fresh']), (130, False))  # older than fresh_s at THIS tick
        self.assertEqual(r['items'][4]['state'], 'unchecked')  # an unknown state is never shown as something else
        s1 = by_id(st['servers'], 's1')
        self.assertEqual(s1['facts']['sites'], {'state': 'yes', 'ok': 1, 'asked': 1, 'kind': 'light', 'at': W - 4, 'age': 4, 'fresh': True})
        self.assertIsNone(S.build(variant('empty'))['ready'])


class Twin(unittest.TestCase):
    """K-1"""

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_build_same_json(self):
        for name in VARIANTS:
            inp = variant(name)
            a = json.loads(json.dumps(S.build(copy.deepcopy(inp))))
            b = run_lua({'op': 'build', 'inp': inp})
            self.assertEqual(norm(a), norm(b), name)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_serve_same_json(self):
        st = json.loads(json.dumps(S.build(rich())))
        for args in ((st, 1001.0, 'b1', True, 'on'), (st, 1100.0, 'b1', True, 'on'), (st, 1001.0, 'b2', True, 'on'),
                     (st, 1001.0, 'b1', False, 'on'), (st, 1001.0, 'b1', False, 'off'), (None, 5.0, 'b1', False, 'on'),
                     ({'meta': {}}, 5.0, None, None, None)):
            a = json.loads(json.dumps(S.serve(copy.deepcopy(args[0]), *args[1:])))
            b = run_lua({'op': 'serve', 'state': args[0], 'now_up': args[1], 'boot': args[2], 'alive': args[3], 'mode': args[4]})
            self.assertEqual(norm(a), norm(b), args[1:])

    def test_no_crash_on_any_variant(self):
        for name in VARIANTS:
            s = S.build(variant(name))
            json.dumps(s)
            self.assertIn(s['headline']['level'], ('ok', 'warn', 'bad', 'nodata'), name)


class Verdicts(unittest.TestCase):
    """K-2"""

    def test_carrier_alive_reserve_alive(self):
        s = S.build(variant('rich'))
        self.assertEqual(s['pair']['carrier']['state'], 'alive')
        self.assertEqual(s['pair']['reserve']['tunnel'], 'v1')  # the pair's OTHER member, never a lane's tunnel (Codex matrix)
        self.assertEqual(s['pair']['reserve']['state'], 'alive')
        self.assertEqual(s['headline']['key'], 'ok')
        self.assertEqual(s['internet']['lan'], 'up')
        self.assertEqual(s['pair']['carrier']['provider'], 'NordVPN')
        self.assertEqual(s['pair']['carrier']['port'], 51820)
        self.assertEqual(s['pair']['reserve']['host'], '5.5.5.5')
        self.assertEqual(s['pair']['reserve']['port'], 1194)

    def test_unchecked_before_first_answer(self):
        s = S.build(variant('unchecked'))
        self.assertEqual(s['pair']['carrier']['state'], 'unchecked')
        self.assertEqual(s['headline']['level'], 'nodata')  # grey, never «VPN работает»
        self.assertEqual(s['internet']['lan'], 'unknown')
        self.assertEqual(by_id(s['servers'], 's1')['state'], 'unchecked')

    def test_judged_carrier143(self):
        """a13-143 A (MT3000 19.12 -142: the reserve provider's t5 carried the LAN ~7 h, «Канал ещё не проверен» while the judge said 6/6)"""
        s = S.build(variant('judged143'))
        self.assertEqual((s['pair']['carrier']['state'], s['pair']['carrier']['why']), ('alive', 'sites'))
        self.assertNotEqual(s['headline']['level'], 'nodata')
        self.assertEqual(s['internet']['lan'], 'up')
        self.assertEqual(by_id(s['servers'], 's1')['state'], 'alive')
        self.assertEqual(S.build(variant('judged143x'))['pair']['carrier']['state'], 'unchecked')
        self.assertEqual(S.build(variant('judged143f'))['pair']['carrier']['state'], 'checking')
        self.assertEqual(S.build(variant('changed143'))['pair']['carrier']['state'], 'alive')
        self.assertEqual(S.build(variant('judged143r'))['pair']['carrier']['state'], 'dead')
        self.assertEqual(S.build(variant('judged143p'))['pair']['carrier']['state'], 'checking')
        h = S.build(variant('judged143c'))['headline']
        self.assertEqual(h['level'], 'ok')
        self.assertTrue(h['text'].startswith('VPN работает через резервного провайдера · основной недоступен'), h['text'])

    def test_reserve_tier_window144(self):
        """a13-144 A2: the reserve tier's answer window (ctl.prov.rst.stats ok_since) = alive, its failure = checking, another good = unchecked"""
        s = S.build(variant('rstats144'))
        self.assertEqual((s['pair']['carrier']['state'], s['pair']['carrier']['why']), ('alive', 'reserve'))
        self.assertEqual(s['internet']['lan'], 'up')
        self.assertNotEqual(s['headline']['level'], 'nodata')
        self.assertEqual(S.build(variant('rstats144g'))['pair']['carrier']['state'], 'unchecked')
        self.assertEqual(S.build(variant('rstats144f'))['pair']['carrier']['state'], 'checking')
        self.assertEqual(S.build(variant('unchecked'))['pair']['carrier']['state'], 'unchecked')  # nothing at all = still grey

    def test_main_wg_switched_off144(self):
        """a13-144 E: the main member's WireGuard servers all switched off - said in the headline, the rows say off, the one that still
        holds the tunnel keeps its real verdict"""
        s = S.build(variant('wgoff144'))
        self.assertEqual(s['headline']['level'], 'ok')
        self.assertEqual(s['headline']['text'], 'Основной VPN работает · серверы WireGuard основного выключены в настройках')
        self.assertEqual((by_id(s['servers'], 's1')['state'], by_id(s['servers'], 's1')['why']), ('alive', 'disabled'))
        self.assertEqual(by_id(s['servers'], 's2')['state'], 'off')
        self.assertTrue(S.build(variant('wgoff144c'))['headline']['text'].startswith('VPN работает через резервного провайдера'))
        self.assertTrue(S.build(variant('wgoff144c'))['headline']['text'].endswith('выключены в настройках'))
        d = S.build(variant('wgoff144d'))['headline']
        self.assertEqual(d['key'], 'all-dead')
        self.assertTrue(d['text'].endswith(' · серверы WireGuard основного выключены в настройках'), d['text'])
        self.assertNotIn('выключены', S.build(variant('rich'))['headline']['text'])
        self.assertNotIn('выключены', S.build(variant('dead'))['headline']['text'])

    def test_one_failure_is_checking_not_red(self):
        s = S.build(variant('onefail'))
        self.assertEqual(s['pair']['carrier']['state'], 'checking')
        self.assertEqual(s['headline']['level'], 'ok')  # a13-159 (owner 27.12): one missed check, the internet is not lost = green
        self.assertNotEqual(s['headline']['key'], 'all-dead')

    def test_threshold_dead(self):
        s = S.build(variant('dead'))
        self.assertEqual(s['pair']['carrier']['state'], 'dead')
        self.assertEqual(s['pair']['reserve']['state'], 'dead')
        self.assertEqual((s['headline']['key'], s['headline']['code'], s['headline']['numeric']), ('all-dead', 'VPN-OWN-055', '005-015-055'))
        self.assertEqual(s['internet']['lan'], 'down')

    def test_wait_sites_and_server_changed(self):
        self.assertEqual(S.build(variant('confirmed139'))['pair']['carrier']['state'], 'alive')
        for name in ('onefail', 'dead', 'pending'):
            x = variant(name)
            x['st']['tunnels'][0]['sites_confirmed'] = True
            self.assertNotEqual(S.build(x)['pair']['carrier']['state'], 'alive')
        self.assertEqual(S.build(variant('sites'))['pair']['carrier']['state'], 'wait_sites')
        self.assertEqual(S.build(variant('changed'))['pair']['carrier']['state'], 'unchecked')

    def test_attempt_in_flight(self):
        s = S.build(variant('pending'))
        self.assertEqual(s['pair']['carrier']['state'], 'checking')

    def test_lanes(self):
        s = S.build(variant('rich'))
        ln = {x['id']: x for x in s['lanes']}
        self.assertEqual(ln['c3']['state'], 'checking')  # one failure of t2 below the threshold
        self.assertEqual(ln['c4']['state'], 'off')
        self.assertEqual(ln['c5']['state'], 'empty')  # no domains, no networks: never «работает»
        self.assertEqual(ln['c6']['state'], 'alive')  # rides the pair's OpenVPN member: ITS verdict (O10)
        self.assertEqual(ln['c6']['via'], {'tunnel': 'v1', 'server': 'h1', 'name': 'nl-ovpn-1', 'proto': 'ovpn', 'follow': True})
        s2 = S.build(variant('ovcarrier'))
        self.assertEqual({x['id']: x for x in s2['lanes']}['c6']['state'], 'dead')
        self.assertEqual(s['lanes'][0]['state'], 'alive')  # alive lanes first

    def test_no_reserve_member_is_empty(self):
        s = S.build(variant('nores'))
        self.assertEqual(s['pair']['reserve']['state'], 'empty')

    def test_servers_wg(self):
        s = S.build(variant('rich'))
        self.assertEqual(by_id(s['servers'], 's2')['state'], 'alive')  # the fresh background check
        self.assertEqual(by_id(s['servers'], 's4')['state'], 'off')
        self.assertEqual(by_id(s['servers'], 's5')['state'], 'unchecked')  # an OLD negative check is no verdict
        f = by_id(s['servers'], 's2')['facts']['icmp']
        self.assertEqual((f['loss'], f['ms']), (60, 30))  # the measured loss (O8), with its time
        self.assertEqual(f['at'], W - 20)
        self.assertTrue(by_id(s['servers'], 's3')['facts']['icmp']['old'])
        self.assertEqual(s['servers'][0]['role'], 'carrier')

    def test_headline_modes(self):
        self.assertEqual(S.build(variant('off'))['headline']['key'], 'gl')
        self.assertEqual(S.build(variant('off'))['headline']['code'], 'VPN-OWN-058')
        self.assertEqual(S.build(variant('restoring'))['headline']['key'], 'gl-hold')
        self.assertEqual(S.build(variant('holdwait'))['headline']['key'], 'hold-wait')
        self.assertEqual(S.build(variant('wandown'))['headline']['key'], 'wan')
        u = S.build(variant('unknownmode'))
        self.assertEqual((u['headline']['key'], u['headline']['code']), ('mode-unknown', 'VPN-OWN-227'))
        b = S.build(variant('bridge'))
        self.assertEqual((b['headline']['key'], b['headline']['code']), ('bridge', 'VPN-OWN-255'))  # a13-153: the bridge carries, only the way back waits
        self.assertTrue(b['pair']['bridge']['budget_spent'])
        self.assertIn('bridge', b['headline']['icons'])


class OvpnHosts(unittest.TestCase):
    """K-3"""

    def test_by_endpoint(self):
        s = S.build(variant('rich'))
        st = {r['id']: r['state'] for r in s['servers'] if r['proto'] == 'ovpn'}
        self.assertEqual(st, {'h1': 'alive', 'h2': 'dead', 'h3': 'dead', 'h4': 'checking', 'h5': 'unchecked', 'h6': 'unchecked', 'h7': 'off'})
        self.assertEqual(by_id(s['servers'], 'h3')['facts']['probe']['result'], 'refused')
        self.assertEqual(by_id(s['servers'], 'h2')['facts']['probe']['endpoint'], '5.5.5.6:1194/udp')
        o = s['ovpn_hosts']
        self.assertEqual((o['total'], o['answer'], o['silent'], o['unchecked']), (6, 1, 2, 3))
        self.assertEqual(o['silent_names'], ['nl-ovpn-2', 'nl-ovpn-3'])
        self.assertFalse(o['none_answered'])
        x = variant('rich')
        x['st']['ovpn']['v1']['verdict'] = 'dead'
        o2 = S.build(x)['ovpn_hosts']
        self.assertTrue(o2['none_answered'])


class Stats(unittest.TestCase):
    """K-4"""

    def test_149_the_pause_is_the_reason(self):
        self.assertEqual(S.build(variant('auth149'))['pair']['reserve']['auth_wait_s'], 590)

    def test_149_one_count_everywhere(self):
        v = variant('stats149')
        v['st']['timeline']['b'][1] = [W // BUCKET - 5, 300, 1, 300, {'nordvpn|wg|0|0': 1}]  # a13-152: the timeline saw that break too
        s = S.build(v)
        o = s['ovpn_hosts']
        self.assertEqual((o['total'], o['answer'], o['silent'], o['unchecked']), (6, 1, 2, 3))  # the same 6 servers as without the lane's copy
        self.assertEqual(o['silent_names'], ['nl-ovpn-2', 'nl-ovpn-3'])
        self.assertEqual([r.get('tunnels') for r in s['servers'] if r['id'] == 's1'], [['t1', 't2']])
        self.assertEqual(s['pair']['carrier']['servers']['n'], 2)
        self.assertEqual(S._pair_member(variant('stats149'), 't2', s['servers'], [])['servers']['n'] if hasattr(S, '_pair_member') else 4, 4)
        self.assertEqual(S._tunnel_fact(variant('stats149')['st'], 't5'), {'ms': 31, 'loss': 25})  # Codex r6 #14: the reserve tier's own window
        g = s['stats24']['gaps']
        self.assertEqual((g['n'], g['longest_s'], g['short'], g['min_s'], g['lanes']), (45, 307, 25, 10, 29))
        t = s['stats24']['transitions']
        self.assertEqual((t['n'], t['avg_s'], t['lanes'], t['kinds']), (33, 42.8, 17, [{'kind': 'server-change', 'n': 7, 'avg_s': 22.9, 'max_s': 118.4}]))
        self.assertEqual((s['stats24']['switch_kinds'][0]['n'], s['stats24']['switch_since']), (914, W - 500000))

    def test_one_sum(self):
        s = S.build(variant('rich'))['stats24']
        self.assertEqual((s['vpn_s'], s['down_s'], s['observed_s']), (710, 10, 720))
        self.assertEqual(s['vpn_pct'], round(710 * 100 / 720, 1))
        self.assertEqual(len(s['hours']), 24)
        for h in s['hours']:
            self.assertEqual(h['from'] % 3600, 0)  # O19: a column is a clock hour
        self.assertEqual(sum(h['observed_s'] for h in s['hours']), s['observed_s'])
        self.assertLessEqual(s['gaps']['longest_s'], 86400)
        self.assertEqual(s['transitions'], {'n': 3, 'avg_s': 4.0, 'max_s': 7.0, 'gap_s': 3.0, 'complete': True, 'lanes': 0, 'kinds': []})

    def test_traffic_bins(self):
        t = S.build(variant('rich'))['stats24']['traffic']
        self.assertEqual(len(t['bins']), 144)
        self.assertEqual(t['bins'][-1]['to'], (W // 60 + 1) * 60)  # the last bar ends with the current minute (O11)
        self.assertEqual(t['bins'][0]['from'], (W // 60 - 1439) * 60)

    def test_no_time_no_numbers(self):
        s = S.build(variant('notime'))['stats24']
        self.assertIsNone(s['vpn_pct'])
        self.assertIsNone(s['window'])
        self.assertIsNone(s['traffic'])


class Serve(unittest.TestCase):
    """K-5"""

    def test_fresh_and_stale(self):
        st = S.build(variant('rich'))
        a = S.serve(st, 1004.0, 'b1', True, 'on')
        self.assertTrue(a['meta']['fresh'])
        self.assertEqual(a['meta']['age_s'], 4)
        self.assertEqual(a['headline']['key'], 'ok')
        for args, why in (((1031.0, 'b1', True, 'on'), 'age'), ((1001.0, 'b2', True, 'on'), 'boot'), ((1001.0, 'b1', False, 'on'), 'daemon')):
            b = S.serve(st, *args)
            self.assertFalse(b['meta']['fresh'], why)
            self.assertEqual(b['meta']['stale_reason'], why)
            self.assertEqual((b['headline']['level'], b['headline']['key']), ('nodata', 'stale'))
            self.assertEqual((b['internet']['lan'], b['internet']['wan'], b['protection']['state']), ('unknown', 'unknown', 'unknown'))
            self.assertEqual(b['headline']['was'], 'ok')
        self.assertEqual(S.serve(None, 1.0, 'b1', False, 'on')['meta']['stale_reason'], 'no-state')

    def test_rpc_built_state_in_mode_off(self):
        x = variant('off')
        x['meta']['source'] = 'rpc'
        a = S.serve(S.build(x), 1001.0, 'b1', False, 'off')
        self.assertTrue(a['meta']['fresh'])
        self.assertEqual(a['headline']['key'], 'gl')


class Journal(unittest.TestCase):
    """K-6 / K-7"""

    def lines(self):
        out = []
        for i in range(30):
            w = 1800000000 + i // 4  # four lines per wall second
            out.append('%d %d.%02d VPN-OWN-%03d i=%d' % (w, 500 + i // 4, i % 4 * 10, 100 + i % 7, i))
        out.append(out[-1])  # one line written twice in the same centisecond: k tells them apart
        return out

    def page_all(self, lines, key, limit, lua=False):
        seen, before, guard = [], None, 0
        while guard < 200:
            guard += 1
            if lua:
                r = run_lua({'op': 'select', 'lines': lines, 'since': None, 'upto': None, 'limit': limit, 'before': before, 'key': key})
                r['rows'] = r['rows'] if isinstance(r['rows'], list) else []
            else:
                r = J.select(lines, None, None, limit, before, key)
            seen += r['rows']
            if r['cursor'] is None:
                break
            before = r['cursor']
        return seen

    def test_same_second_reachable_no_twice(self):
        lines = self.lines()
        for key in ('wup', 'up'):
            for limit in (1, 2, 3, 5):
                rows = self.page_all(lines, key, limit)
                self.assertEqual(sum(r[3] for r in rows), len(lines), (key, limit))
                ids = [r[4] for r in rows]
                self.assertEqual(len(ids), len(set(ids)), (key, limit))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_twin_cursor(self):
        lines = self.lines()
        for key in ('wup', 'up'):
            for limit in (1, 3):
                self.assertEqual(self.page_all(lines, key, limit), self.page_all(lines, key, limit, lua=True), (key, limit))

    def test_gone_cursor_falls_back_to_its_second(self):
        lines = self.lines()
        r = J.select(lines, None, None, 2, '1800000005|999.99#0', 'wup')
        self.assertTrue(all(x[0] < 1800000005 for x in r['rows']))

    def test_short_drop_marked(self):
        s = S.build(variant('rich'))
        t = {x['code']: x for x in s['journal']['tail']}
        self.assertTrue(t['VPN-OWN-669']['short'])
        self.assertEqual(t['VPN-OWN-669']['level'], 'temp')
        self.assertEqual(s['journal']['rev'], '100.10#0')


if __name__ == '__main__':
    unittest.main()
