# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72c: the eight blockers of the first stage V run on the real MT3000 (GL 4.11.0, OpenWrt 21.02;
private/ownvpn/stage-v-72/REPORT.ru.md + BLOCKERS-so-far.ru.md). Each class names its blocker; every test fails on the -72b code
and passes now.
- B0  the gate reads the PRODUCT's real Auto state (ubus auto_live / the product's own files), never the uci option nobody writes;
- B1  the gate ships the values measured on the MT3000 (board, firmware, init hash) and needs no experiment-mark file;
- B2  `uci show` anonymous sections (`route_policy.@rule[0]`) are read;
- B3  the end_point NAMES of GL are resolved on the router (nslookup / resolveip / the resolver), keyless peers are skipped (003);
- B4  «confirmed» is ONE place: the settings.json the page's confirm writes is what the gate reads;
- B5  no `nft -j` anywhere (nftables-nojson): the kernel observer reads the plain `nft list table` text;
- B6  no /dev/stdin: a step's stdin text goes through a 0600 file of the 0700 run directory, removed right after;
- B7  the nat part (masquerade, DNS redirect) goes through iptables when nft has no nat/fib; feature detection; full rollback.
ov_cases_c72.json is exactly what the Python reference produces; the Lua twin answers like Python (ov_driver_c72.lua, ov_driver_c72b.lua)."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PKG = ROOT.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_c72 as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_emu  # noqa: E402
import ov_exec  # noqa: E402
import ov_gate  # noqa: E402
import ov_import  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_uci  # noqa: E402
import test_ov_core as core  # noqa: E402

CASES = json.loads((HERE / 'ov_cases_c72.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
POSIX = os.name == 'posix' and shutil.which('sh') is not None
C = ov_codes.code
norm = core.norm
BY = {c['name']: c for c in CASES['cases']}


def roundtrip(v):
    return json.loads(json.dumps(v))


def lua_run(driver, *args, stdin=None, env=None):
    r = subprocess.run([LUA, str(HERE / driver)] + [str(a) for a in args], input=stdin,
                       capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, **(env or {})))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver %s: rc=%d %s' % (driver, r.returncode, r.stderr[-800:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------------------------------------------------------------
class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(G.build())), norm(CASES),
                         'ov_cases_c72.json is stale: run python router/ownvpn/tests/gen_ov_cases_c72.py and review the diff')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_answers_like_python(self):
        got = lua_run('ov_driver_c72.lua', ROOT, HERE / 'ov_cases_c72.json')
        self.assertEqual(len(got), len(CASES['cases']))
        for g, c in zip(got, CASES['cases']):
            with self.subTest(c['name']):
                self.assertEqual(g['name'], c['name'])
                self.assertEqual(norm(g['out']), norm(c['out']))


def out_of(name):
    return BY[name]['out']


class B2AnonymousSections(unittest.TestCase):
    def test_anonymous_sections_get_stable_ids(self):
        secs, bad = out_of('uci-anonymous-sections')
        self.assertEqual(bad, 0)
        names = [s['.name'] for s in secs]
        for n in ('anon_device_0', 'anon_rule_0', 'anon_rule_1'):
            self.assertIn(n, names)
        rule = next(s for s in secs if s['.name'] == 'anon_rule_0')
        self.assertEqual((rule['.type'], rule['via'], rule['enabled']), ('rule', 'wgclient1', '1'))

    def test_the_numbering_is_the_one_of_the_text(self):
        secs, bad = out_of('uci-anonymous-numbering-per-text')
        self.assertEqual([(s['.name'], s['a']) for s in secs], [('anon_rule_1', '1'), ('anon_rule_0', '2')])

    def test_wrong_shapes_are_counted_never_guessed(self):
        secs, bad = out_of('uci-anonymous-bad-shapes')
        self.assertEqual([s['.name'] for s in secs], ['anon_rule_1'])
        self.assertEqual(bad, 5)

    def test_the_import_of_the_real_gl_shape_finds_the_channel(self):
        """-72b: route_policy.@rule[0] was dropped -> VPN-OWN-010 (no WireGuard server) and the enable button ended there."""
        r = out_of('import-names-resolved')
        self.assertEqual([c['role'] for c in r['model']['channels']], ['pair'])
        codes = [n['code'] for n in r['model']['notes']]
        self.assertNotIn(C('OWN-UCI-UNREADABLE'), codes)
        self.assertNotIn(C('OWN-NO-WG-SERVER'), codes)


class B3ResolvedEndpoints(unittest.TestCase):
    def test_names_become_ipv4_and_the_name_is_kept(self):
        r = out_of('import-names-resolved')
        by_name = {s['name']: s for s in r['model']['servers']}
        self.assertEqual(by_name['de1402.nordvpn.com']['host'], '198.51.100.12')
        self.assertEqual(by_name['de1402.nordvpn.com']['host_name'], 'de1402.nordvpn.com')
        self.assertTrue(by_name['de1402.nordvpn.com']['usable'])
        self.assertEqual(by_name['de1406.nordvpn.com']['host'], '203.0.113.6')  # a literal stays
        self.assertNotIn('host_name', by_name['de1406.nordvpn.com'])

    def test_keyless_peer_is_skipped_with_003_and_the_rest_is_imported(self):
        r = out_of('import-names-resolved')
        notes = {(n['code'], n['source']) for n in r['model']['notes']}
        self.assertIn((C('OWN-WG-KEY-MISSING'), 'wireguard:peer_2059'), notes)
        self.assertNotIn('de1404.nordvpn.com', [s['name'] for s in r['model']['servers']])
        self.assertGreaterEqual(len(r['model']['servers']), 3)

    def test_unresolved_name_keeps_104_only_for_that_server(self):
        r = out_of('import-names-resolved')
        s = next(s for s in r['model']['servers'] if s['name'] == 'de1405.nordvpn.com')
        self.assertFalse(s['usable'])
        self.assertEqual(s['code'], C('OWN-HOST-NOT-IPV4'))
        self.assertIn((C('OWN-HOST-RESOLVED'), 'ok=2 failed=1'),
                      {(n['code'], n.get('detail')) for n in r['model']['notes']})

    def test_a_city_pool_is_never_resolved(self):
        r = out_of('import-names-resolved')
        s = next(s for s in r['model']['servers'] if s['name'] == 'berlin')
        self.assertEqual(s['code'], C('OWN-WG-ENDPOINT-POOL'))
        self.assertEqual(s['host'], 'berlin.de.wg.nordhold.net')

    def test_without_a_resolver_nothing_changes(self):
        r = out_of('import-without-resolver-keeps-104')
        self.assertTrue(all(not s['usable'] or ov_import.ipv4(s['host']) for s in r['model']['servers']))
        self.assertNotIn(C('OWN-HOST-RESOLVED'), [n['code'] for n in r['model']['notes']])

    def test_the_provider_is_told_by_the_stored_name_not_by_the_resolved_ip(self):
        r = out_of('import-provider-of-resolved-name')
        self.assertEqual([s['provider'] for s in r['model']['servers']], ['nordvpn'])
        self.assertEqual([i['provider'] for i in r['model']['identities']], ['nordvpn'])
        self.assertEqual(r['model']['servers'][0]['host'], '198.51.100.12')

    def test_a_raising_resolver_is_just_not_resolved(self):
        def boom(name):
            raise RuntimeError(name)
        model, _ = ov_import.import_gl(G.TEXTS, {'resolve': boom})
        self.assertEqual(sum(1 for s in model['servers'] if s['usable']), 1)  # only the literal address


