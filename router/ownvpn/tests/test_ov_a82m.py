# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82, the Fable architecture review of -81 (FABLE-ARCH-REVIEW-a1281):
- A81-06 the file contract between the twins: every state file one twin writes reads the same in the other (the Lua copy of GL with no
  client up was «damaged» for Python: VPN-OWN-028 on the return button). Lua-cjson writes an empty list as {} and omits a null;
  ov_exec.read_json (Python) turns {} back into [] for the list keys of the module's files (ov_exec.TWIN_LISTS); every file the module
  names is classified; the round trip through the real Lua writer is checked in both directions.
- A81-08 two copies of GL (written and read back before the first change), the first good one is read; no good copy = no blind automatic
  return (VPN-OWN-226, kill switch kept); the owner's button runs the emergency return (VPN-OWN-225).
- A81-09 the race «M2»: the module writes 'enabling' FIRST, then reads the product's Start (intent + claim) and backs off (VPN-OWN-228).
- A81-10 + the open item: one truth table «who owns the tunnels» (ov_mode.owner) in both twins, the init and the watchdog (the same
  shell function); a missing mode.json with a takeover mark is `unknown` (VPN-OWN-227), never «off».
- (14) owner 26.11: the return to GL keeps the module's block until GL's VPN is confirmed (setting hold_gl, default on): VPN-OWN-229..232,
  the owner's «Снять блокировку»."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_plan  # noqa: E402

LUA = shutil.which('lua5.1')
SH = shutil.which('sh')


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_a82m.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1200:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def lines(plan):
    return ['|'.join([s.get('kind') or '', ' '.join(s.get('argv') or []), s.get('wait') or '', ','.join(s.get('ifaces') or []),
                      ','.join(s.get('any_of') or [])]) for s in plan['steps']]


def lua_list(v):
    return [] if v == {} else v  # cjson: an empty list is {}


def drop_none(o):
    """What the Lua twin keeps of a value: a null is no key (E.read_json strips cjson.null)."""
    if isinstance(o, dict):
        return {k: drop_none(v) for k, v in o.items() if v is not None}
    if isinstance(o, list):
        return [drop_none(x) for x in o]
    return o


SECTIONS = [{'.name': 'wgclient1', '.type': 'interface', 'proto': 'wgclient', 'auto': '0'},
            {'.name': 'wgclient2', '.type': 'interface', 'proto': 'wgclient'},  # no `auto` option: null in the copy
            {'.name': 'ovpnclient3', '.type': 'interface', 'proto': 'ovpnclient', 'auto': '1'}]


