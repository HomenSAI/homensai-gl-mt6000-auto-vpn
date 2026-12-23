# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-97 S-01 (lab sec-leaks scenario sl-misconfig-wan, private/fix-a1270/SEC-LEAKS-96-LAB.ru.md). Behaviour on both
twins (Python is the reference; the pure calls are replayed on the Lua twin through test_ov_srv.Twin / ov_driver_srv, the App steps
through ov_driver_s01.lua):
  settings.json local_ifaces / direct_ifaces accepted any device name, the WAN device too (checked only by a regex). local_ifaces=[WAN]
  put `iifname "br-lan" oifname { WAN } accept comment "hv_ov_local"` before hv_ov_leak - the LAN reached the WAN subnet in clear (with
  DHCP-121 routes the whole LAN went direct); direct_ifaces=[WAN] put the WAN into the allowed exits of hv_ov_out and the IPv6
  exception - the guest network unprotected. Now: the WAN devices (ov_model.wan_devs: the default routes of main that are not ours +
  GL's WAN-side interfaces from the netifd dump, or from uci at S19) never reach 'local' / 'direct' of desired(); the skip is said once
  per change (VPN-OWN-357 OWN-LOCAL-IS-WAN). LAN / guest names are unaffected."""
import json
import os
from pathlib import Path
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
import ov_codes  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_a82 import model, verdict  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402

C = ov_codes.code
CODE = 'VPN-OWN-357'
WAN = 'wan0'
ROUTES = [{'dst': 'default', 'gateway': '192.0.2.1', 'dev': WAN, 'protocol': 'dhcp'}, {'dst': 'default', 'dev': 'ovw1'},
          {'dst': '192.0.2.0/24', 'dev': 'eth9'}]
DUMP = {'interface': [{'interface': 'lan', 'up': True, 'device': 'br-lan', 'l3_device': 'br-lan'},
                      {'interface': 'wan', 'up': True, 'device': WAN, 'l3_device': WAN},
                      {'interface': 'wan6', 'up': False, 'device': WAN},
                      {'interface': 'wwan', 'up': False},
                      {'interface': 'secondwan', 'up': True, 'device': 'eth3', 'l3_device': 'pppoe-secondwan'},
                      {'interface': 'guest', 'up': True, 'device': 'br-guest', 'l3_device': 'br-guest'},
                      {'interface': 'wgserver', 'up': True, 'l3_device': 'wgserver'},
                      {'interface': 'wgclient1', 'up': False, 'l3_device': 'ovw1'}]}
UCI = ("network.loopback=interface\nnetwork.loopback.device='lo'\nnetwork.lan=interface\nnetwork.lan.device='br-lan'\n"
       "network.wan=interface\nnetwork.wan.device='eth1'\nnetwork.wan.proto='dhcp'\nnetwork.wan6=interface\nnetwork.wan6.device='@wan'\n"
       "network.wwan=interface\nnetwork.wwan.ifname='apclix0 br-lan'\nnetwork.guest=interface\nnetwork.guest.device='br-guest'\n"
       "network.tethering=interface\nnetwork.tethering.ifname='usb0'\n")


def text_of(local, direct, wan):
    d = ov_model.desired(model(), None, {'dns': 5358, 'local': local, 'direct': direct, 'wan': wan})
    return ov_plan.after(d)['nft'], d


class Pure(Twin):
    """ov_model.wan_devs / wan_skipped / desired on both twins."""

    def test_wan_devs_routes_and_dump(self):
        self.assertEqual(self.call('ov_model.wan_devs', ROUTES, DUMP, None), ['eth3', 'pppoe-secondwan', WAN])

    def test_wan_devs_uci_at_s19(self):
        import ov_uci
        secs = ov_uci.parse_show(UCI)[0]
        # never br-lan / lo / an alias; ifname words split; tethering counts as WAN
        self.assertEqual(self.call('ov_model.wan_devs', None, None, secs), ['apclix0', 'eth1', 'usb0'])

    def test_wan_devs_unreadable(self):
        self.assertEqual(self.call('ov_model.wan_devs', None, None, None), [])
        self.assertEqual(self.call('ov_model.wan_devs', {'x': 1}, {'interface': 'x'}, 'x'), [])
        self.assertEqual(self.call('ov_model.wan_devs', [{'dst': 'default', 'dev': 'ovo3'}, {'dst': 'default', 'dev': 'br-lan'}],
                                   {'interface': [{'interface': 'wan', 'l3_device': 'ovw2'}]}, []), [])

    def test_desired_drops_wan(self):
        d = self.call('ov_model.desired', model(), None, {'dns': 5358, 'local': [WAN, 'br-guest'], 'direct': [WAN, 'wgserver'],
                                                          'wan': [WAN, 'eth3']})
        self.assertEqual(d['local'], ['br-guest'])
        self.assertEqual(d['direct'], ['wgserver'])
        d = self.call('ov_model.desired', model(), None, {'dns': 5358, 'local': [WAN], 'direct': [WAN], 'wan': [WAN]})
        self.assertEqual(d['local'], [])
        self.assertNotIn('direct', d)

    def test_normal_names_unaffected(self):
        for wan in (None, [], ['eth1']):
            d = self.call('ov_model.desired', model(), None, {'dns': 5358, 'local': ['br-guest', 'lan9'], 'direct': ['wgserver'], 'wan': wan})
            self.assertEqual(d['local'], ['br-guest', 'lan9'])
            self.assertEqual(d['direct'], ['wgserver'])

    def test_skipped(self):
        self.assertEqual(self.call('ov_model.wan_skipped', [WAN, 'br-guest', WAN], [WAN, 'eth3', 'wgserver'], [WAN, 'eth3']),
                         [['direct', 'eth3'], ['direct', WAN], ['local', WAN]])
        self.assertEqual(self.call('ov_model.wan_skipped', ['br-guest'], [], [WAN]), [])
        self.assertEqual(self.call('ov_model.wan_skipped', [WAN], None, None), [])


class PlanText(unittest.TestCase):
    """The kill switch text: no WAN in hv_ov_local, in the allowed exits of hv_ov_out or in the IPv6 exception; the LAN never reaches the
    WAN outside the tunnels, the guest network stays closed. (The text builder is shared by both twins: test_ov_core / c72 cases.)"""

    def rules(self, t, comment):
        return [x for x in t.split('\n') if x.endswith('comment "%s"' % comment)]

    def test_local_wan(self):
        bad, _ = text_of([WAN], [], [])  # the old behaviour (no WAN list): the leak the lab measured
        self.assertEqual(verdict(bad, 'br-lan', WAN), 'accept')
        t, d = text_of([WAN, 'br-guest'], [], [WAN])
        self.assertEqual(d['local'], ['br-guest'])
        for line in self.rules(t, 'hv_ov_local') + self.rules(t, 'hv_ov_out'):
            self.assertNotIn('"%s"' % WAN, line)
        self.assertEqual(verdict(t, 'br-lan', WAN), 'drop')
        self.assertEqual(verdict(t, 'br-lan', 'br-guest'), 'accept')
        self.assertEqual(verdict(t, 'br-lan', 'ovw1'), 'accept')

    def test_direct_wan(self):
        bad, _ = text_of([], [WAN], [])
        self.assertEqual(verdict(bad, 'br-guest', WAN), 'pass')  # the old behaviour: the guest network reached the WAN
        t, d = text_of([], [WAN, 'wgserver'], [WAN])
        self.assertEqual(d['direct'], ['wgserver'])
        for line in self.rules(t, 'hv_ov_out') + self.rules(t, 'hv_ov_leak6'):
            self.assertNotIn('"%s"' % WAN, line)
        self.assertEqual(verdict(t, 'br-guest', WAN), 'drop')
        self.assertEqual(verdict(t, 'br-guest', WAN, True), 'drop')
        self.assertEqual(verdict(t, WAN, 'br-guest', True), 'drop')
        self.assertEqual(verdict(t, 'br-lan', WAN), 'drop')
        self.assertEqual(verdict(t, 'wgserver', WAN), 'pass')  # a real «direct» network keeps GL's firewall

    def test_only_wan_given(self):
        t, d = text_of([WAN], [WAN], [WAN])
        self.assertEqual(d['local'], [])
        self.assertNotIn('direct', d)
        self.assertEqual(self.rules(t, 'hv_ov_local'), [])
        self.assertEqual(t, text_of([], [], [])[0])


STEPS = [
    # 1) the WAN read with the MTU (netifd answers): local=[WAN] + direct=[WAN, wgserver] -> dropped, said once
    {'op': 'mtu', 'run': {'route': ROUTES, 'dump': DUMP}, 'local': [WAN, 'br-guest'], 'direct': [WAN, 'wgserver']},
    {'op': 'note', 'local': [WAN, 'br-guest'], 'direct': [WAN, 'wgserver']},  # the same: not said again
    {'op': 'mtu', 'run': {'route': ROUTES, 'dump': DUMP}, 'local': [WAN, 'br-guest'], 'direct': [WAN, 'wgserver']},
    # 2) the owner corrects the setting: nothing to say
    {'op': 'note', 'local': ['br-guest'], 'direct': ['wgserver']},
    # 3) the WAN went down (no default route, dump unreadable, uci read): the WAN device is remembered; the uci WAN device eth1 joins
    {'op': 'devs', 'run': {'route': [], 'dump': None, 'uci': UCI}, 'local': ['eth1'], 'direct': [WAN]},
    {'op': 'note', 'local': ['eth1'], 'direct': [WAN]},
    # 4) a changed skip is said again
    {'op': 'note', 'local': ['eth1', 'usb0'], 'direct': [WAN]},
]


def app_py(conf, ram, steps):
    import ov_main
    lines = []
    app = ov_main.App(conf, ram, out=lambda line: lines.append(line))
    app.lanes_read = lambda m: {}
    app.ovpn_addr = lambda m: {}
    app.fw_backend = lambda: 'nft'
    app.fw_noct = lambda: False
    out = []
    for st in steps:
        r = st.get('run') or {}
        seen = []

        def run(argv, *_a, r=r, seen=seen, **_k):
            seen.append(' '.join(argv))
            if argv[:2] == ['ip', '-j'] and 'route' in argv:
                return 0, json.dumps(r.get('route', [])), ''
            if argv[:2] == ['ip', '-j'] and 'link' in argv:
                return 0, json.dumps([{'ifname': argv[-1], 'mtu': 1500}]), ''
            if argv[0] == 'ubus':
                return (0, json.dumps(r['dump']), '') if r.get('dump') is not None else (4, '', 'Not found')
            if argv[0] == 'uci':
                return (0, r['uci'], '') if r.get('uci') is not None else (1, '', '')
            return 1, '', ''
        app.ctx.run = run
        app.settings['local_ifaces'] = st['local']
        app.settings['direct_ifaces'] = st['direct']
        del lines[:]
        if st['op'] == 'mtu':
            app.wan_mtu_read()
        elif st['op'] == 'devs':
            app.wan_devs_read()
        app.wan_note()
        w = app.want(model())
        out.append({'wan': list(app._wan_devs), 'local': w['local'], 'direct': w.get('direct') or [], 'cmds': seen,
                    'said': [x for x in lines if CODE in x]})
    return out


def app_lua(conf, ram, steps):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_s01.lua'), str(LIBLUA)], input=json.dumps({'op': 'app', 'conf': conf, 'ram': ram,
                       'model': model(), 'steps': steps}), capture_output=True, text=True, encoding='utf-8', timeout=60,
                       env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError(r.stderr[-1500:])
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for o in out:
        for k in ('wan', 'local', 'direct', 'cmds', 'said'):
            if o.get(k) == {}:
                o[k] = []
    return out


class AppSteps(unittest.TestCase):
    """App.wan_mtu_read / wan_devs_read / wan_note / want on both twins: the WAN list, the effective local / direct and VPN-OWN-357 once
    per change."""

    def dirs(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        return conf, ram

    def check(self, out):
        self.assertEqual(out[0]['wan'], ['eth3', 'pppoe-secondwan', WAN])
        self.assertEqual(out[0]['local'], ['br-guest'])
        self.assertEqual(out[0]['direct'], ['wgserver'])
        self.assertEqual(len(out[0]['said']), 1)
        self.assertIn('local=%s' % WAN, out[0]['said'][0])
        self.assertIn('direct=%s' % WAN, out[0]['said'][0])
        self.assertEqual(out[0]['cmds'], ['ip -j -4 route show default', 'ubus -t 4 call network.interface dump',
                                          'ip -j link show dev %s' % WAN])
        self.assertEqual([len(o['said']) for o in out], [1, 0, 0, 0, 1, 0, 1])
        self.assertEqual(out[3]['local'], ['br-guest'])
        self.assertEqual(out[4]['wan'], ['apclix0', 'eth1', 'eth3', 'pppoe-secondwan', 'usb0', WAN])  # remembered + uci
        self.assertEqual(out[4]['cmds'], ['ip -j -4 route show default', 'ubus -t 4 call network.interface dump', 'uci -q show network'])
        self.assertEqual((out[4]['local'], out[4]['direct']), ([], []))
        self.assertIn('local=eth1', out[4]['said'][0])
        self.assertIn('local=eth1,usb0', out[6]['said'][0])

    def test_python(self):
        self.check(app_py(*self.dirs(), STEPS))

    @unittest.skipUnless(LUA, 'no lua')
    def test_lua_same(self):
        conf, ram = self.dirs()
        py = app_py(conf, ram, STEPS)
        lua = app_lua(conf, ram, STEPS)
        self.assertEqual([{k: v for k, v in o.items() if k != 'said'} for o in lua],
                         [{k: v for k, v in o.items() if k != 'said'} for o in py])
        self.assertEqual([[CODE in x for x in o['said']] for o in lua], [[CODE in x for x in o['said']] for o in py])
        self.check(lua)


class FirstWantReads(unittest.TestCase):
    """The first want() of a process reads the WAN devices itself (cmd_early at S19 - netifd not up: uci; a one-shot owner command), later
    ones do not (the WAN MTU read refreshes them every 30 s). Both twins."""

    STEPS = [{'op': 'want', 'run': {'route': None, 'dump': None, 'uci': UCI}, 'local': ['eth1', 'br-guest'], 'direct': ['usb0']},
             {'op': 'want', 'run': {'route': None, 'dump': None, 'uci': UCI}, 'local': ['eth1', 'br-guest'], 'direct': ['usb0']}]

    def test_both(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
        os.makedirs(conf)
        os.makedirs(ram)
        outs = [app_py(conf, ram, self.STEPS)] + ([app_lua(conf, ram, self.STEPS)] if LUA else [])
        for out in outs:
            self.assertEqual(out[0]['cmds'], ['ip -j -4 route show default', 'ubus -t 4 call network.interface dump', 'uci -q show network'])
            self.assertEqual(out[0]['wan'], ['apclix0', 'eth1', 'usb0'])
            self.assertEqual((out[0]['local'], out[0]['direct']), (['br-guest'], []))
            self.assertEqual(out[1]['cmds'], [])
            self.assertEqual([len(o['said']) for o in out], [0, 1])  # the note of step 1 ran before the read; step 2 says it once


class CodeRow(unittest.TestCase):
    def test_code(self):
        self.assertEqual(C('OWN-LOCAL-IS-WAN'), CODE)
        row = ov_codes.CODES[CODE]
        self.assertEqual(row['class'], 'perm')
        self.assertTrue(row['ru'].startswith('В настройках модуля интернет-порт роутера указан как местная сеть. Это открыло бы интернет мимо VPN, поэтому модуль его пропускает.'))
        self.assertTrue(row['en'].startswith('The module settings name the internet port of the router as a local network. This would open the internet outside the VPN, so the module skips it.'))


if __name__ == '__main__':
    unittest.main()