# ---------------------------------------------------------------------------------------------------------------------
def fake_run(rules, calls):
    def has_all(argv, words):
        return all(w in argv for w in words or [])

    def run(argv, stdin=None, timeout=10, max_out=None):
        calls.append(list(argv))
        for r in rules or []:
            ok = argv[0] == r['argv0'] and has_all(argv, r.get('has'))
            if ok and r.get('stdin_has'):
                ok = stdin is not None and all(sub in stdin for sub in r['stdin_has'])
            if ok:
                return r['rc'], r.get('out') or '', r.get('err') or ''
        return 0, '', ''
    return run


class FakeCtx:
    def __init__(self, rules, native=None):
        self.calls = []
        self.run = fake_run(rules, self.calls)
        self.now = 0
        self.fw = 'nft'
        self._native = native or []

    def clock(self):
        return self.now

    def native_resolve(self, name):
        return list(self._native)

    def boot_id(self):
        return 'boot-1'

    def sleep(self, s):
        pass


ALL_JUMPS = {('PREROUTING', 'HV_OV_DNS'), ('POSTROUTING', 'HV_OV_POST'), ('FORWARD', 'HV_OV_FWD'), ('PREROUTING', 'HV_OV_RAW'),
             ('INPUT', 'HV_OV_IN')}  # a12-107 (critic 107 HIGH-2)
NAT_REFUSED = [{'argv0': 'nft', 'has': ['-c'], 'stdin_has': ['type nat'], 'rc': 1,
                'err': 'Error: Could not process rule: No such file or directory\nadd chain inet'},
               {'argv0': 'nft', 'has': ['-c'], 'stdin_has': [' fib '], 'rc': 1, 'err': 'Error: Could not process rule: No such file'}]


class Mixin:
    def both(self, py_fn, case, driver='ov_driver_c72b.lua'):
        """-> (python answer, lua answer or None)."""
        py = roundtrip(py_fn(case))
        if not LUA:
            return py, None
        lua = lua_run(driver, PKG / 'lua', stdin=json.dumps(case), env={'OV_MAIN_LIB': '1'})
        return py, lua

    def same(self, py, lua, keys):
        if lua is None:
            return
        for k in keys:
            self.assertEqual(norm(py.get(k)), norm(lua.get(k)), k)


def facts_py(case):
    said = []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: said.append(line.split()[0] if line else None))
    calls = []
    app.ctx.run = fake_run(case.get('rules'), calls)
    app.ctx.sleep = lambda s: None
    app.ctx.boot_id = lambda: 'boot-1'
    app.wan_mtu_read = lambda: None
    if case.get('root'):
        app.root = case['root']
    f = app.gate_facts()
    out = {'auto_on': f['auto_on'], 'setting': f['setting'], 'mark': f['mark'], 'fw': f['tools']['fw'] or None, 'unread': f['unread'],
           'said': [s for s in said if s]}
    out['nft_checks'] = sum(1 for a in calls if a[:2] == ['nft', '-c'])
    if case.get('again'):
        app.gate_facts()
        out['nft_checks_after_second'] = sum(1 for a in calls if a[:2] == ['nft', '-c'])
    return out