def sample(keys):
    """Every list key of a file empty: at the top, inside an object and inside a list of objects; an empty object and a null stay."""
    base = {k: [] for k in sorted(keys)}
    return dict(base, nested_x={'deep_x': dict(base)}, rows_x=[dict(base), {'n_x': 5, 'f_x': 1.5, 'null_x': None}], obj_x={})


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class TwinFiles(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def path(self, name):
        return os.path.join(self.d, name)

    def backup_args(self, up, links, rules):
        return {'sections': SECTIONS, 'links': links, 'up': up, 'hotplug': True, 'rtp': None, 'rules': rules, 'via': None,
                'init': True, 'lan': None}

    def test_the_lua_copy_of_gl_with_empty_lists_reads_in_python(self):
        """A81-06 (reproduced by the review): the Lua copy with no client up, no rc.d link and no GL rule on (`"up":{}`,
        `"links":{}`, `"rules":{}`, a client without `auto`) is a good copy for Python with the same hand-off and return steps."""
        for up, links, rules in (([], [], []), (['wgclient2'], [], None), ([], ['S95vpn-client'], [])):
            a = self.backup_args(up, links, rules)
            run_lua(dict(a, op='backup', path=self.path('gl-backup.json')))
            with open(self.path('gl-backup.json'), encoding='utf-8') as f:
                raw = f.read()
            ref = ov_plan.gl_backup(a['sections'], links, up, True, None, rules, None, True, None)
            b = ov_exec.read_json(self.path('gl-backup.json'))
            self.assertTrue(ov_plan.gl_backup_ok(b), raw)
            self.assertEqual(lines(ov_plan.gl_restore_steps(b, {}, False)), lines(ov_plan.gl_restore_steps(ref, {}, False)), raw)
            self.assertEqual(lines(ov_plan.gl_off_steps(b)), lines(ov_plan.gl_off_steps(ref)), raw)
            self.assertEqual(ov_plan.gl_auto_clients(b), ov_plan.gl_auto_clients(ref))
            self.assertEqual(drop_none(b), drop_none(ref))

    def test_the_python_copy_reads_in_lua_with_the_same_steps(self):
        for up, links, rules in (([], [], []), (['wgclient2'], ['S95vpn-client'], ['r1'])):
            ref = ov_plan.gl_backup(SECTIONS, links, up, True, None, rules, None, True, None)
            ov_exec.write_json(self.path('gl-backup.json'), ref, sync=False)
            got = run_lua({'op': 'plan', 'path': self.path('gl-backup.json')})
            self.assertTrue(got['ok'])
            self.assertEqual(lua_list(got['restore']), lines(ov_plan.gl_restore_steps(ref, {}, False)))
            self.assertEqual(lua_list(got['off']), lines(ov_plan.gl_off_steps(ref)))

    def names(self):
        out = []
        for k in sorted(ov_exec.TWIN_LISTS):
            out.append((k, ov_exec.TWIN_LISTS[k]))
        for r, keys in ov_exec.TWIN_LISTS_RE:
            out.append(({'klog': 'netwd-b0000001-401.json', 'address': 'upload-0a1b2c.json'}[sorted(keys)[0]], keys))
        return out

    def test_every_list_key_survives_the_lua_writer(self):
        """Python writes a file with every list key empty -> the Lua twin reads and writes it back -> Python reads what it wrote
        (an empty object stays an object, a null is no key) -> the Lua twin reads both files alike."""
        for name, keys in self.names():
            want = sample(keys)
            p = self.path(name)
            ov_exec.write_json(p, want, sync=False)
            ov_exec.write_json(self.path('py-' + name), want, sync=False)
            run_lua({'op': 'rewrite', 'path': p})
            self.assertEqual(ov_exec.read_json(p), drop_none(want), name)
            self.assertTrue(run_lua({'op': 'same', 'a': p, 'b': self.path('py-' + name)})['same'], name)
        for name in sorted(ov_exec.TWIN_TOP_LIST):
            ov_exec.write_json(self.path(name), [], sync=False)
            run_lua({'op': 'rewrite', 'path': self.path(name)})
            self.assertEqual(ov_exec.read_json(self.path(name)), [], name)
        for name, keys in sorted(ov_exec.TWIN_MAP_LISTS.items()):
            want = {'h1': [], 'h2': ['x']} if keys is None else {k: {'h1': [], 'h2': ['x']} for k in keys}
            if keys is not None and 'next' in ov_exec.TWIN_LISTS.get(name, ()):  # integ -111: ovpn.json's own list key; ovpn-need.json has none
                want['next'] = []
            ov_exec.write_json(self.path(name), want, sync=False)
            run_lua({'op': 'rewrite', 'path': self.path(name)})
            self.assertEqual(ov_exec.read_json(self.path(name)), want, name)

    def test_a_python_file_is_unchanged_by_the_reader(self):
        for name, keys in self.names():
            want = dict(sample(keys), more_x={'a_x': {}, 'b_x': [1, {}]})
            ov_exec.write_json(self.path(name), want, sync=False)
            self.assertEqual(ov_exec.read_json(self.path(name)), want, name)


class TwinFileRegistry(unittest.TestCase):
    """Every JSON file the Python twin names is classified (a new file must say whether it holds lists)."""
    known = (set(ov_exec.TWIN_LISTS) | set(ov_exec.TWIN_TOP_LIST) | set(ov_exec.TWIN_MAP_LISTS) | set(ov_exec.TWIN_PLAIN)
             | set(ov_exec.TWIN_DAEMON))

    def test_every_file_is_classified(self):
        seen = set()
        for f in sorted((PKG / 'py').glob('ov_*.py')):
            text = f.read_text(encoding='utf-8')
            seen |= set(re.findall(r"""self\.[pr]\(['"]([A-Za-z0-9_.-]+\.(?:json|stat))['"]\)""", text))
            seen |= set(re.findall(r"""(?:_FILE|_MARK) = ['"]([A-Za-z0-9_.-]+\.json)['"]""", text))
            seen |= set(re.findall(r"""os\.path\.join\(self\.ram, ['"]([A-Za-z0-9_.-]+\.(?:json|stat))['"]\)""", text))
        self.assertGreater(len(seen), 30)
        missing = sorted(n for n in seen if n not in self.known and not any(r.match(n) for r, _ in ov_exec.TWIN_LISTS_RE))
        self.assertEqual(missing, [])



def codes(lines):
    return [m.group(0) for m in (re.search(r'VPN-OWN-\d{3}', x) for x in lines) if m]


class Twins(unittest.TestCase):
    """One App per call list, both twins on the same files: Python first, then the Lua twin on a fresh copy of the same start."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def dirs(self, twin):
        base = os.path.join(self.d, twin)
        conf, ram, root = (os.path.join(base, x) for x in ('conf', 'ram', 'root'))
        for x in (conf, ram, root):
            os.makedirs(x, exist_ok=True)
        return conf, ram, root

    def put(self, conf, name, value):
        with open(os.path.join(conf, name), 'w', encoding='utf-8') as f:
            f.write(value if isinstance(value, str) else json.dumps(value))

    def run_py(self, conf, ram, root, calls):
        said = []
        box = {'hold': '', 'uci': None}

        def run(argv, *a, **k):
            if argv[:2] == ['sh', '-c'] and 'ping -c 1' in argv[2]:
                return (0, box['hold'], '') if box['hold'] else (1, '', '')
            if argv == ['uci', '-q', 'show', 'network'] and box['uci'] is not None:  # a12-83 R82-03: GL's clients now
                return 0, box['uci'], ''
            return 1, '', ''

        def mk():  # a94: 'reinit' = the next process of the page (a new App on the same files)
            a = ov_main.App(conf, ram, out=said.append)
            a.root = root
            a.ctx.clock = lambda: 5000.25
            a.ctx.run = run
            a.ctx.sleep = lambda s: None
            a.ctx.wall = lambda: 1000000.0
            return a
        app = mk()
        res = []
        for c in calls:
            m = c[0]
            if m == 'gl_backup_write':
                res.append([app.gl_backup_write(c[1])])
            elif m == 'gl_backup_read':
                res.append([app.gl_backup_read(c[1] if len(c) > 1 else None)])
            elif m == 'restore':
                res.append([app.restore(c[1])])
            elif m == 'restore_check':
                res.append(list(app.restore_check()))
            elif m == 'unknown_mode':
                res.append([app._unknown_mode(c[1])])
            elif m == 'mode':
                res.append([app.mode()])
            elif m == 'auto_claimed':
                res.append([app.auto_claimed()])
            elif m == 'enable_claim':
                res.append([app.enable_claim(c[1])])
            elif m == 'enable':
                res.append([app.cmd_enable()])
            elif m == 'hold_answer':  # (14): what the confirmation check of GL's VPN prints
                box['hold'] = c[1]
                res.append([True])
            elif m == 'hold_check':
                res.append([app.hold_check(c[1])])
            elif m == 'uci_answer':  # a12-83 R82-03: what `uci -q show network` prints
                box['uci'] = c[1]
                res.append([True])
            elif m == 'hold_keep':  # a12-83 R82-02/03: the state a return keeps until GL's VPN (copy from gl-backup.json)
                keep = app.hold_keep(ov_exec.read_json(app.p('gl-backup.json')), c[1])
                res.append(['none' if keep is None else ('keep-deny53' if keep.get('deny53') is True else 'keep')])
            elif m == 'hold_begin':  # Nano n83core X1: the hold record of a return (copy c[1]; {} = a damaged / emergency copy)
                app._hold_begin(c[1], 'test', [])
                res.append([(ov_exec.read_json(app.p(app.HOLD_FILE)) or {}).get('devs')])
            elif m == 'hold_release':
                res.append([app.cmd_hold_release()])
            elif m == 'hold_view':
                res.append([app.hold_view()])
            elif m == 'recover':
                res.append([app.cmd_recover(c[1])])
            elif m == 'boot':
                res.append([app.cmd_boot()])
            elif m == 'setting':
                res.append([app.cmd_setting(c[1], c[2])])
            elif m == 'reload':  # E82-03: the daemon takes over the page's saved keys
                res.append([app.settings_reload()])
            elif m == 'get':
                res.append([app.settings[c[1]]])
            elif m == 'fake_ov':  # a running OpenVPN member of the daemon (only its cfg matters here)
                app._ov['x'] = type('T', (), {'cfg': {'login_pace': 6}})()
                res.append([True])
            elif m == 'ovcfg':
                res.append([app._ov['x'].cfg])
            elif m == 'flag':
                res.append([os.path.exists(app.r(app.RELOAD_FLAG))])
            elif m == 'put_settings':
                self.put(conf, 'settings.json', c[1])
                ov_exec.write_json(app.r(app.RELOAD_FLAG), {'t': 1}, sync=False)
                res.append([True])
            elif m == 'set_mode':
                app.set_mode(c[1])
                res.append([True])
            elif m == 'rpc':  # the page's RPC ownvpn {action, version}
                r = app.rpc('ownvpn', json.dumps(c[1]))
                res.append([r.get('done'), r.get('code'), r.get('applies')])
            elif m == 'hold_release_cli':  # E82-04: the command `hold-release` of the package removal
                res.append([app.cmd_hold_release()])
            elif m == 'reinit':  # a94: a new process on the same files (the settings are read again)
                app = mk()
                res.append([True])
            elif m == 'product':  # a94 B1: the minute tick / the one-shot status / the mode start: the product's values are applied
                app.product_apply(True)
                res.append([True])
            elif m == 'rpcfull':  # a94: the whole answer of an rpc method
                res.append([app.rpc(c[1], json.dumps(c[2]))])
            elif m == 'call':  # a94: any App method; '$op' = the operation id the last reservation made
                x = getattr(app, c[1])(*[app.op_id if a == '$op' else a for a in c[2:]])
                res.append(list(x) if isinstance(x, tuple) else [x])
            elif m == 'daemon':  # a94: this process is the daemon
                app._daemon = True
                res.append([True])
            elif m == 'filej':  # a94: a state file read as the module reads it ('ram:' = the RAM directory)
                res.append([ov_exec.read_json(app.r(c[1][4:]) if c[1].startswith('ram:') else app.p(c[1]))])
            elif m == 'break_status':  # a94 B3: the status of the Lua RPC fails (py: nothing)
                res.append([True])
            elif m == 'rpcraw':  # a95 B-10: the request body as it is (broken / cut / empty)
                res.append([app.rpc(c[1], c[2])])
            elif m == 'stub_restore':  # a95 F94-01: the return ends with code c[1] and the mode c[2] (a rolled back return: 139, on)
                def stub(reason, app=app, code=c[1], mode=c[2]):
                    app.set_mode(mode)
                    return code
                app.restore = stub
                res.append([True])
            elif m == 'break_off_finish':  # a95 F94-07: finishing a pending off fails (no space for settings.json)
                def boom(*a):
                    raise OSError('no space')
                app.off_finish = boom
                res.append([True])
            elif m == 'inject':  # A81-09: the product's file lands right after the module wrote 'enabling'
                sm, path, value = app.set_mode, root + c[1], c[2]

                def set_mode(mode, sm=sm, path=path, value=value):
                    sm(mode)
                    if mode == 'enabling' and not os.path.exists(path):
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path, 'w') as f:
                            f.write(json.dumps(value))
                app.set_mode = set_mode
                res.append([True])
        return {'results': res, 'said': said}

    def both(self, prep, calls):
        """prep(conf, ram, root) builds the start; -> [(twin, answer, conf, ram, root)]"""
        out = []
        for twin in ('py',) + (('lua',) if LUA else ()):
            conf, ram, root = self.dirs(twin)
            prep(conf, ram, root)
            if twin == 'py':
                a = self.run_py(conf, ram, root, calls)
            else:
                a = run_lua({'op': 'app', 'conf': conf, 'ram': ram, 'root': root, 'calls': calls})
                a['results'] = [[None if x == {} and i == 0 and c[0] == 'gl_backup_read' else x for i, x in enumerate(r)]
                                for r, c in zip(a['results'], calls)]
            out.append((twin, a, conf, ram, root))
        return out


COPY = ov_plan.gl_backup(SECTIONS, ['S95vpn-client'], ['wgclient2'], True, None, ['r1'], None, True, None)


class TwoCopies(Twins):
    """A81-08: the return to GL never rests on one file; no good copy = never a blind automatic return; the owner's button always acts."""

    def test_both_copies_are_written_and_read_back(self):
        for twin, a, conf, _, _ in self.both(lambda c, r, o: None, [['gl_backup_write', COPY]]):
            self.assertEqual(a['results'][0], [True], twin)
            for n in ('gl-backup.json', 'gl-backup.2.json'):
                self.assertEqual(drop_none(ov_exec.read_json(os.path.join(conf, n))), drop_none(COPY), (twin, n))

    def test_a_copy_that_cannot_be_written_stops_the_enable_with_no_copy_left(self):
        def prep(conf, ram, root):
            os.makedirs(os.path.join(conf, 'gl-backup.2.json', 'x'))  # the second copy cannot be renamed into place
        for twin, a, conf, _, _ in self.both(prep, [['gl_backup_write', COPY]]):
            self.assertEqual(a['results'][0], [False], twin)
            self.assertFalse(os.path.isfile(os.path.join(conf, 'gl-backup.json')), twin)

    def test_the_second_copy_is_read_when_the_first_is_damaged(self):
        def prep(conf, ram, root):
            self.put(conf, 'gl-backup.json', '{damaged')
            self.put(conf, 'gl-backup.2.json', COPY)
        for twin, a, _, _, _ in self.both(prep, [['gl_backup_read', 'boot']]):
            self.assertEqual(drop_none(a['results'][0][0]), drop_none(COPY), twin)
            self.assertEqual(codes(a['said']), ['VPN-OWN-224'], twin)

    def bad_on(self, conf, ram, root):
        self.put(conf, 'mode.json', {'mode': 'on'})
        self.put(conf, 'gl-backup.json', '{damaged')
        self.put(conf, 'gl-backup.2.json', '')
        with open(os.path.join(ram, 'guard.json'), 'w') as f:
            f.write('{"forward4":"1","forward6":"1","why":"x"}')

    def test_an_automatic_return_without_a_good_copy_keeps_everything_and_says_once(self):
        for twin, a, conf, ram, _ in self.both(self.bad_on, [['restore', 'setting-off'], ['restore', 'setting-off'],
                                                              ['restore', 'watchdog'], ['mode']]):
            self.assertEqual([r[0] for r in a['results'][:3]], ['VPN-OWN-226'] * 3, twin)
            self.assertEqual(codes(a['said']), ['VPN-OWN-226', 'VPN-OWN-226'], twin)  # once per reason
            self.assertEqual(a['results'][3], ['on'], twin)
            self.assertTrue(os.path.exists(os.path.join(ram, 'guard.json')), twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'mode.json')), {'mode': 'on'}, twin)

    def test_the_owners_button_runs_the_emergency_return(self):
        for twin, a, _, _, _ in self.both(self.bad_on, [['restore_check'], ['restore', 'owner']]):
            self.assertEqual(a['results'][0], [ov_main.C('OWN-RESTORE-STARTED'), True], twin)
            self.assertIn('VPN-OWN-225', codes(a['said']), twin)
            self.assertNotIn('VPN-OWN-028', codes(a['said']), twin)

    def test_the_button_is_refused_only_when_nothing_runs(self):
        def prep(conf, ram, root):
            self.put(conf, 'mode.json', {'mode': 'off'})
        for twin, a, _, _, _ in self.both(prep, [['restore_check']]):
            self.assertEqual(a['results'][0], ['VPN-OWN-028', False], twin)

    def test_a_damaged_mode_with_a_damaged_copy_is_never_taken_as_off(self):
        def prep(conf, ram, root):
            self.bad_on(conf, ram, root)
            self.put(conf, 'mode.json', '{dam')
        for twin, a, conf, ram, _ in self.both(prep, [['unknown_mode', 'boot']]):
            self.assertEqual(a['results'][0], ['VPN-OWN-226'], twin)
            self.assertTrue(os.path.exists(os.path.join(ram, 'guard.json')), twin)  # the boot block stays
            with open(os.path.join(conf, 'mode.json')) as f:
                self.assertEqual(f.read(), '{dam', twin)

    def test_the_emergency_copy_gives_gl_its_service_back_and_touches_no_client(self):
        for init in (True, False):
            b = ov_plan.gl_backup_emergency(init)
            self.assertTrue(ov_plan.gl_backup_ok(b))
            txt = '\n'.join(lines(ov_plan.gl_restore_steps(b, {}, True)))
            self.assertEqual('/etc/init.d/vpn-client enable' in txt, init)
            self.assertEqual('/etc/init.d/vpn-client start' in txt, init)
            self.assertIn(ov_plan.GL_NEUTRAL, txt)  # the parked failover hotplug back
            self.assertNotIn('network.interface.', txt)  # no client brought up or down
            plan = ov_plan.gl_restore_steps(b, {}, True)
            self.assertIn('sh:netrules-on', plan['texts'])  # GL's uci network VPN rules back from the neutral file
            self.assertEqual(plan['texts']['uci:on'], 'commit network\n')  # no client's `auto` changed
            if LUA:
                p = os.path.join(self.d, 'e.json')
                ov_exec.write_json(p, b, sync=False)
                self.assertEqual(lua_list(run_lua({'op': 'plan', 'path': p})['restore']), lines(ov_plan.gl_restore_steps(b, {}, False)))
                self.assertEqual(lua_list(run_lua({'op': 'emergency', 'init': init})['restore']), lines(plan))


