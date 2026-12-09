# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_f3.json: the shared cases of the stage Ф3 pure parts (ov_lanes lists / sets /
DNS packets / lane settings, ov_ctl.decide_lanes + asynchronous actions + budgets per tunnel, ov_model other-country
servers and the lane resolver port, ov_plan lane sets / output chains / the conntrack guard for a shared address,
ov_kernel sports, ov_dns lane domains, ov_import 'other'). The Python modules are the reference; tests/ov_driver_f3.lua
replays every input on the Lua twin and test_ov_f3.py compares. Fictitious keys and addresses only.
Run: python router/ownvpn/tests/gen_ov_cases_f3.py   (rewrites ov_cases_f3.json; review the diff)."""
import copy
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_ctl  # noqa: E402
import ov_dns  # noqa: E402
import ov_import  # noqa: E402
import ov_kernel  # noqa: E402
import ov_lanes  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402

K = G.fake_key
F, T = False, True


def srv(i, host, country, ident='i1', port=51820):
    return {'id': 's%d' % i, 'source': 'wireguard:peer_%d' % (4000 + i), 'name': None, 'host': host, 'port': port,
            'pub': K('srvpub%d' % i), 'psk': False, 'identity': ident, 'keepalive': 25, 'country': country, 'city': None,
            'group': '1', 'usable': True, 'provider': 'wg'}


# pair t1 (i1) + t2 (i2); lane t3 (i1, same address as t1 - one provider account) with servers in nl, others fr/be
LANE_MODEL = {
    'schema': 1, 'country_mode': 'strict', 'openvpn': [], 'notes': [],
    'identities': [{'id': 'i1', 'source': 'wireguard:peer_4001', 'address': ['10.5.0.2/32'], 'mtu': 1420, 'dns': [],
                    'provider': 'wg'},
                   {'id': 'i2', 'source': 'wireguard:peer_4003', 'address': ['10.7.0.2/32'], 'mtu': 1420, 'dns': [],
                    'provider': 'wg'}],
    'servers': [srv(1, '198.51.100.11', 'de'), srv(2, '198.51.100.12', 'de'), srv(3, '198.51.100.13', 'de', 'i2'),
                srv(4, '203.0.113.41', 'nl'), srv(5, '203.0.113.42', 'nl'), srv(6, '203.0.113.42', 'nl', port=51821),
                srv(7, '203.0.113.71', 'fr'), srv(8, '203.0.113.81', 'be')],
    'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'gl_iface': 'wgclient1', 'identity': 'i1', 'servers': ['s1', 's2'],
                 'active': 's1', 'countries': ['de'], 'cost': 0},
                {'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'gl_iface': 'wgclient2', 'identity': 'i2', 'servers': ['s3'],
                 'active': 's3', 'countries': ['de'], 'cost': 0},
                {'id': 't3', 'dev': 'ovw3', 'kind': 'wg', 'gl_iface': 'wgclient3', 'identity': 'i1',
                 'servers': ['s4', 's5', 's6'], 'other': ['s7', 's8'], 'active': 's4', 'countries': ['nl'], 'cost': 0}],
    'channels': [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None,
                  'members': ['t1', 't2'], 'active': 't1', 'primary': 't1'},
                 {'id': 'c2', 'role': 'lane', 'table': 5202, 'prio': 5212, 'mark': '0x00020000',
                  'targets': {'set': 'video', 'list': '/etc/homensai-lab/video.list'}, 'members': ['t3'], 'active': 't3'}]}
# a lane that rides a pair tunnel (GL rule via the same client): the pair controller owns it, the lane controller skips
SHARED_MODEL = copy.deepcopy(LANE_MODEL)
SHARED_MODEL['channels'][1]['members'] = ['t1']
SHARED_MODEL['channels'][1]['active'] = 't1'


def P(ok, rtt=None):
    return {'ok': ok, 'rtt': rtt, 'hs_age': None}


def LC(**kw):
    d = {'probe_targets': ['198.51.100.1'], 'dns_servers': ['198.51.100.53'], 'return_after': 30}
    return {'video': ov_lanes.lane_cfg({'video': kw}, 'video', d)}


OKP = {'t1': T, 't2': T}


def lane_ticks(t3, times, wan=T, ok=T):
    return [[dict(OKP, t3=t3), t, wan, ok] for t in times]


# owner 23.11: the module defaults now follow the product (a failed server is excluded 30 min, no return to the primary on its own,
# the walk order per the product setting). The mechanics cases of this file keep their original meaning with the former values.
LEGACY = {'block_steps': [60, 120, 300], 'return_primary': 'always', 'return_after': 60}


def seq(name, cfg, lcfg, ticks, model='lane'):
    # stage A: these sequences check the Ф3 lane logic at a fast tick - the account guards (storm guard, key/account
    # check) and the block jitter have their own cases (ov_cases_a.json)
    cfg = dict(LEGACY, **dict({'attempts_per_min': 999, 'check_after': 999, 'jitter': 0}, **cfg))
    return {'name': name, 'cfg': cfg, 'lcfg': lcfg, 'ticks': ticks, 'model': model}


CTL_SEQS = [
    seq('lane-restart-same-country-then-other-country-then-home', {'pending_wait': 4, 'block_steps': [100, 200, 300],
                                                                    'budget_lane': 50},
        LC(return_after=10, other_country=True),
        lane_ticks(F, range(1, 44)) + lane_ticks(T, range(44, 70)) + lane_ticks(T, range(150, 175))),
    seq('lane-stable-never-other-country', {'pending_wait': 4, 'block_steps': [100], 'budget_lane': 50},
        LC(character='stable'), lane_ticks(F, range(1, 50))),
    seq('lane-other-country-off-by-user', {'pending_wait': 4, 'block_steps': [100], 'budget_lane': 50},
        LC(other_country=False), lane_ticks(F, range(1, 40))),
    seq('lane-default-other-country-like-product', {'pending_wait': 4, 'block_steps': [100], 'budget_lane': 50},
        LC(), lane_ticks(F, range(1, 40))),
    seq('lane-fast-one-failure', {'pending_wait': 4, 'restart': 'off'}, LC(character='fast'),
        lane_ticks(T, [1]) + lane_ticks(F, [2, 3])),
    seq('lane-budget-per-tunnel', {'pending_wait': 2, 'budget_lane': 2, 'budget_optional': 6, 'block_steps': [5]},
        LC(), lane_ticks(F, range(1, 20)) + [[{'t1': T, 't2': F, 't3': F}, t, T, F] for t in range(20, 26)]),
    seq('pending-wan-down-no-judgement', {'pending_wait': 4, 'restart': 'off'}, LC(),
        lane_ticks(F, [1, 2]) + [[{'t1': F, 't2': F, 't3': F}, t, F, F] for t in (3, 4, 5, 6, 7, 8)]
        + lane_ticks(F, [9, 10])),
    seq('pair-reserve-maintenance-async', {'pending_wait': 10}, LC(),
        [[{'t1': T, 't2': F, 't3': T}, t, T, F] for t in range(1, 9)]
        + [[{'t1': T, 't2': T, 't3': T}, t, T, T] for t in range(9, 12)]),
    seq('lane-on-a-pair-tunnel-is-the-pairs', {'pending_wait': 4}, LC(), lane_ticks(F, range(1, 6)), model='shared'),
]


def ctl_run(s):
    """Like ov_main.cmd_tick: decide (all probes) -> pair action; when the pair does nothing and the WAN is up, the lanes.
    An optional pair action and every async lane action start a pending judgement; the model follows applied actions."""
    model = SHARED_MODEL if s['model'] == 'shared' else LANE_MODEL
    st, out = {}, []
    for probes, now, wan, ok in s['ticks']:
        act, st = ov_ctl.decide(model, st, probes, now, s['cfg'], wan)
        la = None
        if act['do'] in ('server', 'restart', 'switch'):
            if act.get('optional') and act['do'] != 'switch':
                st = ov_ctl.start_pending(st, act, now, s['cfg'])
                applied = True
            else:
                st = ov_ctl.after(st, act, ok, now, s['cfg'])
                applied = ok
            if applied and act['do'] == 'server':
                model = ov_model.apply_server(model, act['tunnel'], act['server'])
            elif applied and act['do'] == 'switch':
                model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
        elif act['do'] == 'none' and wan is not False:
            la, st = ov_ctl.decide_lanes(model, st, probes, now, s['cfg'], s['lcfg'], wan)
            if la['do'] in ('server', 'restart'):
                if la.get('async'):
                    st = ov_ctl.start_pending(st, la, now, s['cfg'])
                    applied = True
                else:
                    st = ov_ctl.after(st, la, ok, now, s['cfg'])
                    applied = ok
                if applied and la['do'] == 'server':
                    model = ov_model.apply_server(model, la['tunnel'], la['server'])
        st = ov_ctl.prune(st, now, s['cfg'])
        active = {t['id']: t['active'] for t in model['tunnels']}
        out.append({'act': act, 'lane': la, 'st': st, 'active': active})
    return out


# lists / sets -----------------------------------------------------------------------------------------------------------
LISTS = [
    'example.com\n203.0.113.10\n# comment\n198.51.100.0/24 ; other comment\n',
    '192.168.9.0/24\n10.0.0.0/8 192.168.8.50, 100.64.1.1 127.0.0.1\n172.20.0.1\n169.254.1.1\n224.0.0.1\n',
    '203.0.113.0/25\n203.0.113.64/26\n203.0.113.128/25\n8.8.8.8\n8.8.8.9\n1.0.0.0/7\n0.0.0.0/0\n5.5.5.5/33\n',
    '*.Video.Example.\nsub.video.example\nlocalhost\n-bad-.com\nexa_mple.com\n1.2.3\n1.2.3.4/x\nok-1.example.org\n',
    '', None, 'a.b.c.d.e.f\n' + 'x' * 70 + '.com\n',
]
LIST_CASES = [{'input': t, 'out': ov_lanes.parse_list(t)} for t in LISTS]
RANGES = [[0, 255], [16909056, 16909311], [3405803776, 3405804031], [3405803776, 3405803777], [3405803776, 3405803778],
          [134744072, 134744073], [134744072, 134744072]]
RANGE_CASES = [{'input': r, 'out': ov_lanes.range_text(*r)} for r in RANGES]
FILL = {'nets': ov_lanes.nets_fill_text('video', ov_lanes.parse_list(LISTS[2])['nets']),
        'empty': ov_lanes.nets_fill_text('video', []),
        'addr': ov_lanes.addr_fill_text('video', [['203.0.113.20', 330], ['192.168.1.1', 30], ['bad', 1],
                                                  ['203.0.113.20', 5], ['198.51.100.9', 99999]]),
        'addr_none': ov_lanes.addr_fill_text('video', [['10.1.1.1', 3]]),
        'timeouts': [ov_lanes.element_timeout(*x) for x in ([30, 300, 300], [3600, 300, 300], [0, 0, 0], [None, 5, 5],
                                                             [100000, 300, 300], [True, 60, 1], [60, -1, 'x'])],
        'sports': [ov_lanes.lane_sport(m) for m in ('0x00020000', '0x00080000', 'bad', None)]}
LANE_CFGS = [[{'video': {'character': 'stable', 'other_country': True, 'probe_targets': ['203.0.113.1'],
                         'return_after': 0}}, 'video'],
             [{'video': {'character': 'fast', 'other_country': False, 'dns_servers': ['1.1.1.1', 'bad']}}, 'video'],
             [{'video': {'character': 'weird', 'return_after': -3, 'probe_targets': []}}, 'video'],
             [{'video': {}}, 'video'], [{'video': {'character': 'fast'}}, 'video'],
             [{'video': 'x'}, 'video'], [None, 'video'], [{'other': {}}, 'video']]
LANE_CFG_CASES = [{'input': x, 'out': ov_lanes.lane_cfg(x[0], x[1], {'probe_targets': ['9.9.9.9'], 'dns_servers':
                                                                        ['9.9.9.9'], 'return_after': 600})}
                  for x in LANE_CFGS]
MATCH_LANES = [{'set': 'video', 'domains': ['example.com', 'video.example.com']}, {'set': 'bank', 'domains': ['bank.test']}]
MATCHES = [[q, ov_lanes.match_lane(q, MATCH_LANES)] for q in ('example.com', 'www.example.com', 'a.video.example.com',
                                                               'VIDEO.EXAMPLE.COM.', 'xexample.com', 'bank.test',
                                                               'other.test', None)]


# DNS packets (built here; the twins only parse / rewrite) ---------------------------------------------------------------
def qname(name):
    return b''.join(bytes([len(l)]) + l.encode() for l in name.split('.')) + b'\x00'


def query(qid, name, qtype=1, rd=True, flags=None):
    f = flags if flags is not None else (0x0100 if rd else 0)
    return struct.pack('>HHHHHH', qid, f, 1, 0, 0, 0) + qname(name) + struct.pack('>HH', qtype, 1)


def answer(qid, name, recs, rcode=0):
    """recs: [(type, ttl, rdata bytes, name or None = pointer to the question)]."""
    body = qname(name) + struct.pack('>HH', 1, 1)
    out = b''
    for typ, ttl, rdata, nm in recs:
        out += (b'\xc0\x0c' if nm is None else qname(nm)) + struct.pack('>HHIH', typ, 1, ttl, len(rdata)) + rdata
    return struct.pack('>HHHHHH', qid, 0x8180 | rcode, 1, len(recs), 0, 0) + body + out


def ip4(s):
    return bytes(int(x) for x in s.split('.'))


CNAME = qname('cdn.example.net')
PACKETS = {
    'q_a': query(0x1234, 'www.example.com'),
    'q_aaaa': query(7, 'video.example.com', 28),
    'q_response': query(9, 'x.example.com', flags=0x8100),
    'q_opcode': query(9, 'x.example.com', flags=0x0900),
    'q_short': b'\x00\x01\x01\x00',
    'a_two': answer(0x1234, 'www.example.com', [(1, 300, ip4('203.0.113.20'), None), (1, 30, ip4('203.0.113.21'), None)]),
    'a_cname': answer(5, 'video.example.com', [(5, 60, CNAME, None), (1, 20, ip4('198.51.100.9'), 'cdn.example.net'),
                                               (28, 20, b'\x20\x01' + b'\x00' * 14, 'cdn.example.net')]),
    'a_nx': answer(6, 'nope.example.com', [], rcode=3),
    'a_trunc': answer(5, 'video.example.com', [(1, 20, ip4('198.51.100.9'), None)])[:-2],
    'a_bigttl': answer(8, 'a.example.com', [(1, 0xfffffff0, ip4('203.0.113.5'), None)]),
    'a_loop': struct.pack('>HHHHHH', 3, 0x8180, 1, 1, 0, 0) + b'\xc0\x0c' + struct.pack('>HH', 1, 1),
}
DNS_CASES = {k: v.hex() for k, v in PACKETS.items()}
DNS_OUT = {
    'parse': {k: ov_lanes.parse_query(v) for k, v in PACKETS.items() if k.startswith('q_')},
    'answers': {k: ov_lanes.answers(v) for k, v in PACKETS.items() if k.startswith('a_')},
    'with_id': ov_lanes.with_id(PACKETS['a_two'], 0x00ff).hex(),
    'servfail': ov_lanes.error_reply(PACKETS['q_a'], 2).hex(),
    'refused': ov_lanes.error_reply(PACKETS['q_aaaa'], 5).hex(),
    'error_bad': ov_lanes.error_reply(PACKETS['q_short'], 2),
}
RESOLVER = ov_lanes.resolver_conf([{'set': 'video', 'domains': ['example.com'], 'servers': ['198.51.100.53'], 'sport': 5362},
                                   {'set': 'empty', 'domains': [], 'servers': ['1.1.1.1'], 'sport': 5363},
                                   {'set': 'bad name', 'domains': ['x.test'], 'servers': [], 'sport': 5364}], 5357, 300, 300)

# model / plans / kernel / dns -------------------------------------------------------------------------------------------
SELECTS = [
    ['t3', {'now': 1}], ['t3', {'now': 1, 'blocked': {'s5': 9, 's6': 9}}],
    ['t3', {'now': 1, 'blocked': {'s5': 9, 's6': 9}, 'other_country': True}],
    ['t3', {'now': 1, 'blocked': {'s5': 9, 's6': 9, 's7': 9}, 'other_country': True}],
    ['t3', {'now': 1, 'blocked': {'s5': 9, 's6': 9, 's7': 9, 's8': 9}, 'other_country': True}],
    ['t3', {'now': 1, 'target': 's7'}], ['t3', {'now': 1, 'target': 's7', 'other_country': True}],
    ['t3', {'now': 1, 'avoid_hosts': ['203.0.113.42'], 'other_country': True}], ['t1', {'now': 1, 'other_country': True}],
]
SELECT_CASES = [{'input': x, 'out': ov_model.select_server(LANE_MODEL, x[0], x[1])} for x in SELECTS]
APPLIED_OTHER = ov_model.apply_server(LANE_MODEL, 't3', 's7')
APPLIED_BAD = ov_model.apply_server(LANE_MODEL, 't1', 's7')
D_LANE = ov_model.desired(LANE_MODEL, None, {'dns': 5358, 'lane_dns': ['video']})
D_LANE_NODNS = ov_model.desired(LANE_MODEL, None, {'dns': 5358})
M_SW = ov_model.switch_member(LANE_MODEL, 'c1', 't2')[0]
D_SW = ov_model.desired(M_SW, None, {'dns': 5358, 'lane_dns': ['video']})
PLANS = [{'name': 'lane-boot', 'desired': D_LANE, 'observed': None, 'fail_closed': True},
         {'name': 'lane-dns-on', 'desired': D_LANE, 'observed': ov_plan.after(D_LANE_NODNS)},
         {'name': 'pair-switch-lane-shares-the-address', 'desired': D_SW, 'observed': ov_plan.after(D_LANE)},
         {'name': 'lane-server-other-country', 'desired': ov_model.desired(APPLIED_OTHER, None, {'lane_dns': ['video']}),
          'observed': ov_plan.after(ov_model.desired(LANE_MODEL, None, {'lane_dns': ['video']}))}]
for p in PLANS:
    p['out'] = ov_plan.build(p['desired'], p['observed'], p.get('fail_closed', False))
T_LANE = ov_plan.nft_text(['ovw1', 'ovw2', 'ovw3'], D_LANE['lanes'], [], 5358)
T_LANE_NODNS = ov_plan.nft_text(['ovw1', 'ovw2', 'ovw3'], D_LANE_NODNS['lanes'], [], 5358)


def nft_json(sports):
    items = [{'metainfo': {'version': '0.9.8', 'json_schema_version': 1}},
             {'table': {'family': 'inet', 'name': 'homensai_ov', 'handle': 2}}]
    for n in ('lane_video', 'lane_video_n'):
        items.append({'set': {'family': 'inet', 'name': n, 'table': 'homensai_ov', 'type': 'ipv4_addr'}})
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'prerouting', 'handle': 4, 'expr': [
            {'match': {'op': '==', 'left': {'payload': {'protocol': 'ip', 'field': 'daddr'}}, 'right': '@' + n}},
            {'mangle': {'key': {'meta': {'key': 'mark'}}, 'value': 131072}}]}})
    items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 6, 'expr': [
        {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
        {'match': {'op': '==', 'left': {'meta': {'key': 'oifname'}}, 'right': {'set': ['ovw1', 'ovw2', 'ovw3']}}},
        {'accept': None}]}})
    items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 7,
                           'comment': 'hv_ov_leak', 'expr': [
                               {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
                               {'counter': {'packets': 0, 'bytes': 0}}, {'drop': None}]}})
    for proto in ('udp', 'tcp'):
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'dstnat', 'handle': 9, 'expr': [
            {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
            {'match': {'op': '==', 'left': {'payload': {'protocol': proto, 'field': 'dport'}}, 'right': 53}},
            {'counter': {'packets': 0, 'bytes': 0}}, {'redirect': {'port': 5358}}]}})
    for sp in sports:
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'output', 'handle': 11, 'expr': [
            {'match': {'op': '==', 'left': {'payload': {'protocol': 'udp', 'field': 'sport'}}, 'right': sp}},
            {'mangle': {'key': {'meta': {'key': 'mark'}}, 'value': 131072}}]}})
    return json.dumps({'nftables': items})


RAW = {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]'}
KERNEL = [{'raw': dict(RAW, nft=nft_json([5362])), 'hint': {'nft_texts': [T_LANE_NODNS, T_LANE]}},
          {'raw': dict(RAW, nft=nft_json([])), 'hint': {'nft_texts': [T_LANE, T_LANE_NODNS]}},
          {'raw': dict(RAW, nft=nft_json([5399])), 'hint': {'nft_texts': [T_LANE, T_LANE_NODNS]}}]
for k in KERNEL:
    k['out'] = ov_kernel.observe(k['raw'], LANE_MODEL, {}, k['hint'])
META_TEXT = [{'input': t, 'out': ov_kernel.nft_meta_text(t)} for t in (T_LANE, T_LANE_NODNS)]
DNS = {'text': ov_dns.servers_text(LANE_MODEL, ['198.51.100.53'], ['video.example.com', 'example.com', 7], 5357),
       'text_no_port': ov_dns.servers_text(LANE_MODEL, ['198.51.100.53'], ['example.com'], None),
       'text_none': ov_dns.servers_text(LANE_MODEL, ['198.51.100.53'], [], 5357)}

# import: the servers of the GL group outside the tunnel's country are kept as 'other' (a lane may use them)
IMPORT_TEXT = {
    'network': "network.lan=interface\nnetwork.lan.proto='static'\nnetwork.wgclient1=interface\n"
               "network.wgclient1.proto='wgclient'\nnetwork.wgclient1.config='peer_5001'\n"
               "network.wgclient3=interface\nnetwork.wgclient3.proto='wgclient'\nnetwork.wgclient3.config='peer_5101'\n",
    'wireguard': ''.join(
        "wireguard.peer_%d=peers\nwireguard.peer_%d.group_id='%s'\nwireguard.peer_%d.name='%s'\n"
        "wireguard.peer_%d.end_point='%s:51820'\nwireguard.peer_%d.public_key='%s'\nwireguard.peer_%d.private_key='%s'\n"
        "wireguard.peer_%d.address_v4='10.5.0.2/32'\n" % (n, n, g, n, nm, n, h, n, K('pub%d' % n), n, K('priv1'), n)
        for n, g, nm, h in ((5001, '1', 'de101.nordvpn.com', '198.51.100.11'), (5002, '1', 'de102.nordvpn.com',
                                                                                 '198.51.100.12'),
                            (5101, '2', 'nl301.nordvpn.com', '203.0.113.41'), (5102, '2', 'nl302.nordvpn.com',
                                                                                '203.0.113.42'),
                            (5103, '2', 'fr401.nordvpn.com', '203.0.113.71'), (5104, '2', 'be501.nordvpn.com',
                                                                                '203.0.113.81'))),
    'ovpnclient': '',
    'route_policy': "route_policy.r1=rule\nroute_policy.r1.enabled='1'\nroute_policy.r1.via='wgclient1'\n"
                    "route_policy.r3=rule\nroute_policy.r3.enabled='1'\nroute_policy.r3.via='wgclient3'\n"
                    "route_policy.r3.to_type='ipset'\nroute_policy.r3.to='video'\n"
                    "route_policy.r3.to_list_external='/etc/homensai-lab/video.list'\n"}
IMPORTED = ov_import.import_gl(IMPORT_TEXT, {})[0]


def build():
    return {
        '_about': 'Shared cases of the own VPN module stage F3 (lanes). Generated by gen_ov_cases_f3.py - do not edit.',
        'lane_model': LANE_MODEL, 'shared_model': SHARED_MODEL,
        'ctl': [dict(s, out=ctl_run(s)) for s in CTL_SEQS],
        'lists': LIST_CASES, 'ranges': RANGE_CASES, 'fill': FILL, 'lane_cfgs': LANE_CFG_CASES,
        'match_lanes': MATCH_LANES, 'matches': MATCHES, 'packets': DNS_CASES, 'dns_out': DNS_OUT, 'resolver': RESOLVER,
        'selects': SELECT_CASES, 'applied_other': APPLIED_OTHER, 'applied_bad': APPLIED_BAD, 'desired_lane': D_LANE,
        'plans': PLANS, 'kernel': KERNEL, 'meta_text': META_TEXT, 'dns': DNS,
        'import_text': IMPORT_TEXT, 'imported': IMPORTED,
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_f3.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_f3.json: %d ctl, %d lists, %d plans, %d selects' % (len(data['ctl']), len(data['lists']),
                                                                       len(data['plans']), len(data['selects'])))
