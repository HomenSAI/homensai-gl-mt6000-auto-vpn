# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, 23.11 (2): the page «Full VPN control» shows and SAVES the settings of the golden rule (warm, warm_every,
warm_fresh, warm_best, server_first, first_total, the lane's other_protocol) - nothing else, the defaults stay - and the status
shows the freshness of the background check of the spare servers (alive / dead, how long ago). RPC `ownvpn` actions `set:<key>` and
`lane:<set>` carry the value in `version` (the RPC contract and its list hash stay unchanged). Python reference + Lua twin."""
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
import gen_ov_cases_x as X  # noqa: E402

LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm

FILES = {'conf': {'model.json': 'lane'},
         'ram': {'ctl.json': {'warm': {'ok': {'s2': 900, 's3': 500}, 'fail': {'s3': 940, 's6': 100}}}}}
STEPS = [
    {'op': 'rpc', 'action': '', 'version': 0},                         # 0 status: the defaults are untouched
    {'op': 'rpc', 'action': 'set:warm', 'version': 0},                 # 1
    {'op': 'rpc', 'action': 'set:server_first', 'version': 0},         # 2
    {'op': 'rpc', 'action': 'set:warm_every', 'version': 120},         # 3
    {'op': 'rpc', 'action': 'set:warm_fresh', 'version': 600},         # 4
    {'op': 'rpc', 'action': 'set:warm_fresh', 'version': 5000},        # 5 above the maximum: refused
    {'op': 'rpc', 'action': 'set:warm_best', 'version': 0},            # 6 below the minimum: refused
    {'op': 'rpc', 'action': 'set:first_total', 'version': 30},         # 7
    {'op': 'rpc', 'action': 'set:warm', 'version': 7},                 # 8 not on/off: refused
    {'op': 'rpc', 'action': 'set:restart_every', 'version': 5},        # 9 not a page setting: refused
    {'op': 'rpc', 'action': 'lane:dst_net7749', 'version': 1},         # 10
    {'op': 'rpc', 'action': 'lane:nosuch', 'version': 1},              # 11 an unknown lane: refused
    {'op': 'rpc', 'action': 'lane:dst_net7749', 'version': 0},         # 12
    {'op': 'rpc', 'action': 'set:warm_best', 'version': 1},            # 13 the one setting with no product analog
    {'op': 'rpc', 'action': 'set:bridge_confirm', 'version': 30},      # 14 a12-82: the bridge's values are module settings too
    {'op': 'rpc', 'action': 'set:bridge_confirm', 'version': 0},       # 15 below the minimum (1 s): refused
]


def read(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def prepare(d):
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    for base, files in ((conf, FILES['conf']), (ram, FILES['ram'])):
        for name, v in files.items():
            with open(os.path.join(base, name), 'w', encoding='utf-8') as f:
                json.dump(X.MODELS[v] if isinstance(v, str) else v, f)
    return conf, ram


def run_py():
    import ov_main
    with tempfile.TemporaryDirectory() as d:
        conf, ram = prepare(d)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.root = ''
        app.ctx.clock = lambda: 1000.0
        out = []
        for s in STEPS:
            res = app.rpc('ownvpn', json.dumps({'action': s['action'], 'version': s['version']}))
            st = res.get('status') or res  # '' = the status object itself
            out.append({'code': res['code'], 'done': res.get('done'), 'settings': st['settings'], 'warm': st['warm'],
                        'lanes': {x['set']: x['other_protocol'] for x in st['lanes']},
                        'saved': read(os.path.join(conf, 'settings.json'))})
        return out


class PageSettings(unittest.TestCase):
    def test_saved_only_and_defaults_stay(self):
        got = run_py()
        import ov_main
        self.assertIn('stops_now', got[0]['settings'])  # a94 B5: what each rule acts with now (its own test: test_ov_ui94)
        self.assertEqual({k: v for k, v in got[0]['settings'].items() if k != 'stops_now'}, dict({'warm': 'on', 'server_first': 'on', 'warm_every': 240, 'warm_fresh': 300,
                                                   'warm_best': 2, 'first_total': 0, 'bridge': 'on',  # owner 25.11: + the bridge (shown)
                                                   'hold_gl': True,  # owner 26.11 (14): hold the block until GL's VPN (default on)
                                                   'direct_ifaces': [],  # a12-82: the networks left «direct» (read only, the page)
                                                   'net_mode': {},  # a12-107: the owner's path per LAN-side network (the page)
                                                   'fails_needed': ov_main.SETTINGS['fails_needed'],  # a12-82: the page saves it
                                                   'stops': {'master': 'on', 'rules': {}},  # a12-83: the page «Остановки»
                                                   'usb_logs': 0,  # a12-107 usb: the logs on a USB stick (off by default, owner 29.11 13:58)
                                                   'usb_state': 1,  # a12-108 (e): the 1-second recording (on by default while the stick is chosen)
                                                   'ovpn_probe': 1, 'ovpn_probe_fresh': 600, 'ovpn_probe_every': 60,  # a12-111 ovprobe: the probe without a login (page)
                                                   'usb_warn_new': 1,  # 30.11 a12-110: warn about a new stick (on by default)
                                                   'shadow': 1, 'shadow_days': 7,  # a12-111 shadow: the detector science shadow (on by default)
                                                   'news': 1, 'news_channel': 0,  # a12-110 news: on by default, stable only
                                                   'gl_ui': 1,  # a12-111 glui: the GL admin page note (on by default)
                                                   'nord_keys': 1,  # a12-111 nordkeys (F3): the keyless NordVPN peers completed (on by default)
                                                   'autopool': 1, 'autopool_max': 10, 'autopool_every': 86400,  # a12-111 nordpool: the provider auto-pool
                                                   'dns_watch': 1,  # a12-111 rc4: the DNS watchdog (on by default)
                                                   'council': 1,  # a13-161: the council of methods orders equal servers (on by default)
                                                   'test': 'on', 'test_window': ov_main.SETTINGS['test_window'],  # a12-110 integ: the
                                                   'test_batch': ov_main.SETTINGS['test_batch'],  # continuous test (page rows)
                                                   # a12-111 glog: the state journal (on), its flash copy (at once), the size caps
                                                   'glog': 1, 'glog_flash': 1, 'glog_flash_mb': 16, 'glog_usb_mb': 1024,
                                                   # owner 30.11 ~18:00: the retention by age
                                                   'glog_flash_hours': 2, 'glog_flash_hours_nostick': 24, 'glog_usb_days': 10,  # a12-111 stick week: 10 days
                                                   'flash_rated_cycles': 30000},  # a12-111 wear
                                                  **{k: ov_main.SETTINGS[k] for k in ov_main.BRIDGE_KEYS},  # a12-82: its values
                                                  **{k: ov_main.SETTINGS[k] for k in ov_main.ANALOG_KEYS},  # a12-110: the analogs settings
                                                  **{k: ov_main.SETTINGS[k] for k in ov_main.PROV_KEYS},  # a12-111 item 31: the reserve provider
                                                  **{k: ov_main.SETTINGS[k] for k in ov_main.LOSS_KEYS},  # a12-112 loss: the background loss probe
                                                  **{k: ov_main.SETTINGS[k] for k in ov_main.ONLINE_KEYS},  # a13-137 stage 5: the readiness map's cadence
                                                  # a12-82: the account's OpenVPN login values (the page's OpenVPN rows)
                                                  ovpn_login_gap=120, ovpn_login_pace=6, ovpn_auth_pause=300, ovpn_unclean_pause=60,
                                                  ovpn_fail_hold=180, ovpn_later_round=0,  # a12-111 lateround  # a12-112 outage: the hold of a failed OpenVPN host (ovpn_probe: above)
                                                  ovpn_session_gap=0,  # a12-111 sessgap (owner 01.12): the pause after a session close, 0 by default
                                                  ovpn_sessions_default=2))  # a12-111 onesession: the sessions of an unknown account (rc4 owner 02.12: 2)
        self.assertEqual(got[0]['settings']['bridge_confirm'], 60)   # owner 26.11 «спокойный набор»
        self.assertIsNone(got[0]['saved'])                       # a status read writes nothing
        self.assertEqual([x['code'] for x in got[1:]],
                         # owner 23.11: the golden-rule values are the product's own Settings (one source of truth): the page SHOWS
                         # them and refuses to save a copy (151); only warm_best (no product analog) and the lane other protocol are saved
                         ['VPN-OWN-151'] * 9 + ['VPN-OWN-150', 'VPN-OWN-151', 'VPN-OWN-150', 'VPN-OWN-150', 'VPN-OWN-150', 'VPN-OWN-151'])
        self.assertEqual([x['done'] for x in got[1:]], [x['code'] == 'VPN-OWN-150' for x in got[1:]])
        self.assertIsNone(got[9]['saved'])                       # nine refusals wrote nothing
        self.assertEqual({k: v for k, v in got[13]['saved'].items() if k != 'lanes'}, {'warm_best': 1})
        self.assertFalse(got[0]['lanes']['dst_net7749'])         # the lane's other_protocol default stays OFF
        self.assertTrue(got[10]['saved']['lanes']['dst_net7749']['other_protocol'])
        self.assertEqual(got[12]['saved']['lanes'], {'dst_net7749': {'other_protocol': False}})
        self.assertEqual((got[14]['saved']['bridge_confirm'], got[15]['saved']), (30, got[14]['saved']))

    def test_a_refused_value_changes_nothing(self):
        got = run_py()
        self.assertEqual(got[5]['saved'], got[4]['saved'])
        self.assertEqual(got[9]['saved'], got[8]['saved'])
        self.assertEqual(got[11]['saved'], got[10]['saved'])

    def test_status_shows_the_freshness_of_the_candidates(self):
        w = run_py()[0]['warm']
        self.assertEqual((w['s2']['state'], w['s2']['ago'], w['s2']['fresh']), ('alive', 100, True))
        self.assertEqual((w['s3']['state'], w['s3']['ago']), ('dead', 60))        # the later answer counts
        self.assertNotIn('s6', w)                                                 # a very old answer is pruned: not shown
        self.assertEqual(sorted(w['s2']), ['ago', 'country', 'fresh', 'host', 'state', 'tunnel'])

    def test_an_unreadable_settings_file_is_never_overwritten(self):
        import ov_main
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            with open(os.path.join(conf, 'settings.json'), 'w') as f:
                f.write('[1, 2')
            app = ov_main.App(conf, ram, out=lambda line: None)
            res = app.rpc('ownvpn', json.dumps({'action': 'set:warm_best', 'version': 1}))
            self.assertEqual(res['code'], 'VPN-OWN-103')
            with open(os.path.join(conf, 'settings.json')) as f:
                self.assertEqual(f.read(), '[1, 2')

    @unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = prepare(d)
            res = subprocess.run([LUA, str(HERE / 'ov_driver_x2.lua'), str(ROOT / '../files/usr/lib/homensai-ov/lua')],
                                 input=json.dumps({'models': X.MODELS, 'steps': STEPS, 'conf': conf, 'ram': ram,
                                                   'clock': 1000.0}),
                                 capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
        if res.returncode != 0:
            raise AssertionError('ov_driver_x2.lua failed: ' + res.stderr[-2000:])
        self.assertEqual(norm(json.loads(res.stdout)), norm(run_py()))


if __name__ == '__main__':
    unittest.main()
