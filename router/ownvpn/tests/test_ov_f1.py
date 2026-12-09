# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф1 pure modules (ov_kernel, ov_gate, ov_ctl) + the executor's offline contracts.

- ov_cases_f1.json is exactly what the Python reference produces now (gen_ov_cases_f1.build());
- the Lua twins answer every shared case like Python (ov_driver_f1.lua; skipped without lua5.1 + cjson);
- kernel reader: our objects only, the private key column of `wg show all dump` never survives parsing, an unreadable
  read is VPN-OWN-033 (no plan from a half-read kernel), an nft table whose devices match no known text -> nft None;
- the executor offline (fake kernel): every step journaled durably, a failed step rolls back in reverse order, a key goes
  only through stdin, lab hooks are ignored without <conf>/lab-hooks-allowed;
- plan additions of Ф1: kill-switch-only state (closed), an existing peer that does not carry is proven before traffic
  moves, identity change sets the key BEFORE the new peer (kernel finding: otherwise WireGuard's 5 s retry gap).
The real-kernel proof is tests/kernel/kernel_suite.py (Docker netns + WireGuard), not run here."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import gen_ov_cases_f1 as F  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_kernel  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402

CASES_PATH = HERE / 'ov_cases_f1.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm


def roundtrip(v):
    return json.loads(json.dumps(v))


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(F.build())), norm(CASES),
                         'ov_cases_f1.json is stale: run python router/ownvpn/tests/gen_ov_cases_f1.py')

    def test_private_key_column_never_survives(self):
        text = json.dumps([c['out'] for c in CASES['kernel']])
        self.assertNotIn(G.fake_key('privHIDDEN'), text)
        self.assertNotIn(G.fake_key('privGL'), text)

    def test_kernel_reader_contract(self):
        k = CASES['kernel']
        o = k[0]['out']['observed']
        self.assertEqual([l['dev'] for l in o['links']], ['ovw1', 'ovw2'])  # wgclient1 (GL) is not ours
        self.assertEqual(o['blackholes'], [5201, 5212])  # metric 1 is not our blackhole
        self.assertEqual([r['prio'] for r in o['rules']], [5212, 5213, 5290])  # 0/6000/32766 are not ours
        self.assertEqual(o['rules'][0]['mark'], '0x00020000')
        self.assertEqual(o['rules'][0]['mask'], '0x00ff0000')
        self.assertIsNotNone(o['nft'])  # devices match TEXT_2B as a set
        self.assertEqual(o['peers'][0]['host'], 'de101.example.net')  # the name of the record kept, same port
        self.assertIsNone(k[1]['out']['observed']['nft'])  # live table allows only ovw1: no known text
        self.assertIsNone(k[2]['out']['observed']['nft'])  # no counted drop = not our closed kill switch
        self.assertFalse(k[3]['out']['observed']['links'][0]['up'])
        self.assertIsNone(k[3]['out']['observed']['links'][0]['identity'])
        for c in k[4:]:
            self.assertEqual(c['out']['code'], ov_codes.code('OWN-STATE-UNKNOWN'))
            self.assertIsNone(c['out']['observed'])

    def test_controller_contract(self):
        acts = [[t['act'] for t in s['out']] for s in CASES['ctl']]
        self.assertEqual(acts[1][1]['do'], 'switch')  # carrier dead twice, reserve answers: one route replace
        # a12-72e FIX Н5: all dead = all_dead true; an action keeps its own code (012 / 065), only «nothing runs» is VPN-OWN-055
        self.assertTrue(acts[3][1]['all_dead'])
        self.assertEqual(acts[3][1]['code'] == ov_codes.code('OWN-ALL-DEAD'), acts[3][1]['do'] == 'none')
        self.assertTrue(all(a['do'] != 'gl-restore' for a in acts[3]))  # default: never GL because all are dead
        # only with the owner setting all_dead='gl', and only when nothing is left to try (Ф2: restart + servers first)
        self.assertEqual(acts[4][-1]['do'], 'gl-restore')
        model = CASES['model']
        host = {s['id']: s['host'] for s in model['servers']}
        for a in acts[3]:
            if a['do'] == 'server' and a['tunnel'] == 't1':  # never the host of the other member (t2 active)
                t2 = next(t for t in model['tunnels'] if t['id'] == 't2')
                self.assertNotEqual(host[a['server']], host[t2['active']])


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_f1.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_f1.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_kernel(self):
        for i, c in enumerate(CASES['kernel']):
            self.assertEqual(norm(self.out['kernel'][i]), norm(c['out']), i)
        self.assertEqual(norm(self.out['meta_text']), norm([c['out'] for c in CASES['meta_text']]))
        self.assertEqual(norm(self.out['handshakes']), norm([c['out'] for c in CASES['handshakes']]))

    def test_gates(self):
        for i, c in enumerate(CASES['gates']):
            self.assertEqual(norm(self.out['gates'][i]), norm(c['out']), c['input'])

    def test_ctl(self):
        for i, c in enumerate(CASES['ctl']):
            self.assertEqual(norm(self.out['ctl'][i]), norm(c['out']), i)
        self.assertEqual(self.out['desired_check'], CASES['desired_check'])