class EnableRace(Twins):
    """A81-09: the module writes 'enabling' FIRST and then reads the product's Start (intent files + claim); a Start that landed in between
    makes it back off (VPN-OWN-228, mode off again, a copy taken by this enable spent) - never both."""
    PR = '/var/run/homensai-vpn'

    def put_root(self, root, rel, value):
        p = root + rel
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w') as f:
            f.write(json.dumps(value))

    def copies(self, conf):
        self.put(conf, 'gl-backup.json', COPY)
        self.put(conf, 'gl-backup.2.json', COPY)

    def test_no_start_the_enable_goes_on(self):
        for twin, a, conf, _, _ in self.both(lambda c, r, o: self.copies(c), [['enable_claim', False], ['mode']]):
            self.assertEqual(a['results'], [[None], ['enabling']], twin)

    def test_a_start_written_right_after_enabling_makes_the_module_back_off(self):
        """The injected interleaving: the product's intent lands between the module's write of 'enabling' and its check."""
        intent = {'mode': 'on', 'revision': 'r', 'time': 4000.0, 'id': 'x'}
        for twin, a, conf, _, root in self.both(lambda c, r, o: self.copies(c),
                                                [['inject', self.PR + '/pair-auto-control.json', intent], ['enable_claim', False],
                                                 ['mode']]):
            self.assertEqual(a['results'][1:], [['VPN-OWN-228'], ['off']], twin)
            self.assertIn('VPN-OWN-228', codes(a['said']), twin)
            self.assertFalse(os.path.exists(os.path.join(conf, 'gl-backup.json')), twin)  # the copy of this enable is spent
            self.assertTrue(os.path.exists(os.path.join(conf, 'gl-backup.prev.json')), twin)

    def test_a_kept_copy_stays_when_the_module_backs_off(self):
        intent = {'mode': 'on', 'revision': 'r', 'time': 4000.0, 'id': 'x'}
        for twin, a, conf, _, _ in self.both(lambda c, r, o: self.copies(c),
                                             [['inject', self.PR + '/auto-control.json', intent], ['enable_claim', True]]):
            self.assertEqual(a['results'][1], ['VPN-OWN-228'], twin)
            self.assertTrue(os.path.exists(os.path.join(conf, 'gl-backup.json')), twin)

    def test_the_claim_of_a_start_in_progress(self):
        now = 1000000.0
        auto = 'python3\0/usr/lib/homensai-vpn/rpc.py\0start\0'
        rows = (({'pid': 4242, 't': now - 5}, auto, 'claim'), ({'pid': 4242, 't': now - 5}, None, ''),
                # Nano n82mode X1: the pid was reused by another process / the claim is stale / no time at all - never a claim
                ({'pid': 4242, 't': now - 5}, '/usr/sbin/dnsmasq\0-C\0/var/etc/dnsmasq.conf\0', ''),
                ({'pid': 4242, 't': now - 500}, auto, ''), ({'pid': 4242}, auto, ''),
                ({'t': now - 5}, None, 'claim'), ({'t': now - 500}, None, ''), ('{bad', None, 'claim'))
        for claim, cmd, want in rows:
            def prep(conf, ram, root, claim=claim, cmd=cmd):
                p = root + self.PR + '/auto-claim.json'
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w') as f:
                    f.write(claim if isinstance(claim, str) else json.dumps(claim))
                if cmd is not None:
                    os.makedirs(root + '/proc/4242', exist_ok=True)
                    with open(root + '/proc/4242/cmdline', 'w') as f:
                        f.write(cmd)
            for twin, a, _, _, _ in self.both(prep, [['auto_claimed']]):
                self.assertEqual(a['results'][0], [want], (twin, claim, cmd))
                shutil.rmtree(os.path.join(self.d, twin), True)

    def test_enable_never_runs_over_a_mode_that_is_not_off(self):
        # Nano n82mode X2: cmd_enable did not check the mode - its race back-off could write 'off' over a running mode (an Auto claim
        # landing while the mode is on); now it refuses like enable_check / cmd_start (VPN-OWN-015) and the mode stays
        claim = {'t': 1000000.0 - 5}
        for mode in ('on', 'enabling', 'restoring'):
            def prep(conf, ram, root, mode=mode):
                self.put(conf, 'settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})
                self.put(conf, 'mode.json', {'mode': mode})
                self.copies(conf)
                p = root + self.PR + '/auto-claim.json'
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w') as f:
                    f.write(json.dumps(claim))
            for twin, a, _, _, _ in self.both(prep, [['enable'], ['mode']]):
                self.assertEqual(a['results'], [[ov_main.C('OWN-PLAN-NOOP')], [mode]], (twin, mode))
                shutil.rmtree(os.path.join(self.d, twin), True)

    def test_an_unreadable_start_state_is_a_start(self):
        def prep(conf, ram, root):
            p = root + self.PR + '/pair-auto-control.json'
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'w') as f:
                f.write('{bad')
        for twin, a, _, _, _ in self.both(prep, [['auto_claimed']]):
            self.assertEqual(a['results'][0], ['unread'], twin)


