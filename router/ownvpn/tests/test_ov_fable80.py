# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-80, the Fable review of 25.11 (FABLE-REVIEW-a1280):
- H1 the status never writes into events.log (its `product-settings` line at every poll pushed the events out of the page after ~13 min);
  the tail filters first, then takes the last 40, and reads the rotated file too; L4 a cut first line never becomes a wrong time.
- M4 the status fields servers / events / clock, the rank record the page reads, and F79-4 (a GL client whose kernel link exists is up).
Both twins answer alike."""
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
import ov_ctl  # noqa: E402
import ov_main  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

LUA = shutil.which('lua5.1')
TWINS = ('py',) + (('lua',) if LUA else ())
NOISE = 'product-settings ' + json.dumps({'block_steps': [600, 1800], 'server_order': 'fastest', 'return_primary': 'never', 'x': 'y' * 170})
NETWORK = "network.wgclient2=interface\nnetwork.wgclient2.proto='wgclient'\nnetwork.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\n"


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fable80.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1200:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf, self.ram, self.root = (os.path.join(self.d, x) for x in ('conf', 'ram', 'root'))
        for x in (self.conf, self.ram, self.root):
            os.makedirs(x)

    def log(self, lines, name='events.log', head=''):
        with open(os.path.join(self.ram, name), 'w', newline='\n') as f:
            f.write(head + ''.join(x + '\n' for x in lines))

    def app(self, out):
        app = ov_main.App(self.conf, self.ram, out=out)
        app.root = self.root
        app.ctx.clock = lambda: 5000.25

        def run(args, *a, **k):
            if args[:1] == ['uci'] and args[2] == 'get':
                return (0, 'hold_reserve\n', '') if args[3] == 'homensai_vpn.main.recovery_return_policy' else (1, '', '')
            if args[:1] == ['uci'] and args[2] == 'show':
                return 0, NETWORK, ''
            if args[0] == 'ubus':
                return 0, '{"up": false}', ''
            return 1, '', ''
        app.ctx.run = run
        return app

    def status(self, twin, n=1):
        if twin == 'lua':
            st = run_lua({'op': 'status', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'n': n})
            return dict(st, events=st['events'] or [])  # cjson: an empty list is {}
        out = []
        for _ in range(n):
            self.app(out.append).cmd_status()
        st = json.loads(out[-1])
        return {k: st[k] for k in ('servers', 'events', 'clock', 'product')}


def ev(t, i):
    return '%.3f VPN-OWN-034 channel=c1 n=%d' % (t, i)


class StatusFields(Base):
    def test_servers_events_and_clock(self):
        m = model_owner(3)
        m['servers'][1]['usable'] = False
        m['servers'][2]['enabled'] = False  # a13-144 E: the owner's switch travels with the row
        m['servers'].append({'id': 'z1', 'host': None, 'pub': 'Z'})  # no tunnel, no country
        with open(os.path.join(self.conf, 'model.json'), 'w') as f:
            json.dump(m, f)
        self.log(['10 VPN-OWN-015', '11. VPN-OWN-015 bad=stamp', 'x VPN-OWN-015', '12.5 VPN-OWN-175 channel=c1 to=v1', '13.000 VPN-SYS-001 a=b',
                  '14.000 VPN-OWN-012x', '15.000 VPN-OWN-034 ' + 'a' * 300])
        # a12-82: + the display name (label / GL name; None here) for the page's information module
        want = {'servers': [{'id': 's%d' % i, 'name': None, 'host': '10.9.0.%d' % i, 'country': 'de', 'usable': i != 2, 'enabled': i != 3, 'tunnel': 't1', 'tunnels': ['t1']} for i in (1, 2, 3)]
                + [{'id': 'z1', 'name': None, 'host': None, 'country': None, 'usable': True, 'enabled': True, 'tunnel': None, 'tunnels': []}],
                'events': [[10.0, 'VPN-OWN-015', ''], [12.5, 'VPN-OWN-175', 'channel=c1 to=v1'], [15.0, 'VPN-OWN-034', 'a' * 200]], 'clock': 5000.25}
        for twin in TWINS:
            st = self.status(twin)
            self.assertEqual(st['product']['applied'].get('return_primary'), 'never', twin)  # the settings were really read here
            del st['product']
            for r in st['servers']:
                r['tunnels'] = r['tunnels'] or []  # cjson: an empty list is {}
            self.assertEqual(st, want, twin)

    def test_the_rank_record_is_what_the_page_reads(self):
        # router/ui/restore_hook.js ovServerRows: [answers, failures, seconds]
        st = ov_ctl.after({}, {'do': 'server', 'tunnel': 't1', 'server': 's2', 'hs_s': 1.25, 'code': 'VPN-OWN-012'}, True, 100, {})
        self.assertEqual(st['rank'], {'s2': [1, 0, 1.25]})
        self.assertEqual(ov_ctl.after(st, {'do': 'server', 'tunnel': 't1', 'server': 's2', 'code': 'VPN-OWN-012'}, False, 200, {})['rank'],
                         {'s2': [1, 1, 15.63]})


class Events(Base):
    def test_a_hundred_status_runs_leave_the_events_alone(self):
        self.log([ev(100 + i, i) for i in range(60)])
        size = os.path.getsize(os.path.join(self.ram, 'events.log'))
        for twin in TWINS:
            st = self.status(twin, 100)
            self.assertEqual([e[2] for e in st['events']], ['channel=c1 n=%d' % i for i in range(20, 60)], twin)
            self.assertEqual(os.path.getsize(os.path.join(self.ram, 'events.log')), size, twin)

    def test_the_daemon_still_writes_its_settings(self):
        app = self.app(lambda line: None)
        app._daemon = True  # a12-108: only the daemon says product-settings
        app.product_apply(True)
        app.product_apply(True)
        with open(os.path.join(self.ram, 'events.log')) as f:
            self.assertEqual(len([x for x in f if 'product-settings' in x]), 1)

    def test_noise_goes_first_then_the_last_forty(self):
        # what a page open for an hour left in the file of an older build: 12 KB of noise = no event at all
        self.log([ev(100 + i, i) for i in range(50)] + ['%.3f %s' % (200 + i, NOISE) for i in range(150)])
        for twin in TWINS:
            self.assertEqual([e[2] for e in self.status(twin)['events']], ['channel=c1 n=%d' % i for i in range(10, 50)], twin)

    def test_the_rotated_file_fills_the_rest(self):
        self.log([ev(100 + i, i) for i in range(50)], 'events.log.1')
        self.log([ev(200 + i, 100 + i) for i in range(3)])
        want = ['channel=c1 n=%d' % i for i in list(range(13, 50)) + [100, 101, 102]]
        for twin in TWINS:
            self.assertEqual([e[2] for e in self.status(twin)['events']], want, twin)
        os.remove(os.path.join(self.ram, 'events.log'))  # between the rename and the next line
        for twin in TWINS:
            self.assertEqual(len(self.status(twin)['events']), 40, twin)

    def test_a_cut_first_line_is_no_event(self):
        for window in (12000, ov_main.EVENTS_MAX):
            line = '123405.250 VPN-OWN-034 cut=1'
            tail = ['%.3f %s' % (123500 + i, NOISE) for i in range((window - 200) // len('123500.000 ' + NOISE + '\n'))]
            body = len(line) + 1 - 3 + sum(len(x) + 1 for x in tail)  # the window starts at the 3rd byte of the line: «405.250 VPN-OWN-034»
            tail.append('123999.000 VPN-OWN-015 pad=' + 'p' * (window - body - len('123999.000 VPN-OWN-015 pad=') - 1))
            self.log(['1.000 first', line] + tail)
            for twin in TWINS:
                times = [e[0] for e in self.status(twin)['events']]
                self.assertNotIn(405.25, times, (twin, window))
                self.assertEqual(times, [123405.25, 123999.0] if window == 12000 else [123999.0], (twin, window))


class KernelLink(Base):
    def test_a_gl_client_with_a_kernel_link_is_up(self):
        # F79-4: netifd says down, the link is in the kernel (a rolled-back return to GL) - the healer must see it
        for links, want in (([], []), (['wgclient2'], ['wgclient2'])):
            for n in links:
                os.makedirs(os.path.join(self.root, 'sys/class/net', n))
                with open(os.path.join(self.root, 'sys/class/net', n, 'operstate'), 'w') as f:
                    f.write('unknown\n')
            self.assertEqual(self.app(lambda line: None).gl_facts(True, True)['up'], want)
            if LUA:
                got = run_lua({'op': 'facts', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'network': NETWORK})['up']
                self.assertEqual(got or [], want)


if __name__ == '__main__':
    unittest.main()
