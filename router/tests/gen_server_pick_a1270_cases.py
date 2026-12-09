# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-70: writes router/tests/server_pick_a1270_cases.json - the shared cases of the -70 parts of server_pick (the Python
twin is the reference; lua/test_server_pick_a1270.lua must give the same): txrx_verdict (whitepaper §6.5), clock_trusted (T4),
probe_detail (the 12 s probe's nft counter line), the AUTH_FAILED memory (auth_decide / rejected / account_until in one
sequence), account_sessions and account_text. Run: python router/tests/gen_server_pick_a1270_cases.py"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import server_pick as S  # noqa: E402

TXRX = [
    ('rx grew over 15 s: alive', {'rx': 1000, 'tx': 5000, 't': 100}, {'rx': 1100, 'tx': 9000, 't': 115}),
    ('tx grew 5000 B, rx flat 20 s: broken', {'rx': 1000, 'tx': 4000, 't': 980}, {'rx': 1000, 'tx': 9000, 't': 1000}),
    ('only keepalives (64 B in 20 s): unknown', {'rx': 1000, 'tx': 4000, 't': 980}, {'rx': 1000, 'tx': 4064, 't': 1000}),
    ('allowance edge: 128 B in 20 s (32*(2+2)) is not broken', {'rx': 5, 'tx': 0, 't': 0}, {'rx': 5, 'tx': 128, 't': 20}),
    ('allowance edge: 129 B in 20 s is broken', {'rx': 5, 'tx': 0, 't': 0}, {'rx': 5, 'tx': 129, 't': 20}),
    ('14 s apart: unknown (too short)', {'rx': 1, 'tx': 1, 't': 0}, {'rx': 1, 'tx': 90000, 't': 14}),
    ('counter reset: unknown', {'rx': 900, 'tx': 900, 't': 0}, {'rx': 10, 'tx': 90000, 't': 30}),
    ('malformed sample: unknown', {'rx': 'x', 'tx': 1, 't': 0}, {'rx': 1, 'tx': 1, 't': 30}),
    ('missing sample: unknown', None, {'rx': 1, 'tx': 1, 't': 30}),
    ('fractional clock 15.5 s, flat rx, 1 KB sent: broken', {'rx': 7, 'tx': 0, 't': 10.25}, {'rx': 7, 'tx': 1024, 't': 25.75}),
]
CLOCK = [(True, 10), (False, 10), (False, 599.9), (False, 600), (False, None), (None, 30), (False, 86400)]
DETAIL = ['hvp w=12 cookie=3 reply=0 all=3 s=12', 'hvp w=12 cookie=0 reply=0 all=0 s=12', 'hvp w=15 cookie=- reply=- all=- s=15',
          'garbage', '', 'hvp w=12 cookie=1 reply=1 all=2 s=4', 'hvp w=123 cookie=1 reply=1 all=2 s=4', None]
# one state, the operations in order (k 3 unless given); hosts are the published addresses
AUTH_SEQ = [
    ('decide', [4192, '40354_2040', '187.13.7.92', 1000.0, 3]),
    ('rejected', [4192, 1010.0]),
    ('rejected', [4192, 1121.0]),
    ('decide', [4192, '40354_2040', '187.13.7.92', 1200.0, 3]),
    ('decide', [4192, '40354_2040', '187.13.7.92', 1400.0, 3]),
    ('rejected', [4192, 1401.0]),
    ('account_until', [1401.0]),
    ('decide', [4192, '40354_2041', '187.13.7.92', 2200.0, 3]),
    ('decide', [4192, '40354_2042', '187.13.7.227', 2300.0, 3]),
    ('account_until', [2301.0]),
    ('account_until', [4200.0]),
    ('decide', [4192, '40354_2050', None, 9000.0, '1']),
    ('decide', [4192, '40354_2051', '', 20000.0, 2]),
    ('decide', [4192, '40354_2051', '', 21900.0, 2]),
    ('rejected', [4192, 21901.0]),
    ('decide', [9231, '40354_2035', '187.40.16.108', 30000.0, 99]),
    ('decide_near', [9231, '40354_2036', '187.40.16.109', 40000.0, 3, True]),
    ('account_until', [40001.0]),
    # a12-70 NANO-A: the new-session hold is bounded (rate limit): 300 s after the 1st refusal, doubling, never past the suspicion
    ('retry_until', [40001.0]),
    ('retry_until', [40299.0]),
    ('retry_until', [40300.0]),
    ('decide_near', [9231, '40354_2037', '187.40.16.110', 40400.0, 3, True]),
    ('retry_until', [40999.0]),
    ('retry_until', [41001.0]),
    ('account_until', [41001.0]),
]
BUDGET = [(None, None), (5, 10), ('5', '10'), (0, 0), (51, 99), (True, 'x'), (-1, 1.5), (50, 50)]
UCI = {'route_policy': {'a': {'enabled': '1'}, 'b': {'enabled': '0'}},
       'wireguard': {'group_10004': {'group_name': 'NordVPN'}}, 'ovpnclient': {'group_40354': {'group_name': 'NordVPN'}}}
TUNNELS = [{'section': 'a', 'tunnel_id': 1, 'protocol': 'wireguard', 'group_id': '10004'},
           {'section': 'c', 'tunnel_id': 2, 'protocol': 'openvpn', 'group_id': '40354'},
           {'section': 'b', 'tunnel_id': 3, 'protocol': 'openvpn', 'group_id': '40354'},
           {'section': 'd', 'tunnel_id': 4, 'protocol': 'openvpn', 'group_id': '777'}]


def main():
    out = {'txrx': [{'name': n, 'before': b, 'after': a, 'expect': S.txrx_verdict(b, a)} for n, b, a in TXRX],
           'clock': [{'synced': s, 'uptime': u, 'expect': S.clock_trusted(s, u)} for s, u in CLOCK],
           'probe_detail': [{'text': x, 'expect': S.probe_detail(x)} for x in DETAIL]}
    state, seq = {}, []
    for op, args in AUTH_SEQ:
        if op in ('decide', 'decide_near'):
            got = list(S.auth_decide(state, *args))
        elif op == 'rejected':
            got = S.rejected(state, *args)
        elif op == 'retry_until':
            got = S.account_retry_until(state, *args)
        else:
            got = S.account_until(state, *args)
        seq.append({'op': op, 'args': args, 'expect': got})
    out['auth'] = seq
    base = S.account_sessions(UCI, TUNNELS)
    out['budget'] = []
    for other, limit in BUDGET:
        rows = S.with_budget([dict(a) for a in base], other, limit)
        out['budget'].append({'other': other, 'limit': limit, 'expect': rows,
                              'full': [S.budget_full(r) for r in rows], 'full2': [S.budget_full(r, 2) for r in rows], 'near': [S.budget_near(r) for r in rows]})
    out['account_sessions'] = [{'uci': UCI, 'tunnels': TUNNELS, 'expect': S.account_sessions(UCI, TUNNELS)}]
    limit = {'code': S.ACCOUNT_LIMIT, 'since': 2300.0, 'until': 4100.0, 'hosts': ['187.13.7.227', '187.13.7.92']}
    accounts = S.account_sessions(UCI, TUNNELS)
    out['account_text'] = [{'limit': limit, 'accounts': accounts, 'lang': lang, 'expect': S.account_text(limit, accounts, lang)}
                           for lang in ('ru', 'en', None)]
    (HERE / 'server_pick_a1270_cases.json').write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
