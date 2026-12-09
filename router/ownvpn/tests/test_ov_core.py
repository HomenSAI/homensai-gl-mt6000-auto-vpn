# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module core (stage 1, emulation only, default OFF) - router/ownvpn/{py,lua}.

- the shared cases ov_cases.json are exactly what the Python reference produces now (gen_ov_cases.build());
- the Lua twin answers every shared case like Python (ov_driver.lua; runs where lua5.1 + lua-cjson exist, e.g. the image
  homensai-vpn-python39:local - see router/ownvpn/run_tests.sh; skipped otherwise);
- every plan applied on the kernel emulator (ov_emu) gives exactly ov_plan.after(desired), with the safety invariants after
  EVERY step (no rule into a table without a blackhole = no WAN leak window; the kill switch allows every active route;
  never two carriers on one interface);
- a failure injected at every command step (not applied / applied then failed) followed by ov_journal.rollback gives back
  the kernel as it was, except a link deleted by an undo-less cleanup step;
- no secret (private key, preshared key) in any argv, undo argv, text, model or case file;
- the codes: one table, number 005-015-NNN, RU+EN decoding, every code used by the code exists, unknown code raises;
- isolation: nothing of router/ownvpn is under router/files (the shipping package path is unchanged)."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_emu  # noqa: E402
import ov_import  # noqa: E402
import ov_journal  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402

CASES_PATH = HERE / 'ov_cases.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')


def norm(v):
    """JSON shape equality across the twins: None/null keys dropped, {} == [] (cjson encodes an empty table as {})."""
    if isinstance(v, dict):
        out = {k: norm(x) for k, x in v.items() if x is not None}
        return [] if not out else out
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v]
    return v


def roundtrip(v):
    return json.loads(json.dumps(v))


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(G.build())), norm(CASES),
                         'ov_cases.json is stale: run python router/ownvpn/tests/gen_ov_cases.py and review the diff')

    def test_cases_cover_the_lessons(self):
        notes = ' '.join(n['code'] for n in CASES['imports'][0]['model']['notes'])
        for key in ('OWN-WG-ENDPOINT-POOL', 'OWN-WG-KEY-BAD', 'OWN-DUP-SERVER', 'OWN-COUNTRY-OUTSIDE', 'OWN-OVPN-DEFERRED',
                    'OWN-VALUE-UNSAFE', 'OWN-WG-ENDPOINT-BAD', 'OWN-WG-ADDRESS-BAD', 'OWN-RULE-UNSUPPORTED'):
            self.assertIn(ov_codes.code(key), notes, key)
        names = [p['name'] for p in CASES['plans']]
        for n in ('boot', 'noop', 'server-change', 'identity-change', 'pair-switch', 'teardown', 'boot-pair-first',
                  'boot-fail-closed'):
            self.assertIn(n, names)


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_codes_table_equal(self):
        py = [[c, r['number'], r['key'], r['class'], r['ru'], r['en'], ov_codes.describe(c), ov_codes.describe(c, 'en'),
               ov_codes.describe(c, 'de')]
              for c, r in ((row[0], ov_codes.CODES[row[0]]) for row in ov_codes.ROWS)]
        self.assertEqual(self.out['codes'], py)
        self.assertTrue(self.out['unknown_code_raises'])

    def test_uci(self):
        for i, c in enumerate(CASES['uci']):
            self.assertEqual(norm(self.out['uci'][i]), norm(c['out']), c['text'])

    def test_validators(self):
        self.assertEqual(norm(self.out['validators']), norm(CASES['validators']['out']))

    def test_imports(self):
        for i, c in enumerate(CASES['imports']):
            got = self.out['imports'][i]
            self.assertEqual(norm(got['model']), norm(c['model']), 'import %d' % i)
            self.assertEqual(norm(got['secret_refs']), norm(c['secret_refs']), 'import %d' % i)
            self.assertEqual(norm(got['desired']), norm(c['desired']), 'import %d' % i)
            self.assertIsNone(got['secret_check'])

    def test_selects_and_switches(self):
        for i, c in enumerate(CASES['selects']):
            self.assertEqual(norm(self.out['selects'][i]), norm(c['out']), c)
        for i, c in enumerate(CASES['switches']):
            self.assertEqual(norm(self.out['switches'][i]), norm(c['out']), c['args'])

    def test_chain_rebuilt_in_lua(self):
        by = {p['name']: p for p in CASES['plans']}
        for name in ('server-change', 'identity-change', 'pair-switch', 'boot-pair-first'):
            self.assertEqual(norm(self.out['chain'][name]), norm(by[name]['desired']), name)
        self.assertEqual(norm(self.out['chain']['after-pair']), norm(by['boot-then-lanes']['observed']))

    def test_plans(self):
        for i, c in enumerate(CASES['plans']):
            self.assertEqual(norm(self.out['plans'][i]['plan']), norm(c['plan']), c['name'])
            self.assertEqual(norm(self.out['plans'][i]['after']), norm(c['after']), c['name'])

    def test_journal_boot_lines_gl(self):
        for i, c in enumerate(CASES['journal']):
            self.assertEqual(norm(self.out['journal'][i]), norm(c['out']), c)
        for i, c in enumerate(CASES['boots']):
            self.assertEqual(norm(self.out['boots'][i]), norm(c['out']), c['input'])
        self.assertEqual(self.out['lines'], [c['out'] for c in CASES['lines']])
        for i, c in enumerate(CASES['gl']):
            for k in ('backup', 'off', 'restore'):
                self.assertEqual(norm(self.out['gl'][i].get(k)), norm(c[k]), (i, k))


