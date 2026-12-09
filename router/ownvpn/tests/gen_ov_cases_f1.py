# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_f1.json: the shared cases of the stage Ф1 pure modules (ov_kernel, ov_gate,
ov_ctl). The Python modules are the reference; tests/ov_driver_f1.lua replays every input on the Lua twin and
test_ov_f1.py compares. The kernel texts copy the exact formats the real kernel printed in the Ф1 lab (iproute2 5.9,
wireguard-tools 1.0.2021, nftables 0.9.8 JSON); every key is fictitious (fake_key: FAKE/test).
Run: python router/ownvpn/tests/gen_ov_cases_f1.py   (rewrites ov_cases_f1.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_ctl  # noqa: E402
import ov_gate  # noqa: E402
import ov_kernel  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402

K = G.fake_key
PUB_I1, PUB_I2 = K('pubI1'), K('pubI2')
SA1, SA3, SB1 = K('pubSA1'), K('pubSA3'), K('pubSB1')


def dump(lines):
    return '\n'.join('\t'.join(str(x) for x in l) for l in lines) + '\n'


WG_FULL = dump([
    ['ovw1', K('privHIDDEN'), PUB_I1, 52703, 'off'],
    ['ovw1', SA1, '(none)', '10.1.0.2:51820', '0.0.0.0/0', 1795273396, 148, 9232, 25],
    ['ovw1', SA3, '(none)', '10.3.0.2:51820', '(none)', 0, 0, 148, 25],
    ['ovw2', K('privHIDDEN2'), PUB_I1, 41000, 'off'],
    ['ovw2', SB1, K('pskX'), '10.2.0.2:51820', '0.0.0.0/0,10.9.0.0/16', 1795273390, 92, 180, 'off'],
    ['wgclient1', K('privGL'), K('pubGL'), 51820, 'off'],
])
WG_BAD = 'ovw1\tonly\tthree\n'


def addr(items):
    out = []
    for i, (name, flags, mtu, addrs) in enumerate(items):
        out.append({'ifindex': i + 4, 'ifname': name, 'flags': flags, 'mtu': mtu, 'qdisc': 'noqueue',
                    'operstate': 'UNKNOWN', 'addr_info': [{'family': 'inet', 'local': a.split('/')[0],
                                                           'prefixlen': int(a.split('/')[1]), 'scope': 'global'}
                                                          for a in addrs] + [{'family': 'inet6', 'local': 'fe80::1',
                                                                              'prefixlen': 64}]})
    return json.dumps(out, separators=(',', ':'))


ADDR_FULL = addr([('lo', ['LOOPBACK', 'UP'], 65536, ['127.0.0.1/8']), ('br-lan', ['UP'], 1500, ['192.168.8.1/24']),
                  ('ovw1', ['POINTOPOINT', 'NOARP', 'UP', 'LOWER_UP'], 1420, ['10.66.0.2/32']),
                  ('ovw2', ['POINTOPOINT', 'NOARP', 'UP', 'LOWER_UP'], 1420, ['10.66.0.2/32', '10.67.0.2/32']),
                  ('wgclient1', ['UP'], 1420, ['10.5.0.2/32'])])
ADDR_DOWN = addr([('ovw1', ['POINTOPOINT', 'NOARP'], 1420, [])])
ROUTES = json.dumps([
    {'dst': 'default', 'dev': 'ovw1', 'table': '5201', 'scope': 'link', 'flags': []},
    {'type': 'blackhole', 'dst': 'default', 'table': '5201', 'metric': 65535, 'flags': []},
    {'type': 'blackhole', 'dst': 'default', 'table': '5212', 'metric': 65535, 'flags': []},
    {'type': 'blackhole', 'dst': 'default', 'table': '5213', 'metric': 1, 'flags': []},
    {'dst': '10.0.0.0/8', 'dev': 'ovw2', 'table': '5212', 'flags': []},
    {'dst': 'default', 'gateway': '10.0.0.1', 'dev': 'wan0', 'flags': []},
    {'dst': 'default', 'dev': 'wgclient1', 'table': '1001', 'flags': []},
    {'type': 'local', 'dst': '10.66.0.2', 'dev': 'ovw1', 'table': 'local', 'flags': []},
], separators=(',', ':'))
RULES = json.dumps([
    {'priority': 0, 'src': 'all', 'table': 'local'},
    {'priority': 5212, 'src': 'all', 'fwmark': '0x20000', 'fwmask': '0xff0000', 'table': '5212'},
    {'priority': 5213, 'src': 'all', 'fwmark': '0x30000', 'table': '5213'},
    {'priority': 5290, 'src': 'all', 'iif': 'br-lan', 'table': '5201'},
    {'priority': 6000, 'src': 'all', 'fwmark': '0x1000', 'table': '1001'},
    {'priority': 32766, 'src': 'all', 'table': 'main'},
], separators=(',', ':'))


def nft_json(owned, lanes, leak=True, packets=7):
    items = [{'metainfo': {'version': '0.9.8', 'json_schema_version': 1}},
             {'table': {'family': 'inet', 'name': 'homensai_ov', 'handle': 2}}]
    for l in lanes:
        items.append({'set': {'family': 'inet', 'name': 'lane_' + l, 'table': 'homensai_ov', 'type': 'ipv4_addr',
                              'flags': ['timeout']}})
        items.append({'set': {'family': 'inet', 'name': 'lane_' + l + '_n', 'table': 'homensai_ov',  # Ф3 list networks
                              'type': 'ipv4_addr', 'flags': ['interval']}})
        for n in ('lane_' + l, 'lane_' + l + '_n'):  # Ф3: the mark rules the kernel reader checks too
            items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'prerouting', 'handle': 4, 'expr': [
                {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
                {'match': {'op': '==', 'left': {'payload': {'protocol': 'ip', 'field': 'daddr'}}, 'right': '@' + n}},
                {'mangle': {'key': {'meta': {'key': 'mark'}}, 'value': 131072}}]}})
    items.append({'chain': {'family': 'inet', 'table': 'homensai_ov', 'name': 'forward', 'type': 'filter',
                            'hook': 'forward', 'prio': -5, 'policy': 'accept'}})
    right = {'set': owned} if len(owned) != 1 else owned[0]
    items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 6, 'expr': [
        {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
        {'match': {'op': '==', 'left': {'meta': {'key': 'oifname'}}, 'right': right}}, {'accept': None}]}})
    if leak:
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 7,
                               'comment': 'hv_ov_leak', 'expr': [
                                   {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
                                   {'counter': {'packets': packets, 'bytes': 588}}, {'drop': None}]}})
    items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'postrouting', 'handle': 10, 'expr': [
        {'match': {'op': '==', 'left': {'meta': {'key': 'oifname'}}, 'right': right}}, {'masquerade': None}]}})
    return json.dumps({'nftables': items})


