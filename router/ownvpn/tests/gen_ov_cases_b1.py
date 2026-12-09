# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_b1.json: the shared cases of stage Б part 1 (phase Ф4):
- the mode gate of the product setting (ov_mode.allowed: OFF by default, the confirmed warning version);
- the OpenVPN members of the controller (ovpn_members / is_ovpn / alive_devs / switch_refused VPN-OWN-131);
- the ovoN addresses (ov_mode.ovpn_addr) -> desired opts 'ovpn_addr' -> the conntrack cleanup of the ovoN NAT address
  when the pair returns from OpenVPN to WG (the open item of stage Г);
- the executor as a HOT RESERVE (ov_ovrun.Tunnel with table None): connected and probed, no channel route touched;
- stage B part 2: the ASYNCHRONOUS executor job (Tunnel.begin / poll / switch(wait=False), generation numbers) and the
  controller's pending action held / resolved by it (ov_ctl.hold_pending / resolve_pending).
The Python modules are the reference; ov_driver_b1.lua replays it on the Lua twin. Fictitious hosts/keys only.
Run: python router/ownvpn/tests/gen_ov_cases_b1.py   (rewrites ov_cases_b1.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_g3 as G3  # noqa: E402
import ov_ctl as CT  # noqa: E402
import ov_mode as M  # noqa: E402
import ov_model as MD  # noqa: E402
import ov_ovrun as R  # noqa: E402
import ov_plan as PL  # noqa: E402

ALLOWED = [None, {}, {'full_control': False, 'full_control_consent': 1}, {'full_control': True},
           {'full_control': True, 'full_control_consent': 0}, {'full_control': True, 'full_control_consent': 2},
           {'full_control': True, 'full_control_consent': True}, {'full_control': True, 'full_control_consent': '1'},
           {'full_control': 'yes', 'full_control_consent': 1}, {'full_control': True, 'full_control_consent': 1}]
CHECKS = [{}, {'v1': {'dev': 'ovo1', 'verdict': 'alive', 'code': None}},
          {'v1': {'dev': 'ovo51', 'verdict': 'dead', 'code': 'VPN-OWN-118'}},
          {'v1': {'dev': None, 'verdict': 'alive'}}, {'v1': {'dev': 'ovw1', 'verdict': 'alive'}},
          {'v1': {'dev': 'ovo51', 'verdict': 'alive'}, 'v2': {'dev': 'ovo2', 'verdict': 'alive'}}]
ADDR = [json.dumps([{'ifname': 'lo', 'addr_info': [{'family': 'inet', 'local': '127.0.0.1', 'prefixlen': 8}]},
                    {'ifname': 'ovo1', 'addr_info': [{'family': 'inet', 'local': '10.8.0.6', 'prefixlen': 24},
                                                     {'family': 'inet6', 'local': 'fe80::1', 'prefixlen': 64}]},
                    {'ifname': 'ovo51', 'addr_info': []},
                    {'ifname': 'ovw1', 'addr_info': [{'family': 'inet', 'local': '10.5.0.2', 'prefixlen': 32}]},
                    {'ifname': 'ovo2', 'addr_info': [{'family': 'inet', 'local': '10.9.0.2', 'prefixlen': 'x'}]}]),
        '', 'not json', '{"ifname": "ovo1"}', '[1, null, {"ifname": 5}]']
OA = {'ovo1': ['10.8.0.6/24'], 'ovo7': ['10.7.0.2/24'], 'ovo51': [], 'bad': 'x'}
DESIRED = [
    {'name': 'ovpn-active-addr', 'model': 'pair-ov', 'opts': {'ovpn_dev': {'v1': 'ovo1'}, 'ovpn_addr': OA}},
    {'name': 'wg-active-addr', 'model': 'pair', 'opts': {'ovpn_addr': OA}},
    {'name': 'wg-active-addr-same-as-wg', 'model': 'pair', 'opts': {'ovpn_addr': {'ovo1': ['10.5.0.2/32']}}},
    {'name': 'wg-active-no-conntrack', 'model': 'pair', 'opts': {'ovpn_addr': OA, 'conntrack': False}},
    {'name': 'wg-active', 'model': 'pair', 'opts': {}},
]
RESERVE = [
    {'name': 'reserve-connect-check-down', 'script': {'wait': [G3.UP], 'probe': [True, True]},
     'ops': [['connect', 0, 1000], ['check'], ['down']]},
    {'name': 'reserve-switch-mbb', 'script': {'wait': [G3.UP, G3.UP], 'probe': [True, True]},
     'ops': [['connect', 0, 1000], ['switch', 1100]]},
    {'name': 'reserve-probe-fail-hold', 'script': {'wait': [G3.UP], 'probe': [False], 'wan_up': True},
     'ops': [['connect', 0, 1000]]},
]
MODELS = {'pair': G3.MODEL, 'pair-ov': G3.M_OV}
PEND = ['pending', None]
START_FAIL = R.C('OWN-OVPN-RUN-NO-SOCKET')
# stage B part 2: the executor job over the scripted I/O ('poll' answers; past the end = still connecting)
ASYNC = [
    {'name': 'async-first-start-ok', 'table': G3.TABLE, 'script': {'poll': [PEND, G3.UP], 'probe': [True, True]},
     'ops': [['begin', 0, 1000], ['poll', 1001], ['poll', 1002], ['check'], ['poll', 1003]]},
    {'name': 'async-reserve-ok', 'table': None, 'script': {'poll': [G3.UP], 'probe': [True]},
     'ops': [['switch_async', 1000], ['poll', 1001]]},
    {'name': 'async-timeout-hold', 'table': G3.TABLE, 'script': {'wan_up': True},
     'ops': [['begin', 0, 1000], ['poll', 1010], ['poll', 1029], ['poll', 1031], ['begin', 0, 1032]]},
    {'name': 'async-tls-hold', 'table': G3.TABLE, 'script': {'poll': [G3.TLS], 'wan_up': True},
     'ops': [['begin', 0, 1000], ['poll', 1001]]},
    {'name': 'async-auth-pause', 'table': G3.TABLE, 'script': {'poll': [G3.AUTH]},
     'ops': [['begin', 0, 1000], ['poll', 1001], ['begin', 0, 1002]]},
    {'name': 'async-busy', 'table': G3.TABLE, 'script': {},
     'ops': [['begin', 0, 1000], ['begin', 1, 1001], ['switch_async', 1002]]},
    {'name': 'async-down-cancels', 'table': G3.TABLE, 'script': {'poll': [G3.UP]},
     'ops': [['begin', 0, 1000], ['down'], ['poll', 1001], ['begin', 0, 1002]]},
    {'name': 'async-mbb-switch', 'table': G3.TABLE, 'script': {'wait': [G3.UP], 'poll': [PEND, G3.UP],
                                                                'probe': [True, True, True, True], 'stop': [[True, 1.1]]},
     'ops': [['connect', 0, 1000], ['switch_async', 1100], ['check'], ['poll', 1101], ['poll', 1102], ['check']]},
    {'name': 'async-start-fail', 'table': G3.TABLE, 'script': {'start': {'ovo1': START_FAIL}},
     'ops': [['begin', 0, 1000], ['poll', 1001]]},
    {'name': 'async-probe-fail', 'table': G3.TABLE, 'script': {'poll': [G3.UP], 'probe': [False], 'wan_up': True},
     'ops': [['begin', 0, 1000], ['poll', 1001]]},
]
ACT = {'do': 'restart', 'tunnel': 'v1', 'server': None, 'code': 'VPN-OWN-001'}
PENDING = [
    {'name': 'hold-then-ok', 'ops': [['start', 1000], ['hold', 'v1', 1020], ['resolve', 'v1', True, 1025]]},
    {'name': 'hold-then-fail', 'ops': [['start', 1000], ['hold', 'v1', 1020], ['resolve', 'v1', False, 1031]]},
    {'name': 'resolve-wan-down', 'ops': [['start', 1000], ['resolve', 'v1', None, 1005]]},
    {'name': 'no-pending', 'ops': [['hold', 'v1', 1000], ['resolve', 'v1', True, 1001]]},
    {'name': 'other-tunnel', 'ops': [['start', 1000], ['hold', 't2', 1020], ['resolve', 't2', True, 1021]]},
]


def desired_cases():
    return [dict(c, out=MD.desired(MODELS[c['model']], None, c['opts'])) for c in DESIRED]


def plan_cases(ds):
    by = {c['name']: c['out'] for c in ds}
    seq = [('ovpn-to-wg-conntrack', 'ovpn-active-addr', 'wg-active-addr'),
           ('ovpn-to-wg-same-address-kept', 'ovpn-active-addr', 'wg-active-addr-same-as-wg'),
           ('ovpn-to-wg-setting-off', 'ovpn-active-addr', 'wg-active-no-conntrack'),
           ('ovpn-to-wg-no-address-known', 'ovpn-active-addr', 'wg-active')]
    out = []
    for name, a, b in seq:
        o = G3.obs_of(by[a])
        out.append({'name': name, 'desired': by[b], 'observed': o, 'out': PL.build(by[b], o)})
    return out


def reserve_run(case):
    io = R.FakeIO(case['script'])
    t = R.Tunnel(G3.ENTRY, None, None, G3.RUN, G3.TARGET, io=io, cfg={'stops': {'rules': G3.NO_GAP}})  # a12-82 (see G3.NO_GAP)
    out = []
    for op in case['ops']:
        if op[0] == 'connect':
            out.append(t.connect(op[1], op[2]))
        elif op[0] == 'switch':
            out.append(t.switch(op[1]))
        elif op[0] == 'check':
            out.append(list(t.check()))
        elif op[0] == 'down':
            t.down()
            out.append(None)
    return {'out': out, 'trace': io.trace, 'st': t.st, 'dev': t.dev, 'idx': t.idx, 'procs': sorted(t.procs)}


def async_run(case):
    io = R.FakeIO(case['script'])
    t = R.Tunnel(G3.ENTRY, case['table'], None, G3.RUN, G3.TARGET, io=io, cfg={'stops': {'rules': G3.NO_GAP}})
    out = []
    for op in case['ops']:
        if op[0] == 'begin':
            out.append(t.begin(op[1], op[2]))
        elif op[0] == 'poll':
            out.append(t.poll(op[1]))
        elif op[0] == 'switch_async':
            out.append(t.switch(op[1], wait=False))
        elif op[0] == 'connect':
            out.append(t.connect(op[1], op[2]))
        elif op[0] == 'check':
            out.append(list(t.check()))
        elif op[0] == 'down':
            t.down()
            out.append(None)
    return {'out': out, 'trace': io.trace, 'st': t.st, 'dev': t.dev, 'idx': t.idx, 'procs': sorted(t.procs),
            'gen': t.gen, 'job': t.job is not None}


def pending_run(case):
    st, out = None, []
    for op in case['ops']:
        if op[0] == 'start':
            st = CT.start_pending(st, ACT, op[1])
            out.append(None)
        elif op[0] == 'hold':
            st = CT.hold_pending(st, op[1], op[2])
            out.append(None)
        elif op[0] == 'resolve':
            st, r = CT.resolve_pending(st, op[1], op[2], op[3])
            out.append(r)
        out.append(st['pending'])
    return {'out': out, 'gen': st['gen'], 'att': st['att']}


def build():
    ds = desired_cases()
    m = G3.MODEL
    return {
        'allowed_in': ALLOWED, 'allowed': [M.allowed(s) for s in ALLOWED],
        'warning_version': M.WARNING_VERSION, 'warning': M.WARNING,
        'models': MODELS,
        'members': {k: [e['id'] for e in M.ovpn_members(v)] for k, v in sorted(MODELS.items())},
        'is_ovpn': [M.is_ovpn(m, x) for x in ('t1', 'v1', 't2', 'nope')],
        'checks_in': CHECKS, 'alive': [M.alive_devs(c) for c in CHECKS],
        'refused': [M.switch_refused(m, tid, M.alive_devs(c)) for tid in ('v1', 't1') for c in CHECKS],
        'addr_in': ADDR, 'addr': [M.ovpn_addr(t) for t in ADDR],
        'desired': ds, 'plans': plan_cases(ds),
        'entry': G3.ENTRY, 'run': G3.RUN, 'target': G3.TARGET,
        'reserve': [dict(c, out=reserve_run(c)) for c in RESERVE],
        'async': [dict(c, out=async_run(c)) for c in ASYNC], 'act': ACT,
        'pending': [dict(c, out=pending_run(c)) for c in PENDING],
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_b1.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                           encoding='utf-8', newline='\n')
    print('ov_cases_b1.json: %d allowed, %d desired, %d plans, %d reserve, %d async, %d pending' % (
        len(data['allowed']), len(data['desired']), len(data['plans']), len(data['reserve']), len(data['async']),
        len(data['pending'])))