class B0B1B4GateFacts(Mixin, unittest.TestCase):
    def dirs(self, settings=None, files=None):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = os.path.join(d.name, 'root')
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        for p in (conf, ram, os.path.join(root, 'var/run/homensai-vpn'), os.path.join(root, 'etc/homensai-vpn')):
            os.makedirs(p)
        if settings is not None:
            with open(os.path.join(conf, 'settings.json'), 'w', encoding='utf-8') as f:
                f.write(settings)
        for rel, text in (files or {}).items():
            with open(os.path.join(root, rel), 'w', encoding='utf-8') as f:
                f.write(text)
        return {'conf': conf, 'ram': ram, 'root': root}

    def run_facts(self, d, rules=None, **kw):
        case = dict(d, cmd='facts', rules=rules or [], **kw)
        py, lua = self.both(facts_py, case)
        self.same(py, lua, ('auto_on', 'setting', 'mark', 'fw', 'unread'))
        return py

    ON = '{"full_control": true, "full_control_consent": 1}'
    LIVE_ON = {'argv0': 'ubus', 'has': ['auto_live'], 'rc': 0, 'out': '{"auto_control":{"requested":"on","pair_phase":"RUNNING"}}'}
    LIVE_OFF = {'argv0': 'ubus', 'has': ['auto_live'], 'rc': 0, 'out': '{"auto_control":{"requested":"off","pair_phase":null}}'}
    NO_UBUS = {'argv0': 'ubus', 'has': ['auto_live'], 'rc': 4, 'err': 'Command failed: Not found'}

    def test_b0_running_auto_is_seen_through_the_product(self):
        f = self.run_facts(self.dirs(self.ON), [self.LIVE_ON])
        self.assertIs(f['auto_on'], True)  # the uci option the old gate read was never written: it said False
        self.assertEqual(ov_gate.check(dict(G.GOOD_FACTS, auto_on=f['auto_on']), ov_gate.effective_allow(None))['code'],
                         C('OWN-GATE-AUTO-ON'))

    def test_b0_a_stopped_auto_passes(self):
        f = self.run_facts(self.dirs(self.ON), [self.LIVE_OFF])
        self.assertIs(f['auto_on'], False)

    def test_b0_the_old_uci_option_is_not_read_any_more(self):
        rules = [{'argv0': 'uci', 'has': ['homensai_vpn.main.auto_enabled'], 'rc': 0, 'out': '1\n'},
                 {'argv0': 'uci', 'has': ['homensai_vpn.main.full_vpn_control'], 'rc': 0, 'out': 'on\n'}, self.LIVE_OFF]
        f = self.run_facts(self.dirs(), rules)
        self.assertIs(f['auto_on'], False)
        self.assertIsNone(f['setting'])  # not confirmed in settings.json: uci `on` does not count

    def test_b0_without_the_rpc_the_products_own_files_decide(self):
        d = self.dirs(self.ON, {'var/run/homensai-vpn/pair-auto-control.json': '{"mode": "on", "time": 100}'})
        self.assertIs(self.run_facts(d, [self.NO_UBUS])['auto_on'], True)
        d = self.dirs(self.ON, {'var/run/homensai-vpn/pair-auto-control.json': '{"mode": "on", "time": 100}',
                                'etc/homensai-vpn/native-stop.json': '{"requested": 200}'})
        self.assertIs(self.run_facts(d, [self.NO_UBUS])['auto_on'], False)  # the owner's Stop is later

    def test_b0_no_rpc_and_no_files_is_a_product_that_is_not_running(self):
        self.assertIs(self.run_facts(self.dirs(self.ON), [self.NO_UBUS])['auto_on'], False)

    def test_b0_an_unreadable_state_is_unknown_and_unread(self):
        d = self.dirs(self.ON, {'var/run/homensai-vpn/pair-auto-control.json': '{broken'})
        f = self.run_facts(d, [self.NO_UBUS])
        self.assertIsNone(f['auto_on'])
        self.assertIn('auto_on', f['unread'])  # a refusal on it is never «confirmed» (a boot check never hands the mode back)
        self.assertEqual(ov_gate.confirmed({'reasons': [C('OWN-GATE-AUTO-ON')]}, f['unread']), [])

    def test_b4_confirm_and_gate_read_the_same_place(self):
        """-72b: the page's confirm wrote settings.json, the gate read uci full_vpn_control -> every enable ended with VPN-OWN-001."""
        d = self.dirs()
        app = ov_main.App(d['conf'], d['ram'], out=lambda line: None)
        app.root = d['root']  # the boot service / cron files of the confirm go under the temp root, never /etc
        app.ctx.run = fake_run([], [])
        self.assertEqual(app.cmd_mode('confirm', str(ov_mode_version())), C('OWN-MODE-CONFIRMED'))
        with open(os.path.join(d['conf'], 'settings.json'), encoding='utf-8') as f:
            self.assertTrue(json.load(f)['full_control'])
        f = self.run_facts(d, [self.LIVE_OFF])  # a NEW process reads the file the confirm wrote
        self.assertEqual(f['setting'], 'on')
        self.assertTrue(f['mark'])

    def test_b7_a_detection_that_did_not_finish_is_unread_not_a_confirmed_refusal(self):
        rules = [{'argv0': 'nft', 'has': ['-c'], 'rc': 1, 'err': 'Error: boom'}, self.LIVE_OFF]
        f = self.run_facts(self.dirs(self.ON), rules)
        self.assertIsNone(f['fw'])
        self.assertIn('fw', f['unread'])
        self.assertEqual(ov_gate.confirmed({'reasons': [C('OWN-GATE-NO-FW')]}, f['unread']), [])
        self.assertEqual(ov_gate.confirmed({'reasons': [C('OWN-GATE-NO-FW')]}, []), [C('OWN-GATE-NO-FW')])

    def test_b4_not_confirmed_is_off_and_a_damaged_file_is_unread(self):
        f = self.run_facts(self.dirs(), [self.LIVE_OFF])
        self.assertIsNone(f['setting'])
        self.assertFalse(f['mark'])
        f = self.run_facts(self.dirs('{broken'), [self.LIVE_OFF])
        self.assertIn('setting', f['unread'])  # never «off by itself»: the strictest variant keeps running (VPN-OWN-103)

    def test_b1_the_experiment_mark_file_is_not_needed_and_still_counts(self):
        d = self.dirs()
        self.assertFalse(self.run_facts(d, [self.LIVE_OFF])['mark'])
        open(os.path.join(d['conf'], 'experiment-mark'), 'w').close()
        self.assertTrue(self.run_facts(d, [self.LIVE_OFF])['mark'])

    def test_b1_the_shipped_values_are_the_pinned_ones_of_the_product(self):
        pins = json.loads((PKG.parent / 'homensai-vpn' / 'native-audit-hashes.json').read_text(encoding='utf-8'))
        mt3000 = ov_gate.SHIPPED_ALLOW['boards']['glinet,mt3000-snand']
        self.assertEqual(mt3000['vpn_client_sha256'], [pins['/etc/init.d/vpn-client']])
        self.assertEqual(mt3000['firmware'], ['4.11.0'])
        # a12-111 (owner 01.12 «включи 6000 в разрешенные»): + the MT6000, EXACT entry from its read-only facts of 27.11 - the same
        # firmware and the same pinned vpn-client hash as the product's own pin; no other board, no wildcard
        self.assertEqual(sorted(ov_gate.SHIPPED_ALLOW['boards']), ['glinet,gl-mt6000', 'glinet,mt3000-snand'])
        mt6000 = ov_gate.SHIPPED_ALLOW['boards']['glinet,gl-mt6000']
        self.assertEqual(mt6000, {'firmware': ['4.11.0'], 'vpn_client_sha256': [pins['/etc/init.d/vpn-client']]})
        for b in ov_gate.SHIPPED_ALLOW['boards']:
            self.assertNotIn('*', b)
            self.assertTrue(b.startswith('glinet,'), b)

    def test_a111_the_mt6000_entry_is_exact_and_every_other_check_stays(self):
        allow = ov_gate.effective_allow(None)
        pin = allow['boards']['glinet,gl-mt6000']['vpn_client_sha256'][0]
        good = {'setting': 'on', 'mark': True, 'board': 'glinet,gl-mt6000', 'firmware': '4.11.0', 'init_sha256': pin,
                'tools': {'wg': True, 'nft': True, 'proto': True, 'fw': 'ipt'}, 'offload': False, 'auto_on': False,
                'journal_open': False, 'gl_switching': False}
        self.assertEqual(ov_gate.check(good, allow), {'code': C('OWN-GATE-OK'), 'ok': True, 'reasons': []})
        self.assertTrue(ov_gate.check(good, allow, True)['ok'])
        for change, key in ((dict(firmware='4.11.1'), 'OWN-GATE-BOARD'), (dict(firmware='4.8.0'), 'OWN-GATE-BOARD'),
                            (dict(init_sha256='1' * 64), 'OWN-GATE-INIT-HASH'), (dict(board='glinet,mt6000'), 'OWN-GATE-BOARD'),
                            (dict(board='glinet,gl-mt6000-x'), 'OWN-GATE-BOARD'), (dict(board='glinet,gl-mt6000 '), 'OWN-GATE-BOARD'),
                            (dict(offload=True), 'OWN-GATE-OFFLOAD'), (dict(auto_on=True), 'OWN-GATE-AUTO-ON')):
            r = ov_gate.check(dict(good, **change), allow)
            self.assertFalse(r['ok'], change)
            self.assertEqual(r['code'], C(key), change)
        r = ov_gate.check(dict(good, tools={'wg': False, 'nft': True, 'proto': True, 'fw': 'ipt'}), allow)
        self.assertFalse(r['ok'])
        # the MT3000 entry is unchanged
        self.assertEqual(allow['boards']['glinet,mt3000-snand'], {'firmware': ['4.11.0'], 'vpn_client_sha256': [pin]})

    def test_b1_shipped_allow_is_not_changed_through_the_result(self):
        a = ov_gate.effective_allow({'boards': {'glinet,mt3000-snand': {'firmware': ['9.9']}}})
        a['boards']['glinet,mt3000-snand']['firmware'].append('x')
        self.assertEqual(ov_gate.SHIPPED_ALLOW['boards']['glinet,mt3000-snand']['firmware'], ['4.11.0'])

    def test_b7_the_backend_is_in_the_facts_detected_once_per_boot(self):
        d = self.dirs(self.ON)
        f = self.run_facts(d, NAT_REFUSED + [self.LIVE_OFF], again=True)
        self.assertEqual(f['fw'], 'ipt')
        self.assertEqual(f['nft_checks'], 3)  # the full text, then the one without nat/fib; a12-86: + the ct probe (detect_ct)
        self.assertEqual(f['nft_checks_after_second'], 3)  # cached in the RAM dir for every process
        with open(os.path.join(d['ram'], 'fw-backend.json'), encoding='utf-8') as fh:
            rec = json.load(fh)
        self.assertEqual((rec['fw'], rec['boot'], rec['ct']), ('ipt', 'boot-1', True))
        self.assertIn(C('OWN-FW-BACKEND'), f['said'])


