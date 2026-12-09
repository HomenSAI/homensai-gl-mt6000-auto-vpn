# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_f2.json: the shared cases of the stage Ф2 pure parts (ov_ctl controller with
probe statistics / WAN / budgets / hysteresis / growing blocks / restart, ov_plan conntrack + suppress + restart + nft
local/DNS, ov_kernel suppress rule + nft local/DNS, ov_proof, ov_dns, ov_import.provider_of). The Python modules are the
reference; tests/ov_driver_f2.lua replays every input on the Lua twin and test_ov_f2.py compares. Fictitious keys only.
Run: python router/ownvpn/tests/gen_ov_cases_f2.py   (rewrites ov_cases_f2.json; review the diff)."""
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_ctl  # noqa: E402
import ov_dns  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_kernel  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_proof  # noqa: E402

K = G.fake_key
MODEL = G.model_of(1)  # pair t1 (i1 10.5.0.2) + t2 (i2 10.7.0.2): different NAT addresses
MODEL_COST = copy.deepcopy(MODEL)
MODEL_COST['tunnels'][1]['cost'] = 5  # t2 is the expensive reserve (wish W4)
F, T = False, True


def P(ok, rtt=None, hs=None):
    return {'ok': ok, 'rtt': rtt, 'hs_age': hs}


# owner 23.11: the module defaults now follow the product (a failed server is excluded 30 min, no return to the primary on its own,
# the walk order per the product setting). The mechanics cases of this file keep their original meaning with the former values.
LEGACY = {'block_steps': [60, 120, 300], 'return_primary': 'always', 'return_after': 60}


def seq(name, cfg, ticks, model='base'):
    """ticks: [probes {t1, t2}, now, wan, ok of the action]"""
    return {'name': name, 'cfg': dict(LEGACY, **(cfg or {})), 'model': model, 'ticks': ticks}


DEAD2 = {'t1': F, 't2': F}
CTL_SEQS = [
    seq('wan-down-never-penalises', {'restart': 'off'},
        [[DEAD2, 1, F, F], [DEAD2, 2, F, F], [DEAD2, 3, F, F], [DEAD2, 4, F, F],
         [{'t1': P(T, 20), 't2': P(T, 31)}, 5, None, T], [DEAD2, 6, T, F], [DEAD2, 7, T, F], [DEAD2, 8, T, F]]),
    # stage A: exact block lengths are checked here - no jitter, no key/account check (those have their own cases in
    # ov_cases_a.json)
    seq('growing-blocks-1-2-5', {'restart': 'off', 'block_steps': [60, 120, 300], 'jitter': 0, 'check_after': 99},
        [[DEAD2, 1 + 30 * i, T, F] for i in range(40)]),
    seq('return-primary-hysteresis-and-flap', {'server_first': 'off', 'return_after': 60, 'return_flap': 120, 'hold': 10},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T],
         [{'t1': P(T, 15), 't2': P(T, 30)}, 3, None, T]]
        + [[{'t1': P(T, 15), 't2': P(T, 30)}, 3 + 10 * i, None, T] for i in range(1, 8)]
        + [[{'t1': F, 't2': T}, 90, T, T], [{'t1': F, 't2': T}, 91, T, T]]
        + [[{'t1': T, 't2': T}, 92 + 20 * i, None, T] for i in range(9)]),
    seq('budget-of-optional-maintenance', {'budget_optional': 2, 'budget_window': 600, 'restart_every': 300},
        [[{'t1': T, 't2': F}, 1 + 5 * i, T, F] for i in range(12)] + [[{'t1': T, 't2': F}, 700, T, F]]),
    # -73 indep (STOPS-73 §6.3): the repairs of the dead primary while the reserve carries use up budget_optional (2 here); the return
    # to the primary has its own budget (budget_return) - it happens after return_after, never held by the repairs' budget
    seq('return-own-budget-not-starved-by-repairs (-73 indep)', {'server_first': 'off', 'budget_optional': 2, 'return_after': 20,
                                                                   'hold': 3, 'restart_every': 5, 'block_steps': [5]},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T]]
        + [[{'t1': F, 't2': T}, 3 + 4 * i, T, F] for i in range(8)]
        + [[{'t1': P(T, 15), 't2': P(T, 30)}, 40 + 4 * i, None, T] for i in range(10)]),
    # ... and the return budget keeps its anti-flap: at most budget_return (1 here) returns per budget_window
    seq('return-budget-anti-flap (-73 indep)', {'server_first': 'off', 'budget_return': 1, 'return_after': 5, 'return_flap': 1,
                                                 'hold': 1},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T]]
        + [[{'t1': T, 't2': T}, 3 + 3 * i, None, T] for i in range(4)]
        + [[{'t1': F, 't2': T}, 20, T, T], [{'t1': F, 't2': T}, 21, T, T]]
        + [[{'t1': T, 't2': T}, 22 + 3 * i, None, T] for i in range(6)]),
    seq('cost-mode-no-return-at-equal-cost', {'server_first': 'off', 'return_primary': 'cost', 'return_after': 5},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T]] + [[{'t1': T, 't2': T}, 3 + 5 * i, None, T]
                                                                          for i in range(5)]),
    seq('cost-mode-returns-from-the-expensive', {'server_first': 'off', 'return_primary': 'cost', 'return_after': 5},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T]] + [[{'t1': T, 't2': T}, 3 + 5 * i, None, T]
                                                                          for i in range(5)], model='cost'),
    seq('never-return', {'server_first': 'off', 'return_primary': 'never', 'return_after': 5},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T]] + [[{'t1': T, 't2': T}, 3 + 5 * i, None, T]
                                                                          for i in range(5)]),
    seq('restart-first-then-server', {'server_first': 'off'},  # the old order (setting off); the new one: ov_cases_s.json/x
        [[DEAD2, 1, T, F], [DEAD2, 2, T, F], [DEAD2, 3, T, F], [DEAD2, 4, T, F], [DEAD2, 5, T, F]]),
    seq('handshake-fresh-no-traffic', None,
        [[{'t1': P(F, None, 12), 't2': P(T, 40)}, 1, T, T], [{'t1': P(F, None, 13), 't2': P(T, 40)}, 2, T, T]]),
    seq('wan-down-during-action-no-judgement', {'restart': 'off'},
        [[DEAD2, 1, T, None], [DEAD2, 2, T, None], [DEAD2, 3, T, None], [DEAD2, 4, T, None]]),
    seq('hold-after-switch', {'server_first': 'off', 'return_after': 0, 'hold': 30},
        [[{'t1': F, 't2': T}, 1, T, T], [{'t1': F, 't2': T}, 2, T, T]] + [[{'t1': T, 't2': T}, 3 + 4 * i, None, T]
                                                                          for i in range(10)]),
    seq('bad-settings-fall-back (Nano F2-X2)', {'budget_optional': 0, 'window': 'x', 'block_steps': [0], 'hold': -1,
                                                'jitter': 0},
        [[{'t1': T, 't2': F}, 1 + 5 * i, T, F] for i in range(4)]),
    seq('failed-switch-backoff (Nano F2-X3)', {'server_first': 'off', 'hold': 5, 'restart': 'off'},
        [[{'t1': F, 't2': T}, 1, T, F], [{'t1': F, 't2': T}, 2, T, F], [{'t1': F, 't2': T}, 3, T, F],
         [{'t1': F, 't2': T}, 4, T, F], [{'t1': F, 't2': T}, 8, T, T]]),
    seq('rtt-stats-and-garbage', {'window': 5},
        [[{'t1': P(T, 10.4), 't2': P(T, 300)}, 1, None, T], [{'t1': P(T, 20.6), 't2': P(T, 1200)}, 2, None, T],
         [{'t1': P(F), 't2': 'yes'}, 3, T, T], [{'t1': {'ok': True, 'rtt': True}, 't2': P(T, -5)}, 4, T, T],
         [{'t1': P(T, 12), 't2': P(T, 5)}, 5, None, T], [{'t1': P(T, 12), 't2': P(T, 5)}, 6, None, T]]),
]


def ctl_run(s):
    model = MODEL_COST if s['model'] == 'cost' else MODEL
    st, out = {}, []
    for probes, now, wan, ok in s['ticks']:
        act, st = ov_ctl.decide(model, st, probes, now, s['cfg'], wan)
        if act['do'] in ('server', 'restart', 'switch'):
            st = ov_ctl.after(st, act, ok, now, s['cfg'])
            if ok and act['do'] == 'switch':  # the model follows a committed action (like ov_main.cmd_tick)
                model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            elif ok and act['do'] == 'server':
                model = ov_model.apply_server(model, act['tunnel'], act['server'])
        st = ov_ctl.prune(st, now, s['cfg'])
        out.append({'act': act, 'st': st, 'timeout': {t: ov_ctl.probe_timeout(st, t) for t in ('t1', 't2')},
                    'loss': {t: ov_ctl.loss(st, t) for t in ('t1', 't2')}})
    return out


# plans ------------------------------------------------------------------------------------------------------------------
D1 = ov_model.desired(MODEL, None, {'local': ['br-guest', 'ovw9', 'br-lan', 'bad name', 7], 'dns': 5358,
                                    'conntrack': True})
M_SW, _c = ov_model.switch_member(MODEL, 'c1', 't2')
D_SW = ov_model.desired(M_SW, None, {'dns': 5358})
D_SW_OFF = ov_model.desired(M_SW, None, {'conntrack': False})
M_SAME = copy.deepcopy(M_SW)
M_SAME['identities'][1]['address'] = ['10.5.0.2/32']  # same NAT address on both tunnels (NordVPN pair, one key)
O_SAME = copy.deepcopy(ov_plan.after(ov_model.desired(MODEL)))
O_SAME['links'][1]['address'] = ['10.5.0.2/32']
PLANS = [
    {'name': 'boot-opts', 'desired': D1, 'observed': None, 'fail_closed': True},
    {'name': 'switch-different-address', 'desired': D_SW, 'observed': ov_plan.after(ov_model.desired(MODEL, None,
                                                                                                      {'dns': 5358}))},
    {'name': 'switch-conntrack-off', 'desired': D_SW_OFF, 'observed': ov_plan.after(ov_model.desired(MODEL))},
    {'name': 'switch-same-address', 'desired': ov_model.desired(M_SAME), 'observed': O_SAME},
    {'name': 'closed-opts', 'desired': ov_exec.closed(D1), 'observed': ov_plan.after(D1), 'fail_closed': True},
    {'name': 'dns-off-again', 'desired': ov_model.desired(MODEL), 'observed': ov_plan.after(D1)},
]
for p in PLANS:
    p['out'] = ov_plan.build(p['desired'], p['observed'], p.get('fail_closed', False))
RESTARTS = [{'peer': D1['peers'][0], 'seconds': 5},
            {'peer': dict(D1['peers'][1], psk=True), 'seconds': 3}]
NFT = [{'input': [['ovw1', 'ovw2'], [], ['br-guest', 'br-iot'], 5358]}, {'input': [['ovw1'], [], [], None]},
       {'input': [[], [{'set': 'dst_a', 'mark': '0x00020000'}], ['br-guest'], 5359]}]
for n in NFT:
    n['out'] = ov_plan.nft_text(*n['input'])

# kernel -----------------------------------------------------------------------------------------------------------------
RULES = json.dumps([{'priority': 0, 'src': 'all', 'table': 'local'},
                    {'priority': 5200, 'src': 'all', 'iif': 'br-lan', 'table': 'main', 'suppress_prefixlen': 0},
                    {'priority': 5290, 'src': 'all', 'iif': 'br-lan', 'table': '5201'},
                    {'priority': 32766, 'src': 'all', 'table': 'main'}], separators=(',', ':'))


def nft_json(owned, local, dns, leak=True):
    items = [{'metainfo': {'version': '0.9.8', 'json_schema_version': 1}},
             {'table': {'family': 'inet', 'name': 'homensai_ov', 'handle': 2}},
             {'chain': {'family': 'inet', 'table': 'homensai_ov', 'name': 'dstnat', 'type': 'nat', 'hook': 'prerouting',
                        'prio': -100, 'policy': 'accept'}}]
    if local:
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 5,
                               'comment': 'hv_ov_local', 'expr': [
                                   {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
                                   {'match': {'op': '==', 'left': {'meta': {'key': 'oifname'}}, 'right': {'set': local}}},
                                   {'accept': None}]}})
    items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 6, 'expr': [
        {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
        {'match': {'op': '==', 'left': {'meta': {'key': 'oifname'}}, 'right': {'set': owned}}}, {'accept': None}]}})
    if leak:
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'forward', 'handle': 7,
                               'comment': 'hv_ov_leak', 'expr': [
                                   {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
                                   {'counter': {'packets': 3, 'bytes': 99}}, {'drop': None}]}})
    if dns:
        for proto in ('udp', 'tcp'):
            items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'dstnat', 'handle': 9, 'expr': [
                {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'br-lan'}},
                {'match': {'op': '==', 'left': {'payload': {'protocol': proto, 'field': 'dport'}}, 'right': 53}},
                {'counter': {'packets': 0, 'bytes': 0}}, {'redirect': {'port': dns}}]}})
    return json.dumps({'nftables': items})


T_FULL = ov_plan.nft_text(['ovw1', 'ovw2'], [], ['br-guest'], 5358)
T_NODNS = ov_plan.nft_text(['ovw1', 'ovw2'], [], ['br-guest'], None)
T_PLAIN = ov_plan.nft_text(['ovw1', 'ovw2'], [], [], None)
RAW = {'wg': '', 'addr': '[]', 'routes': '[]', 'rules': RULES}
KERNEL = [
    {'raw': dict(RAW, nft=nft_json(['ovw1', 'ovw2'], ['br-guest'], 5358)), 'hint': {'nft_texts': [T_PLAIN, T_NODNS,
                                                                                                   T_FULL]}},
    {'raw': dict(RAW, nft=nft_json(['ovw1', 'ovw2'], ['br-guest'], None)), 'hint': {'nft_texts': [T_FULL, T_NODNS]}},
    {'raw': dict(RAW, nft=nft_json(['ovw1', 'ovw2'], [], None)), 'hint': {'nft_texts': [T_FULL, T_NODNS]}},
    {'raw': dict(RAW, nft=nft_json(['ovw1', 'ovw2'], [], 5358, leak=False)), 'hint': {'nft_texts': [T_FULL]}},
]
for k in KERNEL:
    k['out'] = ov_kernel.observe(k['raw'], MODEL, {}, k['hint'])
META_TEXT = [{'input': t, 'out': ov_kernel.nft_meta_text(t)} for t in (T_FULL, T_NODNS, T_PLAIN)]

# proof ------------------------------------------------------------------------------------------------------------------
POOL_SRV = dict(next(s for s in MODEL['servers'] if s['id'] == 's4'), proposed_host='de1559.nordvpn.com')
MODEL_POOL = copy.deepcopy(MODEL)
for i, s in enumerate(MODEL_POOL['servers']):
    if s['id'] == 's4':
        MODEL_POOL['servers'][i] = POOL_SRV


def rec(name, station, pub, ident='wireguard_udp'):
    # stage A (lesson №3): a suitable record is online with an online WireGuard technology (pivot) and a key
    return {'id': 1, 'hostname': name, 'station': station, 'status': 'online', 'technologies': [
        {'identifier': 'openvpn_udp', 'metadata': [], 'pivot': {'status': 'online'}},
        {'identifier': ident, 'metadata': [{'name': 'public_key', 'value': pub}], 'pivot': {'status': 'online'}}]}


PUB = POOL_SRV['pub']
PROOFS = [json.dumps([rec('de1559.nordvpn.com', '203.0.113.59', PUB)]),
          json.dumps({'servers': [rec('DE1559.nordvpn.com', '203.0.113.59', PUB)]}),
          json.dumps([rec('de1559.nordvpn.com', '203.0.113.59', K('otherKEY'))]),
          json.dumps([rec('de1560.nordvpn.com', '203.0.113.60', PUB)]),
          json.dumps([rec('de1559.nordvpn.com', 'berlin.de.wg.nordhold.net', PUB)]),
          json.dumps([rec('de1559.nordvpn.com', '203.0.113.59', PUB, 'openvpn_tcp')]),
          json.dumps({'error': 'x'}), '[]', '{}', 'not json', None]
PROOF_CASES = [{'input': t, 'out': ov_proof.verify(POOL_SRV, t)} for t in PROOFS]
PROOF_CASES.append({'input': PROOFS[0], 'server': dict(POOL_SRV, proposed_host='berlin.de.wg.nordhold.net'),
                    'out': ov_proof.verify(dict(POOL_SRV, proposed_host='berlin.de.wg.nordhold.net'), PROOFS[0])})
M_APPLIED = ov_proof.apply(MODEL_POOL, 's4', '203.0.113.59')
PROOF_MODEL = {
    'candidates': ov_proof.candidates(MODEL_POOL), 'candidates_after': ov_proof.candidates(M_APPLIED),
    'url': ov_proof.query_url('https://api.nordvpn.com/v1/servers', 'de1559.nordvpn.com'),
    'url_bad': ov_proof.query_url('https://x', 'berlin.de.wg.nordhold.net'),
    'applied': M_APPLIED, 'ok': ov_proof.mark_ok(M_APPLIED, 's4'), 'reverted': ov_proof.revert(M_APPLIED, 's4'),
    'refused': ov_proof.refuse(MODEL_POOL, 's4', 'key'),
    'duplicate': ov_proof.apply(MODEL_POOL, 's4', MODEL_POOL['servers'][1]['host']) if MODEL_POOL['servers'][1]['pub'] ==
    PUB else ov_proof.apply(MODEL_POOL, 's4', '203.0.113.59'),
}

# dns + provider ---------------------------------------------------------------------------------------------------------
M_NODNS = copy.deepcopy(MODEL)
for i in M_NODNS['identities']:
    i['dns'] = []
DNS = {'servers': ov_dns.servers(MODEL, ['1.1.1.1']), 'text': ov_dns.servers_text(MODEL, ['1.1.1.1']),
       'text_default': ov_dns.servers_text(M_NODNS, ['1.1.1.1', 'bad', '9.9.9.9']),
       'conf': ov_dns.conf_text(5358, '/var/run/homensai-ov/dns-servers'), 'devs': ov_dns.pair_devs(MODEL)}
# a13-129: the upstream lines move from the servers-file into the configuration (read while dnsmasq is still root)
_SPLIT_IN = ov_dns.servers_text(MODEL, ['1.1.1.1'], ['b.example.com', 'a.example.com'], 5357, {'t9': 'ovo53'})
DNS['split'] = list(ov_dns.split_upstream(_SPLIT_IN))
DNS['conf_up'] = ov_dns.conf_text(5358, '/var/run/homensai-ov/dns-servers', ['br-guest'], DNS['split'][0] + ['bad', 7])
PROVIDERS = [[n, h] for n, h in (('de1554.nordvpn.com', None), (None, 'berlin.de.wg.nordhold.net'),
                                 ('Office', 'vpn.example.net'), (None, '.wg.nordhold.net'), ('X', 'DE12.NORDVPN.COM'),
                                 (None, None))]


def build():
    return {
        '_about': 'Shared cases of the own VPN module stage F2 (controller, plans, kernel, proof, DNS, provider). '
                  'Generated by gen_ov_cases_f2.py - do not edit by hand.',
        'model': MODEL, 'model_cost': MODEL_COST, 'model_pool': MODEL_POOL, 'model_nodns': M_NODNS,
        'ctl': [dict(s, out=ctl_run(s)) for s in CTL_SEQS],
        'plans': PLANS, 'restarts': [dict(r, out=ov_plan.restart_steps(r['peer'], r['seconds'])) for r in RESTARTS],
        'nft': NFT, 'desired_opts': D1, 'closed_opts': ov_exec.closed(D1),
        'kernel': KERNEL, 'meta_text': META_TEXT, 'rules': {'input': RULES, 'out': ov_kernel.parse_rules(RULES)},
        'proof': PROOF_CASES, 'proof_server': POOL_SRV, 'proof_model': PROOF_MODEL,
        'dns': DNS, 'providers': [{'input': p, 'out': ov_import.provider_of(*p)} for p in PROVIDERS],
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_f2.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_f2.json: %d ctl, %d plans, %d kernel, %d proof' % (len(data['ctl']), len(data['plans']),
                                                                       len(data['kernel']), len(data['proof'])))