class TunnelOwner(Twins):
    """A81-10 + the open item: the one truth table «who owns the tunnels» (ov_mode.owner) - every row in both twins, the init and the
    watchdog (the same shell function), and the product side."""
    MARKS = ('gl-backup.json', 'gl-backup.2.json', 'gl-neutral/99-vpn-client-tunnel-switch', 'gl-neutral/network-rules')
    ROWS = [(None, (), 'off')] + [(None, (m,), 'unknown') for m in MARKS] + [
        ('{"mode":"off"}', MARKS, 'off'), ('{"mode":"on"}', (), 'on'), ('{"mode":"enabling"}', (), 'enabling'),
        ('{"mode":"restoring"}', (), 'restoring'), ('{dam', (), 'unknown'), ('', (), 'unknown'), ('[1]', (), 'unknown'),
        ('{"mode":"frozen"}', (), 'unknown'), ('{"mode":null}', ('gl-backup.json',), 'unknown'), ('"off"', (), 'unknown')]

    def prep_row(self, conf, text, marks):
        if text is not None:
            self.put(conf, 'mode.json', text)
        for m in marks:
            os.makedirs(os.path.dirname(os.path.join(conf, m)), exist_ok=True)
            with open(os.path.join(conf, m), 'w') as f:
                f.write('x')

    def test_every_row_in_both_twins(self):
        for text, marks, want in self.ROWS:
            for twin, a, _, _, _ in self.both(lambda c, r, o: self.prep_row(c, text, marks), [['mode']]):
                self.assertEqual(a['results'][0], [want], (twin, text, marks))
                shutil.rmtree(os.path.join(self.d, twin), True)
            self.assertEqual(ov_mode.owner(None if text is None else (ov_exec.read_json(self.write_tmp(text))),
                                           lambda: list(marks)), want, (text, marks))

    def write_tmp(self, text):
        p = os.path.join(self.d, 'm.json')
        with open(p, 'w') as f:
            f.write(text)
        return p

    @unittest.skipUnless(SH, 'sh not installed')
    def test_the_shell_function_is_the_same_table_and_the_same_text(self):
        texts = []
        for name in ('homensai-ov.init', 'homensai-ov-watchdog.sh'):
            src = (PKG / 'service' / name).read_text(encoding='utf-8')
            m = re.search(r'^ov_owner\(\) \{\n.*?^\}\n', src, re.S | re.M)
            self.assertIsNotNone(m, name)
            texts.append(m.group(0))
        self.assertEqual(texts[0], texts[1])
        for text, marks, want in self.ROWS:
            conf = os.path.join(self.d, 'sh')
            shutil.rmtree(conf, True)
            os.makedirs(conf)
            self.prep_row(conf, text, marks)
            r = subprocess.run([SH, '-c', texts[0] + 'ov_owner "$1"; echo "$mode"', 'sh', conf], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), want, (text, marks))

    def test_a_missing_mode_with_a_copy_returns_gl_and_names_the_missing_file(self):
        def prep(conf, ram, root):
            self.put(conf, 'gl-backup.json', COPY)
            with open(os.path.join(ram, 'guard.json'), 'w') as f:
                f.write('{"forward4":"1","forward6":"1","why":"x"}')
        for twin, a, conf, _, _ in self.both(prep, [['unknown_mode', 'boot']]):
            self.assertEqual(codes(a['said'])[0], 'VPN-OWN-227', twin)
            self.assertNotIn('VPN-OWN-226', codes(a['said']), twin)  # a copy reads: the return to GL runs

    def test_a_missing_mode_with_only_a_parked_gl_file_keeps_the_block(self):
        def prep(conf, ram, root):
            self.prep_row(conf, None, ('gl-neutral/network-rules',))
            with open(os.path.join(ram, 'guard.json'), 'w') as f:
                f.write('{"forward4":"1","forward6":"1","why":"x"}')
        for twin, a, conf, ram, _ in self.both(prep, [['unknown_mode', 'boot'], ['mode']]):
            self.assertEqual(a['results'], [['VPN-OWN-226'], ['unknown']], twin)
            self.assertEqual(codes(a['said'])[:2], ['VPN-OWN-227', 'VPN-OWN-226'], twin)
            self.assertTrue(os.path.exists(os.path.join(ram, 'guard.json')), twin)
            self.assertFalse(os.path.exists(os.path.join(conf, 'mode.json')), twin)  # never written «off»


STUB = {'sysctl': '#!/bin/sh\necho "sysctl $*" >>"$LOG"\n[ "$1" = "-n" ] && echo 1\nexit 0\n',
        'nft': '#!/bin/sh\necho "nft $*" >>"$LOG"\ncat >/dev/null\nexit 0\n',
        'run': '#!/bin/sh\necho "run $*" >>"$LOG"\nexit 1\n'}
HARNESS = ('procd_open_instance() { echo open >>"$LOG"; }\nprocd_set_param() { echo "param $*" >>"$LOG"; }\n'
           'procd_close_instance() { echo close >>"$LOG"; }\nlogger() { :; }\n. "$INIT"\nstart_service\n')