TEXT_2 = ov_plan.nft_text(['ovw1', 'ovw2'], [{'set': 'dst_a', 'mark': '0x00020000'}])
TEXT_2B = ov_plan.nft_text(['ovw2', 'ovw1'], [{'set': 'dst_a', 'mark': '0x00020000'}])
TEXT_1 = ov_plan.nft_text(['ovw1'], [])
MODEL = G.model_of(1)
IDPUB = {'i1': PUB_I1, 'i2': PUB_I2}
HINT_PEERS = [{'dev': 'ovw1', 'pub': SA1, 'host': 'de101.example.net', 'port': 51820}]

KERNEL = [
    {'raw': {'wg': WG_FULL, 'addr': ADDR_FULL, 'routes': ROUTES, 'rules': RULES,
             'nft': nft_json(['ovw2', 'ovw1'], ['dst_a'])}, 'idpub': IDPUB,
     'hint': {'nft_texts': [TEXT_1, TEXT_2B], 'peers': HINT_PEERS}},
    {'raw': {'wg': WG_FULL, 'addr': ADDR_FULL, 'routes': ROUTES, 'rules': RULES,
             'nft': nft_json(['ovw1'], ['dst_a'])}, 'idpub': IDPUB, 'hint': {'nft_texts': [TEXT_2], 'peers': []}},
    {'raw': {'wg': WG_FULL, 'addr': ADDR_FULL, 'routes': ROUTES, 'rules': RULES,
             'nft': nft_json(['ovw1', 'ovw2'], ['dst_a'], leak=False)}, 'idpub': {}, 'hint': {'nft_texts': [TEXT_2]}},
    {'raw': {'wg': '', 'addr': ADDR_DOWN, 'routes': '[]', 'rules': '[]', 'nft': None}, 'idpub': IDPUB, 'hint': None},
    {'raw': {'wg': WG_BAD, 'addr': ADDR_FULL, 'routes': ROUTES, 'rules': RULES, 'nft': None}, 'idpub': IDPUB},
    {'raw': {'wg': WG_FULL, 'addr': '[{"ifname":', 'routes': ROUTES, 'rules': RULES, 'nft': None}},
    {'raw': {'wg': WG_FULL, 'addr': ADDR_FULL, 'routes': ROUTES, 'rules': RULES, 'nft': 'Error: x'}},
    {'raw': {'wg': WG_FULL, 'addr': ADDR_FULL, 'routes': None, 'rules': RULES, 'nft': None}},
    {'raw': None},
]
HANDSHAKES = [[WG_FULL, 'ovw1', SA1], [WG_FULL, 'ovw1', SA3], [WG_FULL, 'ovw9', SA1],
              [SA1 + '\t1795273396\n' + SA3 + '\t0\n', 'ovw1', SA3], [None, 'ovw1', SA1]]