def status_py(case):
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: lines.append(line))
    lines = []
    calls = []
    app.ctx.run = fake_run(case.get('rules'), calls)
    app.ctx.sleep = lambda s: None
    app.ctx.boot_id = lambda: 'boot-1'
    app.wan_mtu_read = lambda: None
    if case.get('root'):
        app.root = case['root']
    app.cmd_status()
    out = {'fw': json.loads(lines[-1]).get('fw'), 'nft_checks': sum(1 for a in calls if a[:2] == ['nft', '-c'])}
    if case.get('then_facts'):
        app.gate_facts()
        out['nft_checks_after_facts'] = sum(1 for a in calls if a[:2] == ['nft', '-c'])
        os.remove(os.path.join(case['ram'], 'fw-backend.json'))  # the Lua twin starts from the same state
    return out


class B7StatusNeverDetects(Mixin, unittest.TestCase):
    """Two kernel probes at once would disturb each other (the throw-away chain): a status poll only shows what was detected."""

    def dirs(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        return {'conf': conf, 'ram': ram, 'root': os.path.join(d.name, 'root')}

    def test_status_without_a_detection_shows_none_and_probes_nothing(self):
        d = self.dirs()
        py, lua = self.both(status_py, dict(d, cmd='status', rules=NAT_REFUSED, then_facts=True))
        self.assertEqual((py['fw'], py['nft_checks']), (None, 0))
        self.assertEqual(py['nft_checks_after_facts'], 3)  # the gate (a command / the daemon) does detect (a12-86: + the ct probe)
        self.same(py, lua, ('fw', 'nft_checks', 'nft_checks_after_facts'))

    def test_status_shows_the_cached_backend(self):
        d = self.dirs()
        with open(os.path.join(d['ram'], 'fw-backend.json'), 'w', encoding='utf-8') as f:
            f.write('{"fw": "ipt", "boot": "boot-1"}')
        py, lua = self.both(status_py, dict(d, cmd='status', rules=NAT_REFUSED))
        self.assertEqual((py['fw'], py['nft_checks']), ('ipt', 0))
        self.same(py, lua, ('fw', 'nft_checks'))


def ov_mode_version():
    import ov_mode
    return ov_mode.WARNING_VERSION


# ---------------------------------------------------------------------------------------------------------------------
def detect_py(case):
    ctx = FakeCtx(case['rules'])
    r = ov_exec.detect_fw(ctx)
    return {'fw': r['fw'], 'why': r['why'], 'calls': ctx.calls}


class B7FeatureDetection(Mixin, unittest.TestCase):
    def detect(self, rules):
        py, lua = self.both(detect_py, {'cmd': 'detect', 'rules': rules})
        self.same(py, lua, ('fw', 'why', 'calls'))
        return py

    def test_a_firmware_with_nft_nat_and_fib_keeps_nft(self):
        r = self.detect([])
        self.assertEqual(r['fw'], 'nft')
        self.assertFalse(any(c[0] == 'iptables' for c in r['calls']))

    def test_gl_21_02_has_no_nft_nat_and_no_fib_so_iptables(self):
        r = self.detect(NAT_REFUSED)
        self.assertEqual(r['fw'], 'ipt')
        self.assertIn('nft: Error: Could not process rule', r['why'])
        ipt = [c for c in r['calls'] if c[0] == 'iptables']
        for table in ('nat', 'filter', 'raw'):  # a72d O1/O2: every table of the data plane is probed, the probe chain removed again
            self.assertIn(['iptables', '-w', '5', '-t', table, '-X', 'HV_OV_PROBE'], ipt)
            self.assertIn(['iptables', '-w', '5', '-t', table, '-F', 'HV_OV_PROBE'], ipt)
            self.assertIn(['iptables', '-w', '5', '-t', table, '-N', 'HV_OV_PROBE'], ipt)
        self.assertEqual(ipt[-1], ['iptables', '-w', '5', '-t', 'raw', '-X', 'HV_OV_PROBE'])

    def test_the_probe_changes_nothing_of_ours(self):
        r = self.detect(NAT_REFUSED)
        for c in r['calls']:
            self.assertNotIn(ov_plan.NFT_TABLE, ' '.join(c))  # nft is only CHECKED (-c), never written
        self.assertTrue(all(c[1] == '-c' for c in r['calls'] if c[0] == 'nft'))

    def test_no_nat_table_in_iptables_means_no_backend(self):
        rules = NAT_REFUSED + [{'argv0': 'iptables', 'has': ['-N'], 'rc': 1,
                                'err': "iptables v1.8.7 (legacy): can't initialize iptables table `nat': Table does not exist"}]
        r = self.detect(rules)
        self.assertIsNone(r['fw'])
        self.assertIn('iptables', r['why'])
        self.assertEqual([c for c in r['calls'] if c[0] == 'iptables'][-1][-2:], ['-X', 'HV_OV_PROBE'])

    def test_a_missing_redirect_target_means_no_backend(self):
        rules = NAT_REFUSED + [{'argv0': 'iptables', 'has': ['REDIRECT'], 'rc': 2, 'err': 'No chain/target/match by that name.'}]
        self.assertIsNone(self.detect(rules)['fw'])

    def test_a_missing_nft_core_means_no_backend(self):
        self.assertIsNone(self.detect([{'argv0': 'nft', 'has': ['-c'], 'rc': 1, 'err': 'Error: boom'}])['fw'])

    def test_missing_iptables_restore_means_no_backend(self):
        r = self.detect(NAT_REFUSED + [{'argv0': 'iptables-restore', 'rc': 127, 'err': 'not found'}])
        self.assertIsNone(r['fw'])
        self.assertIn('iptables-restore missing', r['why'])


# ---------------------------------------------------------------------------------------------------------------------
def resolve_py(case):
    ctx = FakeCtx(case['rules'], case.get('native'))
    f = ov_exec.resolver(ctx, case['budget'])
    ips = []
    for t in case['steps']:
        ctx.now = t['now']
        ips.append(f(t['name']))
    return {'ips': ips, 'n_calls': len(ctx.calls)}


class B3Resolver(Mixin, unittest.TestCase):
    def resolve(self, rules, steps, native=None, budget=60):
        py, lua = self.both(resolve_py, {'cmd': 'resolve', 'rules': rules, 'steps': steps, 'native': native or [], 'budget': budget})
        self.same(py, lua, ('ips', 'n_calls'))
        return py

    NSL = {'argv0': 'nslookup', 'rc': 0, 'out': 'Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\nName:\tx.example\nAddress: 198.51.100.12\n'}

    def test_nslookup_first(self):
        r = self.resolve([self.NSL], [{'name': 'de1402.nordvpn.com', 'now': 0}])
        self.assertEqual(r['ips'], ['198.51.100.12'])
        self.assertEqual(r['n_calls'], 1)

    def test_resolveip_when_nslookup_has_no_answer(self):
        rules = [{'argv0': 'nslookup', 'rc': 1, 'out': "** server can't find x: NXDOMAIN"},
                 {'argv0': 'resolveip', 'rc': 0, 'out': '198.51.100.13\n'}]
        self.assertEqual(self.resolve(rules, [{'name': 'de1403.nordvpn.com', 'now': 0}])['ips'], ['198.51.100.13'])

    def test_the_process_resolver_is_the_last_resort(self):
        rules = [{'argv0': 'nslookup', 'rc': 1}, {'argv0': 'resolveip', 'rc': 127}]
        r = self.resolve(rules, [{'name': 'de1403.nordvpn.com', 'now': 0}], native=['198.51.100.55'])
        self.assertEqual(r['ips'], ['198.51.100.55'])

    def test_nothing_resolves_is_none(self):
        rules = [{'argv0': 'nslookup', 'rc': 1}, {'argv0': 'resolveip', 'rc': 1}]
        self.assertEqual(self.resolve(rules, [{'name': 'de1403.nordvpn.com', 'now': 0}])['ips'], [None])

    def test_a_bad_name_never_reaches_a_command(self):
        r = self.resolve([self.NSL], [{'name': 'x;reboot', 'now': 0}, {'name': 'a b.example', 'now': 0}])
        self.assertEqual((r['ips'], r['n_calls']), ([None, None], 0))

    def test_an_answer_that_is_not_a_public_ipv4_is_not_an_answer(self):
        rules = [{'argv0': 'nslookup', 'rc': 0, 'out': 'Name:\tx.example\nAddress: 127.0.0.1\nAddress: 224.0.0.1\n'},
                 {'argv0': 'resolveip', 'rc': 1}]
        self.assertEqual(self.resolve(rules, [{'name': 'de1403.nordvpn.com', 'now': 0}])['ips'], [None])

    def test_the_time_budget_of_one_import_is_kept(self):
        r = self.resolve([self.NSL], [{'name': 'a1.example', 'now': 0}, {'name': 'a2.example', 'now': 59},
                                      {'name': 'a3.example', 'now': 61}], budget=60)
        self.assertEqual(r['ips'], ['198.51.100.12', '198.51.100.12', None])
        self.assertEqual(r['n_calls'], 2)


# ---------------------------------------------------------------------------------------------------------------------
def read_kernel_py(case):
    ctx = FakeCtx(case['rules'])
    ctx.fw = case['fw']
    r = ov_exec.read_kernel(ctx, {'channels': [], 'servers': []}, {}, {'nft_texts': [], 'peers': []})
    o = r.get('observed')
    return {'code': r['code'], 'nft_present': o['nft_present'] if o else None,
            'ipt_hooked': o.get('ipt_hooked') if o and 'ipt_hooked' in o else None, 'calls': ctx.calls}


class B5NoNftJson(Mixin, unittest.TestCase):
    def read(self, fw, extra=None):
        rules = [{'argv0': 'wg', 'rc': 0, 'out': ''}, {'argv0': 'ip', 'has': ['addr'], 'rc': 0, 'out': '[]'},
                 {'argv0': 'ip', 'has': ['route'], 'rc': 0, 'out': '[]'}, {'argv0': 'ip', 'has': ['rule'], 'rc': 0, 'out': '[]'},
                 {'argv0': 'nft', 'has': ['-j'], 'rc': 1, 'err': 'JSON support not compiled-in'},
                 {'argv0': 'nft', 'has': ['table'], 'rc': 0, 'out': G.LIST_ONE},
                 {'argv0': 'iptables-save', 'rc': 0, 'out': G.IPT_HOOKED}] + (extra or [])
        py, lua = self.both(read_kernel_py, {'cmd': 'read_kernel', 'rules': rules, 'fw': fw})
        self.same(py, lua, ('code', 'nft_present', 'ipt_hooked', 'calls'))
        return py

    def test_the_observer_works_where_nft_has_no_json(self):
        """-72b: `nft -j list table` -> rc 1 -> VPN-OWN-033 twice -> the journal rolled the enable back (VPN-OWN-024)."""
        r = self.read('nft')
        self.assertEqual(r['code'], C('OWN-PLAN-NOOP'))
        self.assertTrue(r['nft_present'])
        self.assertFalse(any(c[0] == 'nft' and '-j' in c for c in r['calls']), r['calls'])
        self.assertIn(['nft', 'list', 'table', 'inet', 'homensai_ov'], r['calls'])

    def test_no_missing_table_is_not_unknown(self):
        rules = [{'argv0': 'wg', 'rc': 0}, {'argv0': 'ip', 'has': ['addr'], 'rc': 0, 'out': '[]'},
                 {'argv0': 'ip', 'has': ['route'], 'rc': 0, 'out': '[]'}, {'argv0': 'ip', 'has': ['rule'], 'rc': 0, 'out': '[]'},
                 {'argv0': 'nft', 'has': ['table'], 'rc': 1, 'err': 'Error: No such file or directory\nlist table inet homensai_ov'}]
        py, lua = self.both(read_kernel_py, {'cmd': 'read_kernel', 'rules': rules, 'fw': 'nft'})
        self.assertEqual((py['code'], py['nft_present']), (C('OWN-PLAN-NOOP'), False))
        self.same(py, lua, ('code', 'nft_present'))

    def test_another_nft_failure_is_unknown(self):
        rules = [{'argv0': 'wg', 'rc': 0}, {'argv0': 'ip', 'rc': 0, 'out': '[]'},
                 {'argv0': 'nft', 'has': ['table'], 'rc': 1, 'err': 'Error: Operation not permitted'}]
        py, lua = self.both(read_kernel_py, {'cmd': 'read_kernel', 'rules': rules, 'fw': 'nft'})
        self.assertEqual(py['code'], C('OWN-STATE-UNKNOWN'))
        self.same(py, lua, ('code',))

    def test_the_iptables_part_is_read_only_under_the_iptables_backend(self):
        r = self.read('nft')
        self.assertFalse(any(c[0] == 'iptables-save' for c in r['calls']))
        r = self.read('ipt')
        self.assertIn(['iptables-save', '-t', 'nat'], r['calls'])
        self.assertTrue(r['ipt_hooked'])

    def test_unreadable_iptables_is_unknown_not_empty(self):
        r = self.read('ipt', [])
        self.assertEqual(r['code'], C('OWN-PLAN-NOOP'))
        rules = [{'argv0': 'iptables-save', 'rc': 1, 'err': 'Permission denied'}, {'argv0': 'wg', 'rc': 0},
                 {'argv0': 'ip', 'rc': 0, 'out': '[]'}, {'argv0': 'nft', 'has': ['table'], 'rc': 0, 'out': G.LIST_ONE}]
        py, lua = self.both(read_kernel_py, {'cmd': 'read_kernel', 'rules': rules, 'fw': 'ipt'})
        self.assertEqual(py['code'], C('OWN-STATE-UNKNOWN'))
        self.same(py, lua, ('code',))

    def test_the_text_of_a_real_listing_is_the_text_of_our_state(self):
        """The listing of the real kernel (nftables 0.9.8, fixtures) is recognised as exactly the canonical text it came from."""
        meta = ov_kernel.nft_meta_list(G.LIST_FULL)
        want = ov_kernel.nft_meta_text(G.CANON)
        for k in ('owned', 'lanes', 'local', 'dns', 'sports', 'marked', 'hosts', 'masq', 'spoof'):
            self.assertEqual(meta[k], want[k], k)
        self.assertTrue(meta['leak'])

    def test_the_counters_of_a_candidate_endpoint_are_read_from_the_text(self):
        import ov_health
        text = G.RAW_CHAIN.replace('hv_ov_hs72 203.0.113.1"', 'hv_ov_hs72 203.0.113.1"').replace(
            'counter packets 0 bytes 0 comment "hv_ov_hs100', 'counter packets 7 bytes 700 comment "hv_ov_hs100')
        self.assertEqual(ov_health.hsdiag_counts(text, '203.0.113.1'), {'c72': 0, 'c100': 7, 'cx': 0})
        self.assertIsNone(ov_health.hsdiag_counts(text, '203.0.113.2'))

    def test_no_module_source_calls_nft_with_json(self):
        import re
        call = re.compile(r"""['"]nft['"]\s*,\s*['"](-j|--json)['"]""")
        for path in list((PKG / 'py').glob('*.py')) + list((PKG / 'lua').glob('*.lua')):
            self.assertIsNone(call.search(path.read_text(encoding='utf-8')), path.name)
        for path in (PKG / 'service').glob('*'):
            self.assertIsNone(re.search(r'nft\s+(-j|--json)', path.read_text(encoding='utf-8')), path.name)


# ---------------------------------------------------------------------------------------------------------------------
@unittest.skipUnless(POSIX, 'sh not installed')
class B6StdinFile(Mixin, unittest.TestCase):
    # a command that REFUSES the literal /dev/stdin like the firmware (no such device node) and prints the file it was given
    SCRIPT = ('case "$1" in /dev/stdin) echo "no /dev/stdin" >&2; exit 9;; esac; cat "$1"; '
              'echo; ls -ld "$1" | cut -c1-10; ls -ld "$(dirname "$1")" | cut -c1-10')

    def case(self, d):
        return {'cmd': 'run', 'conf': d['conf'], 'ram': d['ram'], 'argv': ['sh', '-c', self.SCRIPT, 'x', '/dev/stdin'],
                'stdin': 'SECRET-TEXT\n'}

    def dirs(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        conf, ram = os.path.join(t.name, 'conf'), os.path.join(t.name, 'ram')
        os.makedirs(conf)
        return {'conf': conf, 'ram': ram}

    def py(self, case):
        ctx = ov_exec.Ctx(case['conf'], case['ram'], {})
        rc, out, err = ctx.run(case['argv'], case['stdin'])
        return {'rc': rc, 'out': out, 'err': err, 'left': sorted(os.listdir(case['ram']))}

    def test_a_step_stdin_text_reaches_the_command_through_a_private_file(self):
        d = self.dirs()
        py, lua = self.both(self.py, self.case(d))
        self.assertEqual(py['rc'], 0, py)
        lines = py['out'].split('\n')
        self.assertEqual(lines[0], 'SECRET-TEXT')
        self.assertEqual(lines[2], '-rw-------')  # the file: 0600
        self.assertEqual(py['err'], '')

    def test_the_run_directory_is_private_and_nothing_is_left(self):
        d = self.dirs()
        py = self.py(self.case(d))
        self.assertEqual(py['out'].split('\n')[3], 'drwx------')
        self.assertEqual(os.listdir(os.path.join(d['ram'], 'tmp')), [])  # removed right after the command
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d['ram'], 'tmp')).st_mode), 0o700)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_lua_twin_does_the_same(self):
        d = self.dirs()
        lua = lua_run('ov_driver_c72b.lua', PKG / 'lua', stdin=json.dumps(self.case(d)), env={'OV_MAIN_LIB': '1'})
        self.assertEqual(lua['rc'], 0, lua)
        self.assertEqual(lua['out'].split('\n')[0], 'SECRET-TEXT')
        self.assertEqual(lua['out'].split('\n')[2], '-rw-------')
        self.assertEqual(lua['out'].split('\n')[3], 'drwx------')
        self.assertEqual([x for x in lua['left'] if x.startswith('.cmd-')], [])  # no file of a command is left

    def test_a_failing_command_leaves_nothing_either(self):
        d = self.dirs()
        ctx = ov_exec.Ctx(d['conf'], d['ram'], {})
        rc, _o, _e = ctx.run(['sh', '-c', 'exit 3', 'x', '/dev/stdin'], 'S\n')
        self.assertEqual(rc, 3)
        self.assertEqual(os.listdir(os.path.join(d['ram'], 'tmp')), [])

    def test_without_a_stdin_text_the_argument_is_not_touched(self):
        d = self.dirs()
        ctx = ov_exec.Ctx(d['conf'], d['ram'], {})
        rc, _o, err = ctx.run(['sh', '-c', self.SCRIPT, 'x', '/dev/stdin'])
        self.assertEqual((rc, 'no /dev/stdin' in err), (9, True))  # nothing invented: only a step WITH a text gets the file

    def test_every_plan_stdin_user_goes_through_the_one_place(self):
        """The ~25 callers (plans, the lane filler, the lane resolver) pass the token to ctx.run: the one place that replaces it."""
        for step_plan in (ov_plan.build(G.DESIRED_IPT, None), ov_plan.build(G.DESIRED, None)):
            self.assertTrue(any('/dev/stdin' in s['argv'] for s in step_plan['steps'] if s['kind'] == 'cmd'))
        self.assertEqual(ov_exec.STDIN_REF, '/dev/stdin')


