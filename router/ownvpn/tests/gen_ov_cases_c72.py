# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_c72.json: the shared cases of a12-72c (the blockers B0-B7 of the first stage V run on
the real MT3000, GL 4.11.0 / OpenWrt 21.02, private/ownvpn/stage-v-72/BLOCKERS-so-far.ru.md). Every case is a PURE function call
{fn, args} of the Python reference; tests/ov_driver_c72.lua replays them on the Lua twin, test_ov_c72.py compares.
  B0  gate.auto_running            the product's real Auto state (ubus auto_live / the product's own files)
  B1  gate.effective_allow/check   the shipped MT3000 values + the owner's file; a board that is not verified never passes
  B2  uci.parse_show               anonymous sections `config.@type[n]`
  B3  import.import_gl             end_point NAMES resolved (opts.resolved), keys missing = skipped with VPN-OWN-003, unresolved = 104
  B5  kernel.nft_meta_list / health.hsdiag_counts / kernel.observe   the PLAIN `nft list table` text (nftables-nojson)
  B7  plan.fw_nft_text / ipt_text / build / after, kernel.ipt_meta   the iptables backend of the nat part (no nft nat, no fib)
Fictitious data only (keys spell FAKE/test, hosts are example names / documentation addresses).
Run: python router/ownvpn/tests/gen_ov_cases_c72.py   (rewrites ov_cases_c72.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
import ov_gate  # noqa: E402
import ov_health  # noqa: E402
import ov_import  # noqa: E402
import ov_kernel  # noqa: E402
import ov_plan  # noqa: E402
import ov_uci  # noqa: E402

FN = {
    'uci.parse_show': ov_uci.parse_show,
    'import.import_gl': lambda texts, opts: ov_import.import_gl(texts, opts),
    'import.parse_nslookup': ov_import.parse_nslookup,
    'import.parse_resolveip': ov_import.parse_resolveip,
    'gate.auto_running': ov_gate.auto_running,
    'gate.effective_allow': ov_gate.effective_allow,
    'gate.check': ov_gate.check,
    'kernel.nft_meta_list': ov_kernel.nft_meta_list,
    'kernel.nft_meta_text': ov_kernel.nft_meta_text,
    'kernel.ipt_meta': ov_kernel.ipt_meta,
    'kernel.observe': ov_kernel.observe,
    'health.hsdiag_counts': ov_health.hsdiag_counts,
    'plan.fw_nft_text': ov_plan.fw_nft_text,
    'plan.ipt_text': ov_plan.ipt_text,
    'plan.build': ov_plan.build,
    'plan.after': ov_plan.after,
}


def fake_key(tag):
    return ((tag + 'FAKEtest' * 8)[:42]) + 'A='


K1, K2, K3, K4 = fake_key('a'), fake_key('b'), fake_key('c'), fake_key('d')

# ---- B2 / B3: what `uci show` prints on GL 4.11.0 (the shapes of the stand report; every value is fictitious) -------------------
NETWORK = """network.loopback=interface
network.loopback.proto='static'
network.@device[0]=device
network.@device[0].name='br-lan'
network.@device[0].ports='lan1' 'lan2'
network.wgclient1=interface
network.wgclient1.proto='wgclient'
network.wgclient1.config='peer_2057'
network.wgclient2=interface
network.wgclient2.proto='wgclient'
network.wgclient2.auto='0'
network.wgclient2.config='peer_2058'
"""
ROUTE_POLICY = """route_policy.global=global
route_policy.global.enabled='1'
route_policy.@rule[0]=rule
route_policy.@rule[0].enabled='1'
route_policy.@rule[0].via='wgclient1'
route_policy.@rule[0].killswitch='1'
route_policy.@rule[1]=rule
route_policy.@rule[1].enabled='0'
route_policy.@rule[1].via='wgclient2'
"""


def peer(n, name, host, pub, priv, addr='10.5.0.2/32', group='10004'):
    lines = ["wireguard.peer_%d=peers" % n, "wireguard.peer_%d.group_id='%s'" % (n, group),
             "wireguard.peer_%d.name='%s'" % (n, name), "wireguard.peer_%d.end_point='%s'" % (n, host),
             "wireguard.peer_%d.public_key='%s'" % (n, pub), "wireguard.peer_%d.address_v4='%s'" % (n, addr),
             "wireguard.peer_%d.persistent_keepalive='25'" % n]
    if priv:
        lines.append("wireguard.peer_%d.private_key='%s'" % (n, priv))
    return '\n'.join(lines) + '\n'


WIREGUARD = (peer(2057, 'de1402.nordvpn.com', 'de1402.nordvpn.com:51820', K1, K3)
             + peer(2058, 'de1403.nordvpn.com', 'de1403.nordvpn.com:51820', K2, K3)
             + peer(2059, 'de1404.nordvpn.com', 'de1404.nordvpn.com:51820', K4, None)  # GL fills the key at selection: 003
             + peer(2060, 'de1405.nordvpn.com', 'de1405.nordvpn.com:51820', K4, K3)    # the name does not resolve: 104
             + peer(2061, 'de1406.nordvpn.com', '203.0.113.6:51820', K1, K3)           # a literal address stays as it is
             + peer(2062, 'berlin', 'berlin.de.wg.nordhold.net:51820', K2, K3))        # a city pool is never resolved: 006
TEXTS = {'network': NETWORK, 'wireguard': WIREGUARD, 'ovpnclient': '', 'route_policy': ROUTE_POLICY}
RESOLVED = {'de1402.nordvpn.com': '198.51.100.12', 'de1403.nordvpn.com': '198.51.100.13',
            'de1404.nordvpn.com': '198.51.100.14', 'berlin.de.wg.nordhold.net': '198.51.100.99'}

# ---- B5 / B7: real listings (nftables 0.9.8 in the lab image; 0.9.6 prints the same shapes) ----------------------------------
FIX = HERE / 'fixtures'
LIST_FULL = (FIX / 'nft_list_full.txt').read_text(encoding='utf-8')
LIST_ONE = (FIX / 'nft_list_ipt.txt').read_text(encoding='utf-8')
RAW_CHAIN = (FIX / 'nft_chain_raw.txt').read_text(encoding='utf-8')
IPT_HOOKED = (FIX / 'iptables_save_hooked.txt').read_text(encoding='utf-8')
IPT_PARTIAL = IPT_HOOKED.replace('-A PREROUTING -j HV_OV_DNS\n', '')
IPT_FOREIGN = (FIX / 'iptables_save_nat_foreign.txt').read_text(encoding='utf-8')

LANES = [{'set': 'video', 'mark': '0x00020000', 'sport': 5361}]
EXT = {'spoof': [['10.5.0.2', ['ovw1']]], 'hosts': [['203.0.113.1', 51820]]}
CANON = ov_plan.nft_text(['ovw1', 'ovw2'], LANES, ['ovw9'], 5353, EXT)
CANON_ONE = ov_plan.nft_text(['ovw1'], [], None, None, None)

LINK = {'dev': 'ovw1', 'identity': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420}
PEER = {'dev': 'ovw1', 'server': 's1', 'pub': K1, 'host': '203.0.113.1', 'port': 51820, 'keepalive': 25, 'psk': False,
        'carrier': True}
DESIRED = {'links': [LINK], 'peers': [PEER], 'routes': [{'table': 5201, 'dev': 'ovw1'}],
           'rules': [{'prio': 5290, 'table': 5201, 'iif': 'br-lan'}], 'owned': ['ovw1'], 'lanes': [], 'local': [], 'dns': 5353,
           'conntrack': True}
DESIRED_IPT = dict(DESIRED, fw='ipt')
EMPTY = {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None, 'nft_present': False}
LIVE_IPT = dict(ov_plan.after(DESIRED_IPT), nft_present=True, ipt_present=True)
GOOD_FACTS = {'setting': 'on', 'mark': True, 'board': 'glinet,mt3000-snand', 'firmware': '4.11.0',
              'init_sha256': ov_gate.SHIPPED_ALLOW['boards']['glinet,mt3000-snand']['vpn_client_sha256'][0],
              'tools': {'wg': True, 'nft': True, 'proto': True, 'fw': 'ipt'}, 'offload': False, 'auto_on': False,
              'journal_open': False, 'gl_switching': False}
MODEL = {'channels': [], 'servers': []}


def case(name, fn, *args):
    return {'name': name, 'fn': fn, 'args': list(args)}


CASES = [
    # B2
    case('uci-anonymous-sections', 'uci.parse_show', NETWORK + ROUTE_POLICY),
    case('uci-anonymous-numbering-per-text', 'uci.parse_show', "x.@rule[1]=rule\nx.@rule[1].a='1'\nx.@rule[0]=rule\nx.@rule[0].a='2'\n"),
    case('uci-anonymous-bad-shapes', 'uci.parse_show',
         "x.@rule[a]=rule\nx.@=rule\nx.@rule[1]=rule\nx.@rule[1].v='1'\nx.@rule[1]=rule\nx.@rule[2].v='orphan'\nx.rule[0]=rule\n"),
    case('uci-named-still-named', 'uci.parse_show', "x.main=settings\nx.main.a='b c'\nx.main.l='1' '2'\n"),
    # B3
    case('nslookup-busybox', 'import.parse_nslookup',
         "Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\nName:\tde1402.nordvpn.com\nAddress: 198.51.100.12\n"),
    case('nslookup-two-families', 'import.parse_nslookup',
         "Server:    192.0.2.53\nAddress 1: 192.0.2.53 dns.example\n\nName:      x.example\nAddress 1: 198.51.100.7 a\nAddress 2: 2001:db8::7\nAddress 3: 198.51.100.8\n"),
    case('nslookup-nxdomain', 'import.parse_nslookup', "Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\n** server can't find x.example: NXDOMAIN\n"),
    case('nslookup-resolver-address-only', 'import.parse_nslookup', "Server:\t\t127.0.0.1\nAddress:\t127.0.0.1#53\n"),
    case('resolveip-lines', 'import.parse_resolveip', "198.51.100.12\n198.51.100.12\n127.0.0.1\nnot-an-ip\n198.51.100.13\n"),
    case('import-names-resolved', 'import.import_gl', TEXTS, {'resolved': RESOLVED}),
    case('import-without-resolver-keeps-104', 'import.import_gl', TEXTS, {}),
    # Nano a72c X2: the provider of a server stays the one of the NAME GL stored (the display name has no provider domain)
    case('import-provider-of-resolved-name', 'import.import_gl',
         {'network': NETWORK, 'route_policy': ROUTE_POLICY, 'ovpnclient': '',
          'wireguard': peer(2057, 'Germany 1402', 'de1402.nordvpn.com:51820', K1, K3)}, {'resolved': RESOLVED}),
    # B0
    case('auto-live-on', 'gate.auto_running', {'auto_control': {'requested': 'on', 'pair_phase': 'RUNNING'}}, None),
    case('auto-live-off', 'gate.auto_running', {'auto_control': {'requested': 'off', 'pair_phase': None}}, None),
    case('auto-live-off-but-stopping', 'gate.auto_running', {'auto_control': {'requested': 'off', 'pair_phase': 'STOPPING'}}, None),
    case('auto-live-held', 'gate.auto_running', {'auto_control': {'requested': 'off', 'pair_phase': 'HELD'}}, None),
    case('auto-live-stopped', 'gate.auto_running', {'auto_control': {'requested': 'off', 'pair_phase': 'STOPPED'}}, None),
    case('auto-live-unknown', 'gate.auto_running', {'auto_control': {'requested': 'unknown', 'pair_phase': None}}, None),
    case('auto-files-none-means-off', 'gate.auto_running', None, {'pair': None, 'legacy': None, 'stop': None}),
    case('auto-files-pair-on', 'gate.auto_running', None, {'pair': {'mode': 'on', 'time': 100}, 'legacy': None, 'stop': None}),
    case('auto-files-stop-wins', 'gate.auto_running', None,
         {'pair': {'mode': 'on', 'time': 100}, 'legacy': {'mode': 'on', 'time': 90}, 'stop': {'requested': 100}}),
    case('auto-files-later-pair-over-stop', 'gate.auto_running', None,
         {'pair': {'mode': 'on', 'time': 120}, 'legacy': {'mode': 'on', 'time': 90}, 'stop': {'requested': 100}}),
    case('auto-files-legacy-on', 'gate.auto_running', None, {'pair': None, 'legacy': {'mode': 'on', 'time': 90}, 'stop': {}}),
    case('auto-files-unreadable', 'gate.auto_running', None, {'pair': False, 'legacy': None, 'stop': None}),
    case('auto-nothing-known', 'gate.auto_running', None, None),
    # B1
    case('allow-shipped', 'gate.effective_allow', None),
    case('allow-owner-file-adds', 'gate.effective_allow',
         {'boards': {'glinet,mt3000-snand': {'firmware': ['4.11.1'], 'vpn_client_sha256': ['abc']},
                     'glinet,gl-mt6000': {'firmware': ['4.8.0'], 'vpn_client_sha256': ['def']}}}),
    case('allow-damaged-file', 'gate.effective_allow', {'boards': 7}),
    case('gate-mt3000-ok', 'gate.check', GOOD_FACTS, ov_gate.effective_allow(None), False),
    case('gate-mt6000-not-verified', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000', firmware='4.8.0'),
         ov_gate.effective_allow(None), False),
    # a12-111 (owner 01.12 «включи 6000 в разрешенные»): the MT6000 exact entry (its read-only facts of 27.11) passes; another
    # firmware / another vpn-client hash / an unknown board still refuse; the other checks stay for it (offload, Auto, tools)
    case('gate-mt6000-ok', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000'), ov_gate.effective_allow(None), False),
    case('gate-mt6000-ok-at-boot', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000'), ov_gate.effective_allow(None), True),
    case('gate-mt6000-other-firmware', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000', firmware='4.11.1'),
         ov_gate.effective_allow(None), False),
    case('gate-mt6000-other-hash', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000', init_sha256='1' * 64),
         ov_gate.effective_allow(None), False),
    case('gate-mt6000-offload', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000', offload=True),
         ov_gate.effective_allow(None), False),
    case('gate-mt6000-auto-running', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000', auto_on=True),
         ov_gate.effective_allow(None), False),
    case('gate-mt6000-no-wg', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000',
                                                 tools={'wg': False, 'nft': True, 'proto': True, 'fw': 'ipt'}),
         ov_gate.effective_allow(None), False),
    case('gate-unknown-board', 'gate.check', dict(GOOD_FACTS, board='glinet,mt6000'), ov_gate.effective_allow(None), False),
    case('gate-board-prefix-no-wildcard', 'gate.check', dict(GOOD_FACTS, board='glinet,gl-mt6000-x'),
         ov_gate.effective_allow(None), False),
    case('gate-other-firmware', 'gate.check', dict(GOOD_FACTS, firmware='4.12.0'), ov_gate.effective_allow(None), False),
    case('gate-init-hash-changed', 'gate.check', dict(GOOD_FACTS, init_sha256='0' * 64), ov_gate.effective_allow(None), False),
    case('gate-auto-running', 'gate.check', dict(GOOD_FACTS, auto_on=True), ov_gate.effective_allow(None), False),
    case('gate-auto-unknown', 'gate.check', dict(GOOD_FACTS, auto_on=None), ov_gate.effective_allow(None), False),
    case('gate-auto-ignored-at-boot', 'gate.check', dict(GOOD_FACTS, auto_on=True), ov_gate.effective_allow(None), True),
    case('gate-no-fw-backend', 'gate.check', dict(GOOD_FACTS, tools={'wg': True, 'nft': True, 'proto': True, 'fw': None}),
         ov_gate.effective_allow(None), False),
    case('gate-fw-nft-ok', 'gate.check', dict(GOOD_FACTS, tools={'wg': True, 'nft': True, 'proto': True, 'fw': 'nft'}),
         ov_gate.effective_allow(None), False),
    case('gate-not-confirmed-is-off', 'gate.check', dict(GOOD_FACTS, setting=None), ov_gate.effective_allow(None), False),
    # B5
    case('nft-list-full', 'kernel.nft_meta_list', LIST_FULL),
    case('nft-list-ipt-form', 'kernel.nft_meta_list', LIST_ONE),
    case('nft-list-not-our-table', 'kernel.nft_meta_list', 'table inet other {\n}\n'),
    case('nft-list-error-text', 'kernel.nft_meta_list', 'Error: No such file or directory\nlist table inet homensai_ov\n'),
    case('nft-text-meta-canonical', 'kernel.nft_meta_text', CANON),
    case('nft-chain-raw-counters', 'health.hsdiag_counts', RAW_CHAIN, '203.0.113.1'),
    case('nft-chain-raw-other-host', 'health.hsdiag_counts', RAW_CHAIN, '203.0.113.9'),
    # B7
    case('fw-nft-text', 'plan.fw_nft_text', CANON),
    case('ipt-text', 'plan.ipt_text', CANON),
    case('ipt-text-no-dns-no-owned', 'plan.ipt_text', ov_plan.nft_text([], [], None, None, None)),
    case('ipt-meta-hooked', 'kernel.ipt_meta', IPT_HOOKED),
    case('ipt-meta-jump-missing', 'kernel.ipt_meta', IPT_PARTIAL),
    case('ipt-meta-foreign-only', 'kernel.ipt_meta', IPT_FOREIGN),
    case('observe-ipt-recognised', 'kernel.observe',
         {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]', 'nft': LIST_ONE, 'ipt': IPT_HOOKED},
         MODEL, {}, {'nft_texts': [CANON], 'peers': []}),
    case('observe-ipt-jump-missing-not-recognised', 'kernel.observe',
         {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]', 'nft': LIST_ONE, 'ipt': IPT_PARTIAL},
         MODEL, {}, {'nft_texts': [CANON], 'peers': []}),
    case('observe-nft-text-recognised-without-ipt', 'kernel.observe',
         {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]', 'nft': LIST_FULL},
         MODEL, {}, {'nft_texts': [CANON], 'peers': []}),
    case('observe-ipt-unreadable', 'kernel.observe',
         {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': '[]', 'nft': LIST_ONE, 'ipt': 7}, MODEL, {}, {}),
    case('plan-ipt-first-apply', 'plan.build', DESIRED_IPT, EMPTY, False),
    case('plan-ipt-first-apply-fail-closed', 'plan.build', DESIRED_IPT, EMPTY, True),
    case('plan-ipt-noop-when-observed', 'plan.build', DESIRED_IPT, dict(LIVE_IPT, nft_present=True), False),
    case('plan-ipt-rewrite-over-old', 'plan.build', dict(DESIRED_IPT, dns=5399), dict(LIVE_IPT), False),
    case('plan-ipt-teardown-by-kernel', 'plan.build', {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []},
         dict(LIVE_IPT), False),
    case('plan-ipt-teardown-only-nat-left', 'plan.build', {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []},
         dict(EMPTY, ipt_present=True), False),
    case('plan-nft-backend-unchanged', 'plan.build', DESIRED, EMPTY, False),
    case('after-ipt', 'plan.after', DESIRED_IPT),
    case('after-ipt-closed', 'plan.after', {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': ['ovw1'], 'lanes': [],
                                            'dns': 5353, 'closed': True, 'fw': 'ipt'}),
]


def build():
    out = []
    for c in CASES:
        res = FN[c['fn']](*c['args'])
        if c['fn'] == 'import.import_gl':
            model, secrets = res
            res = {'model': model, 'secret_keys': sorted(secrets)}
        out.append(dict(c, out=json.loads(json.dumps(res))))
    return {'cases': out}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_c72.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                            encoding='utf-8', newline='\n')
    print('ov_cases_c72.json: %d cases' % len(data['cases']))