OK_FACTS = {'setting': 'on', 'mark': True, 'board': 'GL-MT3000', 'firmware': '4.11.0', 'init_sha256': 'ab' * 32,
            'tools': {'wg': True, 'nft': True, 'proto': True}, 'offload': False, 'auto_on': False,
            'journal_open': False, 'gl_switching': False}
ALLOW = {'boards': {'GL-MT3000': {'firmware': ['4.11.0'], 'vpn_client_sha256': ['ab' * 32]}}}


def facts(**kw):
    f = json.loads(json.dumps(OK_FACTS))
    f.update(kw)
    return f


GATES = [
    [OK_FACTS, ALLOW, False], [OK_FACTS, None, False], [OK_FACTS, {'boards': 'x'}, False],
    [facts(setting='off'), ALLOW, False], [facts(setting=None, mark=False), ALLOW, False],
    [facts(firmware='4.12.0'), ALLOW, False], [facts(init_sha256='cd' * 32), ALLOW, False],
    [facts(tools={'wg': True, 'nft': False, 'proto': True}), ALLOW, False], [facts(offload=True), ALLOW, False],
    [facts(offload=None), ALLOW, False], [facts(auto_on=True), ALLOW, False], [facts(journal_open=True), ALLOW, False],
    [facts(gl_switching=True, auto_on=True, mark=False), ALLOW, False], [facts(auto_on=True, mark=False), ALLOW, True],
    [facts(init_sha256='cd' * 32), ALLOW, True], [facts(board=None), ALLOW, True], [None, None, False],
]