# ---------------------------------------------------------------------------------------------------------------------
def desired_of(model_index, fw):
    return ov_model.desired(core.G.model_of(model_index), None, {'dns': 5353, 'fw': fw})


class Nft096Syntax(unittest.TestCase):
    """Stand pre-check 24.11 01:03 (nftables 0.9.6): a one-line `chain c { ...; rule drop; }` is a SYNTAX ERROR (a semicolon before the
    closing brace after a rule), the multi-line / `add rule` form is fine. The module only writes `add rule` lines; the single-line
    `{ ...; }` is allowed ONLY in the declarations `add chain` / `add set` (the form the stand's nftfeat.sh proved: chain-filter,
    chain-route, set-interval). The lab nft 0.9.8 would accept more, so this is a static guard on every text the module sends."""

    def texts(self):
        import ov_lanes
        out = []
        lanes = [{'set': 'video', 'mark': '0x00020000', 'sport': 5361}]
        ext = {'spoof': [['10.5.0.2', ['ovw1']]], 'hosts': [['203.0.113.1', 51820]]}
        for owned, ln, loc, dns in ((['ovw1', 'ovw2'], lanes, ['ovw9'], 5353), (['ovw1'], [], None, None), ([], [], None, None)):
            c = ov_plan.nft_text(owned, ln, loc, dns, ext)
            out += [c, ov_plan.fw_nft_text(c)]
        out.append(ov_lanes.nets_fill_text('video', [(1, 2), (5, 5)]))
        out.append(ov_lanes.addr_fill_text('video', [['198.51.100.1', 30]]))
        out.append(ov_exec._probe_text())
        out.append(ov_plan.fw_nft_text(ov_exec._probe_text()))
        return out

    def test_no_semicolon_before_a_closing_brace_outside_declarations(self):
        import re
        decl = re.compile(r'^add (chain|set) [^{]*\{ [^{}]*; \}$')
        for text in self.texts():
            for line in text.split('\n'):
                if re.search(r';\s*\}', line):
                    self.assertIsNotNone(decl.match(line), line)

    def test_no_rule_line_has_a_brace_block(self):
        import re
        for text in self.texts():
            for line in text.split('\n'):
                if line.startswith('add rule '):
                    self.assertNotRegex(line, r'\{[^}]*;[^}]*\}', line)  # a set literal never holds a semicolon

    def test_no_nested_one_line_table_or_chain_block(self):
        for text in self.texts():
            for line in text.split('\n'):
                self.assertFalse(line.startswith('table ') or ' chain ' in line and line.count('{') > 1, line)