def _texts(plan, k):
    return plan['texts'].get(k)


def _norm_after(o):
    """ov_plan.after / observed record -> the emulator's observed() form."""
    if not o:
        o = {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None}
    links = sorted(({'dev': l['dev'], 'identity': l['identity'], 'address': list(l['address']), 'mtu': l['mtu']}
                    for l in o['links']), key=lambda x: x['dev'])
    peers = sorted(({'dev': p['dev'], 'pub': p['pub'], 'host': p['host'], 'port': p['port'], 'keepalive': p['keepalive'],
                     'psk': bool(p.get('psk')), 'allowed': bool(p.get('allowed'))} for p in o['peers']),
                   key=lambda x: (x['dev'], x['pub']))
    rules = sorted((r['prio'], (('iif', r['iif'], 'lookup', str(r['table'])) if r.get('iif') else
                                ('fwmark', '%s/%s' % (r['mark'], r['mask']), 'lookup', str(r['table'])))
                    + (('suppress_prefixlength', str(r['suppress'])) if r.get('suppress') is not None else ()))
                   for r in o['rules'])
    return {'links': links, 'peers': peers, 'routes': sorted(o['routes'], key=lambda r: r['table']),
            'blackholes': sorted(o['blackholes']), 'rules': rules, 'nft': o['nft']}


def _kernel_obs(k):
    o = k.observed()
    o['peers'] = sorted(o['peers'], key=lambda x: (x['dev'], x['pub']))
    return o


def _run_step(k, plan, s):
    if s['kind'] == 'wait':
        return
    stdin = s.get('stdin')
    k.run(s['argv'], stdin, _texts(plan, stdin) if stdin else None)