# controller sequences on the two-tunnel pair model (model_of(1)): each tick = [probes, now, ok of a server action]
CTL_SEQS = [
    {'cfg': None, 'ticks': [[{'t1': True, 't2': True}, 1, True], [{'t1': True, 't2': True}, 2, True]]},
    {'cfg': {'server_first': 'off'},  # the switch mechanics (the golden rule has its own cases: ov_cases_s.json)
     'ticks': [[{'t1': False, 't2': True}, 1, True], [{'t1': False, 't2': True}, 2, True]]},
    {'cfg': {'fails_needed': 3}, 'ticks': [[{'t1': False, 't2': True}, 1, True], [{'t1': False, 't2': True}, 2, True],
                                           [{'t1': False, 't2': True}, 3, True]]},
    {'cfg': None, 'ticks': [[{'t1': False, 't2': False}, 1, False], [{'t1': False, 't2': False}, 2, False],
                            [{'t1': False, 't2': False}, 3, False], [{'t1': False, 't2': False}, 4, False],
                            [{'t1': False, 't2': False}, 5, False], [{'t1': False, 't2': False}, 6, False],
                            [{'t1': False, 't2': False}, 7, False], [{'t1': False, 't2': False}, 8, False],
                            [{'t1': False, 't2': False}, 70, False], [{'t1': True, 't2': False}, 71, True],
                            [{'t1': True, 't2': False}, 72, True]]},
    {'cfg': {'all_dead': 'gl', 'all_dead_gl_after': 5}, 'ticks': [[{'t1': False, 't2': False}, 1, False]] * 3 + [
        [{'t1': False, 't2': False}, 9, False], [{'t1': False, 't2': False}, 9.5, False],
        [{'t1': False, 't2': False}, 10, False], [{'t1': False, 't2': False}, 11, False]] +
        [[{'t1': False, 't2': False}, 12 + i, False] for i in range(4)]},
    {'cfg': None, 'ticks': [[{'t1': True, 't2': False}, 1, True], [{'t1': True, 't2': False}, 2, True],
                            [{'t1': True, 't2': True}, 3, True]]},
    {'cfg': None, 'ticks': [[{}, 1, True], [{'t1': 'yes', 't2': 0}, 2, True], [{'t1': False}, 3, True]]},
]


# owner 23.11: the module defaults now follow the product (a failed server is excluded 30 min, no return to the primary on its own,
# the walk order per the product setting). The mechanics cases of this file keep their original meaning with the former values.
LEGACY = {'block_steps': [60, 120, 300], 'return_primary': 'always', 'return_after': 60}


for _s in CTL_SEQS:
    _s['cfg'] = dict(LEGACY, **(_s['cfg'] or {}))


def ctl_run(seq):
    st, out = {}, []
    for probes, now, ok in seq['ticks']:
        act, st = ov_ctl.decide(MODEL, st, probes, now, seq['cfg'])
        if act['do'] in ('server', 'restart', 'switch'):  # Ф2: after() judges every action (cfg: the growing blocks)
            st = ov_ctl.after(st, act, ok, now, seq['cfg'], MODEL)  # a12-88: like ov_main - the model scopes the account check
        st = ov_ctl.prune(st, now, seq['cfg'])
        out.append({'act': act, 'st': st})
    return out


def build():
    return {
        '_about': 'Shared cases of the own VPN module stage F1 (ov_kernel, ov_gate, ov_ctl). Generated by '
                  'gen_ov_cases_f1.py - do not edit by hand.',
        'model': MODEL,
        'kernel': [dict(c, out=ov_kernel.observe(c['raw'], MODEL, c.get('idpub'), c.get('hint'))) for c in KERNEL],
        'meta_text': [{'input': t, 'out': ov_kernel.nft_meta_text(t)} for t in (TEXT_2, TEXT_1, 'flush ruleset\n', None)],
        'handshakes': [{'input': h, 'out': ov_kernel.handshake_of(*h)} for h in HANDSHAKES],
        'gates': [{'input': g, 'out': ov_gate.check(*g)} for g in GATES],
        'ctl': [dict(s, out=ctl_run(s)) for s in CTL_SEQS],
        'desired_check': ov_model.desired(MODEL)['owned'],
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_f1.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_f1.json: %d kernel, %d gates, %d ctl' % (len(data['kernel']), len(data['gates']), len(data['ctl'])))
