# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_x.json: the shared cases of the 23.11 (2) review of the golden rule - the search
through the servers of the failed channel comes FIRST on every path of ov_ctl.decide (also after a failed switch / during its
hold, and when the other member is dead too), and an OpenVPN attempt held by the executor is waited for only for `hold_max`
seconds. The Python reference is ov_ctl; tests/ov_driver_x.lua replays every input on the Lua twin, test_ov_x.py compares.
tick = [probes, now, wan, ok of the action ('pending' = asynchronous), facts, tunnels the executor still holds (optional)].
Run: python router/ownvpn/tests/gen_ov_cases_x.py   (rewrites ov_cases_x.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_s as S  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402

F, T = False, True
DEAD1, BASE = S.DEAD1, S.BASE
BOTH = {'t1': F, 't2': F}
ALIVE = {'t1': T, 't2': T}
MODELS = dict(S.MODELS, pair_t2=ov_model.switch_member(S.PAIR, 'c1', 't2')[0])  # the owner moved the pair to t2 (not the primary)
HELD = {'manual': {'c1': 't2'}}  # the owner's hold of the channel member t2 (ov_main reads it from manual.json)
RET = dict(BASE, return_after=5, hold=0)
FAILED_SWITCH = {'switch_fail': {'t2': 1000}}  # the last switch to t2 failed: no new switch before `hold` ends


# owner 23.11: the module defaults now follow the product (a failed server is excluded 30 min, no return to the primary on its own,
# the walk order per the product setting). The mechanics cases of this file keep their original meaning with the former values.
LEGACY = {'block_steps': [60, 120, 300], 'return_primary': 'always', 'return_after': 60}


def seq(name, model, cfg, ticks, st0=None):
    return {'name': name, 'model': model, 'cfg': dict(LEGACY, **(cfg or {})), 'st0': st0 or {}, 'lcfg': S.LCFG, 'ticks': ticks}


SEQS = [
    # the other member answers but its switch just failed (hold): the carrier's servers are searched, not its peer restarted
    seq('hold-servers-first', 'pair', BASE, [[DEAD1, 1, T, F, None], [DEAD1, 2, T, F, None], [DEAD1, 17, T, F, None]],
        FAILED_SWITCH),
    # the whole list is tried during the hold, then (nothing left to try) the restart of the carrier follows
    seq('hold-all-servers-then-restart', 'pair', BASE,
        [[DEAD1, 1, T, F, None]] + [[DEAD1, 2 + 15 * i, T, F, None] for i in range(6)], FAILED_SWITCH),
    # every other server blocked BEFORE this failure: a12-82 W1 - the walk still tries them (a block from before only orders); before -82
    # this was «nothing to try -> a restart of the carrier»
    seq('hold-nothing-left-restart', 'pair', BASE, [[DEAD1, 1, T, F, None], [DEAD1, 2, T, F, None]],
        dict(FAILED_SWITCH, blocked={'s2': 900, 's3': 900, 's5': 900, 's6': 900})),
    # both members dead: the carrier's channel is still searched before any restart
    seq('both-dead-servers-first', 'pair', BASE,
        [[BOTH, 1, T, F, None], [BOTH, 2, T, F, None], [BOTH, 17, T, F, None]]),
    # the setting off: the old order (restart first)
    seq('both-dead-server-first-off', 'pair', dict(BASE, server_first='off'),
        [[BOTH, 1, T, F, None], [BOTH, 2, T, F, None]]),
    # an OpenVPN attempt the executor still holds is waited for only `hold_max` seconds (pending_wait 11, hold_max 40)
    seq('hold-pending-capped', 'ovpn', dict(BASE, hold_max=40),
        [[DEAD1, 1, T, F, {'ovpn_next': {'t1': T}}], [DEAD1, 2, T, 'pending', {'ovpn_next': {'t1': T}}]] +
        [[DEAD1, n, T, F, {'ovpn_next': {'t1': T}}, ['t1']] for n in (7, 17, 27, 37, 47, 52, 57)]),
    # the owner's choice holds the CHANNEL (the member), never a server: no return to the primary while it is held ...
    seq('manual-held-no-return', 'pair_t2', RET, [[ALIVE, n, T, T, HELD] for n in (1, 10, 20, 40, 100)]),
    # ... the same pair without the hold goes back to the primary (control)
    seq('manual-not-held-returns', 'pair_t2', RET, [[ALIVE, n, T, T, None] for n in (1, 10, 20)]),
    # a hold on a member that is not the carrier is stale: ignored
    seq('manual-stale-hold-ignored', 'pair_t2', RET, [[ALIVE, n, T, T, {'manual': {'c1': 't1'}}] for n in (1, 10, 20)]),
    # a held channel that fails: its servers are searched first, the pair leaves it only when none is left
    seq('manual-held-dead-servers-first', 'pair_t2', BASE,
        [[{'t1': T, 't2': F}, n, T, F, HELD] for n in (1, 2, 17, 32)]),
]


def run(s):
    model = MODELS[s['model']]
    st, out = dict(s['st0']), []
    for t in s['ticks']:
        probes, now, wan, ok, facts = t[:5]
        for tid in (t[5] if len(t) > 5 else []):
            st = ov_ctl.hold_pending(st, tid, now, s['cfg'])
        act, st = ov_ctl.decide(model, st, probes, now, s['cfg'], wan, facts)
        model, st = S.apply(model, st, act, ok, now, s['cfg'])
        st = ov_ctl.prune(st, now, s['cfg'])
        out.append({'act': act, 'st': st})
    return out


def build():
    return {'_about': 'Shared cases of the own VPN golden rule review 23.11 (2). Generated by gen_ov_cases_x.py - do not '
                      'edit by hand.', 'models': MODELS, 'ctl': [dict(s, out=run(s)) for s in SEQS]}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_x.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_x.json: %d sequences' % len(data['ctl']))
