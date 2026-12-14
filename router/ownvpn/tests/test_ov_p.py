# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, 23.11 owner decision «Как в продукте»: for the stage-V test the module behaves LIKE THE PRODUCT on the open items.
- the return after an emergency switch = the product policy (default «Держать рабочий канал» = never; the daemon reads the product's
  UCI recovery settings through product_map / product_apply, the module's own settings.json wins);
- lane return per character 15 / 5 / 2 min, another country ON (stable never);
- a failed server / OpenVPN host is excluded 30 min (the walk never returns to the server that just failed);
- the walk order follows the product setting server_order ('fastest' default | 'list');
- the failure walk has no count limits of its own: the only pacing left is the NordVPN one (a host once per 60 s, the session
  budget of the account) and the account-protection pauses;
- the second channel of a lane stays dormant (other_protocol OFF by default).
Python reference + Lua twin (explicit hand-written expectations: they FAIL on the code before the change)."""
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
LIBPY = ROOT / '../files/usr/lib/homensai-ov/py'
LIBLUA = (ROOT / '../files/usr/lib/homensai-ov/lua').resolve()
sys.path.insert(0, str(LIBPY))
sys.path.insert(0, str(HERE))
import gen_ov_cases_w as W  # noqa: E402
import ov_ctl  # noqa: E402
import ov_lanes  # noqa: E402
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_ovpn  # noqa: E402

LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_p.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def roundtrip(v):
    return json.loads(json.dumps(v))


def steps(name):
    s = next(x for x in W.SEQS if x['name'] == name)
    out = []
    for t, o in zip(s['ticks'], roundtrip(W.run(s))):
        a = o['lane'] if o['act']['do'] == 'none' and o['lane'] else o['act']
        out.append((t['now'], a['do'], a.get('tunnel'), a.get('server'), a['code'], a.get('fresh') is True, o['st'].get('blocked')))
    return out


MAPS = [
    {},                                                                                   # nothing read: nothing said
    {'recovery_return_policy': None},                                                     # unset = the product default hold_reserve
    {'recovery_return_policy': 'hold_reserve'},
    {'recovery_return_policy': 'healthy_primary'},                                        # default primary_stable 120
    {'recovery_return_policy': 'healthy_primary', 'recovery_primary_stable': '150'},
    {'recovery_return_policy': 'healthy_primary', 'recovery_primary_stable': '9999'},     # out of range = the default
    {'recovery_return_policy': 'healthy_primary', 'recovery_primary_stable': 'x'},
    {'recovery_return_policy': 'priority_channel'},                                        # primary, rescue_stable default 10
    {'recovery_return_policy': 'priority_channel', 'recovery_priority_member': 'primary', 'recovery_rescue_stable': '30'},
    {'recovery_return_policy': 'priority_channel', 'recovery_priority_member': 'primary', 'recovery_rescue_stable': '3'},
    {'recovery_return_policy': 'priority_channel', 'recovery_priority_member': 'reserve'},  # no equivalent: never
    {'recovery_return_policy': 'nonsense'},
    {'server_order': 'list'}, {'server_order': 'fastest'}, {'server_order': None}, {'server_order': 'x'},
    {'recovery_return_policy': 'healthy_primary', 'recovery_primary_stable': '60', 'server_order': 'list'},
    {'server_first': '0'}, {'server_first': None}, {'server_first_total': '30'}, {'server_first_total': '5'},      # 17..20
    {'server_warm': '0'}, {'server_warm': None}, {'server_warm_every': '120', 'server_first_fresh_s': '600'},       # 21..23
    {'server_warm_every': '5000', 'server_first_fresh_s': '10'},                                                    # 24
    {'lanes_character': '6010:stable 6020:fast 7749:bogus x:fast 8000:normal'}, {'lanes_character': None},        # 25, 26
    {'net_freeze_reboot': '1'}, {'net_freeze_reboot': None}, {'net_freeze_reboot': '0'},                          # 27..29
    {'account_sessions_limit': '8', 'account_sessions_other': '2'}, {'account_sessions_limit': None, 'account_sessions_other': None},
    {'account_sessions_limit': '99', 'account_sessions_other': 'x'},                                               # 30..32
    {'server_bridge': None}, {'server_bridge': '0'}, {'server_bridge': '1'},  # a12-98 AR-06: module-only key, the UCI value is ignored
    {'online_strict': '1'}, {'online_strict': ' 0 '}, {'online_strict': '2'}, {'online_strict': None},  # a13-137 stage 5 (owner 13.12)
]
MAP_EXPECT = [
    {}, {'return_primary': 'never'}, {'return_primary': 'never'},
    {'return_primary': 'always', 'return_after': 120}, {'return_primary': 'always', 'return_after': 150},
    {'return_primary': 'always', 'return_after': 120}, {'return_primary': 'always', 'return_after': 120},
    {'return_primary': 'always', 'return_after': 10}, {'return_primary': 'always', 'return_after': 30},
    {'return_primary': 'always', 'return_after': 10}, {'return_primary': 'never'}, {'return_primary': 'never'},
    {'server_order': 'list'}, {'server_order': 'fastest'}, {'server_order': 'fastest'}, {'server_order': 'fastest'},
    {'return_primary': 'always', 'return_after': 60, 'server_order': 'list'},
    {'server_first': 'off'}, {'server_first': 'on'}, {'first_total': 30}, {'first_total': 0},
    {'warm': 'off'}, {'warm': 'on'}, {'warm_every': 120, 'warm_fresh': 600},
    {'warm_every': 240, 'warm_fresh': 300},
    {'lane_chars': {'dst_net6010': 'stable', 'dst_net6020': 'fast', 'dst_net8000': 'normal'}}, {'lane_chars': {}},
    {'netwd_enabled': True}, {'netwd_enabled': False}, {'netwd_enabled': False},
    {'account_sessions': 8, 'sessions_others': 2}, {'account_sessions': 10, 'sessions_others': 2}, {'account_sessions': 10, 'sessions_others': 2},  # a12-98 AR-07: 2
    {}, {}, {},
    {'online_strict': 1}, {'online_strict': 0}, {'online_strict': 0}, {},
]

PRODUCT_KEYS = ['homensai_vpn.main.' + k for k in ('recovery_return_policy', 'recovery_primary_stable', 'recovery_rescue_stable',
                                                  'recovery_priority_member', 'server_order', 'server_first', 'server_first_total',
                                                  'server_warm', 'server_warm_every', 'server_first_fresh_s', 'lanes_character',
                                                  'net_freeze_reboot', 'account_sessions_limit', 'account_sessions_other')]
ANSWERS_HEALTHY = {'homensai_vpn.main.recovery_return_policy': [0, 'healthy_primary\n'],
                   'homensai_vpn.main.recovery_primary_stable': [0, '150\n'],
                   'homensai_vpn.main.server_order': [0, 'list\n']}
APPLY_STEPS = [{'t': 100, 'force': True}, {'t': 130}, {'t': 161}]


class ProductMap(unittest.TestCase):
    def test_python(self):
        self.assertEqual([ov_main.product_map(v) for v in MAPS], MAP_EXPECT)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(norm(lua({'op': 'map', 'values': MAPS})), norm(MAP_EXPECT))


def apply_py(conf_settings, answers, daemon=True):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        if conf_settings is not None:
            with open(os.path.join(conf, 'settings.json'), 'w') as f:
                json.dump(conf_settings, f)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app._daemon = daemon  # a12-108: the refresh steps are the daemon's; daemon=False = a one-shot RPC process
        now = [0]
        app.ctx.clock = lambda: now[0]
        calls = [0]

        def run(args, *a, **k):
            calls[0] += 1
            r = answers.get(args[3])
            return (1, '', '') if r is None else (r[0], r[1], '')
        app.ctx.run = run
        out = []
        for s in APPLY_STEPS:
            now[0] = s['t']
            app.product_apply(s.get('force') is True)
            out.append({'calls': calls[0], 'return_primary': app.settings['return_primary'],
                        'return_after': app.settings['return_after'], 'server_order': app.settings['server_order'],
                        'warm_every': app.settings['warm_every'], 'first_total': app.settings['first_total'],
                        'prod': app._prod})
        ev = ''
        try:
            with open(os.path.join(ram, 'events.log')) as f:
                ev = f.read()
        except OSError:
            pass
        return {'steps': out, 'events': ev}


def apply_lua(conf_settings, answers, daemon=True):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        if conf_settings is not None:
            with open(os.path.join(conf, 'settings.json'), 'w') as f:
                json.dump(conf_settings, f)
        return lua({'op': 'apply', 'conf': conf, 'ram': ram, 'answers': answers, 'steps': APPLY_STEPS, 'daemon': daemon})


def view(r):
    return [{k: (v if k != 'prod' else dict(v)) for k, v in s.items()} for s in r['steps']]


class ProductApply(unittest.TestCase):
    CASES = [
        # (name, module settings.json, UCI answers, expected after the three steps)
        ('product-defaults-no-uci-options', None, {},
         {'return_primary': 'never', 'return_after': 120, 'server_order': 'fastest'}),
        ('healthy-primary-and-list', None, ANSWERS_HEALTHY,
         {'return_primary': 'always', 'return_after': 150, 'server_order': 'list'}),
        ('uci-unreadable-changes-nothing', None,
         {k: [2, ''] for k in PRODUCT_KEYS},
         {'return_primary': 'never', 'return_after': 120, 'server_order': 'fastest'}),
        # one source of truth (owner 23.11): the product wins whenever it can be read; the module's own file is only the fallback
        ('product-wins-over-the-modules-own-file', {'return_primary': 'never', 'server_order': 'fastest', 'warm_every': 600, 'first_total': 99},
         dict(ANSWERS_HEALTHY, **{'homensai_vpn.main.server_warm_every': [0, '120\n'], 'homensai_vpn.main.server_first_total': [0, '30\n']}),
         {'return_primary': 'always', 'return_after': 150, 'server_order': 'list', 'warm_every': 120, 'first_total': 30}),
        ('own-file-is-the-fallback-when-uci-is-unreadable', {'return_primary': 'always', 'warm_every': 600},
         {k: [2, ''] for k in PRODUCT_KEYS},
         {'return_primary': 'always', 'return_after': 120, 'server_order': 'fastest', 'warm_every': 600}),
    ]

    def check(self, fn):
        for name, conf_settings, answers, want in self.CASES:
            r = fn(conf_settings, answers)
            got = view(r)
            for k, v in want.items():
                self.assertEqual(got[0][k], v, name + ' ' + k)
            # the 60 s refresh: 19 reads at the start (a12-98 AR-06: server_bridge is no longer read; a13-137 stage 5: + the 4 online_*_s
            # and online_strict), none at t=130 (30 s later), 19 again at t=161
            self.assertEqual([s['calls'] for s in got], [19, 19, 38], name)
            self.assertEqual(r['events'].count('product-settings'), 0 if name.startswith(('uci-unreadable', 'own-file-is-the-fallback')) else 1, name)

    def test_python(self):
        self.check(apply_py)

    def test_one_shot_processes_never_log_the_settings(self):
        """a12-108 (stand 29.11 19:17: events.log got a `product-settings` line every ~11 s): every one-shot RPC process (servers_get,
        edit, ...) starts with an empty _prod, so a comparison with it always «changed»; only the daemon may say it (on a real change)."""
        twins = [('py', apply_py)] + ([('lua', apply_lua)] if LUA else [])
        for twin, fn in twins:
            for name, conf_settings, answers, _ in self.CASES:
                r = fn(conf_settings, answers, daemon=False)
                self.assertEqual(r['events'].count('product-settings'), 0, (twin, name))
                self.assertTrue(view(r)[0]['prod'] or name.startswith(('uci-unreadable', 'own-file-is-the-fallback')), (twin, name))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.check(apply_lua)
        for name, conf_settings, answers, _ in self.CASES:
            self.assertEqual(norm(view(apply_lua(conf_settings, answers))), norm(view(apply_py(conf_settings, answers))), name)


H1 = 'a' * 64
H2 = 'b' * 64
GLW_STEPS = [
    {'t': 0, 'ps': 'PID USER COMMAND\n 1 root /sbin/procd\n', 'hash': H1, 'force': True},
    {'t': 30, 'ps': ' 7 root /bin/sh /usr/bin/vpn-failover-watcher.sh\n', 'hash': H1},                     # inside the 60 s: not read
    {'t': 100, 'ps': ' 7 root /bin/sh /usr/bin/vpn-failover-watcher.sh\n', 'hash': H1},                    # a watcher: reported
    {'t': 200, 'ps': ' 7 root /bin/sh /usr/bin/vpn-failover-watcher.sh\n', 'hash': H1},                    # the same: not again
    {'t': 300, 'ps': ' 7 root /bin/sh /usr/bin/vpn-failover-watcher.sh\n', 'hash': H2},                    # GL changed its profiles: reported
    {'t': 400, 'ps': ' 9 root /bin/sh /usr/bin/tunnel-switch.sh x\n', 'hash': H2},                          # a switch in progress
    {'t': 500, 'ps': ' 1 root /sbin/procd\n', 'hash': H2},                                                  # scripts gone, files still changed
]


def glw_py():
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        now, cur = [0], [None]
        app.ctx.clock = lambda: now[0]

        def run(args, *a, **k):
            if args[0] == 'ps':
                return 0, cur[0]['ps'], ''
            if args[0] == 'sh':
                return 0, cur[0]['hash'] + '  -\n', ''
            return 1, '', ''
        app.ctx.run = run
        out = []
        for s in GLW_STEPS:
            now[0], cur[0] = s['t'], s
            app.gl_watch(s.get('force') is True)
            g = app.gl_failover()
            out.append({'says': len(lines), 'running': g['running'], 'profiles': g['profiles'],
                        'switching': 'tunnel-switch.sh' in g['running']})
        return out, lines


LANES_ANSWERS = {'homensai_vpn.main.lanes_character': [0, '7749:stable'+ chr(10)]}


def lanes_py(answers, lanes_settings=None):
    import gen_ov_cases_x as X
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        if lanes_settings is not None:
            with open(os.path.join(conf, 'settings.json'), 'w') as f:
                json.dump({'lanes': lanes_settings}, f)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.ctx.clock = lambda: 0
        app.ctx.run = lambda args, *a, **k: ((answers[args[3]][0], answers[args[3]][1], '') if args[3] in answers else (1, '', ''))
        app.product_apply(True)
        return app.lanes_cfg(X.MODELS['lane'])


class LanesFollowTheProduct(unittest.TestCase):
    def shape(self, cfg):
        return {k: (v['character'], v['other_country'], v['return_after']) for k, v in cfg.items()}

    def check(self, fn):
        # the lane dst_net7749 is the product lane 7749: stable -> its own country only, home after 15 min
        self.assertEqual(self.shape(fn(LANES_ANSWERS)), {'dst_net7749': ('stable', False, 900)})
        # the option is read and does not list the lane: the product default normal (another country allowed, 5 min)
        self.assertEqual(self.shape(fn({'homensai_vpn.main.lanes_character': [0, '1:fast' + chr(10)]})), {'dst_net7749': ('normal', True, 300)})
        # the product wins over the module's own file; unreadable = the own file is the fallback
        own = {'dst_net7749': {'character': 'fast'}}
        self.assertEqual(self.shape(fn(LANES_ANSWERS, own)), {'dst_net7749': ('stable', False, 900)})
        self.assertEqual(self.shape(fn({'homensai_vpn.main.lanes_character': [2, '']}, own)), {'dst_net7749': ('fast', True, 120)})

    def test_python(self):
        self.check(lanes_py)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        import gen_ov_cases_x as X

        def fn(answers, lanes_settings=None):
            with tempfile.TemporaryDirectory() as d:
                conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
                os.makedirs(conf)
                os.makedirs(ram)
                if lanes_settings is not None:
                    with open(os.path.join(conf, 'settings.json'), 'w') as f:
                        json.dump({'lanes': lanes_settings}, f)
                return lua({'op': 'lanecfg', 'conf': conf, 'ram': ram, 'answers': answers, 'model': X.MODELS['lane']})
        self.check(fn)


class StatusShowsTheProduct(unittest.TestCase):
    ANSWERS = {'homensai_vpn.main.server_warm': [0, '0' + chr(10)], 'homensai_vpn.main.server_warm_every': [0, '120' + chr(10)],
               'homensai_vpn.main.recovery_return_policy': [0, 'healthy_primary' + chr(10)], 'homensai_vpn.main.server_order': [0, 'list' + chr(10)]}

    def check(self, st):
        # Nano a72-4 X1: the one-shot status process reads the product Settings itself: the page shows what the daemon uses
        self.assertEqual((st['settings']['warm'], st['settings']['warm_every']), ('off', 120))
        self.assertEqual((st['product']['return_primary'], st['product']['server_order']), ('always', 'list'))

    def test_python(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.ctx.clock = lambda: 0
            app.ctx.run = lambda args, *a, **k: ((self.ANSWERS[args[-1]][0], self.ANSWERS[args[-1]][1], '') if args[-1] in self.ANSWERS else (1, '', ''))
            app.cmd_status()
            self.check(json.loads(lines[-1]))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            self.check(lua({'op': 'status', 'conf': conf, 'ram': ram, 'answers': self.ANSWERS}))


class FollowSwitch(unittest.TestCase):
    def test_the_lab_switch_stops_following_the_product(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            with open(os.path.join(conf, 'settings.json'), 'w') as f:
                json.dump({'follow_product': False, 'server_first': 'off'}, f)
            app = ov_main.App(conf, ram, out=lambda line: None)
            calls = []
            app.ctx.run = lambda args, *a, **k: calls.append(args) or (0, 'on', '')
            app.product_apply(True)
            self.assertEqual((calls, app.settings['server_first']), ([], 'off'))      # nothing read, the own value stays
        self.assertIs(ov_main.SETTINGS['follow_product'], True)                      # the default is the product


class GlHotplug(unittest.TestCase):
    HP = '/etc/hotplug.d/iface/99-vpn-client-tunnel-switch'
    NEUTRAL = '/etc/homensai-ov/gl-neutral/99-vpn-client-tunnel-switch'

    def plan_py(self, hotplug):
        import ov_plan
        b = ov_plan.gl_backup([], [], [], hotplug)
        return {'backup_hotplug': b['hotplug'], 'off': [s.get('argv') for s in ov_plan.gl_off_steps(b)['steps']],
                'restore': [s.get('argv') for s in ov_plan.gl_restore_steps(b, {}, False)['steps']]}

    def check(self, fn):
        # GL failover (stage V part A): the hotplug that starts tunnel-switch.sh on an ifdown of GL's clients is moved out FIRST and put
        # back FIRST on the return; without the file on the router nothing is moved
        on, off = fn(True), fn(False)
        self.assertTrue(on['backup_hotplug'])
        self.assertEqual(on['off'][0][:2], ['sh', '-c'])
        # a12-107: GL's file (firmware lower layer) is never renamed: copied into the neutral folder, synced, then unlinked
        self.assertIn('cp -p ' + self.HP + ' ' + self.NEUTRAL + '.new && { sync -f ' + self.NEUTRAL + '.new 2>/dev/null || sync; } && mv -f ' +
                      self.NEUTRAL + '.new ' + self.NEUTRAL + ' && { sync -f ' + self.NEUTRAL + ' 2>/dev/null || sync; } && rm -f ' + self.HP +
                      ' && { sync -f /etc/hotplug.d/iface 2>/dev/null || sync; }', on['off'][0][2])
        self.assertNotIn('mv ' + self.HP, on['off'][0][2])
        self.assertEqual(on['off'][1], ['uci', 'batch'])                       # the hand-off itself comes after
        # a12-72e FIX (stage V 24.11 08:47, GL's tunnel-switch.sh walked during the return): on the return the hotplug comes back
        # right AFTER the GL route wait (GL's clients had their first chance; our tunnels still carry the LAN), before our teardown
        self.assertEqual(on['restore'][0], ['uci', 'batch'])
        w = on['restore'].index(None)  # the GL route wait (no argv)
        self.assertEqual(on['restore'][w + 1][:2], ['sh', '-c'])
        self.assertIn('mv ' + self.NEUTRAL + ' ' + self.HP, on['restore'][w + 1][2])
        self.assertFalse(any('mv ' + self.NEUTRAL in ' '.join(a) for a in on['restore'][:w] if a))
        self.assertFalse(off['backup_hotplug'])
        self.assertEqual(off['off'][0], ['uci', 'batch'])
        self.assertEqual(off['restore'][0], ['uci', 'batch'])
        self.assertFalse(any('mv ' + self.NEUTRAL in ' '.join(a) for a in off['restore'] if a))
        # Nano a72-5 X3: a copy from an earlier build has no `hotplug` key: the idempotent step is built anyway
        import ov_plan
        b = ov_plan.gl_backup([], [], [], True)
        del b['hotplug']
        self.assertEqual(ov_plan.gl_off_steps(b)['steps'][0]['argv'][:2], ['sh', '-c'])
        rs = ov_plan.gl_restore_steps(b, {}, False)['steps']
        w = next(i for i, s in enumerate(rs) if s.get('wait') == 'gl-route')
        self.assertEqual(rs[w + 1]['argv'][:2], ['sh', '-c'])

    def test_plan_python(self):
        self.check(self.plan_py)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_plan_lua_twin(self):
        self.check(lambda hp: lua({'op': 'plan', 'hotplug': hp}))
        self.assertEqual(norm(lua({'op': 'plan', 'hotplug': True})), norm(self.plan_py(True)))

    def test_the_watch_reports_a_returned_hotplug(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = os.path.join(d, 'c'), os.path.join(d, 'r'), os.path.join(d, 'root')
            for x in (conf, ram, os.path.dirname(root + self.HP)):
                os.makedirs(x)
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.root = root
            app.ctx.clock = lambda: 0
            app.ctx.run = lambda args, *a, **k: (1, '', '')
            app.gl_watch(True)
            self.assertEqual((app.gl_failover()['hotplug'], lines), (False, []))
            with open(root + self.HP, 'w') as f:
                f.write('x')
            app.ctx.clock = lambda: 100
            app.gl_watch()
            self.assertTrue(app.gl_failover()['hotplug'])
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith('VPN-OWN-152') and 'gl_hotplug=true' in lines[0])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_watch_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = os.path.join(d, 'c'), os.path.join(d, 'r'), os.path.join(d, 'root')
            for x in (conf, ram, os.path.dirname(root + self.HP)):
                os.makedirs(x)
            with open(root + self.HP, 'w') as f:
                f.write('x')
            got = lua({'op': 'glhp', 'conf': conf, 'ram': ram, 'root': root})
        self.assertEqual((got['hotplug'], got['says']), (True, 1))
        self.assertTrue(got['first'].startswith('VPN-OWN-152'))


class WatchdogIsNotCron(unittest.TestCase):
    SERVICE = ROOT / '../files/usr/lib/homensai-ov/service'

    def test_the_init_runs_the_watchdog_as_its_own_procd_instance(self):
        text = (self.SERVICE / 'homensai-ov.init').read_text(encoding='utf-8')
        self.assertIn('procd_open_instance watchdog', text)
        self.assertIn('homensai-ov-watchdog.sh} loop', text)
        self.assertNotIn('crontabs/root', text)

    def test_the_watchdog_has_a_loop_mode_and_no_cron(self):
        text = (self.SERVICE / 'homensai-ov-watchdog.sh').read_text(encoding='utf-8')
        self.assertTrue(text.index('"$1" = loop') < text.index('is_daemon()'))
        self.assertIn('sleep "${OV_EVERY:-60}"', text)

    def test_a_service_restart_never_counts_as_a_broken_daemon(self):
        # F79-3 (stand -79 25.11 15:04: two restarts 40 s apart = two strikes = an unwanted return to GL): the loop sleeps one period
        # BEFORE its first pass, and the service start clears the strike count
        text = (self.SERVICE / 'homensai-ov-watchdog.sh').read_text(encoding='utf-8')
        loop = text[text.index('"$1" = loop'):text.index('strike()')]
        self.assertLess(loop.index('sleep "${OV_EVERY:-60}"'), loop.index('/bin/sh "$0"'))
        init = (self.SERVICE / 'homensai-ov.init').read_text(encoding='utf-8')
        self.assertLess(init.index('rm -f "$OV_RAM/watchdog.strikes"'), init.index('procd_open_instance watchdog'))

    def test_the_product_never_rewrites_gl_profiles_while_the_module_owns_the_tunnels(self):
        # the product side (agent.py / monitor.lua): server_pick is not enabled while the module mode is on / enabling / restoring
        lib = ROOT / '../files/usr/lib/homensai-vpn'
        agent = (lib / 'agent.py').read_text(encoding='utf-8')
        self.assertIn("request={'enabled':settings.get('server_pick') is True and not own_vpn_owns_tunnels()", agent)
        self.assertIn("return own_vpn_state(OWN_MODE_FILE)!='off'", agent)  # A81-10: the one truth table (damaged = the module's side)
        mon = (lib / 'lua/monitor.lua').read_text(encoding='utf-8')
        self.assertIn('local enabled=settings.server_pick==true and not own_vpn_owns_tunnels()', mon)
        self.assertIn("require('control_request').own_vpn_state({read=rd,exists=ex},path or '/etc/homensai-ov/mode.json')~='off'", mon)


class ModelFile(unittest.TestCase):
    def test_a_model_without_its_lists_is_no_model(self):
        # Nano a72-1 X1: a hand-damaged model.json is refused at the door, never a KeyError in the controller (Lua twin: App:model)
        import gen_ov_cases_x as X
        for model, ok in ((X.MODELS['lane'], True), ({'tunnels': [], 'servers': []}, False), ({'tunnels': 1, 'servers': [], 'channels': []}, False),
                          ([], False)):
            with tempfile.TemporaryDirectory() as d:
                conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
                os.makedirs(conf)
                os.makedirs(ram)
                with open(os.path.join(conf, 'model.json'), 'w') as f:
                    json.dump(model, f)
                self.assertEqual(ov_main.App(conf, ram, out=lambda line: None).model() is not None, ok)


class GlFailover(unittest.TestCase):
    EXPECT_SAYS = [0, 0, 1, 1, 2, 3, 4]

    def check(self, got):
        self.assertEqual([x['says'] for x in got], self.EXPECT_SAYS)
        self.assertEqual([x['switching'] for x in got], [False, False, False, False, False, True, False])
        self.assertEqual(got[0]['profiles'], 'a' * 12)
        self.assertEqual(got[2]['running'], ['vpn-failover-watcher.sh'])

    def test_python(self):
        got, lines = glw_py()
        self.check(got)
        self.assertTrue(all(l.startswith('VPN-OWN-152') for l in lines))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            got = lua({'op': 'glw', 'conf': conf, 'ram': ram, 'steps': GLW_STEPS})['steps']
        for x in got:
            x['running'] = x['running'] if isinstance(x['running'], list) else []  # cjson: an empty array is {}
        self.check(got)

    def test_status_compares_with_the_baseline_the_daemon_wrote(self):
        # `ownvpn_status` is a separate process: the daemon writes the profile hash it saw at its start (<ram>/gl-profiles.json)
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            lines, cur = [], {'hash': 'a' * 64}

            def mk():
                a = ov_main.App(conf, ram, out=lines.append)
                a.ctx.clock = lambda: 1000.0

                def run(args, *x, **k):
                    if args[0] == 'ps':
                        return 0, 'PID COMMAND', ''
                    if args[0] == 'sh':
                        return 0, cur['hash'] + '  -' + '\\n', ''
                    return 1, '', ''
                a.ctx.run = run
                return a
            mk().gl_watch(True)
            mk().cmd_status()
            self.assertIs(json.loads(lines[-1])['gl_failover']['changed'], False)
            cur['hash'] = 'b' * 64
            mk().cmd_status()
            g = json.loads(lines[-1])['gl_failover']
            self.assertEqual((g['changed'], g['profiles'], g['running']), (True, 'b' * 12, []))

    def test_the_mode_gate_refuses_while_gl_switches(self):
        # tunnel-switch.sh running = a switch in progress: VPN-OWN-048 (temp, wait and repeat); the long-lived watcher alone is only reported
        import ov_gate
        f = dict(setting='on', mark=True, board='b', firmware='f', init_sha256='x', tools={'wg': True, 'nft': True, 'proto': True},
                 offload=False, auto_on=False, journal_open=False, gl_switching=True, mark_conflict=False)
        self.assertIn(ov_codes.code('OWN-GATE-BUSY'), ov_gate.check(f, {'boards': {}})['reasons'])


LANE_INPUTS = [
    [None, 'video', {}],                                                                  # defaults: normal, other country ON, 300 s
    [{'video': {'character': 'stable'}}, 'video', {}],                                    # stable: never another country, 900 s
    [{'video': {'character': 'fast'}}, 'video', {}],                                      # fast: 120 s
    [{'video': {'character': 'fast', 'other_country': False}}, 'video', {}],              # explicit off stays off
    [{'video': {'return_after': 77}}, 'video', {}],                                       # the own value of a lane wins
    [{'video': {'return_after': 0}}, 'video', {}],                                        # 0 = never return
    [{'video': {}}, 'video', {'return_after': 400}],                                      # the setting lane_return_after replaces the table
    [{'video': {'character': 'stable'}}, 'video', {'return_after': 0}],                   # 0 = per character
    [{'video': {'other_protocol': True}}, 'video', {}],                                   # the second channel is the choice of the user
]
LANE_EXPECT = [
    ('normal', True, False, 300), ('stable', False, False, 900), ('fast', True, False, 120), ('fast', False, False, 120),
    ('normal', True, False, 77), ('normal', True, False, 0), ('normal', True, False, 400), ('stable', False, False, 900),
    ('normal', True, True, 300),
]


class LaneDefaults(unittest.TestCase):
    def shape(self, cfgs):
        return [(c['character'], c['other_country'], c['other_protocol'], c['return_after']) for c in cfgs]

    def test_python(self):
        got = [ov_lanes.lane_cfg(a, b, c) for a, b, c in LANE_INPUTS]
        self.assertEqual(self.shape(got), LANE_EXPECT)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        got = lua({'op': 'lane', 'inputs': LANE_INPUTS})
        self.assertEqual(self.shape(got), LANE_EXPECT)

    def test_module_defaults(self):
        self.assertEqual(ov_main.SETTINGS['lane_return_after'], 0)
        self.assertEqual(ov_main.SETTINGS['return_primary'], 'never')
        self.assertEqual(ov_main.SETTINGS['block_steps'], [1800])
        self.assertEqual(ov_main.SETTINGS['server_order'], 'fastest')
        self.assertEqual(ov_ctl.CFG['block_steps'], [1800])
        self.assertEqual(ov_ctl.CFG['return_primary'], 'never')
        self.assertEqual(ov_ovpn.CFG['soft_backoff'], [180])  # a12-112 (owner 30.11 ~18:50): no 30-minute OpenVPN pause (was [1800])
        self.assertIn('server_order', ov_main.CTL_KEYS)
        self.assertEqual(ov_main.SETTINGS['server_first'], 'on')   # the golden rule stays
        self.assertEqual(ov_main.SETTINGS['first_total'], 0)       # no total limit of the failure walk


class WalkLikeProduct(unittest.TestCase):
    def test_list_order_does_not_move_a_fresh_live_server_to_the_front(self):
        fastest = [(s[2:5]) for s in steps('warm-fresh-live-first')[1:]]
        listed = [(s[2:5]) for s in steps('order-list-ignores-fresh')[1:]]
        self.assertEqual([x[1] for x in fastest], ['s6', 's2', 's3'])   # the product default: fresh live first
        self.assertEqual([x[1] for x in listed], ['s2', 's3', 's6'])    # GL's list order, wrapping
        self.assertFalse(any(s[5] for s in steps('order-list-ignores-fresh')))   # no «fresh, no probe» shortcut in list mode

    def test_list_order_in_a_lane(self):
        self.assertEqual([s[3] for s in steps('order-list-lane')[1:]], ['s3', 's6', 's5'])    # s2 dead (skipped), s6 not first
        self.assertEqual([s[3] for s in steps('warm-lane-fresh-first')[1:]], ['s6', 's3', 's5'])  # 'fastest': s6 first

    def test_unknown_order_is_fastest(self):
        self.assertEqual(steps('order-unknown-is-fastest')[1][3], 's6')

    def test_a_failed_server_is_excluded_30_min(self):
        rows = steps('defaults-like-product-block-30-min')
        # s2 failed at 2 -> blocked until ~1802; the walk goes on (s3, s6), never back to s2 before the block ends
        self.assertEqual([r[3] for r in rows[1:4]], ['s2', 's3', 's6'])
        self.assertEqual(round(rows[1][6]['s2'] - 2), 1800)
        # a12-72e merge: the ONE walk memory is failed_at (FIX, failed_memory 1800 s = the product's 30-minute exclusion of a failed
        # server); at 1900 s both the block and the memory of s2 have ended - s2 is an untried server again and comes first in the
        # list order (never before: rows 2-3 are s3, s6)
        # a12-73 (owner 24.11 21:20, the speed table): s2 is untried again but its failure keeps it at the bottom of «самые быстрые» -
        # a never measured server (s5) goes first
        self.assertEqual(rows[4][3], 's5')
        self.assertTrue(all(r[3] != 's2' for r in rows[2:4]))

    def test_no_walk_limit_of_the_module(self):
        # the whole list is walked, one attempt after another (15 s apart in the case): no count limit stops the golden-rule walk
        rows = steps('defaults-like-product-block-30-min')
        self.assertTrue(all(r[1] == 'server' for r in rows[1:]))
        self.assertEqual(ov_ctl.CFG['first_total'], 0)

    def test_no_return_to_the_primary_on_its_own(self):
        rows = steps('defaults-like-product-no-return')
        self.assertEqual(rows[1][1], 'switch')                       # the emergency switch to the other member
        self.assertTrue(all(r[1] == 'none' for r in rows[2:]))        # «Держать рабочий канал»: no return, however long it is healthy
        control = steps('return-always-control')
        self.assertEqual((control[-1][1], control[-1][4]), ('switch', 'VPN-OWN-063'))   # the old policy would return


class OvpnHostExcluded(unittest.TestCase):
    def test_a_silent_host_is_excluded_30_min_by_default(self):
        # a12-112 (owner 30.11 ~18:50 «убрать 30-минутную паузу OpenVPN ... каждые 3 минуты проверяем»): the hold is 180 s now (the setting
        # ovpn_fail_hold, 60..1800; the owner 23.11 «30 min like the product» is superseded) - the name of the test is kept for the history
        st, pol = ov_ovpn.soft_failed({}, '203.0.113.10', 1000, None, {'wan_up': True})
        self.assertEqual(pol['retry_at'] - 1000, 180)
        st, pol = ov_ovpn.soft_failed(st, '203.0.113.10', 1100, None, {'wan_up': True})
        self.assertEqual(pol['retry_at'] - 1100, 180)               # repeats do not shorten or lengthen it
        self.assertFalse(ov_ovpn.may_try(st, '203.0.113.10', 1279, None)[0])
        self.assertTrue(ov_ovpn.may_try(st, '203.0.113.10', 1280, None)[0])
        self.assertTrue(ov_ovpn.may_try(st, '203.0.113.11', 1101, None)[0])   # another host is free at once (60 s pacing aside)


if __name__ == '__main__':
    unittest.main()
