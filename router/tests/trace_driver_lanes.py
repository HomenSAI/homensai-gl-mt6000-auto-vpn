#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Trace-conformance driver of the lane apply, Python line (tools/formal/trace_lanes.py, lanes step 3b part 2).

Runs the REAL pair_auto.lane_start / lane_resume_boot on the fake router of tests/test_pair_lanes.World and applies
the scenario events (tools/formal/trace_lanes.generate): p1_down/p1_up/p2_down/p2_up (the managed lane's tunnels),
pair_down/pair_up, wan_down/wan_up, new_good/new_bad (the outcome of a server move's verification), dispatch (the
dispatcher's hand-off, by the rule of lane_dispatch on this state), pass, pass_foreign (a foreign edit of a pair rule
lands at the commit), crash@k / power@k (the process dies at the k-th router command of the pass; a power cut also
loses the staged uci changes and RAM), boot (the supervisor start). After every event the abstract state is read
back from the product files and the fake router. Lua twin: tests/lua/trace_driver_lanes.lua.

  python3 router/tests/trace_driver_lanes.py scenarios.json traces.json
"""
import copy
import json
from pathlib import Path
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE))
import lane_apply as A  # noqa: E402
import native_switch as n  # noqa: E402
import pair_auto as pair  # noqa: E402
import pair_policy  # noqa: E402
from test_pair_lanes import World, ON, REVISION  # noqa: E402
from unittest.mock import patch  # noqa: E402

PHASES = ('APPLYING', 'VERIFYING', 'DONE', 'ROLLING-BACK', 'ROLLED-BACK', 'FAILED')


class Driver:
    def __init__(self, lanes, start):
        self.w = World(lanes, start=start)
        self.state = self.w.session('rolled-back')
        self.p1 = self.p2 = self.pup = self.wan = self.new_good = True
        self.req = '-'
        self.kind = None
        self.crashed = False
        self.auto = True
        self.owner = False
        self.press_at_probe = False
        self.w.health = self.health

    def lane(self, i):
        names = [r[0] for r in self.w.router.committed]
        opts = {r[0]: r[2] for r in self.w.router.committed}
        first = 2 if names.index('lane%d_ov' % i) < names.index('lane%d_wg' % i) else 1
        moved = (opts['lane%d_wg' % i].get('peer_id') != str(100 + i)) != (opts['lane%d_ov' % i].get('client_id') != str(200 + i))
        return [first, 1 if moved else 0, 1 if opts['lane%d_ov' % i].get('enabled') == '1' else 0]

    def health(self, identifier):
        if self.press_at_probe:
            self.owner = True   # the owner presses Stop while the lane change is being verified
            self.press_at_probe = False
        if self.kind == 'server':
            return self.new_good
        return self.p1 if identifier.startswith('wireguard:') else self.p2

    def want(self):
        """lane_dispatch.decide for the managed lane on this state (the rule of model.lane_want)."""
        first = self.lane(1)[0]
        carrying = self.p1 if first == 1 else self.p2
        if not self.wan or not (self.pup or carrying or self.w.lanes > 1):
            return '-'
        if first == 2 and self.p1:
            return 'return'
        if not carrying:
            return 'protocol' if first == 1 and self.p2 else 'server'
        return '-'

    def hand_off(self, kind):
        first = self.lane(1)[0]
        opts = {r[0]: r[2] for r in self.w.router.committed}
        if kind == 'protocol':
            row = {'lane_id': 6010, 'action': 'protocol', 'tunnel_id': 6010, 'to_tunnel_id': 6011, 'from': None, 'to': None}
        elif kind == 'return':
            row = {'lane_id': 6010, 'action': 'return', 'tunnel_id': 6011, 'to_tunnel_id': 6010, 'from': None, 'to': None}
        elif first == 1:
            cur = opts['lane1_wg']['peer_id']
            row = {'lane_id': 6010, 'action': 'server', 'tunnel_id': 6010, 'to_tunnel_id': None, 'from': '10004_' + cur,
                   'to': '10004_' + ('999' if cur == '101' else '101')}
        else:
            cur = opts['lane1_ov']['client_id']
            row = {'lane_id': 6010, 'action': 'server', 'tunnel_id': 6011, 'to_tunnel_id': None, 'from': '1_' + cur,
                   'to': '1_' + ('999' if cur == '201' else '201')}
        row['time'] = pair.time.time()
        self.w.files['/run/' + A.REQUEST] = json.dumps(row)
        self.kind = kind

    def bound(self):
        w, state = self.w, self.w.saved
        try:
            with w.patched(state):
                live = w.order()
                return bool(w.identity(w.rows()) == state['network_identity'] and not pair.changed(state, w.configs())
                            and pair_policy.state_order_matches(state, w.journal, live)
                            and (state['selected_policy']['order'], state['selected_policy']['hash']) == live)
        except Exception:  # noqa: BLE001 - a damaged session is not bound
            return False

    def observe(self):
        rec = self.w.lane_record()
        return {'jr': rec['phase'] if isinstance(rec, dict) and rec.get('phase') in PHASES else 'NONE',
                'lc': 'lane_change' in (self.w.saved or {}), 'rt': [self.lane(i) for i in range(1, self.w.lanes + 1)],
                'bound': self.bound(), 'req': self.req,
                'up': [[self.p1, self.p2]] + [[True, True]] * (self.w.lanes - 1), 'pup': self.pup, 'wan': self.wan,
                'auto': self.auto, 'owner': self.owner}

    def run_pass(self, die=None, power=False, foreign=False):
        w = self.w
        state = copy.deepcopy(w.saved)
        if foreign:
            def edit(router):
                row = next(r for r in router.committed if r[0] == 'pair_ov')
                row[2]['enabled'] = '0'
            w.foreign = edit
        real = w.router.exec
        calls = {'n': 0}
        died = []

        def dying(argv, seconds):
            calls['n'] += 1
            if die is not None and calls['n'] == die:
                died.append(1)
                raise SystemExit('died')
            return real(argv, seconds)
        w.router.exec = dying
        try:
            with w.patched(state), patch.object(pair, '_lane_owner', side_effect=lambda directory=None: self.owner):
                pair.lane_start(w, state, ON, REVISION, w.journal)
        except SystemExit:
            pass
        finally:
            w.router.exec = real
            w.foreign = None
        if died and power:
            w.router.staged = None
            w.router.net_staged = None
        w.files.pop('/run/' + A.REQUEST, None)
        self.req = '-'
        return bool(died)

    def boot(self):
        with self.w.patched(copy.deepcopy(self.w.saved)):
            pair.lane_resume_boot(self.w)
        self.kind = None

    def event(self, e):
        if e in ('p1_down', 'p1_up'):self.p1 = e.endswith('up')
        elif e in ('p2_down', 'p2_up'):self.p2 = e.endswith('up')
        elif e in ('pair_down', 'pair_up'):self.pup = e.endswith('up')
        elif e in ('wan_down', 'wan_up'):self.wan = e.endswith('up')
        elif e in ('new_good', 'new_bad'):self.new_good = e == 'new_good'
        elif e == 'dispatch':
            want = self.want()
            if want != '-':
                self.hand_off(want)
            elif self.req != '-':
                self.w.files.pop('/run/' + A.REQUEST, None)
            self.req = want
        elif e in ('pass', 'pass_foreign'):
            self.run_pass(foreign=e == 'pass_foreign')
        elif e == 'pass_stop':
            self.press_at_probe = True
            self.run_pass()
            if self.press_at_probe:   # nothing was verified (no hand-off): it was a plain pass
                self.press_at_probe = False
                return 'pass'
        elif e == 'stop_honoured':
            if not self.owner:
                return None
            self.owner = False   # the lock is free: Stop takes it, Auto is off
            self.auto = False
        elif e.split('@')[0] in ('crash', 'power'):
            kind, at = e.split('@')
            self.crashed = self.run_pass(die=int(at), power=kind == 'power')
            if not self.crashed:
                return 'pass'   # the pass ended before its k-th router command: it was a whole pass
        elif e == 'boot':
            if not self.crashed:
                return None     # no crash happened: no supervisor start to record
            self.crashed = False
            self.boot()
        return e


def run(scenarios):
    out = []
    for sc in scenarios:
        trace = {'name': sc['name'], 'steps': []}
        try:
            d = Driver(sc['lanes'], sc.get('start', 'before'))
            trace['steps'].append({'event': 'init', 'obs': d.observe()})
            for e in sc['events']:
                done = d.event(e)
                if done is None:
                    continue
                trace['steps'].append({'event': done, 'obs': d.observe()})
                if done in ('pass_foreign', 'stop_honoured'):
                    break
        except Exception:  # noqa: BLE001 - reported as a driver error
            trace['error'] = traceback.format_exc()[-3000:]
        out.append(trace)
    return out


if __name__ == '__main__':
    scenarios = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    Path(sys.argv[2]).write_text(json.dumps(run(scenarios), sort_keys=True), encoding='utf-8')