class Emulator(unittest.TestCase):
    def scenarios(self):
        return G.scenario_plans()

    def test_every_plan_reaches_the_desired_state_safely(self):
        for name, d, o in self.scenarios():
            with self.subTest(name):
                k = ov_emu.Kernel.from_observed(o)
                plan = G.build_plan(name, d, o)
                for s in plan['steps']:
                    _run_step(k, plan, s)
                    self.assertEqual(k.check(), [], '%s step %d %s' % (name, s['n'], s.get('argv')))
                self.assertEqual(_kernel_obs(k), _norm_after(ov_plan.after(d)), name)
                again = ov_plan.build(d, ov_plan.after(d))
                self.assertEqual(again['steps'], [], name + ': a second build must be empty (idempotent)')

    def test_lane_set_survives_a_reapply(self):
        d0 = ov_model.desired(G.model_of(0))
        k = ov_emu.Kernel()
        plan = ov_plan.build(d0, None)
        for s in plan['steps']:
            _run_step(k, plan, s)
        k.lanes['lane_dst_net7749'] = ['198.51.100.9']
        m = G.model_of(0)
        sel = ov_model.select_server(m, 't1', {'now': 1})
        d1 = ov_model.desired(ov_model.apply_server(m, 't1', sel['to']))
        p2 = ov_plan.build(d1, ov_plan.after(d0))
        for s in p2['steps']:
            _run_step(k, p2, s)
        self.assertEqual(k.lanes['lane_dst_net7749'], ['198.51.100.9'])

    def test_failure_at_every_step_rolls_back(self):
        for name, d, o in self.scenarios():
            plan = G.build_plan(name, d, o)
            cmds = [s for s in plan['steps'] if s['kind'] == 'cmd']
            for s_fail in cmds:
                for applied in (False, True):
                    with self.subTest(name=name, step=s_fail['n'], applied=applied):
                        k = ov_emu.Kernel.from_observed(o)
                        before = _kernel_obs(k)
                        j = ov_journal.begin(plan, 'b1', 0)
                        for s in plan['steps']:
                            if s['n'] == s_fail['n']:
                                if applied:
                                    _run_step(k, plan, s)
                                j, code = ov_journal.step_failed(j, s['n'])
                                self.assertEqual(code, ov_codes.code('OWN-JOURNAL-FAILED'))
                                break
                            _run_step(k, plan, s)
                            j, code = ov_journal.step_done(j, s['n'])
                            self.assertEqual(code, ov_codes.code('OWN-JOURNAL-STEP'))
                        complete = ov_journal.rollback_complete(plan, j)
                        for u in ov_journal.rollback(plan, j):
                            if u.get('only_if_applied') and not applied:
                                continue
                            try:
                                k.run(u['argv'], u.get('stdin'), _texts(plan, u.get('stdin')) if u.get('stdin') else None)
                            except ov_emu.EmuError:
                                if not u['may_fail']:
                                    raise
                            self.assertEqual([b for b in k.check() if 'kill switch' not in b], [])
                        after = _kernel_obs(k)
                        lost = [s for s in plan['steps'][:s_fail['n']] if s.get('irreversible')]
                        self.assertEqual(complete, not lost)
                        if lost:  # the journal says ROLLBACK-INCOMPLETE and the way out is the GL restore
                            self.assertEqual({x['phase'] for x in lost}, {'cleanup'})
                        elif name in G.FAIL_CLOSED and s_fail['n'] > 1 - int(applied):
                            # fail closed: everything is undone except the kill switch, which stays (LAN -> WAN closed)
                            self.assertEqual(dict(after, nft=None), dict(before, nft=None))
                            self.assertEqual(after['nft'], plan['texts']['nft:union'])
                        else:
                            self.assertEqual(after, before)

    def test_waits_required_only_for_carriers(self):
        m1 = G.model_of(1)
        plan = ov_plan.build(ov_model.desired(m1), None)
        waits = [(s['dev'], s['required']) for s in plan['steps'] if s['kind'] == 'wait']
        self.assertEqual(waits, [('ovw1', True), ('ovw2', False)])

    def test_server_change_never_recreates_the_interface(self):
        by = {n: (d, o) for n, d, o in self.scenarios()}
        for name in ('server-change', 'identity-change', 'pair-switch'):
            plan = ov_plan.build(*by[name])
            for s in plan['steps']:
                if s['kind'] == 'cmd':
                    self.assertNotIn(s['argv'][:3], (['ip', 'link', 'add'], ['ip', 'link', 'del']), name)
                    self.assertNotIn('ifup', s['argv'])
                    if name != 'pair-switch':
                        self.assertNotIn('conntrack', s['argv'])
        pair = ov_plan.build(*by['pair-switch'])
        # Ф2 (owner decision 21.11 #10): the old tunnel has ANOTHER address (10.5.0.2) than the new one -> exactly one
        # targeted deletion of its NAT entries right after the route replace; never a flush
        self.assertEqual([s['argv'] for s in pair['steps'] if s['kind'] == 'cmd'],
                         [['ip', 'route', 'replace', 'default', 'dev', 'ovw2', 'table', '5201', 'proto', '199'],
                          ['conntrack', '-D', '-f', 'ipv4', '--reply-dst', '10.5.0.2']])
        self.assertEqual(pair['steps'][-1]['ok_rc'], [0, 1])
        # Nano D3: the move waits for a live session of the target tunnel first
        self.assertEqual([(s['kind'], s.get('dev'), s.get('required')) for s in pair['steps']],
                         [('wait', 'ovw2', True), ('cmd', None, None), ('cmd', None, None)])
        d, o = by['pair-switch']
        off = ov_plan.build(dict(d, conntrack=False), o)  # the user setting off: no deletion at all
        self.assertEqual([s['argv'][0] for s in off['steps'] if s['kind'] == 'cmd'], ['ip'])

    def test_fail_closed_never_removes_the_kill_switch(self):
        d0 = ov_model.desired(G.model_of(0))
        plan = ov_plan.build(d0, None, True)
        self.assertIsNone(plan['steps'][0]['undo'])
        self.assertEqual(plan['steps'][0]['argv'], ['nft', '-f', '/dev/stdin'])
        open_plan = ov_plan.build(d0, None)
        self.assertEqual(open_plan['steps'][0]['undo']['argv'], ['nft', 'delete', 'table', 'inet', 'homensai_ov'])