class B7PlanOnTheKernelEmulator(unittest.TestCase):
    """The iptables backend as the plan emits it, on the kernel emulator (nft side without nat/fib, nat part in two chains)."""

    def apply(self, k, plan):
        for s in plan['steps']:
            core._run_step(k, plan, s)
            self.assertEqual([b for b in k.check()], [], '%d %s' % (s['n'], s.get('argv')))

    def test_a_full_apply_then_the_teardown_leaves_nothing(self):
        d = desired_of(0, 'ipt')
        k = ov_emu.Kernel()
        plan = ov_plan.build(d, None)
        self.apply(k, plan)
        after = ov_plan.after(d)
        self.assertEqual(k.nft, ov_plan.fw_nft_text(after['nft']))
        self.assertNotIn('masquerade', k.nft)
        self.assertNotIn(' fib ', k.nft)
        self.assertNotIn('type nat', k.nft)
        self.assertEqual(sorted(k.ipt['chains']), ['HV_OV_DNS', 'HV_OV_FWD', 'HV_OV_IN', 'HV_OV_POST', 'HV_OV_RAW'])
        self.assertEqual(k.ipt['jumps'], ALL_JUMPS)
        self.assertEqual(sorted(r.split()[1] for r in k.ipt['chains']['HV_OV_POST']), sorted(d['owned']))
        self.assertEqual(len(k.ipt['chains']['HV_OV_DNS']), 2)  # udp + tcp
        self.assertEqual(len(k.ipt['chains']['HV_OV_FWD']), 2 * len(d['owned']))  # a72d O1: both directions of every tunnel
        self.assertEqual(len(k.ipt['chains']['HV_OV_RAW']), 1)  # a72d O2: the LAN DNS accept of the raw table
        # the same state again is a no-op
        again = ov_plan.build(d, dict(after, nft_present=True))
        self.assertEqual(again['steps'], [])
        # the return to GL: the teardown removes EVERY rule the backend added
        tear = ov_plan.build({'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []},
                             dict(after, nft_present=True))
        self.apply(k, tear)
        self.assertIsNone(k.nft)
        self.assertEqual(k.ipt, {'chains': {}, 'jumps': set()})

    def test_the_nat_part_is_never_missing_for_a_routed_tunnel(self):
        """make-before-break keeps the old tunnel's masquerade until the traffic moved (the union text), then drops it."""
        m = core.G.model_of(0)
        sel = ov_model.select_server(m, 't1', {'now': 1})
        d0 = ov_model.desired(m, None, {'dns': 5353, 'fw': 'ipt'})
        k = ov_emu.Kernel()
        self.apply(k, ov_plan.build(d0, None))
        d1 = ov_model.desired(ov_model.apply_server(m, 't1', sel['to']), None, {'dns': 5353, 'fw': 'ipt'})
        self.apply(k, ov_plan.build(d1, ov_plan.after(d0)))
        self.assertEqual(k.nft, ov_plan.fw_nft_text(ov_plan.after(d1)['nft']))
        self.assertEqual(k.ipt['jumps'], ALL_JUMPS)

    def test_a_failure_at_every_step_rolls_every_rule_back(self):
        d = desired_of(0, 'ipt')
        for fail_closed in (False, True):
            plan = ov_plan.build(d, None, fail_closed)
            cmds = [s for s in plan['steps'] if s['kind'] == 'cmd']
            for s_fail in cmds:
                for applied in (False, True):
                    with self.subTest(fail_closed=fail_closed, step=s_fail['n'], applied=applied):
                        k = ov_emu.Kernel()
                        j = core.ov_journal.begin(plan, 'b1', 0)
                        for s in plan['steps']:
                            if s['n'] == s_fail['n']:
                                if applied:
                                    core._run_step(k, plan, s)
                                j, _ = core.ov_journal.step_failed(j, s['n'])
                                break
                            core._run_step(k, plan, s)
                            j, _ = core.ov_journal.step_done(j, s['n'])
                        for u in core.ov_journal.rollback(plan, j):
                            if u.get('only_if_applied') and not applied:
                                continue
                            try:
                                k.run(u['argv'], u.get('stdin'), core._texts(plan, u.get('stdin')) if u.get('stdin') else None)
                            except ov_emu.EmuError:
                                if not u['may_fail']:
                                    raise
                        if fail_closed and s_fail['n'] > 1 - int(applied):
                            self.assertIsNotNone(k.nft)  # the kill switch stays (no LAN -> WAN window) ...
                        else:
                            self.assertIsNone(k.nft)
                            self.assertEqual(k.ipt, {'chains': {}, 'jumps': set()})  # ... but never a rule of the nat part left over

    def test_a_failing_teardown_gives_the_nat_part_back_too(self):
        """Nano a72c p2 X1: a teardown that fails after the nat chains went must not leave the tunnels without masquerade / DNS redirect."""
        d = desired_of(0, 'ipt')
        empty = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
        live = dict(ov_plan.after(d), nft_present=True)
        live['ipt_present'] = True
        tear = ov_plan.build(empty, live)
        names = [s['argv'][0] for s in tear['steps'] if s['phase'] == 'killswitch']
        self.assertEqual(len(names), 3)  # nft table, unhook, delete chains (the last two with an undo each)
        for s_fail in [s for s in tear['steps'] if s['kind'] == 'cmd']:
            for applied in (False, True):
                with self.subTest(step=s_fail['n'], applied=applied):
                    k = ov_emu.Kernel.from_observed(live)
                    before = k.snapshot()
                    j = core.ov_journal.begin(tear, 'b1', 0)
                    for s in tear['steps']:
                        if s['n'] == s_fail['n']:
                            if applied:
                                core._run_step(k, tear, s)
                            j, _ = core.ov_journal.step_failed(j, s['n'])
                            break
                        core._run_step(k, tear, s)
                        j, _ = core.ov_journal.step_done(j, s['n'])
                    lost = [s for s in tear['steps'][:s_fail['n']] if s.get('irreversible')]
                    for u in core.ov_journal.rollback(tear, j):
                        if u.get('only_if_applied') and not applied:
                            continue
                        try:
                            k.run(u['argv'], u.get('stdin'), core._texts(tear, u.get('stdin')) if u.get('stdin') else None)
                        except ov_emu.EmuError:
                            if not u['may_fail']:
                                raise
                    if not lost:
                        self.assertEqual(k.snapshot()['ipt'], before['ipt'])
                        self.assertEqual(k.snapshot()['nft'], before['nft'])

    def test_a_teardown_of_an_unknown_text_removes_the_nat_part_in_one_idempotent_step(self):
        empty = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
        plan = ov_plan.build(empty, dict(G.EMPTY, ipt_present=True))
        self.assertEqual([s['argv'] for s in plan['steps']], [ov_plan.IPT_REMOVE])
        self.assertIsNone(plan['steps'][0]['undo'])

    def test_the_nft_backend_is_exactly_as_before(self):
        d = desired_of(0, None)
        plan = ov_plan.build(d, None)
        self.assertNotIn('fw', d)
        self.assertEqual({s['argv'][0] for s in plan['steps'] if s['phase'] == 'killswitch'}, {'nft'})  # no iptables step at all
        self.assertNotIn('ipt:union', plan['texts'])

    def test_the_closed_state_carries_the_backend(self):
        d = desired_of(0, 'ipt')
        c = ov_exec.closed(d)
        self.assertEqual(c['fw'], 'ipt')
        self.assertEqual(ov_plan.after(c)['ipt_present'], True)
        self.assertNotIn('fw', ov_exec.closed(desired_of(0, None)))

    def test_secrets_never_reach_the_nat_texts(self):
        d = desired_of(0, 'ipt')
        plan = ov_plan.build(d, None)
        self.assertIsNone(ov_plan.check_secrets(plan, {'key:i1': core.G.fake_key('z')}))

    def test_the_repair_trigger_is_the_nat_hooks(self):
        """a firewall reload of GL flushes the nat table: the observer reports the nat part as not hooked -> the tick repairs it."""
        o = out_of('observe-ipt-jump-missing-not-recognised')['observed']
        self.assertEqual((o['nft_present'], o['ipt_hooked'], o['ipt_present'], o['nft']), (True, False, True, None))
        o = out_of('observe-ipt-recognised')['observed']
        self.assertEqual((o['ipt_hooked'], o['nft'] is not None), (True, True))


if __name__ == '__main__':
    unittest.main()
