# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_s.json: the shared cases of the owner's GOLDEN RULE (23.11) for the pair and the
lanes - a failed channel is first searched through ALL its servers (blocked / cooling skipped, unchecked tried), the pair
moves to the other member (another protocol) only when nothing is left (ov_ctl.decide / decide_lanes). The Python
reference is ov_ctl; tests/ov_driver_s.lua replays every input on the Lua twin and test_ov_s.py compares.
Run: python router/ownvpn/tests/gen_ov_cases_s.py   (rewrites ov_cases_s.json; review the diff)."""
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402

PAIR = G.model_of(1)       # pair t1 (s1 active; s2 s3 s5 s6 usable, s4 not) + t2 (s7 active, s8)
OVPN = copy.deepcopy(PAIR)  # t1 is an OpenVPN member (the executor owns its hosts: only the fact ovpn_next is known)
OVPN['openvpn'] = [{'id': 't1', 'kind': 'ovpn'}]
LANE = G.model_of(0)        # pair c1 [t1] + lane c2 [t2] (nl: s7 active, s8 usable)
MODELS = {'pair': PAIR, 'ovpn': OVPN, 'lane': LANE}
F, T = False, True
LCFG = {'dst_net7749': {'character': 'normal', 'other_country': False, 'return_after': 0}}


def seq(name, model, cfg, ticks, lcfg=None):
    """ticks: [probes, now, wan, ok of the action ('pending' = asynchronous), facts]"""
    return {'name': name, 'model': model, 'cfg': cfg, 'lcfg': lcfg or LCFG, 'ticks': ticks}


DEAD1 = {'t1': F, 't2': T}   # the carrier is dead, the other member answers
BASE = {'check_after': 99, 'jitter': 0, 'block_steps': [600]}
SEQS = [
    # every server of the carrier's list one after another (s2 s3 s6, the same host s5 last), then the pair moves
    seq('pair-all-servers-then-switch', 'pair', BASE,
        [[DEAD1, 1, T, F, None]] + [[DEAD1, 2 + 15 * i, T, F, None] for i in range(6)]),
    # the old order (setting off): the pair moves at once
    seq('pair-server-first-off', 'pair', dict(BASE, server_first='off'),
        [[DEAD1, 1, T, F, None], [DEAD1, 2, T, F, None], [DEAD1, 17, T, F, None]]),
    # the optional total cap (protective, default off): after it the pair moves although servers are left
    seq('pair-total-cap', 'pair', dict(BASE, first_total=20),
        [[DEAD1, 1, T, F, None]] + [[DEAD1, 2 + 15 * i, T, F, None] for i in range(4)]),
    # a server that works ends the search at once (no switch), the failed ones stay blocked
    seq('pair-first-live-server-wins', 'pair', BASE,
        [[DEAD1, 1, T, F, None], [DEAD1, 2, T, F, None], [DEAD1, 17, T, T, None],
         [{'t1': T, 't2': T}, 18, T, F, None]]),
    # the check of key / account / WAN after check_after silent servers: the account guard holds the search -> the pair moves.
    # a12-72e FIX (stage V 24.11) + Ф6 (the -72d stand bug): the check opens only when EVERY server of the channel was tried -
    # never while one is left; it never cuts the walk short, only then the pair moves to the member that answers
    seq('pair-account-suspect-moves', 'pair', {'jitter': 0, 'block_steps': [600], 'check_after': 2},
        [[DEAD1, 1, T, F, None]] + [[DEAD1, 2 + 15 * i, T, F, None] for i in range(7)]),
    # an attempt in flight (asynchronous) is waited for, never overtaken by the switch; its failure goes on to the next server
    seq('pair-attempt-in-flight-waited', 'pair', BASE,
        [[DEAD1, 1, T, F, None], [DEAD1, 2, T, 'pending', None], [DEAD1, 5, T, F, None], [DEAD1, 8, T, F, None],
         [DEAD1, 14, T, F, None], [DEAD1, 20, T, F, None]]),
    # the WAN is down: nothing is judged, nothing is tried, nobody moves
    seq('pair-wan-down-no-search', 'pair', BASE,
        [[DEAD1, 1, T, F, None], [DEAD1, 2, F, F, None], [DEAD1, 3, F, F, None], [DEAD1, 4, F, F, None]]),
    # the other member is dead too: the carrier's servers are searched first too (23.11 review (2)); restart only when nothing is left
    seq('pair-both-dead-servers-first', 'pair', BASE,
        [[{'t1': F, 't2': F}, 1, T, F, None], [{'t1': F, 't2': F}, 2, T, F, None], [{'t1': F, 't2': F}, 3, T, F, None]]),
    # an OpenVPN carrier: while the executor has a host to try it rotates (no restart_every pause), none left -> the pair moves
    seq('ovpn-hosts-first-then-switch', 'ovpn', BASE,
        [[DEAD1, 1, T, F, {'ovpn_next': {'t1': T}}], [DEAD1, 2, T, F, {'ovpn_next': {'t1': T}}],
         [DEAD1, 17, T, F, {'ovpn_next': {'t1': T}}], [DEAD1, 32, T, F, {'ovpn_next': {'t1': F}}]]),
    # without the executor's fact the old restart rule stays (compatibility)
    seq('ovpn-no-fact-old-rule', 'ovpn', BASE,
        [[DEAD1, 1, T, F, None], [DEAD1, 2, T, F, None]]),
    # a lane: the other servers of its channel before a restart of the failed one, then restart, then down
    seq('lane-servers-then-restart-then-down', 'lane', BASE,
        [[{'t1': T, 't2': F}, 1, T, F, None], [{'t1': T, 't2': F}, 2, T, F, None], [{'t1': T, 't2': F}, 17, T, F, None],
         [{'t1': T, 't2': F}, 32, T, F, None], [{'t1': T, 't2': F}, 47, T, F, None]]),
    seq('lane-server-first-off', 'lane', dict(BASE, server_first='off'),
        [[{'t1': T, 't2': F}, 1, T, F, None], [{'t1': T, 't2': F}, 2, T, F, None], [{'t1': T, 't2': F}, 17, T, F, None]]),
]


def apply(model, st, act, ok, now, cfg):
    if act['do'] not in ('server', 'restart', 'switch'):
        return model, st
    a2 = dict(act, do='restart', server=None) if act['do'] == 'server' and act.get('server') is None else act
    if ok == 'pending':
        return model, ov_ctl.start_pending(st, a2, now, cfg)
    st = ov_ctl.after(st, a2, ok, now, cfg)
    if ok and act['do'] == 'switch':
        model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
    elif ok and act['do'] == 'server' and act.get('server') is not None:
        model = ov_model.apply_server(model, act['tunnel'], act['server'])
    return model, st


def run(s):
    model = MODELS[s['model']]
    st, out = {}, []
    for probes, now, wan, ok, facts in s['ticks']:
        act, st = ov_ctl.decide(model, st, probes, now, s['cfg'], wan, facts)
        lane = None
        if act['do'] == 'none' and s['model'] == 'lane':
            lane, st = ov_ctl.decide_lanes(model, st, probes, now, s['cfg'], s['lcfg'], wan, facts)
            act2 = lane
        else:
            act2 = act
        model, st = apply(model, st, act2, ok, now, s['cfg'])
        st = ov_ctl.prune(st, now, s['cfg'])
        out.append({'act': act, 'lane': lane, 'st': st})
    return out


def build():
    return {'_about': 'Shared cases of the own VPN golden rule (server first, then the other protocol/channel). '
                      'Generated by gen_ov_cases_s.py - do not edit by hand.',
            'models': MODELS, 'ctl': [dict(s, out=run(s)) for s in SEQS]}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_s.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_s.json: %d sequences' % len(data['ctl']))