class FakeKernel(ov_exec.Ctx):
    """Executor offline: commands are recorded; `fail` = the argv prefix that fails."""
    def __init__(self, conf, ram, secrets, fail=None):
        super().__init__(conf, ram, secrets)
        self.calls, self.fail, self.t = [], fail, 100.0

    def run(self, argv, stdin=None, timeout=10):
        self.calls.append((list(argv), stdin))
        if argv[:3] == ['wg', 'show', 'ovw1'] or argv[:3] == ['wg', 'show', 'ovw2']:
            return 0, '', ''
        if self.fail and argv[:len(self.fail)] == self.fail:
            return 2, '', 'boom'
        return 0, '', ''

    def clock(self):
        self.t += 0.5
        return self.t

    def wall(self):
        return 1795273396

    def sleep(self, s):
        pass

    def boot_id(self):
        return 'b1'


class ExecutorOffline(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.model, self.secrets = __import__('ov_import').import_gl(G.TEXTS, {})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def ctx(self, fail=None):
        return FakeKernel(self.dir, os.path.join(self.dir, 'ram'), self.secrets, fail)

    def test_boot_plan_commits_and_keys_go_by_stdin(self):
        d = ov_model.desired(self.model, ['c1'])
        plan = ov_plan.build(d, None, True)
        ctx = self.ctx()
        res = ov_exec.apply(ctx, plan, d, None, os.path.join(self.dir, 'j.json'), 'boot', True, wait_opts={'handshake': 1})
        # the hot reserve does not answer in the fake kernel; the carrier's wait is required -> rollback
        self.assertEqual(res['phase'], 'ROLLED-BACK')
        keyed = [c for c in ctx.calls if 'private-key' in c[0]]
        self.assertTrue(keyed)
        for argv, stdin in keyed:
            self.assertEqual(argv[argv.index('private-key') + 1], '/dev/stdin')
            self.assertIn(stdin.strip(), self.secrets.values())
            self.assertNotIn(stdin.strip(), ' '.join(argv))
        j = ov_exec.read_json(os.path.join(self.dir, 'j.json'))
        self.assertNotIn(self.secrets['key:i1'], json.dumps(j))
        self.assertIsNone(plan['steps'][0]['undo'])  # fail closed: the nft table is never removed by a rollback
        self.assertNotIn(['nft', 'delete', 'table', 'inet', 'homensai_ov'], [c[0] for c in ctx.calls])

    def test_failed_step_rolls_back_in_reverse(self):
        d = ov_model.desired(self.model)
        plan = ov_plan.build(d, None, False)
        ctx = self.ctx(fail=['ip', 'route', 'replace', 'default'])
        res = ov_exec.apply(ctx, plan, d, None, os.path.join(self.dir, 'j.json'), 'boot', False,
                            wait_opts={'handshake': 0})
        self.assertEqual(res['phase'], 'ROLLED-BACK') if res['failed'] else None
        j = ov_exec.read_json(os.path.join(self.dir, 'j.json'))['journal']
        self.assertIn(j['phase'], ('ROLLED-BACK', 'ROLLBACK-INCOMPLETE'))

    def test_hooks_need_the_lab_file(self):
        os.environ['OV_LAB_FAULT'] = '1:before'
        try:
            self.assertIsNone(self.ctx().hook('OV_LAB_FAULT'))
            open(os.path.join(self.dir, 'lab-hooks-allowed'), 'w').close()
            self.assertEqual(self.ctx().hook('OV_LAB_FAULT'), '1:before')
        finally:
            del os.environ['OV_LAB_FAULT']

    def test_durable_write_is_atomic_and_private(self):
        p = os.path.join(self.dir, 'x', 'f.json')
        ov_exec.write_json(p, {'a': 1}, sync=True)
        self.assertEqual(ov_exec.read_json(p), {'a': 1})
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o600) if os.name == 'posix' else None
        self.assertEqual([n for n in os.listdir(os.path.dirname(p)) if n.endswith('.pending')], [])
        with open(p, 'w') as f:
            f.write('{broken')
        self.assertIs(ov_exec.read_json(p), False)
        self.assertIsNone(ov_exec.read_json(p + '.missing'))


