# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_g3.json: the shared cases of stage G part 3 (phase F6):
- the soft hold of a host after a NON-password failure (ov_ovpn.soft_failed / wan_restored / may_try VPN-OWN-127);
- the two devices of an OpenVPN tunnel (ov_ovprof.devs / mbb_dev);
- the OpenVPN executor (ov_ovrun.Tunnel) over a scripted I/O (FakeIO): every call traced, the same on both twins;
- kind 'ovpn' in channels: the GL import with a WG primary + an OpenVPN reserve (the product's pair), ov_model.desired
  with opts 'ovpn_dev', the ov_plan of the pair switch WG -> OpenVPN -> WG, ov_kernel.parse_routes on an ovoN route.
The Python modules are the reference; ov_driver_g3.lua replays it on the Lua twin. Fictitious hosts/keys only.
Run: python router/ownvpn/tests/gen_ov_cases_g3.py   (rewrites ov_cases_g3.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G1  # noqa: E402
import gen_ov_cases_g2 as G2  # noqa: E402
import ov_import as I  # noqa: E402
import ov_kernel as K  # noqa: E402
import ov_model as MD  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
import ov_ovrun as R  # noqa: E402
import ov_plan as PL  # noqa: E402

C = O.C
H1, H2, H3 = '203.0.113.10', '203.0.113.11', '203.0.113.12'
SOFT = [
    {'name': 'repeats-60-120-300-300', 'cfg': {'soft_backoff': [60, 120, 300]}, 'ops': [['soft', H1, 1000], ['may', H1, 1010], ['soft', H1, 1070],
                                               ['soft', H1, 1200], ['soft', H1, 1600], ['may', H2, 1600]]},
    {'name': 'default-host-excluded-30-min-like-product', 'ops': [['soft', H1, 1000], ['may', H1, 1500], ['may', H1, 2799], ['may', H1, 2801], ['soft', H1, 2900], ['may', H1, 4600]]},
    # a12-112 (owner 30.11 ~18:50): the default hold of a failed host is 180 s (setting ovpn_fail_hold), no longer 30 min
    {'name': 'default-host-held-180-s', 'ops': [['soft', H1, 1000], ['may', H1, 1179], ['may', H1, 1180]]},
    {'name': 'window-resets', 'cfg': {'soft_backoff': [60, 120, 300]}, 'ops': [['soft', H1, 1000], ['soft', H1, 2000]]},
    {'name': 'wan-down-no-hold', 'ops': [['soft_wan_down', H1, 1000], ['may', H1, 1001]]},
    {'name': 'wan-restored-clears', 'cfg': {'soft_backoff': [60, 120, 300]}, 'ops': [['soft', H1, 1000], ['soft', H2, 1000], ['wan_restored'],
                                            ['may', H1, 1001]]},
    # a12-96 (review O1-01): only the records made since the WAN-down verdict minus WAN_GRACE are forgiven, an older one stays
    {'name': 'wan-restored-keeps-before', 'cfg': {'soft_backoff': [60, 120, 300]},
     'ops': [['soft', H1, 1000], ['soft', H2, 1100], ['wan_restored', 1090], ['may', H1, 1101], ['may', H2, 1101]]},
    {'name': 'connected-clears-host', 'ops': [['soft', H1, 1000], ['soft', H2, 1000], ['connected', H1],
                                              ['may', H1, 1001], ['may', H2, 1001]]},
    {'name': 'cfg-backoff', 'cfg': {'soft_backoff': [5, 10], 'soft_window': 100},
     'ops': [['soft', H1, 1000], ['soft', H1, 1010], ['soft', H1, 1020], ['soft', H1, 1200]]},
    {'name': 'cfg-bad-kept-default', 'cfg': {'soft_backoff': [0, -1], 'soft_window': 'x'}, 'ops': [['soft', H1, 1000]]},
    {'name': 'auth-pause-wins-over-hold', 'ops': [['soft', H1, 1000], ['auth', H1, 1001], ['may', H1, 1002]]},
]


def soft_run(case):
    st, out, cfg = {}, [], case.get('cfg')
    for op in case['ops']:
        k = op[0]
        if k == 'soft':
            st, pol = O.soft_failed(st, op[1], op[2], cfg, {'wan_up': True})
            out.append(pol)
        elif k == 'soft_wan_down':
            st, pol = O.soft_failed(st, op[1], op[2], cfg, {'wan_up': False})
            out.append(pol)
        elif k == 'may':
            out.append(list(O.may_try(st, op[1], op[2], cfg)))
        elif k == 'wan_restored':
            st = O.wan_restored(st, op[1] if len(op) > 1 else None)
            out.append(None)
        elif k == 'connected':
            st = O.connected(st, op[1])
            out.append(None)
        elif k == 'auth':
            st, pol = O.auth_failed(st, op[1], op[2], cfg)
            out.append(pol)
    return {'out': out, 'st': st}


ENTRY = P.describe(P.parse_profile(G2.PROFILES[2]['text'])[0], 'v1', 'ovo1')  # 3 servers: .10 udp, .11 tcp, .12 udp
DEVS = [ENTRY, dict(ENTRY, dev='ovo49'), dict(ENTRY, dev='ovo50'), dict(ENTRY, dev='tun0'), None]
MBB = [[ENTRY, []], [ENTRY, ['ovo1']], [ENTRY, ['ovo1', 'ovo51']], [ENTRY, ['ovo51']]]

UP = ['up', {'code': C('OWN-OVPN-CONNECTED')}]
TLS = ['down', {'code': C('OWN-OVPN-TLS-ERROR'), 'decide': True}]
SILENT = ['down', None]
AUTH = ['auth', {'code': C('OWN-OVPN-AUTH-FAILED'), 'auth': True, 'decide': True}]
RUN = '/var/run/homensai-ov'
TABLE = 5202
TARGET = '198.51.100.1'
PROBE_ADD_1 = ' '.join(P.probe_steps('ovo1')['add'][1])
TUNNELS = [
    {'name': 'first-start-ok', 'script': {'wait': [UP], 'probe': [True]}, 'ops': [['connect', 0, 1000]]},
    {'name': 'mbb-switch-ok', 'script': {'wait': [UP, UP], 'probe': [True, True], 'stop': [[True, 1.2]]},
     'ops': [['connect', 0, 1000], ['switch', 1100]]},
    {'name': 'mbb-switch-old-needs-kill', 'script': {'wait': [UP, UP], 'probe': [True, True], 'stop': [[False, 3.0]]},
     'ops': [['connect', 0, 1000], ['switch', 1100], ['connect', 0, 1120]]},
    {'name': 'tls-hold-repeats', 'cfg': {'soft_backoff': [60, 120, 300], 'later_gap': 0}, 'script': {'wait': [TLS, TLS, TLS, SILENT]},
     'ops': [['connect', 0, 1000], ['connect', 0, 1010], ['connect', 0, 1070], ['connect', 0, 1200],
             ['connect', 0, 1600]]},
    {'name': 'wan-down-no-hold', 'script': {'wait': [TLS, UP], 'probe': [True], 'wan_up': False},
     'ops': [['connect', 0, 1000], ['connect', 0, 1001]]},
    {'name': 'probe-fail-hold', 'script': {'wait': [UP], 'probe': [False]}, 'ops': [['connect', 0, 1000]]},
    {'name': 'auth-pause', 'script': {'wait': [AUTH]}, 'ops': [['connect', 0, 1000], ['connect', 0, 1001]]},
    {'name': 'switch-skips-held-host', 'script': {'wait': [UP, TLS, UP], 'probe': [True, True],
                                                   'tick': [{'alive': True}]},
     'ops': [['connect', 0, 1000], ['switch', 1100], ['switch', 1110], ['check']]},
    {'name': 'cmd-fail', 'script': {'wait': [UP], 'cmd_fail': [PROBE_ADD_1]}, 'ops': [['connect', 0, 1000]]},
    {'name': 'start-fail', 'script': {'start': {'ovo1': C('OWN-OVPN-RUN-NO-SOCKET')}}, 'ops': [['connect', 0, 1000]]},
    {'name': 'down-after-switch', 'script': {'wait': [UP, UP], 'probe': [True, True]},
     'ops': [['connect', 0, 1000], ['switch', 1100], ['down'], ['check']]},
    {'name': 'wan-restored-clears', 'script': {'wait': [TLS, UP], 'probe': [True], 'wan_up': True},
     'ops': [['connect', 0, 1000], ['wan_restored'], ['connect', 0, 1010]]},
    {'name': 'wan-restored-keeps-before-outage', 'script': {'wait': [TLS, UP], 'probe': [True], 'wan_up': True},
     'ops': [['connect', 0, 1000], ['wan_restored', 1500], ['connect', 0, 1010]]},  # a12-96 O1-01: the TLS record of 1000 stays
    {'name': 'check-dead-process', 'script': {'wait': [UP], 'probe': [True], 'tick': [{'alive': True}],
                                              'dead': [True]},
     'ops': [['connect', 0, 1000], ['check']]},
    {'name': 'check-dead-after-3-probes', 'script': {'wait': [UP], 'probe': [True, False, False, False]},
     'ops': [['connect', 0, 1000], ['check'], ['check'], ['check']]},
]


# a12-82: these executor cases test the plan, the holds and the liveness; the account's login gap / unclean pause (several starts within
# seconds here) have their own cases (tests/test_ov_logins.py, ov_cases_logins.json)
NO_GAP = {'ovpn_login_gap': False, 'ovpn_unclean_pause': False}


def eff_cfg(case):
    return dict(case.get('cfg') or {}, stops={'rules': NO_GAP})


def tunnel_run(case):
    io = R.FakeIO(case['script'])
    t = R.Tunnel(ENTRY, TABLE, None, RUN, TARGET, io=io, cfg=eff_cfg(case))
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
        elif op[0] == 'wan_restored':
            t.wan_restored(None, op[1] if len(op) > 1 else None)
            out.append(None)
    return {'out': out, 'trace': io.trace, 'st': t.st, 'dev': t.dev, 'idx': t.idx, 'procs': sorted(t.procs)}


# the product's pair: WG primary (wgclient1) + OpenVPN reserve (ovpnclient1 '1_2'), a WG lane (wgclient2)
GL_OC = "ovpnclient.1_2=clients\novpnclient.1_2.username='example-user'\novpnclient.1_2.password='fake-gl-word'\n"
TEXTS = dict(G1.TEXTS, ovpnclient=GL_OC, ovpn_profiles={'1_2': G2.PROFILES[0]['text']})
# an OpenVPN lane too (the rule r3 of the lane goes through ovpnclient1 instead of wgclient2)
TEXTS_LANE = dict(TEXTS, route_policy=G1.TEXTS['route_policy'].replace("route_policy.r3.via='wgclient2'",
                                                                        "route_policy.r3.via='ovpnclient1'"))
MODEL, _ = I.import_gl(TEXTS)
MODEL_LANE, _ = I.import_gl(TEXTS_LANE)
M_OV, _ = MD.switch_member(MODEL, 'c1', 'v1')
DESIRED = [
    {'name': 'wg-active', 'model': 'pair', 'opts': {}},
    {'name': 'ovpn-active-on-ovo1', 'model': 'pair-ov', 'opts': {'ovpn_dev': {'v1': 'ovo1'}}},
    {'name': 'ovpn-active-on-twin', 'model': 'pair-ov', 'opts': {'ovpn_dev': {'v1': 'ovo51'}}},
    {'name': 'ovpn-active-not-up', 'model': 'pair-ov', 'opts': {}},
    {'name': 'ovpn-active-foreign-dev', 'model': 'pair-ov', 'opts': {'ovpn_dev': {'v1': 'ovo7'}}},
    {'name': 'ovpn-lane', 'model': 'lane', 'opts': {'ovpn_dev': {'v1': 'ovo51'}}},
    # a13-127 (owner 05.12 «да», MT6000 20:44): the lane rides the pair's OpenVPN v1; v1 not up -> the lane follows the pair's carrier (VPN-OWN-705)
    {'name': 'ovpn-lane-follows-pair', 'model': 'lane', 'opts': {}},
    {'name': 'ovpn-lane-follow-off', 'model': 'lane', 'opts': {'lane_follow_pair': False}},
]
MODELS = {'pair': MODEL, 'pair-ov': M_OV, 'lane': MODEL_LANE}


def obs_of(d):
    o = PL.after(d)
    o['routes'] = [{'table': r['table'], 'dev': r['dev']} for r in o['routes']]
    return o


def desired_cases():
    out = []
    for c in DESIRED:
        out.append(dict(c, out=MD.desired(MODELS[c['model']], None, c['opts'])))
    return out


def plan_cases(ds):
    by = {c['name']: c['out'] for c in ds}
    seq = [('wg-to-ovpn', 'wg-active', 'ovpn-active-on-ovo1'), ('ovpn-mbb-seen', 'ovpn-active-on-ovo1',
                                                                 'ovpn-active-on-twin'),
           ('ovpn-to-wg', 'ovpn-active-on-twin', 'wg-active'), ('ovpn-not-up-keeps-route', 'wg-active',
                                                                 'ovpn-active-not-up')]
    out = []
    for name, a, b in seq:
        o = obs_of(by[a])
        out.append({'name': name, 'desired': by[b], 'observed': o, 'out': PL.build(by[b], o)})
    return out


ROUTES_JSON = json.dumps([{'dst': 'default', 'dev': 'ovo51', 'table': 5201, 'scope': 'link'},
                          {'dst': 'default', 'dev': 'ovo1', 'table': 5202, 'protocol': '199', 'scope': 'link'},
                          {'dst': 'default', 'dev': 'tun0', 'table': 5203, 'scope': 'link'}])


def build():
    ds = desired_cases()
    return {
        'soft': [dict(c, out=soft_run(c)) for c in SOFT],
        'entry': ENTRY,
        'devs': [P.devs(e) for e in DEVS], 'devs_in': DEVS,
        'mbb': [P.mbb_dev(e, u) for e, u in MBB], 'mbb_in': MBB,
        'tunnels': [dict(c, cfg=eff_cfg(c), out=tunnel_run(c)) for c in TUNNELS],
        'run': RUN, 'table': TABLE, 'target': TARGET,
        'imports': [{'name': 'wg-primary-ovpn-reserve', 'texts': TEXTS, 'out': list(I.import_gl(TEXTS))},
                    {'name': 'ovpn-lane', 'texts': TEXTS_LANE, 'out': list(I.import_gl(TEXTS_LANE))}],
        'models': MODELS,
        'desired': ds,
        'plans': plan_cases(ds),
        'routes_json': ROUTES_JSON, 'routes': list(K.parse_routes(ROUTES_JSON)),
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_g3.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                           encoding='utf-8', newline='\n')
    print('ov_cases_g3.json: %d soft, %d tunnels, %d desired, %d plans' % (
        len(data['soft']), len(data['tunnels']), len(data['desired']), len(data['plans'])))