@unittest.skipUnless(SH, 'sh not installed')
class ServiceOwner(unittest.TestCase):
    """A81-10 through the installed shell: a missing mode.json with a takeover mark takes the guard path at boot (S19) and the watchdog
    recovers it; without a mark nothing starts (never enabled)."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf, self.ram = os.path.join(self.d, 'conf'), os.path.join(self.d, 'ram')
        os.makedirs(self.conf)
        os.makedirs(self.ram)
        for n, text in STUB.items():
            with open(os.path.join(self.d, n), 'w', newline='\n') as f:
                f.write(text)
            os.chmod(os.path.join(self.d, n), 0o755)
        self.log = os.path.join(self.d, 'log')

    def init(self):
        env = dict(os.environ, LOG=self.log, INIT=str(PKG / 'service' / 'homensai-ov.init'), OV_CONF=self.conf, OV_RAM=self.ram,
                   OV_RUN=os.path.join(self.d, 'run'), OV_SYSCTL=os.path.join(self.d, 'sysctl'), OV_NFT=os.path.join(self.d, 'nft'),
                   OV_PROC=os.path.join(self.d, 'proc'))
        if os.path.exists(self.log):
            os.remove(self.log)
        r = subprocess.run([SH, '-c', HARNESS], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def wd(self):
        os.makedirs(os.path.join(self.d, 'proc'), exist_ok=True)
        with open(os.path.join(self.d, 'proc', 'uptime'), 'w') as f:
            f.write('1000.00 1.00\n')
        env = dict(os.environ, OV_CONF=self.conf, OV_RAM=self.ram, OV_PROC=os.path.join(self.d, 'proc'), OV_STALE='90', OV_CMD='echo CMD')
        return subprocess.run([SH, str(PKG / 'service' / 'homensai-ov-watchdog.sh')], env=env, capture_output=True, text=True).stdout

    def test_missing_mode_without_a_mark_starts_nothing(self):
        self.assertEqual(self.init(), [])
        self.assertIn('watchdog=idle', self.wd())

    def test_missing_mode_with_a_mark_takes_the_guard_path(self):
        for mark in ('gl-backup.json', 'gl-backup.2.json', 'gl-neutral/network-rules'):
            os.makedirs(os.path.dirname(os.path.join(self.conf, mark)), exist_ok=True)
            with open(os.path.join(self.conf, mark), 'w') as f:
                f.write('{damaged')
            log = self.init()
            self.assertTrue(log and log[0].endswith(' early'), (mark, log))
            self.assertIn('sysctl -w net.ipv4.ip_forward=0', log, mark)  # `early` refused (stub rc 1): the independent block
            self.assertIn('open', log, mark)
            with open(os.path.join(self.ram, 'guard.json')) as f:
                g = json.load(f)
            self.assertEqual(g['why'], 'early-unknown', mark)
            self.assertIn('strike=1 why=interrupted-unknown', self.wd(), mark)  # two strikes, as for any interrupted transition
            self.assertIn('CMD recover watchdog', self.wd(), mark)
            os.remove(os.path.join(self.conf, mark))
            os.remove(os.path.join(self.ram, 'guard.json'))


HOLD = {'t': 1764115200, 'reason': 'owner', 'devs': ['wgclient2']}


class HoldUntilGlVpn(Twins):
    """(14) owner 26.11: the module's block stays after the return to GL until GL's VPN is confirmed; crash-safe (flash state), checked again
    without a time limit, the owner can release it; never the return again while holding."""

    def holding(self, conf, ram, root):
        self.put(conf, 'mode.json', {'mode': 'restoring'})
        self.put(conf, 'gl-backup.json', COPY)
        self.put(conf, 'gl-backup.2.json', COPY)
        self.put(conf, 'gl-hold.json', HOLD)

    def test_confirmed_removes_the_block_and_completes_the_return(self):
        for twin, a, conf, _, _ in self.both(self.holding, [['hold_answer', 'ready=wgclient2 miss=\n'], ['hold_check', 'daemon'],
                                                             ['mode']]):
            self.assertEqual(a['results'][1:], [['VPN-OWN-230'], ['off']], twin)
            for n in ('gl-hold.json', 'gl-backup.json', 'gl-backup.2.json'):
                self.assertFalse(os.path.exists(os.path.join(conf, n)), (twin, n))
            self.assertIn('VPN-OWN-230', codes(a['said']), twin)

    def test_not_confirmed_keeps_everything_and_says_only_when_the_reason_changes(self):
        calls = [['hold_answer', 'ready=- miss=wgclient2:probe'], ['hold_check', 'daemon'], ['hold_check', 'daemon'],
                 ['hold_answer', 'ready=- miss=wgclient2:table'], ['hold_check', 'daemon'], ['mode'], ['hold_view']]
        for twin, a, conf, _, _ in self.both(self.holding, calls):
            r = a['results']
            self.assertEqual([r[1], r[2], r[4], r[5]], [['VPN-OWN-229'], ['VPN-OWN-229'], ['VPN-OWN-229'], ['restoring']], twin)
            self.assertEqual(codes(a['said']).count('VPN-OWN-232'), 2, twin)
            self.assertTrue(os.path.exists(os.path.join(conf, 'gl-hold.json')), twin)
            self.assertTrue(os.path.exists(os.path.join(conf, 'gl-backup.json')), twin)
            v = r[6][0]
            self.assertEqual((v['since'], v['reason'], lua_list(v['devs']), v['miss']),
                             (HOLD['t'], 'owner', ['wgclient2'], 'wgclient2:table'), twin)

    def test_a_restore_a_recover_and_a_boot_while_holding_only_check(self):
        """A power cut / the watchdog / a repeated button during the hold: never the return again (no GL step), the block stays."""
        calls = [['hold_answer', 'ready=- miss=wgclient2:probe'], ['restore', 'watchdog'], ['recover', 'watchdog'], ['boot'], ['mode']]
        for twin, a, conf, _, _ in self.both(self.holding, calls):
            self.assertEqual([x[0] for x in a['results'][1:4]], ['VPN-OWN-229'] * 3, twin)
            self.assertEqual(a['results'][4], ['restoring'], twin)
            self.assertFalse(os.path.exists(os.path.join(conf, 'gl-journal.json')), twin)  # no step of a return ran
            self.assertTrue(os.path.exists(os.path.join(conf, 'gl-hold.json')), twin)

    def test_a_stale_hold_record_never_turns_a_return_into_a_check(self):
        """a12-82 integration (kernel bridge-ovpn-walk «our openvpn processes are gone {left:1}»): a hold record left beside mode 'on'
        (an enable over a hold before Nano n82mode X2) made every later return only a confirmation check - no return, our OpenVPN and
        tunnels stayed. A record beside a mode that is not 'restoring' is stale: not held, not shown, dropped by the return."""
        def prep(conf, ram, root):
            self.holding(conf, ram, root)
            self.put(conf, 'mode.json', {'mode': 'on'})
        for twin, a, conf, _, _ in self.both(prep, [['hold_view'], ['hold_release'], ['restore', 'owner']]):
            self.assertIn(a['results'][0], ([None], [{}]), twin)  # not shown as a held block
            self.assertEqual(a['results'][1], ['VPN-OWN-015'], twin)  # nothing held to release
            self.assertNotEqual(a['results'][2][0], 'VPN-OWN-229', twin)  # the return ran (not a mere check)
            self.assertTrue(os.path.exists(os.path.join(conf, 'gl-journal.json')), twin)  # a step of the return ran
            self.assertFalse(os.path.exists(os.path.join(conf, 'gl-hold.json')), twin)  # the stale record went

    def test_the_owners_release(self):
        for twin, a, conf, _, _ in self.both(self.holding, [['hold_release'], ['mode'], ['hold_release'], ['hold_view']]):
            self.assertEqual(a['results'][:3], [['VPN-OWN-231'], ['off'], ['VPN-OWN-015']], twin)
            self.assertIn(a['results'][3], ([None], [{}]), twin)
            self.assertFalse(os.path.exists(os.path.join(conf, 'gl-hold.json')), twin)

    def test_no_gl_client_known_ends_the_hold(self):
        # a12-83 R82-03 (review -82): a hold record that knows no GL client (GL had none at the return; a record of -82) would wait
        # for nothing until the owner's button - the hold ends at once, VPN-OWN-261 why=none, the return completes
        def prep(conf, ram, root):
            self.holding(conf, ram, root)
            self.put(conf, 'gl-hold.json', dict(HOLD, devs=[]))
        for twin, a, conf, _, _ in self.both(prep, [['hold_check', 'boot'], ['mode']]):
            self.assertEqual(a['results'], [['VPN-OWN-261'], ['off']], twin)
            self.assertIn('why=none', [x for x in a['said'] if 'VPN-OWN-261' in x][0], twin)
            self.assertFalse(os.path.exists(os.path.join(conf, 'gl-hold.json')), twin)

    def test_the_setting_from_the_page(self):
        for twin, a, conf, _, _ in self.both(lambda c, r, o: None, [['setting', 'set:hold_gl', '0']]):
            self.assertEqual(a['results'][0][0], ov_main.C('OWN-SETTING-SAVED'), twin)
            self.assertIs(ov_exec.read_json(os.path.join(conf, 'settings.json'))['hold_gl'], False, twin)
        self.assertIs(ov_main.SETTINGS['hold_gl'], True)  # default on

    def test_the_bridge_settings_from_the_page(self):
        """a12-82 (item 4c): the rows of the bridge branch are live - set:<key> saves a valid number of fails_needed / bridge_confirm /
        bridge_flap / bridge_budget / bridge_stable / walk_fresh, refuses one out of range (VPN-OWN-151), in both twins."""
        calls = [['setting', 'set:fails_needed', '4'], ['setting', 'set:bridge_confirm', '90'], ['setting', 'set:bridge_flap', '3'],
                 ['setting', 'set:bridge_budget', '5'], ['setting', 'set:bridge_stable', '600'], ['setting', 'set:walk_fresh', '180'],
                 ['setting', 'set:fails_needed', '11'], ['setting', 'set:fails_needed', '0'], ['setting', 'set:bridge_confirm', '0']]
        for twin, a, conf, _, _ in self.both(lambda c, r, o: None, calls):
            saved, refused = ov_main.C('OWN-SETTING-SAVED'), ov_main.C('OWN-SETTING-REFUSED')
            self.assertEqual([x[0] for x in a['results']], [saved] * 6 + [refused] * 3, twin)
            s = ov_exec.read_json(os.path.join(conf, 'settings.json'))
            self.assertEqual({k: s[k] for k in ('fails_needed', 'bridge_confirm', 'bridge_flap', 'bridge_budget', 'bridge_stable', 'walk_fresh')},
                             {'fails_needed': 4, 'bridge_confirm': 90, 'bridge_flap': 3, 'bridge_budget': 5, 'bridge_stable': 600,
                              'walk_fresh': 180}, twin)
        self.assertIn('fails_needed', ov_main.App.PAGE_NUM)  # shown in status.settings (the page reads own.fails_needed)

    def test_the_stops_from_the_page(self):
        """a12-83 «Остановки»: stop:<rule> switches one switchable rule of ov_stops, stop:master all of them; a safety / not switchable /
        unknown rule is refused (VPN-OWN-151); the other keys of settings.json stay; both twins."""
        import ov_stops
        sw = next(r['id'] for r in ov_stops.RULES if r['switchable'] and not r['safety'])
        safe = next(r['id'] for r in ov_stops.RULES if r['safety'])
        fixed = next(r['id'] for r in ov_stops.RULES if not r['switchable'] and not r['safety'])
        calls = [['setting', 'set:hold_gl', '0'], ['setting', 'stop:' + sw, '0'], ['setting', 'stop:master', '0'],
                 ['setting', 'stop:' + safe, '0'], ['setting', 'stop:' + fixed, '0'], ['setting', 'stop:nosuch', '0'], ['setting', 'stop:' + sw, '2']]
        for twin, a, conf, _, _ in self.both(lambda c, r, o: None, calls):
            saved, refused = ov_main.C('OWN-SETTING-SAVED'), ov_main.C('OWN-SETTING-REFUSED')
            self.assertEqual([x[0] for x in a['results']], [saved] * 3 + [refused] * 4, twin)
            s = ov_exec.read_json(os.path.join(conf, 'settings.json'))
            self.assertEqual(s['stops'], {'master': 'off', 'rules': {sw: False}}, twin)
            self.assertIs(s['hold_gl'], False, twin)

    def test_a_saved_page_setting_works_in_the_running_daemon(self):
        """E82-03 (review -82): `set:<key>` / `stop:<rule>` saved by the page (another process) mark <ram>/settings.changed; the running
        daemon (settings_reload) takes over exactly the page's keys - no mode re-enable -, its running OpenVPN members get the new login
        values, a wrong value in the file = the default, no mark = nothing read; the answer says 'now' while the mode is on, 'next' when off
        and for a lane - in both twins."""
        import ov_stops
        sw = next(r['id'] for r in ov_stops.RULES if r['switchable'] and not r['safety'])

        def prep(conf, ram, root):
            self.put(conf, 'settings.json', {'ovpn': {'login_window': 900}, 'fails_needed': 3, 'probe_targets': ['192.0.2.1']})
            self.put(conf, 'mode.json', {'mode': 'on'})
        calls = [['get', 'fails_needed'], ['fake_ov'], ['setting', 'set:fails_needed', '5'], ['get', 'fails_needed'], ['flag'],
                 ['reload'], ['get', 'fails_needed'], ['flag'], ['reload'],
                 ['setting', 'set:ovpn_login_pace', '3'], ['reload'], ['ovcfg'],
                 ['setting', 'stop:' + sw, '0'], ['reload'], ['get', 'stops'],
                 ['setting', 'set:bridge_stable', '600'], ['setting', 'set:hold_gl', '0'], ['reload'], ['get', 'bridge_stable'], ['get', 'hold_gl'],
                 ['put_settings', {'fails_needed': 99, 'probe_targets': []}], ['reload'], ['get', 'fails_needed'], ['get', 'probe_targets'],
                 ['rpc', {'action': 'set:bridge_confirm', 'version': 90}], ['rpc', {'action': 'stop:master', 'version': 0, 'ack': 'risk'}],
                 ['rpc', {'action': 'set:bridge_confirm', 'version': 999999}], ['reload'],
                 ['set_mode', 'off'], ['rpc', {'action': 'set:bridge_confirm', 'version': 120}]]
        for twin, a, conf, ram, _ in self.both(prep, calls):
            r = [([] if x[0] == {} else x[0]) if len(x) == 1 else x for x in a['results']]  # Lua cjson: an empty list is {}
            saved = ov_main.C('OWN-SETTING-SAVED')
            self.assertEqual(r[0], 3, twin)
            self.assertEqual(r[2:5], [saved, 3, True], (twin, 'saved, not yet in force, marked'))
            self.assertEqual(r[5:9], [['fails_needed'], 5, False, []], (twin, 'taken over; the mark is gone; no mark = nothing'))
            self.assertEqual(r[10], ['ovpn'], twin)
            self.assertEqual(r[11], {'login_window': 900, 'login_pace': 3, 'stops': {'master': 'on', 'rules': {}}}, (twin, 'the running member'))
            self.assertEqual(r[13], ['stops'], twin)
            self.assertEqual(r[14], {'master': 'on', 'rules': {sw: False}}, twin)
            self.assertEqual(r[17:20], [['bridge_stable', 'hold_gl'], 600, False], twin)
            # a wrong value in the file = the default (like at the start); a key the page does not save is not taken (probe_targets)
            self.assertEqual(r[21:24], [['bridge_stable', 'fails_needed', 'hold_gl', 'ovpn', 'stops'], ov_main.SETTINGS['fails_needed'], ['192.0.2.1']],
                             twin)
            self.assertEqual(r[24], [True, saved, 'now'], (twin, 'the RPC answer: applies now'))
            self.assertEqual(r[25], [True, saved, 'now'], (twin, 'a12-83: the RPC takes stop:<rule> (it went to cmd_mode before)'))
            self.assertEqual(r[26], [False, ov_main.C('OWN-SETTING-REFUSED'), None], (twin, 'E82-11: above the bound'))
            self.assertEqual(r[27], ['bridge_confirm', 'stops'], twin)
            self.assertEqual(r[29], [True, saved, 'next'], (twin, 'mode off: applies at the next start'))
            with open(os.path.join(ram, 'events.log'), encoding='utf-8') as f:
                self.assertIn('settings-reloaded bridge_confirm,stops', f.read(), twin)

    def test_applies_now_only_for_a_key_the_daemon_rereads(self):
        """Nano n83edge X2: every key `set:` accepts is one settings_reload takes over (so 'now' is true for it); the golden-rule keys the
        page «Полное управление VPN» only SHOWS (warm, warm_every, warm_fresh, server_first, first_total: the product's own settings) are
        refused - never answered 'now'; a lane's other protocol is 'next'. Both twins."""
        accepted = list(ov_main.App.PAGE_SAVE) + ['hold_gl', 'bridge', 'test'] + list(ov_ovpn.PAGE)  # a12-110 integ: + test (on/off)
        self.assertEqual([k for k in accepted if k not in ov_main.App.RELOAD_KEYS and k not in ov_ovpn.PAGE], [])
        good = {'warm_best': 1, 'fails_needed': 4, 'bridge_confirm': 90, 'bridge_flap': 3, 'bridge_flap_window': 900, 'bridge_budget': 4,
                'bridge_window': 7200, 'bridge_stable': 600, 'walk_fresh': 300, 'hold_gl': 0, 'bridge': 0, 'ovpn_login_gap': 180,
                'ovpn_login_pace': 4, 'ovpn_auth_pause': 600, 'ovpn_unclean_pause': 30, 'ovpn_session_gap': 30, 'usb_logs': 2, 'usb_state': 0, 'usb_warn_new': 0,
                'probe_need': 2, 'q_fail_loss': 50, 'q_fail_rtt': 1200, 'q_rec_loss': 5, 'q_rec_rtt': 400, 'q_min': 12, 'q_switch': 1, 'q_hold': 120,
                'tput_rate': 128, 'tput_every': 1800, 'tput_bytes': 131072, 'tput_timeout': 20, 'signal_max': 1, 'tg_max_hour': 10, 'news': 0, 'news_channel': 1, 'ovpn_walk_cap': 1,
                'test': 0, 'test_window': 10, 'test_batch': 8,  # a12-110 integ: + the continuous test; golden3: + ovpn_walk_cap; a12-110 analogs; a12-110 news; a12-107 usb; a12-108 (e); a12-110 stick; a12-108: 0 would need the risk ack (VPN-OWN-464)
                'glog': 0, 'glog_flash': 2, 'glog_flash_mb': 8, 'glog_usb_mb': 64, 'glog_flash_hours': 6, 'glog_flash_hours_nostick': 48,
                'glog_usb_days': 30, 'flash_rated_cycles': 60000, 'gl_ui': 0, 'nord_keys': 0, 'shadow': 0, 'shadow_days': 14,  # a12-111 nordkeys; a12-111 glui; a12-111 glog / wear / shadow
                'outage_max': 240, 'ovpn_fail_hold': 300, 'ovpn_later_round': 120,  # a12-112 outage: the outage guard, the hold of a failed OpenVPN host
                'provider_failover': 0, 'provider_return_after': 300, 'provider_bridge': 0, 'provider_bridge_after': 240, 'provider_bridge_silent': 0, 'reserve_plan': 2,
                'reserve_keep': 2,  # a12-111 item 31: the reserve provider
                'net_min_s': 30,  # a12-111 stick week: the short-drop threshold
                'loss_every': 600, 'loss_bad': 30,  # a12-112 loss: the background loss probe
                'ovpn_probe': 0, 'ovpn_probe_fresh': 300, 'ovpn_probe_every': 120, 'ovpn_sessions_default': 3,
                'dns_watch': 0,  # a12-111 rc4: the DNS watchdog switch (on by default)
                'council': 0,  # a13-161: the votes of the methods (on by default)
                'autopool': 0, 'autopool_max': 25, 'autopool_every': 43200,
                'online_carrier': 10, 'online_reserve': 30, 'online_sweep': 60, 'online_fresh': 100, 'online_strict': 1}  # a13-137 stage 5: the readiness map  # a12-111 nordpool: the provider auto-pool; a12-111 ovprobe: the OpenVPN probe without a login (+ its background period)
        self.assertEqual(sorted(good), sorted(accepted))
        shown = ['warm', 'warm_every', 'warm_fresh', 'server_first', 'first_total']

        def prep(conf, ram, root):
            self.put(conf, 'mode.json', {'mode': 'on'})
        calls = [['rpc', {'action': 'set:' + k, 'version': v}] for k, v in sorted(good.items())] + [['reload']] + \
                [['rpc', {'action': 'set:' + k, 'version': 300 if 'warm_' in k else 0}] for k in shown]
        saved, refused = ov_main.C('OWN-SETTING-SAVED'), ov_main.C('OWN-SETTING-REFUSED')
        for twin, a, _, _, _ in self.both(prep, calls):
            n = len(good)
            self.assertEqual(a['results'][:n], [[True, saved, 'now']] * n, twin)
            changed = a['results'][n][0]
            # a94 B1: 'bridge' IS re-read and kept: the product's UCI server_bridge changes it only when it is a real string (here unset)
            self.assertEqual(sorted(changed), sorted(set(['ovpn'] + [k for k in good if k in ov_main.App.RELOAD_KEYS])),
                             (twin, 'each one re-read'))
            self.assertEqual(a['results'][n + 1:], [[False, refused, None]] * len(shown), (twin, 'shown-only keys are refused'))

    def test_the_bridge_keys_have_an_upper_bound(self):
        """E82-11: the bridge's values / walk_fresh are refused above their bound in both twins (never a bridge kept for ever)."""
        keys = {'bridge_confirm': 3600, 'bridge_flap': 100, 'bridge_flap_window': 86400, 'bridge_budget': 100, 'bridge_window': 86400,
                'bridge_stable': 86400, 'walk_fresh': 86400}
        self.assertEqual({k: ov_main.MAX_SETTING[k] for k in keys}, keys)
        calls = [['setting', 'set:' + k, str(v)] for k, v in keys.items()] + [['setting', 'set:' + k, str(v + 1)] for k, v in keys.items()]
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
            n = len(keys)
            self.assertEqual([x[0] for x in a['results']], [ov_main.C('OWN-SETTING-SAVED')] * n + [ov_main.C('OWN-SETTING-REFUSED')] * n, twin)

    def test_the_package_removal_ends_a_held_block(self):
        """E82-04: `hold-release` (the CLI the package removal calls after its bounded wait) ends a held block like the page's button and
        is a NOOP without one - both twins; the command is in both command tables."""
        def prep(conf, ram, root):
            self.put(conf, 'mode.json', {'mode': 'restoring'})
            self.put(conf, 'gl-hold.json', {'t': 1, 'reason': 'owner', 'devs': ['wgclient1']})
        for twin, a, conf, _, _ in self.both(prep, [['hold_release_cli'], ['mode'], ['hold_release_cli']]):
            self.assertEqual([x[0] for x in a['results']], [ov_main.C('OWN-GL-HOLD-RELEASED'), 'off', ov_main.C('OWN-PLAN-NOOP')], twin)
            self.assertFalse(os.path.exists(os.path.join(conf, 'gl-hold.json')), twin)
        py = (PKG / 'py/ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua/ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("'hold-release': lambda *a: app.cmd_hold_release()", py)
        self.assertIn("['hold-release']=function(self) return self:cmd_hold_release() end", lua)
        # E82-14: the daemon loads the OpenVPN executor first thing (a package upgrade never mixes new modules into an old daemon)
        self.assertIn("never mis-timed)\n        # E82-14", py)
        self.assertIn("import ov_ovrun  # noqa: F401", py.split('def cmd_daemon(self):', 1)[1][:600])
        self.assertIn("pcall(require,'ov_ovrun')", lua.split('function App:cmd_daemon()', 1)[1][:600])

    def test_the_openvpn_login_settings_from_the_page(self):
        """a12-82 integration (settings page, section OpenVPN): set:ovpn_login_gap / ovpn_login_pace / ovpn_auth_pause / ovpn_unclean_pause
        save into settings.ovpn (the keys the executor reads: login_gap, login_pace, auth_backoff, unclean_pause), keep the file's other
        ovpn keys, refuse a value out of range (VPN-OWN-151) - in both twins; status.settings shows what the module runs with."""
        def prep(conf, ram, root):
            ov_exec.write_json(os.path.join(conf, 'settings.json'), {'ovpn': {'login_window': 900}}, sync=False)
        calls = [['setting', 'set:ovpn_login_gap', '180'], ['setting', 'set:ovpn_login_pace', '4'], ['setting', 'set:ovpn_auth_pause', '600'],
                 ['setting', 'set:ovpn_unclean_pause', '0'], ['setting', 'set:ovpn_login_gap', '901'], ['setting', 'set:ovpn_login_pace', '0'],
                 ['setting', 'set:ovpn_auth_pause', '59'], ['setting', 'set:ovpn_nothing', '5']]
        for twin, a, conf, _, _ in self.both(prep, calls):
            saved, refused = ov_main.C('OWN-SETTING-SAVED'), ov_main.C('OWN-SETTING-REFUSED')
            self.assertEqual([x[0] for x in a['results']], [saved] * 4 + [refused] * 4, twin)
            s = ov_exec.read_json(os.path.join(conf, 'settings.json'))
            self.assertEqual(s['ovpn'], {'login_window': 900, 'login_gap': 180, 'login_pace': 4, 'auth_backoff': [600, 1200, 1800],
                                         'unclean_pause': 0}, twin)
            self.assertEqual(ov_ovpn.page_view(s['ovpn']), {'ovpn_login_gap': 180, 'ovpn_login_pace': 4, 'ovpn_auth_pause': 600,
                                                            'ovpn_unclean_pause': 0, 'ovpn_fail_hold': 180, 'ovpn_later_round': 0, 'ovpn_session_gap': 0, 'ovpn_sessions_default': 2}, twin)  # a12-112: + fail hold
        self.assertEqual(ov_ovpn.page_view(None), {'ovpn_login_gap': 120, 'ovpn_login_pace': 6, 'ovpn_auth_pause': 300,
                                                   'ovpn_unclean_pause': 60, 'ovpn_fail_hold': 180, 'ovpn_later_round': 0, 'ovpn_session_gap': 0, 'ovpn_sessions_default': 2})  # the ov_stops defaults (a12-112: + fail hold)
        self.assertEqual(ov_ovpn.page_set({}, 'ovpn_auth_pause', 60)['auth_backoff'], [60, 300, 600, 1200, 1800])

    def test_the_plan_keeps_our_kill_switch_and_drops_our_tunnels(self):
        from test_ov_stops import model_owner
        d = os.path.join(self.d, 'p')
        os.makedirs(os.path.join(d, 'conf'))
        os.makedirs(os.path.join(d, 'ram'))
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda *_: None)
        m = model_owner(2)
        for s in m['servers']:
            s['psk'] = None
        desired = app.want(m)
        observed = ov_plan.after(desired)
        keep = ov_exec.closed(desired)
        full = lines(ov_plan.gl_restore_steps(COPY, observed, False, None))
        held = lines(ov_plan.gl_restore_steps(COPY, observed, False, None, keep))
        argv = [x.split('|')[1] for x in held]
        self.assertTrue(any(x.startswith('nft') and 'delete table' in x for x in (y.split('|')[1] for y in full)), full)
        self.assertFalse(any(x.startswith('nft') and 'delete table' in x for x in argv), held)  # our kill switch stays
        self.assertFalse(any(x.startswith('ip') and ' rule del' in x for x in argv), held)  # our rules stay
        self.assertTrue(any(x.startswith('ip link del') for x in argv), held)  # our tunnels go: GL owns the tunnels
        if LUA:
            got = run_lua({'op': 'hold_plan', 'b': COPY, 'observed': observed, 'keep': keep})
            self.assertEqual(lua_list(got['held']), held)
            self.assertEqual(lua_list(got['full']), full)

    def test_the_check_command_and_its_answer_in_both_twins(self):
        cases = [(['wgclient2', 'ovpnclient3', 'x;y'], ['1.1.1.1', '9.9.9.9', '8.8.8.8', 'bad']), ([], ['1.1.1.1']), (['wgclient1'], ['a.b'])]
        for devs, tg in cases:
            argv = ov_plan.gl_hold_cmd(devs, tg)
            if argv is not None:
                self.assertNotIn("'", argv[2])
                self.assertIn('ping -c 1 -W 1 -I $i $a', argv[2])  # Nano n82mode X3: 1 s per ping (was 3)
                self.assertIn('for i in wgclient2 ovpnclient3; do', argv[2])
                self.assertIn('for a in 1.1.1.1 9.9.9.9; do', argv[2])
            if LUA:
                got = run_lua({'op': 'hold_cmd', 'devs': devs, 'targets': tg})['argv']
                self.assertEqual(got or None, argv, (devs, tg))
        self.assertEqual(ov_plan.gl_hold_read('ready=wgclient2 miss=\n'), {'ready': 'wgclient2', 'miss': ''})
        self.assertEqual(ov_plan.gl_hold_read('ready=- miss=wgclient2:probe'), {'ready': None, 'miss': 'wgclient2:probe'})
        self.assertIsNone(ov_plan.gl_hold_read('garbage'))
        self.assertEqual(ov_plan.gl_hold_devs(COPY), ['ovpnclient3', 'wgclient2'])
        self.assertEqual(ov_plan.gl_hold_devs(ov_plan.gl_backup_emergency(True), ['wgclient1', 'lan']), ['wgclient1'])
        if LUA:
            got = run_lua({'op': 'hold_devs', 'b': COPY, 'e': ov_plan.gl_backup_emergency(True)})
            self.assertEqual((got['copy'], got['emergency']), (['ovpnclient3', 'wgclient2'], ['wgclient1']))

    @unittest.skipUnless(SH, 'sh not installed')
    def test_the_check_runs_in_a_shell(self):
        """The real script with stub ip / iptables / ping: confirmed only when route, rule, NAT, forward, mark AND the probe hold."""
        b = os.path.join(self.d, 'bin')
        os.makedirs(b)
        stubs = {'ip': '#!/bin/sh\ncase "$*" in *route*) echo "default dev wgclient2 table 1001";; '
                       '*rule*) echo "6000: from all fwmark 0x1000/0xf000 lookup 1001";; esac\n',
                 'iptables': '#!/bin/sh\ncase "$*" in *POSTROUTING*) echo "-A zone_wan -o wgclient2 -j MASQUERADE";; '
                             '*mangle*) echo "-A TUNNEL1_ROUTE_POLICY -j MARK --set-xmark 0x1000/0xf000";; '
                             '*) echo "-A zone_lan_dest_ACCEPT -o wgclient2 -j ACCEPT";; esac\n',
                 'ping': '#!/bin/sh\n[ -f "$PING_OK" ]\n'}
        for n, text in stubs.items():
            with open(os.path.join(b, n), 'w', newline='\n') as f:
                f.write(text)
            os.chmod(os.path.join(b, n), 0o755)
        ok = os.path.join(self.d, 'ping-ok')
        env = dict(os.environ, PATH=b + ':' + os.environ.get('PATH', ''), PING_OK=ok)
        argv = ov_plan.gl_hold_cmd(['wgclient2', 'wgclient1'], ['1.1.1.1'])
        out = subprocess.run(argv, env=env, capture_output=True, text=True).stdout
        self.assertEqual(ov_plan.gl_hold_read(out), {'ready': None, 'miss': 'wgclient2:probe,wgclient1:table'}, out)
        with open(ok, 'w'):
            pass
        out = subprocess.run(argv, env=env, capture_output=True, text=True).stdout
        self.assertEqual(ov_plan.gl_hold_read(out)['ready'], 'wgclient2', out)


    @unittest.skipUnless(SH, 'sh not installed')
    def test_two_dead_clients_before_the_live_one_are_confirmed_within_the_deadline(self):
        """Nano n82mode X3: wgclient1 and wgclient2 look right but do not answer, wgclient3 answers. Before: 2 x 2 pings of -W 3 = 12 s
        under the generic 10 s command deadline - cut, never confirmed, the LAN blocked until the button. Now -W 1 and the check's own
        deadline (ov_plan.gl_hold_budget) - wgclient3 confirmed."""
        b = os.path.join(self.d, 'bin')
        os.makedirs(b)
        devs = ['wgclient1', 'wgclient2', 'wgclient3']
        route = ''.join('default dev %s table 100%d\\n' % (d, i + 1) for i, d in enumerate(devs))
        rule = ''.join('600%d: from all fwmark 0x%d000/0xf000 lookup 100%d\\n' % (i + 1, i + 1, i + 1) for i in range(3))
        nat = ' '.join('-A zone_wan -o %s -j MASQUERADE' % d for d in devs)
        fwd = '\\n'.join('-A zone_lan_dest_ACCEPT -o %s -j ACCEPT' % d for d in devs)
        mangle = '\\n'.join('-A TUNNEL%d_ROUTE_POLICY -j MARK --set-xmark 0x%d000/0xf000' % (i + 1, i + 1) for i in range(3))
        stubs = {'ip': '#!/bin/sh\ncase "$*" in *route*) printf "%s";; *rule*) printf "%s";; esac\n' % (route, rule),
                 'iptables': '#!/bin/sh\ncase "$*" in *POSTROUTING*) echo "%s ";; *mangle*) printf "%%b\\n" "%s";; '
                             '*) printf "%%b\\n" "%s";; esac\n' % (nat, mangle, fwd),  # (%b: a text starting with - is no option)
                 # a dead client: the ping waits its whole -W and fails; the live one answers at once
                 'ping': '#!/bin/sh\nw=1; dev=; while [ $# -gt 0 ]; do case "$1" in -W) w=$2; shift;; -I) dev=$2; shift;; esac; shift; done\n'
                         '[ "$dev" = wgclient3 ] && exit 0; sleep $w; exit 1\n'}
        for n, text in stubs.items():
            with open(os.path.join(b, n), 'w', newline='\n') as fh:
                fh.write(text)
            os.chmod(os.path.join(b, n), 0o755)
        tg = ['1.1.1.1', '9.9.9.9']
        argv = ov_plan.gl_hold_cmd(devs, tg)
        budget = getattr(ov_plan, 'gl_hold_budget', lambda d, t: ov_exec.cmd_timeout(argv))(devs, tg)
        env = dict(os.environ, PATH=b + ':' + os.environ.get('PATH', ''))
        try:
            out = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=budget).stdout
        except subprocess.TimeoutExpired:
            out = 'cut by the deadline of %s s' % budget
        self.assertEqual(ov_plan.gl_hold_read(out), {'ready': 'wgclient3', 'miss': 'wgclient1:probe,wgclient2:probe'}, out)
        self.assertGreater(ov_plan.gl_hold_budget(devs, tg), ov_exec.CMD_TIMEOUT)  # more than the generic deadline for 3 x 2 pings
        if LUA:
            self.assertEqual(run_lua({'op': 'hold_budget', 'devs': devs, 'targets': tg})['budget'], ov_plan.gl_hold_budget(devs, tg))

    def test_the_check_runs_with_its_own_deadline(self):
        """Nano n82mode X3: hold_check hands its budget to the executor (both twins: the Lua twin is checked by hold_budget above)."""
        seen = []
        app = ov_main.App(*self.dirs('py')[:2], out=lambda *_: None)
        app.root = self.dirs('py')[2]
        ov_exec.write_json(app.p(app.HOLD_FILE), {'devs': ['wgclient1', 'wgclient2']}, sync=False)
        app.set_mode('restoring')  # a12-98: a check runs only while the block is held (record + mode restoring)
        app.ctx.run = lambda argv, *a, **k: (seen.append(k.get('timeout')), (1, '', ''))[1]
        app.ctx.wall = lambda: 1000000.0
        app.hold_check('tick')
        self.assertEqual(seen, [ov_plan.gl_hold_budget(['wgclient1', 'wgclient2'], app.settings['probe_targets'])])


if __name__ == '__main__':
    unittest.main()