class Secrets(unittest.TestCase):
    def test_no_secret_anywhere(self):
        for c in G.IMPORTS:
            model, secrets = ov_import.import_gl(c['texts'], c['opts'])
            values = [v for v in secrets.values()]
            blob = json.dumps(model)
            for v in values:
                self.assertNotIn(v, blob)
            plan = ov_plan.build(ov_model.desired(model), None)
            self.assertIsNone(ov_plan.check_secrets(plan, secrets))
        def outputs(v):  # every answer of the case file; the GL input texts ('input') legitimately hold the fake keys
            if isinstance(v, dict):
                return {k: outputs(x) for k, x in v.items() if k != 'input'}
            if isinstance(v, list):
                return [outputs(x) for x in v]
            return v
        text = json.dumps(outputs(CASES))
        for v in (G.PRIV_A, G.PRIV_B, G.PRIV_C, G.PSK_B):
            self.assertNotIn(v, text)

    def test_guard_catches_a_key_in_argv(self):
        model, secrets = ov_import.import_gl(G.TEXTS, {})
        plan = ov_plan.build(ov_model.desired(model), None)
        plan['steps'][1]['argv'] = plan['steps'][1]['argv'] + [secrets['key:i1']]
        self.assertEqual(ov_plan.check_secrets(plan, secrets), ov_codes.code('OWN-SECRET-IN-ARGV'))

    def test_keys_only_through_stdin(self):
        model, secrets = ov_import.import_gl(G.TEXTS, {})
        plan = ov_plan.build(ov_model.desired(model), None)
        for s in plan['steps']:
            if s['kind'] == 'cmd' and ('private-key' in s['argv'] or 'preshared-key' in s['argv']):
                self.assertEqual(s['argv'][s['argv'].index('private-key' if 'private-key' in s['argv'] else 'preshared-key') + 1],
                                 '/dev/stdin')
                self.assertIn(s['stdin'], secrets)


class Codes(unittest.TestCase):
    def test_table(self):
        nums = set()
        for c, r in ov_codes.CODES.items():
            self.assertRegex(c, r'^VPN-OWN-[0-9]{3}$')
            self.assertEqual(r['number'], '005-015-' + c[-3:])
            self.assertIn(r['class'], ('info', 'temp', 'perm'))
            self.assertTrue(r['ru'] and r['en'])
            self.assertNotIn(r['number'], nums)
            nums.add(r['number'])
        with self.assertRaises(KeyError):
            ov_codes.describe('VPN-OWN-999')
        with self.assertRaises(KeyError):
            ov_codes.code('OWN-NOPE')
        with self.assertRaises(KeyError):
            ov_journal.line('VPN-OWN-999', [])

    def test_every_key_used_exists(self):
        for path in list((ROOT / '../files/usr/lib/homensai-ov/py').glob('*.py')) + list((ROOT / '../files/usr/lib/homensai-ov/lua').glob('*.lua')):
            text = path.read_text(encoding='utf-8')
            for key in re.findall(r"""C\(['"](OWN-[A-Z-]+)['"]\)|code\(['"](OWN-[A-Z-]+)['"]\)""", text):
                k = key[0] or key[1]
                self.assertIn(k, ov_codes.BY_KEY, '%s uses an unknown key %s' % (path.name, k))
            for key in re.findall(r"""['"](OWN-[A-Z-]+)['"]""", text):
                if key in ('OWN-',):
                    continue
                self.assertIn(key, ov_codes.BY_KEY, '%s names an unknown key %s' % (path.name, key))

    def test_group_015_belongs_only_to_the_module(self):
        # stage Б part 1 (b510bc27) moved the VPN-OWN codes into the product database: 005-015-NNN is ours alone now
        db = json.loads((ROOT.parent.parent / 'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
        for x in db['codes']:
            if str(x.get('number', '')).startswith('005-015-'):
                self.assertTrue(x['code'].startswith('VPN-OWN-'), x['code'])


class Isolation(unittest.TestCase):
    def test_package_place_and_inert_install(self):
        """Stage Б part 3: the module ships in the package under /usr/lib/homensai-ov only (py, lua, service), apart
        from the product's own modules; installing the package starts nothing of it: no init script, hotplug or cron
        entry of the module is installed (the service files stay inside /usr/lib/homensai-ov/service until the owner
        turns the mode on), so a user who never enables «Полное управление VPN» gets exactly the old behaviour."""
        files = ROOT.parent / 'files'
        own = files / 'usr/lib/homensai-ov'
        for p in files.rglob('ov_*'):
            self.assertIn(own, p.parents, 'own VPN module file outside usr/lib/homensai-ov: %s' % p)
        for p in files.rglob('*homensai-ov*'):
            self.assertTrue(p == own or own in p.parents, 'own VPN entry point installed by the package: %s' % p)
        self.assertTrue((own / 'lua/ov_main.lua').is_file() and (own / 'py/ov_main.py').is_file())
        self.assertFalse((files / 'usr/lib/homensai-vpn/lua/ov_plan.lua').exists())


if __name__ == '__main__':
    unittest.main()
