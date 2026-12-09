# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_a.json: the shared cases of stage A (22.11 research: PROTOCOL-CODE-LESSONS T1-T12,
PROTOCOL-DOCS-LESSONS R1-R11, VPN-CLIENTS-CODE-LESSONS №1-22): ov_health (monotonic handshake age, clock jump / NTP,
passive liveness, tx without rx, tick-late watchdog, hot standby health, endpoint counters, jitter, MTU), ov_ctl (two WG
thresholds, cookie, no penalty, key/account check, session budget, storm guard, probation, generations, jitter), ov_plan
(remove + add, keepalive, IPv4 only, raw chain, MSS, mark guard, proto), ov_kernel (foreign routes / marks, endpoint
hosts, transfer), ov_proof (whole answer, suitable server), ov_gate (mark conflict). The Python modules are the reference;
tests/ov_driver_a.lua replays every input on the Lua twin and test_ov_a.py compares. Fictitious keys only.
Run: python router/ownvpn/tests/gen_ov_cases_a.py   (rewrites ov_cases_a.json; review the diff)."""
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import gen_ov_cases_f2 as F2  # noqa: E402
import gen_ov_cases_f3 as F3  # noqa: E402
import ov_ctl  # noqa: E402
import ov_gate  # noqa: E402
import ov_health  # noqa: E402
import ov_kernel  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_proof  # noqa: E402

K = G.fake_key
MODEL = G.model_of(1)  # pair t1 (i1) + t2 (i2)
F, T = False, True

# health -----------------------------------------------------------------------------------------------------------------
P1 = K('pubH1')


def peer(hs, rx, tx, pub=P1):
    return {'pub': pub, 'hs': hs, 'rx': rx, 'tx': tx}


# [now, wall, synced, peers]
HEALTH_SEQS = [
    {'name': 'monotonic-age-and-passive-rx', 'ticks': [
        [10, 1000010, True, {'t1': peer(1000000, 100, 100)}],      # first sight, synced: wall age converted once (10 s)
        [11, 1000011, True, {'t1': peer(1000000, 180, 150)}],      # rx grew
        [12, 1000012, True, {'t1': peer(1000000, 180, 200)}],      # tx without rx starts
        [13, 999000, True, {'t1': peer(1000000, 180, 260)}],       # wall jumped back 1013 s: no penalty window
        [14, 999001, True, {'t1': peer(999001, 180, 300)}],        # a NEW handshake with a SMALLER stamp: age 0
        [19, 999006, True, {'t1': peer(999001, 180, 350)}],
        [24, 999011, True, {'t1': peer(999001, 180, 400)}],
        [27, 999014, True, {'t1': peer(999001, 180, 420)}],        # tx without rx for 15+ s
        [30, 999017, True, {'t1': peer(999001, 500, 450)}]]},      # rx again
    # kernel-lab finding: a server that cannot hear us sends its own initiations (148 B) - rx grows, but it is no life
    {'name': 'server-initiations-are-not-life', 'ticks': [
        [1, 101, True, {'t1': peer(90, 1000, 500)}], [2, 102, True, {'t1': peer(90, 1148, 532)}],
        [3, 103, True, {'t1': peer(90, 1148, 564)}], [4, 104, True, {'t1': peer(90, 1296, 596)}],
        [5, 105, True, {'t1': peer(90, 1360, 628)}]]},
    # kernel-lab finding: a WAN outage is never «tx without rx» - the baselines restart while / after the WAN is down
    {'name': 'wan-down-resets-tx-without-rx', 'wan_down': [3, 4], 'ticks': [
        [1, 101, True, {'t1': peer(90, 100, 100)}], [2, 102, True, {'t1': peer(90, 100, 132)}],
        [3, 103, True, {'t1': peer(90, 100, 164)}], [4, 104, True, {'t1': peer(90, 100, 196)}],
        [5, 105, True, {'t1': peer(90, 100, 228)}], [6, 106, True, {'t1': peer(90, 100, 260)}]]},
    # Nano 1aa6c0ee X1: a server that answers only with cookies (64 B) - no handshake (hs 0) = no life
    {'name': 'cookie-only-server-is-not-life', 'ticks': [
        [1, 101, True, {'t1': peer(0, 0, 148)}], [2, 102, True, {'t1': peer(0, 64, 296)}],
        [3, 103, True, {'t1': peer(0, 128, 444)}]]},
    {'name': 'unsynced-first-sight-unknown-age', 'ticks': [
        [5, 500, False, {'t1': peer(400, 1, 1)}], [6, 501, False, {'t1': peer(400, 1, 1)}],
        [7, 502, True, {'t1': peer(400, 1, 1)}]]},
    {'name': 'late-tick-resets-counters', 'end_after': [0], 'ticks': [
        [10, 110, True, {'t1': peer(100, 10, 10)}], [17, 117, True, {'t1': peer(100, 20, 30)}],
        [18, 118, True, {'t1': peer(100, 30, 40)}]]},
    {'name': 'standby-aging-stale-and-new-pub', 'ticks': [
        [1, 1001, True, {'t2': peer(1000, 5, 5)}], [152, 1152, True, {'t2': peer(1000, 5, 5)}],
        [182, 1182, True, {'t2': peer(1000, 5, 5)}], [183, 1183, True, {'t2': peer(1180, 0, 0, K('pubH2'))}],
        [184, 1184, True, {'t2': peer(0, 0, 0, K('pubH2'))}]]},
]


def health_run(s):
    h, out = {}, []
    for i, (now, wall, synced, peers) in enumerate(s['ticks']):
        h, info = ov_health.track(h, now, wall, synced, peers, 1.0, i in s.get('wan_down', []))
        if i in s.get('end_after', range(len(s['ticks']))):
            h = ov_health.tick_end(h, now)
        out.append({'h': h, 'info': info})
    return out


ADJUST = [{'probes': {'t1': {'ok': False, 'rtt': None}, 't2': {'ok': True, 'rtt': 20}, 't3': False},
           'info': {'tunnels': {'t1': {'rx_grew': True, 'hs_age': 30, 'txnorx': None},
                                't2': {'rx_grew': False, 'hs_age': 3.5, 'txnorx': None},
                                't3': {'rx_grew': False, 'hs_age': None, 'txnorx': 16}}}},
          {'probes': {'t1': {'ok': False}}, 'info': {'tunnels': {'t1': {'rx_grew': False, 'txnorx': 14.9}}}},
          # stage A emergency path: the tick's rx growth predates the death (no rx DURING the failed probe) -> failure now;
          # rx during the probe -> passive alive; unknown window -> the tick's growth decides (as before)
          {'probes': {'t1': {'ok': False}, 't2': {'ok': False}, 't3': {'ok': False}},
           'info': {'tunnels': {'t1': {'rx_grew': True}, 't2': {'rx_grew': True}, 't3': {'rx_grew': True}}},
           'window': {'t1': False, 't2': True}}]
RX_WINDOW = [[100, 100], [100, 132], [100, 248], [None, 200], [100, None], [200, 100]]
RX_OF = 'ovw1\tpubA\t1000\t2000\novw3\tpubB\t48\t96\n'


def raw_json(rules):
    items = [{'metainfo': {'version': '0.9.8'}}]
    for comment, packets in rules:
        items.append({'rule': {'family': 'inet', 'table': 'homensai_ov', 'chain': 'raw', 'comment': comment,
                               'expr': [{'match': {'op': '==', 'left': {'payload': {'protocol': 'ip', 'field': 'saddr'}},
                                                   'right': '203.0.113.54'}},
                                        {'counter': {'packets': packets, 'bytes': packets * 72}}]}})
    return json.dumps({'nftables': items})


HOST = '203.0.113.54'
J0 = raw_json([('hv_ov_hs72 ' + HOST, 0), ('hv_ov_hs100 ' + HOST, 0), ('hv_ov_hsx ' + HOST, 0)])
J_COOKIE = raw_json([('hv_ov_hs72 ' + HOST, 2), ('hv_ov_hs100 ' + HOST, 0), ('hv_ov_hsx ' + HOST, 0)])
J_RESP = raw_json([('hv_ov_hs72 ' + HOST, 1), ('hv_ov_hs100 ' + HOST, 1), ('hv_ov_hsx ' + HOST, 0)])
J_OTHER = raw_json([('hv_ov_hs72 ' + HOST, 0), ('hv_ov_hs100 ' + HOST, 0), ('hv_ov_hsx ' + HOST, 4),
                    ('hv_ov_hs72 198.51.100.7', 9), ('hv_ov_spoof', 3)])
HSDIAG = [{'text': t, 'host': h} for t, h in ((J0, HOST), (J_COOKIE, HOST), (J_RESP, HOST), (J_OTHER, HOST),
                                               (J_OTHER, '198.51.100.99'), ('not json', HOST), (None, HOST))]
for c in HSDIAG:
    c['out'] = ov_health.hsdiag_counts(c['text'], c['host'])
HSDIAG_CODES = [[None, HSDIAG[0]['out']], [HSDIAG[0]['out'], HSDIAG[1]['out']], [HSDIAG[0]['out'], HSDIAG[2]['out']],
                [HSDIAG[0]['out'], HSDIAG[3]['out']], [HSDIAG[1]['out'], HSDIAG[1]['out']], [None, None]]
JITTER = [['s1', 1, 100, 10], ['s1', 2, 100, 10], ['s12', 1, 3600.7, 10], ['account', 0, 50, 10], ['s1', 1, 100, 0],
          [None, 3, 7, 25]]
MTU = [[1500, 1420], [1492, 1420], [1400, 1420], [1300, 1420], [None, 1420], ['x', 1420], [1500, 1380], [9000, 1420]]

# controller -------------------------------------------------------------------------------------------------------------
DEAD2 = {'t1': F, 't2': F}


# owner 23.11: the module defaults now follow the product (a failed server is excluded 30 min, no return to the primary on its own,
# the walk order per the product setting). The mechanics cases of this file keep their original meaning with the former values.
LEGACY = {'block_steps': [60, 120, 300], 'return_primary': 'always', 'return_after': 60}


def seq(name, cfg, ticks):
    """ticks: [probes, now, wan, ok of the action, extra {'facts', 'silent', 'diag'}]"""
    return {'name': name, 'cfg': dict(LEGACY, **(cfg or {})), 'ticks': ticks}


NOJ = {'jitter': 0, 'restart': 'off'}
CTL_SEQS = [
    # A1 (T2/R2): a 6 s silent change is only «slow» (skip 10 s); the second 6 s of the same server = 12 s -> dead + block
    seq('two-thresholds-slow-then-dead', dict(NOJ, check_after=99),
        [[DEAD2, 1, T, F, {}], [DEAD2, 2, T, F, {'silent': 6.0}], [DEAD2, 9, T, F, {'silent': 6.0}],
         [DEAD2, 16, T, F, {'silent': 6.0}], [DEAD2, 23, T, F, {'silent': 6.0}], [DEAD2, 30, T, F, {'silent': 6.0}],
         # a12-110 (the golden rule across members): the untried s8 of the dead t2 goes before t1's second round - s2 again at 37
         [DEAD2, 37, T, F, {'silent': 6.0}]]),
    # A5 (T3): a cookie = alive under load: never a strike
    seq('cookie-never-strikes', dict(NOJ, check_after=99),
        [[DEAD2, 1, T, F, {}], [DEAD2, 2, T, F, {'silent': 11.0, 'diag': 'VPN-OWN-086'}],
         [DEAD2, 3, T, F, {'silent': 11.0, 'diag': 'VPN-OWN-086'}]]),
    # A2 (T4/R4): clock not synchronised / jumped back - no strike, only a skip
    seq('no-penalty-before-ntp', NOJ,
        [[DEAD2, t, T, F, {'facts': {'no_penalty': True}, 'silent': 11.0}] for t in range(1, 6)]),
    # A4 (R1 + №2): tx without rx = dead at once; a late tick = no verdict, counters reset
    seq('tx-no-rx-and-late-tick', {'restart': 'off', 'server_first': 'off'},
        [[{'t1': {'ok': False, 'txnorx': True}, 't2': T}, 1, T, T, {}],
         [{'t1': F, 't2': F}, 10, T, T, {'facts': {'late': True}}], [{'t1': T, 't2': F}, 11, T, T, {}]]),
    # A6 (№5): 3 silent servers -> check (blocks lifted) -> the last good server answers -> the silent ones blocked
    seq('account-check-good-answers', dict(NOJ),
        [[DEAD2, 1, T, T, {}], [DEAD2, 2, T, T, {}], [DEAD2, 3, T, T, {}], [DEAD2, 4, T, F, {'diag': 'VPN-OWN-085'}],
         [DEAD2, 5, T, F, {'diag': 'VPN-OWN-085'}], [DEAD2, 6, T, F, {'diag': 'VPN-OWN-085'}], [DEAD2, 7, T, T, {}],
         [{'t1': T, 't2': T}, 8, T, T, {}]]),
    # A6 + A7: the last good server is silent too -> suspect: no blocks, pauses 30 -> 60 s, no storm
    seq('account-suspect-backoff', dict(NOJ),
        [[DEAD2, 1, T, T, {}], [DEAD2, 2, T, F, {}], [DEAD2, 3, T, F, {}], [DEAD2, 4, T, F, {}], [DEAD2, 5, T, F, {}]]
        + [[DEAD2, t, T, F, {}] for t in (6, 20, 36, 40, 70, 97, 160)]),
    # A7 (№7): the session budget and the storm guard
    seq('session-budget-and-storm', {'jitter': 0, 'check_after': 99, 'attempts_per_min': 3, 'restart': 'off'},
        [[DEAD2, 1, T, F, {'facts': {'sessions': 8}}], [DEAD2, 2, T, F, {'facts': {'sessions': 8}}],
         [DEAD2, 3, T, F, {'facts': {'sessions': 7}}], [DEAD2, 4, T, F, {'facts': {'sessions': 7}}],
         [DEAD2, 5, T, F, {'facts': {'sessions': 7}}], [DEAD2, 6, T, F, {'facts': {'sessions': 7}}],
         [DEAD2, 70, T, F, {'facts': {'sessions': 7}}]]),
    # A11 (№19): blocks with jitter (+-10 %)
    seq('blocks-with-jitter', {'restart': 'off', 'check_after': 99},
        [[DEAD2, 1 + 30 * i, T, F, {}] for i in range(8)]),
    # A11 (№16): a server after its block answers once -> probation; trusted after 2 answers in a row
    # (a12-72e FIX: failed_memory 0 = the mechanics of a block in the old order - the walk would take a never failed server first)
    seq('probation-after-block', dict(NOJ, check_after=99, block_steps=[5], failed_memory=0, server_order='list'),  # a12-73: probation, not the speed table
        [[DEAD2, 1, T, F, {}], [DEAD2, 2, T, F, {}], [DEAD2, 3, T, F, {}], [DEAD2, 9, T, T, {}],
         [{'t1': T, 't2': F}, 10, T, T, {}], [{'t1': F, 't2': F}, 11, T, T, {}], [{'t1': T, 't2': F}, 12, T, T, {}],
         [{'t1': T, 't2': F}, 13, T, T, {}]]),
]


def ctl_run(s, model=MODEL):
    st, out = {}, []
    for probes, now, wan, ok, extra in s['ticks']:
        act, st = ov_ctl.decide(model, st, probes, now, s['cfg'], wan, extra.get('facts'))
        if act['do'] in ('server', 'restart', 'switch'):
            a2 = dict(act)
            for k in ('silent', 'diag'):
                if k in extra:
                    a2[k] = extra[k]
            st = ov_ctl.after(st, a2, ok, now, s['cfg'], model)  # a12-88: like ov_main - the model scopes the account check
            if ok and act['do'] == 'switch':
                model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            elif ok and act['do'] == 'server':
                model = ov_model.apply_server(model, act['tunnel'], act['server'])
        st = ov_ctl.prune(st, now, s['cfg'])
        ev = st['ev']
        st['ev'] = []  # like ov_main: the events are logged and cleared every tick
        out.append({'act': act, 'st': st, 'ev': ev})
    return out


# pending (async) with probation and generations
PENDING = []


def pending_run():
    cfg = {'jitter': 0, 'check_after': 99, 'pending_wait': 11}
    st = {'strikes': {'s3': [1, 0]}}
    a = {'do': 'server', 'tunnel': 't2', 'server': 's3', 'code': 'VPN-OWN-012', 'optional': True}
    st = ov_ctl.start_pending(st, a, 1, cfg)
    out = []
    for probes, now in (({'t1': T, 't2': {'ok': True, 'gen': 0}}, 2), ({'t1': T, 't2': T}, 3), ({'t1': T, 't2': F}, 4),
                        ({'t1': T, 't2': T}, 5), ({'t1': T, 't2': T}, 6)):
        act, st = ov_ctl.decide(MODEL, st, probes, now, cfg, T)
        out.append({'act': act, 'st': st})
    return out


# Nano a85135b3 X1/X2/X3/X5 + the lab finding «other counts as silence»: direct after()/decide()/start_pending cases
CK = {'servers': ['s2', 's3', 's6'], 'tunnel': 't1', 'tried': True, 'suspect': False, 'n': 0, 't': 10, 'next': None}
XCFG = {'jitter': 0}
AFTERS = [
    # X1: a success of ANOTHER tunnel never ends the check of t1
    {'st': {'check': CK, 'good': {'t1': 's1'}}, 'action': {'do': 'server', 'tunnel': 't2', 'server': 's8'}, 'ok': True,
     'now': 20},
    {'st': {'check': CK, 'good': {'t1': 's1'}}, 'action': {'do': 'restart', 'tunnel': 't2'}, 'ok': True, 'now': 20},
    # the check (flagged) answered on its own tunnel: the silent servers get their block
    {'st': {'check': CK, 'good': {'t1': 's1'}}, 'action': {'do': 'server', 'tunnel': 't1', 'server': 's1', 'check': True},
     'ok': True, 'now': 20},
    # X5: a lane / asynchronous failure never opens the check
    {'st': {'run': ['s2', 's3']}, 'action': {'do': 'server', 'tunnel': 't3', 'server': 's9', 'lane': True}, 'ok': False,
     'now': 30},
    {'st': {'run': ['s2', 's3']}, 'action': {'do': 'server', 'tunnel': 't2', 'server': 's9', 'async': True}, 'ok': False,
     'now': 30},
    # «other» (088) counts like silence -> the 3rd opens the check; «not us» (087) resets the run
    {'st': {'run': ['s2', 's3']}, 'action': {'do': 'server', 'tunnel': 't1', 'server': 's6', 'diag': 'VPN-OWN-088'},
     'ok': False, 'now': 30},
    {'st': {'run': ['s2', 's3']}, 'action': {'do': 'server', 'tunnel': 't1', 'server': 's6', 'diag': 'VPN-OWN-087'},
     'ok': False, 'now': 30},
]
for a in AFTERS:
    a['out'] = ov_ctl.after(a['st'], a['action'], a['ok'], a['now'], XCFG)
# X2: an asynchronous check keeps its flag in pending and is resolved as the check
X2_ST = ov_ctl.start_pending({'check': dict(CK, tried=False, tunnel='t2'), 'good': {'t2': 's8'}},
                             {'do': 'restart', 'tunnel': 't2', 'check': True, 'optional': True}, 5, XCFG)
X2_OUT = ov_ctl.decide(MODEL, X2_ST, {'t1': T, 't2': F}, 20, XCFG, T)[1]
# X3: a check refused by the storm guard is not «tried»
# a12-72e Ф6 + merge: the storm guard holds only a LATER round of the carrier's walk (an untried server is never held): every
# server of t1 and of t2 failed within failed_memory (the one walk memory) = the next round of both walks
X3_ST = {'check': dict(CK, tried=False), 'good': {'t1': 's9'}, 'att': [50, 51], 'fails': {'t1': 5, 't2': 5},
         'failed_at': {'t1': {'s%d' % i: 40 + i for i in range(1, 7)}, 't2': {'s%d' % i: 40 + i for i in range(7, 10)}},
         'walk_ep': {'t1': 40}}  # a12-82 W1: those failures are of the CURRENT failure episode of the carrier
X3_OUT = ov_ctl.decide(MODEL, X3_ST, DEAD2, 52, {'jitter': 0, 'attempts_per_min': 2, 'restart': 'off'}, T)

# Nano f1ad1e80 X2: a check refused by the optional budget (the check tunnel is the reserve now) is not «tried»
T2_ACTIVE = next(t['active'] for t in MODEL['tunnels'] if t['id'] == 't2')
XB_ST = {'check': dict(CK, tried=False, tunnel='t2'), 'good': {'t2': T2_ACTIVE}, 'fails': {'t2': 5},
         'opt': {'t2': [40, 41, 42, 43, 44, 45]}}
XB_OUT = ov_ctl.decide(MODEL, XB_ST, {'t1': T, 't2': F}, 50, {'jitter': 0}, T)


# plans ------------------------------------------------------------------------------------------------------------------
D0 = ov_model.desired(MODEL)
O0 = ov_plan.after(D0)
M_HOST = copy.deepcopy(MODEL)
s_active = next(s for s in M_HOST['servers'] if s['id'] == M_HOST['tunnels'][0]['active'])
s_active['host'] = '203.0.113.200'  # the same key, another address (a pool member) -> remove + add (T7)
M_PORT = copy.deepcopy(MODEL)
next(s for s in M_PORT['servers'] if s['id'] == M_PORT['tunnels'][0]['active'])['port'] = 4500  # same host -> edit
M_KA0 = copy.deepcopy(MODEL)
for s in M_KA0['servers']:
    s['keepalive'] = 0
D_MTU = ov_model.desired(MODEL, None, {'wan_mtu': 1492})
O_NAME = copy.deepcopy(O0)
O_NAME['peers'][0]['host'] = 'de1554.nordvpn.com'  # a kernel record with a name (old version) -> set again
PLANS = [
    {'name': 'host-change-remove-add', 'desired': ov_model.desired(M_HOST), 'observed': O0},
    {'name': 'same-host-port-edit', 'desired': ov_model.desired(M_PORT), 'observed': O0},
    {'name': 'keepalive-zero-becomes-25', 'desired': ov_model.desired(M_KA0), 'observed': None},
    {'name': 'mtu-from-wan-pppoe', 'desired': D_MTU, 'observed': O0},
    {'name': 'boot-raw-chain', 'desired': D0, 'observed': None, 'fail_closed': True},
    {'name': 'name-in-kernel-record', 'desired': D0, 'observed': O_NAME},
]
# lane-budget-per-tunnel (kernel finding): the lane tunnel t3 moved to s5 in the model, the kernel still has s4 (or no
# peer): the pair switch c1 -> t2 re-creates the lane peer with a required wait - ov_main runs it with the lane device in
# the asynchronous list (ov_model.others_async), so the emergency switch never waits for the lane's handshake
O_LANE = ov_plan.after(ov_model.desired(F3.LANE_MODEL))
M_LANE_SW = ov_model.switch_member(ov_model.apply_server(F3.LANE_MODEL, 't3', 's5'), 'c1', 't2')[0]
PLANS.append({'name': 'pair-switch-lane-peer-differs', 'desired': ov_model.desired(M_LANE_SW), 'observed': O_LANE})
OTHERS_ASYNC = {'model': M_LANE_SW, 'out': {t: ov_model.others_async(M_LANE_SW, t) for t in ('t1', 't2', 't3', 'x')}}
for p in PLANS:
    p['out'] = ov_plan.build(p['desired'], p['observed'], p.get('fail_closed', False))
PEER_NAME = {'dev': 'ovw1', 'server': 's9', 'pub': K('pubN'), 'host': 'vpn6.example.net', 'port': 51820, 'keepalive': 0,
             'psk': False}
RESTART_NAME = ov_plan.restart_steps(PEER_NAME, 6)
NFT = [{'input': [['ovw1', 'ovw2'], [{'set': 'dst_a', 'mark': '0x00020000'}], [], 5358,
                  ov_plan._ext([{'host': '203.0.113.54', 'port': 51820}, {'host': 'x.example', 'port': 1},
                                {'host': '203.0.113.54', 'port': 51820}, {'host': '198.51.100.7', 'port': 51821}],
                               [{'dev': 'ovw1', 'address': ['10.5.0.2/32']}, {'dev': 'ovw2', 'address': ['10.5.0.2/32']},
                                {'dev': 'ovw3', 'address': ['10.7.0.9/32', 'bad']}])]},
       {'input': [[], [], [], None, None]}]
for n in NFT:
    n['out'] = ov_plan.nft_text(*n['input'])

# kernel -----------------------------------------------------------------------------------------------------------------
ROUTES = json.dumps([
    {'type': 'blackhole', 'dst': 'default', 'table': '5201', 'protocol': '199', 'metric': 65535},
    {'dst': 'default', 'dev': 'ovw1', 'table': '5201', 'protocol': '199'},
    {'dst': 'default', 'dev': 'ovw2', 'table': '5202', 'protocol': 'boot'},           # an older version's route: ours
    {'dst': '10.0.0.0/8', 'dev': 'eth0', 'table': '5201', 'protocol': 'static'},      # foreign
    {'type': 'blackhole', 'dst': 'default', 'table': '5203', 'metric': 10},          # foreign (not our metric)
    {'dst': 'default', 'dev': 'eth0', 'table': 'main', 'protocol': 'dhcp'}])          # not our table
RULES = json.dumps([{'priority': 0, 'src': 'all', 'table': 'local'},
                    {'priority': 5210, 'src': 'all', 'fwmark': '0x20000', 'fwmask': '0xff0000', 'table': '5210'},
                    {'priority': 6000, 'src': 'all', 'fwmark': '0x10000', 'fwmask': '0xff0000', 'table': '256'},
                    {'priority': 6001, 'src': 'all', 'fwmark': '0x1', 'fwmask': '0xff', 'table': '257'},
                    {'priority': 6002, 'src': 'all', 'fwmark': '0x30000', 'table': '258'},
                    {'priority': 32766, 'src': 'all', 'table': 'main'}])
T_HOSTS = ov_plan.after(D0)['nft']
WG = '\n'.join(['ovw1\t(hidden)\t%s\t51820\toff' % K('id1'),
                'ovw1\t%s\t(none)\t203.0.113.54:51820\t0.0.0.0/0\t1700000000\t1234\t5678\t25' % D0['peers'][0]['pub']])
KERNEL = {'routes': ov_kernel.parse_routes(ROUTES), 'marks': ov_kernel.foreign_marks(RULES),
          'marks_bad': ov_kernel.foreign_marks('x'), 'meta_text': ov_kernel.nft_meta_text(T_HOSTS),
          'observe': ov_kernel.observe({'wg': WG, 'addr': json.dumps([{'ifname': 'ovw1', 'mtu': 1420, 'flags': ['UP'],
                                                                       'addr_info': []}]),
                                        'routes': ROUTES, 'rules': RULES}, MODEL, {}, {})}

# proof + gate -----------------------------------------------------------------------------------------------------------
SRV = F2.POOL_SRV
PUB = SRV['pub']
REC = F2.rec('de1559.nordvpn.com', '203.0.113.59', PUB)
OTHER = F2.rec('de1600.nordvpn.com', '203.0.113.60', K('pub1600'))


def mod(r, **kw):
    r = copy.deepcopy(r)
    r.update(kw)
    return r


def tech(r, i, **kw):
    r = copy.deepcopy(r)
    r['technologies'][i].update(kw)
    return r


PROOFS = [json.dumps([REC, OTHER]), json.dumps([REC, mod(OTHER, station=None)]), json.dumps([REC, 'x']),
          json.dumps([mod(REC, status='maintenance')]), json.dumps([tech(REC, 1, pivot={'status': 'offline'})]),
          json.dumps([tech(REC, 1, pivot=None)]), json.dumps([tech(REC, 1, metadata=[])]),
          json.dumps([mod(REC, technologies={'a': 1})]), json.dumps([tech(REC, 0, identifier=7)]),
          json.dumps([mod(REC, status='')])]
PROOF_CASES = [{'input': t, 'out': ov_proof.verify(SRV, t)} for t in PROOFS]
GATE_FACTS = {'setting': 'on', 'mark': True, 'board': 'b', 'firmware': 'f', 'init_sha256': 'h',
              'tools': {'wg': True, 'nft': True, 'proto': True}, 'offload': False, 'auto_on': False,
              'journal_open': False}
ALLOW = {'boards': {'b': {'firmware': ['f'], 'vpn_client_sha256': ['h']}}}
GATES = [{'facts': dict(GATE_FACTS, mark_conflict=True), 'boot': False},
         {'facts': dict(GATE_FACTS, mark_conflict=True), 'boot': True},
         {'facts': dict(GATE_FACTS, mark_conflict=False), 'boot': False}]
for g in GATES:
    g['out'] = ov_gate.check(g['facts'], ALLOW, g['boot'])


def build():
    return {
        '_about': 'Shared cases of the own VPN module stage A (health, controller, plans, kernel, proof, gate). '
                  'Generated by gen_ov_cases_a.py - do not edit by hand.',
        'model': MODEL,
        'health': [dict(s, out=health_run(s)) for s in HEALTH_SEQS],
        'adjust': [dict(a, out=ov_health.adjust(a['probes'], a['info'], a.get('window'))) for a in ADJUST],
        'rx_window': [{'input': w, 'out': ov_health.rx_window(*w)} for w in RX_WINDOW],
        'rx_of': {'text': RX_OF, 'out': [ov_kernel.rx_of(RX_OF, 'ovw1', 'pubA'), ov_kernel.rx_of(RX_OF, 'ovw3', 'pubB'),
                                         ov_kernel.rx_of(RX_OF, 'ovw2', 'pubA'), ov_kernel.rx_of(None, 'ovw1', 'pubA')]},
        'hsdiag': HSDIAG, 'hsdiag_codes': [{'input': c, 'out': ov_health.hsdiag_code(*c)} for c in HSDIAG_CODES],
        'jitter': [{'input': j, 'out': ov_health.jitter(*j)} for j in JITTER],
        'mtu': [{'input': m, 'out': ov_health.tunnel_mtu(*m)} for m in MTU],
        'ctl': [dict(s, out=ctl_run(s)) for s in CTL_SEQS], 'pending': pending_run(),
        'afters': AFTERS, 'x2': {'st': X2_ST, 'out': X2_OUT}, 'x3': {'st': X3_ST, 'out': list(X3_OUT)},
        'xb': {'st': XB_ST, 'out': list(XB_OUT)},
        'plans': PLANS, 'others_async': OTHERS_ASYNC, 'restart_name': {'peer': PEER_NAME, 'out': RESTART_NAME}, 'nft': NFT,
        'desired_mtu': D_MTU, 'desired_ka0': ov_model.desired(M_KA0),
        'kernel_input': {'routes': ROUTES, 'rules': RULES, 'text': T_HOSTS, 'wg': WG}, 'kernel': KERNEL,
        'proof_server': SRV, 'proof': PROOF_CASES, 'gate_allow': ALLOW, 'gates': GATES,
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_a.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_a.json: %d health, %d ctl, %d plans, %d proof' % (len(data['health']), len(data['ctl']),
                                                                      len(data['plans']), len(data['proof'])))