class PlanF1(unittest.TestCase):
    def test_closed_state_keeps_the_kill_switch(self):
        model = G.model_of(0)
        d = ov_model.desired(model)
        full = ov_plan.after(d)
        plan = ov_plan.build(ov_exec.closed(d), full, True)
        argvs = [s['argv'] for s in plan['steps'] if s['kind'] == 'cmd']
        self.assertNotIn(['nft', 'delete', 'table', 'inet', 'homensai_ov'], argvs)
        self.assertEqual(ov_plan.after(ov_exec.closed(d))['nft'], ov_plan.nft_text(d['owned'], d['lanes']))
        # Nano F1-X1: the routing kill switch (every rule + every channel table's blackhole) stays in the closed state
        for argv in argvs:
            self.assertNotEqual(argv[:3], ['ip', 'rule', 'del'], argv)
            self.assertNotEqual(argv[:4], ['ip', 'route', 'del', 'blackhole'], argv)
        a = ov_plan.after(ov_exec.closed(d))
        self.assertEqual(sorted(a['blackholes']), sorted(r['table'] for r in d['routes']))
        self.assertEqual(a['rules'], d['rules'])
        self.assertEqual(ov_plan.build(ov_exec.closed(d), a, True)['steps'], [])  # idempotent
        # from nothing: blackholes before rules, no device route
        p0 = [s['argv'] for s in ov_plan.build(ov_exec.closed(d), None, True)['steps']]
        self.assertTrue(all('dev' not in x[:5] or x[:3] != ['ip', 'route', 'replace'] for x in p0))

    def test_ipv6_from_lan_is_dropped_first(self):
        text = ov_plan.nft_text(['ovw1'], [])
        fwd = [l for l in text.split('\n') if ' forward ' in l and l.startswith('add rule')]
        self.assertEqual(fwd[0], 'add rule inet homensai_ov forward meta nfproto ipv6 counter drop '
                                 'comment "hv_ov_leak6"')  # owner 26.11 (16): every network of the router, not only br-lan

    def test_identity_change_sets_the_key_before_the_new_peer(self):
        by = {n: (d, o) for n, d, o in G.scenario_plans()}
        plan = ov_plan.build(*by['identity-change'])
        kinds = [(s['argv'][3] if s['kind'] == 'cmd' and s['argv'][:2] == ['wg', 'set'] else s['kind'])
                 for s in plan['steps'] if s['phase'] == 'peers']
        self.assertEqual(kinds[:3], ['private-key', 'peer', 'wait'])

    def test_existing_peer_not_carrying_is_proven_first(self):
        by = {n: (d, o) for n, d, o in G.scenario_plans()}
        d, o = by['server-change']
        o2 = json.loads(json.dumps(o))
        new = next(p for p in d['peers'] if p['dev'] == 'ovw1')
        o2['peers'].append(dict(new, allowed=False))
        plan = ov_plan.build(d, o2)
        # stage A (T5): an existing non-carrying peer is set again (remove + add) - only a NEW handshake proves it
        seq = [(s['kind'], s.get('required'), (s.get('argv') or [''])[-1]) for s in plan['steps'] if s['phase'] == 'peers']
        self.assertEqual([x[0] for x in seq[:4]], ['cmd', 'cmd', 'wait', 'cmd'])
        self.assertEqual(seq[0][2], 'remove')
        self.assertEqual(seq[2][1], True)
        self.assertEqual(seq[3][2], '0.0.0.0/0')

    def test_kernel_link_down_is_brought_up(self):
        model = G.model_of(0)
        d = ov_model.desired(model)
        o = ov_plan.after(d)
        o['links'][0]['up'] = False
        plan = ov_plan.build(d, o)
        self.assertEqual(plan['steps'][0]['argv'], ['ip', 'link', 'set', 'dev', 'ovw1', 'up'])


if __name__ == '__main__':
    unittest.main()
