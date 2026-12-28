# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_w.json: the shared cases of the owner's GOLDEN RULE part two (23.11): the background
check of the spare WireGuard servers (fresh live -> applied first without a probe, fresh dead -> skipped, the pick of the next
probe and its guards), the OpenVPN lane repair (hosts -> restart -> LANE-DOWN) and the second stage of a lane (another
protocol, setting other_protocol). The Python reference is ov_ctl; tests/ov_driver_w.lua replays every input on the Lua twin
and test_ov_w.py compares.
Run: python router/ownvpn/tests/gen_ov_cases_w.py   (rewrites ov_cases_w.json; review the diff)."""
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

PAIR = G.model_of(1)        # pair t1 (s1 active; s2 s3 s5 s6 usable, s4 not) + t2 (s7 active, s8)
LANE0 = G.model_of(0)       # pair c1 [t1] + lane c2 [t2] (s7 active, s8 usable)


def _lane_on_t1():
    """pair c1 [t2] + lane c2 [t1]: the lane tunnel has four spare servers (s2 s3 s5 s6)."""
    m = copy.deepcopy(PAIR)
    m['channels'][0].update({'members': ['t2'], 'active': 't2', 'primary': 't2'})
    m['channels'].append({'id': 'c2', 'role': 'lane', 'table': 202, 'prio': 5300, 'mark': '0x00020000',
                          'targets': {'set': 'dst_net7749', 'list': None}, 'members': ['t1'], 'active': 't1'})
    return m


def _ovpn_lane():
    """pair c1 [t1] + an OpenVPN lane c2 [v1]: v1 is no WireGuard tunnel (as an imported model has it)."""
    m = copy.deepcopy(LANE0)
    m['tunnels'] = [t for t in m['tunnels'] if t['id'] != 't2']
    m['channels'][1].update({'members': ['v1'], 'active': 'v1'})
    m['openvpn'] = [{'id': 'v1', 'kind': 'ovpn'}]
    return m


def _two_protocols():
    """a lane c2 with two members: the WireGuard tunnel t2 (s7, s8) and the OpenVPN tunnel v1."""
    m = copy.deepcopy(LANE0)
    m['channels'][1].update({'members': ['t2', 'v1'], 'active': 't2'})
    m['openvpn'] = [{'id': 'v1', 'kind': 'ovpn'}]
    return m


MODELS = {'pair': PAIR, 'lane1': _lane_on_t1(), 'ovlane': _ovpn_lane(), 'twoproto': _two_protocols()}
F, T = False, True
LCFG = {'dst_net7749': {'character': 'normal', 'other_country': False, 'return_after': 0, 'other_protocol': False}}
LCFG_P = {'dst_net7749': {'character': 'normal', 'other_country': False, 'return_after': 100, 'other_protocol': True}}
BASE = {'check_after': 99, 'jitter': 0, 'block_steps': [600], 'restart_every': 300}
FACT = {'sessions': 2}   # the account sessions our tunnels use now (two tunnels)


def tick(probes, now, wan=True, ok=None, facts=None, pre=None, pick=False):
    return {'probes': probes, 'now': now, 'wan': wan, 'ok': ok, 'facts': facts, 'pre': pre or [], 'pick': pick}


def seq(name, model, cfg, ticks, lcfg=None):
    return {'name': name, 'model': model, 'cfg': cfg, 'lcfg': lcfg or LCFG, 'ticks': ticks}


DEAD1 = {'t1': F, 't2': T}   # the pair carrier t1 is dead, t2 answers
OK2 = {'t1': T, 't2': T}
LIVE = ['warm_note', 's6', True, 1]
SEQS = [
    # the next probe: the best two spare servers of the carrying channel, one at a time, never twice inside the period
    seq('warm-pick-schedule', 'pair', BASE,
        [tick(OK2, 1, facts=FACT, pick=True),
         tick(OK2, 2, facts=FACT, pre=[['warm_note', 's2', None, 2]], pick=True),
         tick(OK2, 40, facts=FACT, pick=True),
         tick(OK2, 80, facts=FACT, pre=[['warm_note', 's3', False, 45]], pick=True),
         tick(OK2, 120, facts=FACT, pre=[['warm_note', 's6', True, 90]], pick=True),
         tick(OK2, 400, facts=FACT, pick=True)]),
    # lanes are carrying channels too: their tunnel's spare servers are probed (a pair + a lane)
    seq('warm-pick-lane', 'lane1', BASE,
        [tick({'t2': T, 't1': T}, 1, facts=FACT, pick=True),
         tick({'t2': T, 't1': T}, 40, facts=FACT, pre=[['warm_note', 's8', True, 1]], pick=True),
         tick({'t2': T, 't1': T}, 80, facts=FACT, pre=[['warm_note', 's2', True, 41]], pick=True)]),
    # the guards: each tick must offer nothing
    seq('warm-pick-guards', 'pair', BASE,
        [tick(OK2, 1, facts={'sessions': 7}, pick=True),                       # 10 - 2 - 7 = 1 free session: not tried
         tick(OK2, 2, facts={'sessions': 6}, pick=True),                       # two free: tried
         tick(OK2, 3, facts=None, pick=True),                                  # sessions unknown: not tried
         tick({'t1': F, 't2': T}, 4, facts=FACT, pick=True),                   # a failing tunnel: the repair comes first
         tick(OK2, 5, facts={'sessions': 2, 'late': True}, pick=True),        # a late tick
         tick(OK2, 6, facts={'sessions': 2, 'no_penalty': True}, pick=True),  # clock not trusted
         tick(OK2, 7, wan=False, facts=FACT, pick=True)]),                     # WAN down
    # a13-160: a silent OpenVPN lane carries nothing that a WireGuard check could disturb - the spare servers are still checked
    seq('warm-pick-dead-ovpn-lane', 'ovlane', BASE,
        [tick({'t1': T, 'v1': F}, 100 + 100 * i, ok=F, facts={'sessions': 2, 'ovpn_next': {'v1': F}}, pick=True) for i in range(4)]),
    seq('warm-pick-off', 'pair', dict(BASE, warm='off'), [tick(OK2, 1, facts=FACT, pick=True)]),
    seq('warm-pick-needs-server-first', 'pair', dict(BASE, server_first='off'), [tick(OK2, 1, facts=FACT, pick=True)]),
    # an OpenVPN tunnel is never probed in the background: only the WireGuard carrier is offered, then nothing
    seq('warm-pick-ovpn-never', 'ovlane', BASE,
        [tick({'t1': T, 'v1': T}, 1, facts={'sessions': 2, 'ovpn_next': {'v1': T}}, pick=True),
         tick({'t1': T, 'v1': T}, 40, facts={'sessions': 2, 'ovpn_next': {'v1': T}},
              pre=[['warm_note', 's2', True, 2], ['warm_note', 's3', True, 3]], pick=True)]),
    # a fresh live server (s6, not first in the list) is applied first, WITHOUT a probe (fresh): then its failure moves on
    seq('warm-fresh-live-first', 'pair', BASE,
        [tick(DEAD1, 1, pre=[LIVE]), tick(DEAD1, 2, ok=F), tick(DEAD1, 17, ok=F), tick(DEAD1, 32, ok=F)]),
    # fresh dead (s2) is skipped like a blocked server - no strike, no block recorded for it
    seq('warm-fresh-dead-skipped', 'pair', BASE,
        [tick(DEAD1, 1, pre=[['warm_note', 's2', False, 1]]), tick(DEAD1, 2, ok=F), tick(DEAD1, 17, ok=F),
         tick(DEAD1, 32, ok=F), tick(DEAD1, 47, ok=F)]),
    # an old answer (older than the window) is not fresh: the list order again
    seq('warm-stale-ignored', 'pair', BASE,
        [tick(DEAD1, 1, pre=[['warm_note', 's6', True, 1]]), tick(OK2, 500, pre=[]), tick(DEAD1, 501), tick(DEAD1, 502)]),
    # the setting off: the answers are ignored
    seq('warm-off-ignores-answers', 'pair', dict(BASE, warm='off'),
        [tick(DEAD1, 1, pre=[LIVE]), tick(DEAD1, 2)]),
    # a lane takes the fresh live server first (s6), the dead one (s2) is skipped
    seq('warm-lane-fresh-first', 'lane1', BASE,
        [tick({'t2': T, 't1': F}, 1, pre=[LIVE, ['warm_note', 's2', False, 1]]), tick({'t2': T, 't1': F}, 2, ok='pending'),
         tick({'t2': T, 't1': F}, 20, ok=F), tick({'t2': T, 't1': F}, 40, ok='pending')]),
    # an OpenVPN lane: the executor's hosts first (a rotation keeps the restart clock), then ONE restart, then LANE-DOWN
    seq('lane-ovpn-hosts-restart-down', 'ovlane', BASE,
        [tick({'t1': T, 'v1': F}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 2, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 20, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 40, ok=F, facts={'ovpn_next': {'v1': F}}),
         tick({'t1': T, 'v1': F}, 60, ok=F, facts={'ovpn_next': {'v1': F}}),
         tick({'t1': T, 'v1': F}, 80, ok=F, facts={'ovpn_next': {'v1': F}})]),
    seq('lane-ovpn-server-first-off', 'ovlane', dict(BASE, server_first='off'),
        [tick({'t1': T, 'v1': F}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 2, ok=F, facts={'ovpn_next': {'v1': T}})]),
    # a lane the executor does not report (no fact): as before, nothing is decided
    seq('lane-ovpn-without-fact', 'ovlane', BASE,
        [tick({'t1': T, 'v1': F}, 1), tick({'t1': T, 'v1': F}, 2), tick({'t1': T, 'v1': F}, 20)]),
    # the asynchronous rotation is judged by the next probes and keeps the restart clock
    seq('lane-ovpn-pending-rotation', 'ovlane', BASE,
        [tick({'t1': T, 'v1': F}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 2, ok='pending', facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 5, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 14, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 'v1': F}, 15, facts={'ovpn_next': {'v1': F}})]),
    # the second stage: nothing is left inside the channel -> the lane moves to its member of another protocol when it
    # answers; later it returns to its first member after return_after s of answers
    seq('lane-other-protocol', 'twoproto', BASE,
        [tick({'t1': T, 't2': F, 'v1': T}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 2, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 20, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 40, ok=T, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 50, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': T, 'v1': T}, 60, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': T, 'v1': T}, 170, ok=T, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': T, 'v1': T}, 180, facts={'ovpn_next': {'v1': T}})], lcfg=LCFG_P),
    # the setting off (the default): the lane stays down, its sites stay blocked
    seq('lane-other-protocol-off', 'twoproto', BASE,
        [tick({'t1': T, 't2': F, 'v1': T}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 2, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 20, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 40, ok=F, facts={'ovpn_next': {'v1': T}})]),
    # the other member is silent too: no move
    seq('lane-other-protocol-member-dead', 'twoproto', BASE,
        [tick({'t1': T, 't2': F, 'v1': F}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': F}, 2, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': F}, 20, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': F}, 40, ok=F, facts={'ovpn_next': {'v1': T}})], lcfg=LCFG_P),
    # a failed move is not repeated before `hold`
    seq('lane-other-protocol-failed-move', 'twoproto', dict(BASE, hold=10),
        [tick({'t1': T, 't2': F, 'v1': T}, 1, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 2, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 20, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 40, ok=F, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 45, facts={'ovpn_next': {'v1': T}}),
         tick({'t1': T, 't2': F, 'v1': T}, 60, facts={'ovpn_next': {'v1': T}})], lcfg=LCFG_P),
    # a12-83 R82-06 (the owner's golden rule W1 for the lanes): the lane's first episode fails s2 (blocked 600 s) and carries on s3; it
    # answers longer than walk_fresh (the episode ends); the next failure is a NEW episode - s5, s6 (never failed), then s1 (failed in
    # the first episode) and s2 (blocked by the first episode: before, skipped until its block ended), never a server skipped
    seq('lane-walk-new-episode', 'lane1', BASE,
        [tick({'t2': T, 't1': F}, 1), tick({'t2': T, 't1': F}, 2, ok=F), tick({'t2': T, 't1': F}, 20, ok=T),
         tick({'t2': T, 't1': T}, 30), tick({'t2': T, 't1': T}, 200), tick({'t2': T, 't1': F}, 300),
         tick({'t2': T, 't1': F}, 301, ok=F), tick({'t2': T, 't1': F}, 320, ok=F), tick({'t2': T, 't1': F}, 340, ok=F),
         tick({'t2': T, 't1': F}, 360, ok=T)]),
    # owner 23.11 (the walk order = the product setting server_order): 'list' = the list order, a fresh live server (s6) is NOT moved
    # to the front (the 'fastest' default does it: warm-fresh-live-first)
    seq('order-list-ignores-fresh', 'pair', dict(BASE, server_order='list'),
        [tick(DEAD1, 1, pre=[LIVE]), tick(DEAD1, 2, ok=F), tick(DEAD1, 17, ok=F), tick(DEAD1, 32, ok=F)]),
    seq('order-list-lane', 'lane1', dict(BASE, server_order='list'),
        [tick({'t2': T, 't1': F}, 1, pre=[LIVE, ['warm_note', 's2', False, 1]]), tick({'t2': T, 't1': F}, 2, ok='pending'),
         tick({'t2': T, 't1': F}, 20, ok=F), tick({'t2': T, 't1': F}, 40, ok='pending')]),
    # an unknown value is the default 'fastest'
    seq('order-unknown-is-fastest', 'pair', dict(BASE, server_order='nonsense'),
        [tick(DEAD1, 1, pre=[LIVE]), tick(DEAD1, 2, ok=F)]),
    # the module defaults like the product: a failed server is excluded 30 min (no block_steps given), the pair does not return
    # to the primary on its own (return_primary default never) after the emergency switch
    seq('defaults-like-product-block-30-min', 'pair', {'check_after': 99, 'jitter': 0, 'restart_every': 300},
        [tick(DEAD1, 1), tick(DEAD1, 2, ok=F), tick(DEAD1, 17, ok=F), tick(DEAD1, 1000, ok=F), tick(DEAD1, 1900, ok=F)]),
    seq('defaults-like-product-no-return', 'pair', {'check_after': 99, 'jitter': 0, 'server_first': 'off'},
        [tick(DEAD1, 1), tick(DEAD1, 2, ok=T), tick({'t1': T, 't2': T}, 100), tick({'t1': T, 't2': T}, 400),
         tick({'t1': T, 't2': T}, 5000)]),
    # control: the same pair with the old default (return_primary always, 60 s) goes back to the primary
    seq('return-always-control', 'pair', {'check_after': 99, 'jitter': 0, 'server_first': 'off', 'return_primary': 'always',
                                          'return_after': 60},
        [tick(DEAD1, 1), tick(DEAD1, 2, ok=T), tick({'t1': T, 't2': T}, 100), tick({'t1': T, 't2': T}, 400)]),
]


def apply(model, st, act, ok, now, cfg):
    if act['do'] not in ('server', 'restart', 'switch'):
        return model, st
    a2 = act
    if act['do'] == 'server' and act.get('server') is None:  # an OpenVPN host rotation (the executor chose the host)
        a2 = dict(act, do='restart', server=None, rotate=True)
    if ok == 'pending':
        return model, ov_ctl.start_pending(st, a2, now, cfg)
    st = ov_ctl.after(st, a2, ok, now, cfg, model)  # a12-88: like ov_main - the model scopes the account check
    if ok and act['do'] == 'switch':
        model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
    elif ok and act['do'] == 'server' and act.get('server') is not None:
        model = ov_model.apply_server(model, act['tunnel'], act['server'])
    return model, st


def run(s):
    model = MODELS[s['model']]
    st, out = {}, []
    for t in s['ticks']:
        now = t['now']
        for op in t['pre']:  # ['warm_note', sid, ok, at]
            st = ov_ctl.warm_note(st, op[1], op[2], op[3], s['cfg'])
        act, st = ov_ctl.decide(model, st, t['probes'], now, s['cfg'], t['wan'], t['facts'])
        lane = None
        if act['do'] == 'none':
            lane, st = ov_ctl.decide_lanes(model, st, t['probes'], now, s['cfg'], s['lcfg'], t['wan'], t['facts'])
            act2 = lane
        else:
            act2 = act
        model, st = apply(model, st, act2, t['ok'], now, s['cfg'])
        st = ov_ctl.prune(st, now, s['cfg'])
        rec = {'act': act, 'lane': lane, 'st': st}
        if t['pick']:
            rec['pick'] = ov_ctl.warm_pick(model, st, now, s['cfg'], t['facts'])
        out.append(rec)
    return out


def build():
    return {'_about': 'Shared cases of the own VPN golden rule part two: the background check of spare WireGuard servers, '
                      'OpenVPN lanes, the second stage of a lane. Generated by gen_ov_cases_w.py - do not edit by hand.',
            'models': MODELS, 'ctl': [dict(s, out=run(s)) for s in SEQS]}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_w.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_w.json: %d sequences' % len(data['ctl']))
