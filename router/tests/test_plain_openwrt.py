"""Plain OpenWrt 21.02+ without GL.iNet firmware (ROADMAP "Still separate" item 7): lua/plain_openwrt.lua (primary) and
plain_openwrt.py (fallback) give the same answers on the shared cases plain_openwrt_cases.json (gen_plain_openwrt_cases.py):
platform detection, release, the WireGuard/OpenVPN channel reader (21.02 ifname, 22.03+ device, stock openvpn examples,
servers skipped, ambiguous devices refused), the up/down/bring-up plans and the request checks. No secret of the fixtures
(..._SENTINEL) reaches any output. The Python side also reads `uci show` text and runs a request with a fake executor and
lock. The Lua twin runs under lua5.1 when it is installed (Docker homensai-vpn-python39); otherwise that test is skipped.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / 'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import plain_openwrt  # noqa: E402

CASES = json.loads((HERE / 'plain_openwrt_cases.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')


def reader(files):
    return lambda path, limit=65536: files.get(path)


def norm(value):
    """Lua cjson encodes an empty table as {}: compare it as []."""
    if value == {}:
        return []
    if isinstance(value, list):
        return [norm(v) for v in value]
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items()}
    return value


class CasesFile(unittest.TestCase):
    def test_generator_matches_file(self):
        sys.path.insert(0, str(HERE))
        import gen_plain_openwrt_cases
        self.assertEqual(json.loads(json.dumps(gen_plain_openwrt_cases.DATA)), CASES)


class PythonTwin(unittest.TestCase):
    def test_platform(self):
        for c in CASES['platform']:
            self.assertEqual(plain_openwrt.platform(reader(c['files'])), c['expect'], c['name'])

    def test_release(self):
        for c in CASES['release']:
            self.assertEqual(plain_openwrt.release(c['text']), c['expect'], c['text'])

    def test_channels(self):
        for c in CASES['channels']:
            got = plain_openwrt.channels(c['network'], c['openvpn'], c['facts'])
            self.assertEqual(got, c['expect'], c['name'])
            self.assertNotIn('SENTINEL', json.dumps(got))

    def test_plan(self):
        for c in CASES['plan']:
            steps, code = plain_openwrt.plan(c['row'], c['action'])
            self.assertEqual((steps, code), (c.get('steps'), c.get('code')), c)

    def test_request(self):
        rows = CASES['request']['rows']
        for c in CASES['request']['cases']:
            checked, code = plain_openwrt.request(c['body'], c['platform'], rows)
            self.assertEqual(code, c.get('code'), c)
            self.assertEqual(checked and checked['steps'], c.get('steps'), c)
            self.assertEqual(checked and checked['row']['id'], c.get('id'), c)

    def test_openvpn_facts(self):
        for c in CASES['openvpn_facts']:
            got = plain_openwrt.openvpn_facts(c['sections'], reader(c['files']))
            self.assertEqual(got, c['expect'])
            self.assertNotIn('SENTINEL', json.dumps(got))

    def test_binding(self):
        for c in CASES['binding']:
            self.assertEqual(plain_openwrt.device_binding(c['device'], c['answers'], c['ifindex']), c['expect'], c['name'])


UCI_NETWORK = """network.loopback=interface
network.loopback.device='lo'
network.loopback.proto='static'
network.lan=interface
network.lan.device='br-lan'
network.wg0=interface
network.wg0.proto='wireguard'
network.wg0.private_key='PRIVATE_KEY_SENTINEL'
network.wg0.addresses='10.7.0.2/32' 'fd00::2/128'
network.@wireguard_wg0[0]=wireguard_wg0
network.@wireguard_wg0[0].description='Provider '\\''A'\\'''
network.@wireguard_wg0[0].public_key='PUBLIC_KEY_SENTINEL'
network.@wireguard_wg0[0].allowed_ips='0.0.0.0/0'
network.vpn_ovpn=interface
network.vpn_ovpn.proto='none'
network.vpn_ovpn.device='tun0'
"""
UCI_OPENVPN = """openvpn.custom_config=openvpn
openvpn.custom_config.enabled='0'
openvpn.custom_config.config='/etc/openvpn/my-vpn.conf'
openvpn.office=openvpn
openvpn.office.enabled='1'
openvpn.office.config='/etc/openvpn/office.ovpn'
"""


class UciShow(unittest.TestCase):
    def test_parse(self):
        sections = plain_openwrt.parse_uci_show(UCI_NETWORK)
        self.assertEqual([s['.name'] for s in sections], ['loopback', 'lan', 'wg0', '@wireguard_wg0[0]', 'vpn_ovpn'])
        self.assertEqual(sections[2]['addresses'], ['10.7.0.2/32', 'fd00::2/128'])
        self.assertEqual(sections[3]['description'], "Provider 'A'")
        self.assertEqual(sections[3]['.type'], 'wireguard_wg0')

    def test_current_rows_plain(self):
        files = {'/etc/openwrt_release': "DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='23.05.5'\n",
                 '/etc/openvpn/office.ovpn': 'client\ndev tun0\n'}
        shows = {'network': UCI_NETWORK, 'openvpn': UCI_OPENVPN}
        kind, rows = plain_openwrt.current_rows(reader(files), shows.get)
        self.assertEqual(kind, 'plain-openwrt')
        self.assertEqual([(r['id'], r['interface'], r['name']) for r in rows],
                         [('wireguard:wg0', 'wg0', "Provider 'A'"), ('openvpn:office', 'vpn_ovpn', 'office')])
        self.assertNotIn('SENTINEL', json.dumps(rows))

    def test_current_rows_gl_reads_nothing(self):
        files = {'/etc/glversion': '4.11.0', '/etc/openwrt_release': "DISTRIB_ID='OpenWrt'\n"}
        def show(config):
            raise AssertionError('GL firmware: the plain reader must not read ' + config)
        self.assertEqual(plain_openwrt.current_rows(reader(files), show), ('gl', []))


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.lock = os.path.join(self.tmp, 'run', 'plain-channel.lock')
        self.files = {'/etc/openwrt_release': "DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='21.02.7'\n",
                      '/etc/openvpn/office.ovpn': 'dev tun0\n'}
        self.shows = {'network': UCI_NETWORK, 'openvpn': UCI_OPENVPN}

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_body(self, body, execute):
        return plain_openwrt.run(body, reader(self.files), self.shows.get, execute, self.lock)

    def test_bring_up_runs_down_then_up(self):
        calls = []
        result = self.run_body({'profile': 'wireguard:wg0', 'action': 'bring-up'}, lambda argv: calls.append(argv) or 0)
        self.assertEqual(result, {'done': True, 'code': None, 'profile': 'wireguard:wg0', 'action': 'bring-up', 'steps': 2})
        self.assertEqual(calls, [['ubus', 'call', 'network.interface.wg0', 'down'], ['ubus', 'call', 'network.interface.wg0', 'up']])
        self.assertFalse(os.path.exists(self.lock))

    def test_failed_step_is_coded_and_stops(self):
        calls = []
        result = self.run_body({'profile': 'wireguard:wg0', 'action': 'bring-up'}, lambda argv: calls.append(argv) or 1)
        self.assertEqual(result['code'], 'PLAIN-CHANNEL-COMMAND-FAILED')
        self.assertEqual(len(calls), 1)
        self.assertFalse(os.path.exists(self.lock))

    def test_busy_lock(self):
        os.makedirs(self.lock)
        result = self.run_body({'profile': 'openvpn:office', 'action': 'up'}, lambda argv: 0)
        self.assertEqual(result, {'done': False, 'code': 'PLAIN-CHANNEL-BUSY'})

    def test_gl_refused_without_command(self):
        self.files['/etc/glversion'] = '4.11.0\n'
        result = self.run_body({'profile': 'wireguard:wg0', 'action': 'up'}, lambda argv: self.fail('no command on GL'))
        self.assertEqual(result, {'done': False, 'code': 'PLAIN-CHANNEL-GL-FIRMWARE'})


@unittest.skipUnless(LUA, 'lua5.1 not installed (run in Docker homensai-vpn-python39)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run([LUA, str(HERE / 'plain_openwrt_driver.lua'), str(LIB), str(HERE / 'plain_openwrt_cases.json')],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=True)
        cls.got = norm(json.loads(out.stdout))

    def test_platform(self):
        self.assertEqual(self.got['platform'], [c['expect'] for c in CASES['platform']])

    def test_release(self):
        self.assertEqual(self.got['release'], [c['expect'] for c in CASES['release']])

    def test_channels(self):
        for got, c in zip(self.got['channels'], CASES['channels']):
            self.assertEqual(got, c['expect'], c['name'])
        self.assertNotIn('SENTINEL', json.dumps(self.got))

    def test_plan(self):
        for got, c in zip(self.got['plan'], CASES['plan']):
            self.assertEqual((got['steps'], got['code']), (c.get('steps'), c.get('code')), c)

    def test_request(self):
        for got, c in zip(self.got['request'], CASES['request']['cases']):
            self.assertEqual((got['steps'], got['id'], got['code']), (c.get('steps'), c.get('id'), c.get('code')), c)

    def test_openvpn_facts(self):
        for got, c in zip(self.got['openvpn_facts'], CASES['openvpn_facts']):
            self.assertEqual(got, c['expect'])

    def test_binding(self):
        for got, c in zip(self.got['binding'], CASES['binding']):
            self.assertEqual(got, c['expect'], c['name'])


def harness(*args):
    out = subprocess.run([LUA, str(HERE / 'plain_openwrt_harness.lua'), str(LIB)] + list(args),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr.decode())
    return norm(json.loads(out.stdout))


@unittest.skipUnless(LUA, 'lua5.1 not installed (run in Docker homensai-vpn-python39)')
class LuaIntegration(unittest.TestCase):
    def test_inventory_plain_adds_netifd_channels(self):
        data = harness('inventory', 'plain')
        self.assertEqual(data['settings']['platform'], 'plain-openwrt')
        plain = [p for p in data['profiles'] if p.get('platform') == 'plain-openwrt']
        self.assertEqual([(p['id'], p['interface'], p['name']) for p in plain],
                         [('wireguard:wg0', 'wg0', 'Provider A'), ('openvpn:office', 'vpn_ovpn', 'office')])
        self.assertNotIn('SENTINEL', json.dumps(data))

    def test_inventory_gl_unchanged(self):
        data = harness('inventory', 'gl')
        self.assertEqual(data['settings']['platform'], 'gl')
        self.assertEqual([p['id'] for p in data['profiles']], ['wireguard:peer_56'])
        self.assertNotIn('SENTINEL', json.dumps(data))

    def test_probe_binding_plain_is_device_only(self):
        data = harness('binding', 'plain')
        self.assertEqual(data['binding'], {'device': 'wg0', 'mark': 0, 'table': '254', 'ifindex': 7})
        self.assertTrue(data['valid'])
        self.assertEqual(data['commands'][-3:], ['route_get_oif 1.1.1.1 wg0', 'route_get_oif 8.8.8.8 wg0',
                                                 'route_get_oif 9.9.9.9 wg0'])

    def test_probe_binding_gl_unchanged(self):
        data = harness('binding', 'gl')
        self.assertEqual(data['binding'], {'code': 'CHECK-001', 'device': 'wg0'})
        self.assertFalse(any(c.startswith('route_get_oif') for c in data['commands']))

    def test_channel_run(self):
        data = harness('channel', 'plain', '{"profile":"wireguard:wg0","action":"bring-up"}')
        self.assertEqual(data['answer'], {'done': True, 'profile': 'wireguard:wg0', 'action': 'bring-up', 'steps': 2})
        self.assertEqual(data['ran'], ['ubus call network.interface.wg0 down', 'ubus call network.interface.wg0 up'])
        self.assertEqual(data['locked'], 0)
        data = harness('channel', 'plain', '{"profile":"openvpn:office","action":"up"}')
        self.assertEqual(data['ran'], ['/etc/init.d/openvpn start office'])

    def test_channel_failure_busy_and_gl(self):
        data = harness('channel', 'plain', '{"profile":"wireguard:wg0","action":"bring-up"}', 'fail')
        self.assertEqual(data['answer']['code'], 'PLAIN-CHANNEL-COMMAND-FAILED')
        self.assertEqual(len(data['ran']), 1)
        self.assertEqual(data['locked'], 0)
        data = harness('channel', 'plain', '{"profile":"wireguard:wg0","action":"up"}', 'busy')
        self.assertEqual((data['answer'], data['ran']), ({'done': False, 'code': 'PLAIN-CHANNEL-BUSY'}, []))
        data = harness('channel', 'gl', '{"profile":"wireguard:wg0","action":"up"}')
        self.assertEqual((data['answer'], data['ran']), ({'done': False, 'code': 'PLAIN-CHANNEL-GL-FIRMWARE'}, []))


try:
    import agent  # noqa: E402  (needs a Linux Python: fcntl and friends)
    import icmp_ping  # noqa: E402
except ImportError:  # pragma: no cover - Windows
    agent = None


@unittest.skipUnless(agent, 'agent.py needs a Linux Python')
class PythonAgent(unittest.TestCase):
    def outputs(self, device):
        status = {'up': True, 'l3_device': device}
        routes = [{'dst': 'default', 'dev': 'eth1'}]
        gets = [[{'dst': t[0], 'dev': device}] for t in agent.TARGETS]
        return [json.dumps(v).encode() for v in [status, routes, []] + gets]

    def test_plain_binding_device_only(self):
        # 'lo' has a real /sys/class/net/lo/ifindex (1) in any Linux container
        with patch.object(agent, 'platform_kind', return_value='plain-openwrt'), \
                patch.object(agent, 'command', side_effect=self.outputs('lo')) as command:
            binding = agent.route_binding('wg0')
        self.assertEqual(binding, {'code': None, 'device': 'lo', 'mark': 0, 'table': '254', 'ifindex': 1})
        self.assertEqual(command.call_args_list[-1][0][0], ['ip', '-4', '-j', 'route', 'get', '9.9.9.9', 'oif', 'lo'])
        self.assertTrue(icmp_ping.binding_valid(binding))

    def test_gl_binding_unchanged(self):
        with patch.object(agent, 'platform_kind', return_value='gl'), \
                patch.object(agent, 'command', side_effect=self.outputs('lo')) as command:
            self.assertEqual(agent.route_binding('wg0'), {'code': 'CHECK-001', 'device': 'lo'})
        self.assertEqual(command.call_count, 3)

    def test_mark_zero_needs_main_table(self):
        self.assertFalse(icmp_ping.binding_valid({'code': None, 'device': 'wg0', 'mark': 0, 'table': '1001', 'ifindex': 3}))
        self.assertTrue(icmp_ping.binding_valid({'code': None, 'device': 'wg0', 'mark': 4096, 'table': '1001', 'ifindex': 3}))
        with self.assertRaises(ValueError):
            agent.bound_socket('wg0', -1)
        with patch.object(agent, 'platform_kind', return_value='gl'), self.assertRaises(ValueError):
            agent.bound_socket('wg0', 0)  # GL.iNet: an unmarked socket stays refused
        from unittest.mock import MagicMock
        fake = MagicMock()
        with patch.object(agent, 'platform_kind', return_value='plain-openwrt'),                 patch.object(agent.socket, 'socket', return_value=fake):
            agent.bound_socket('wg0', 0)
        self.assertEqual([c[0][1] for c in fake.setsockopt.call_args_list], [agent.SO_BINDTODEVICE])


ROUTER = HERE.parent
FAKE_UCI = "package.preload.uci=function() return {cursor=function() return {foreach=function() end} end} end"


@unittest.skipUnless(LUA, 'lua5.1 not installed (run in Docker homensai-vpn-python39)')
class LuaCli(unittest.TestCase):
    """plain_channel.lua as rpcd runs it: request on stdin, one JSON answer on stdout."""
    def cli(self, body, preload=FAKE_UCI):
        argv = [LUA] + (['-e', preload] if preload else []) + [str(LIB / 'plain_channel.lua')]
        out = subprocess.run(argv, input=body.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr.decode())
        return json.loads(out.stdout)

    def test_not_an_openwrt_test_host(self):
        # the test container has no /etc/openwrt_release: refused before any command
        self.assertEqual(self.cli('{"profile":"wireguard:wg0","action":"up"}'),
                         {'done': False, 'code': 'PLAIN-CHANNEL-PLATFORM-UNKNOWN'})

    def test_malformed_request(self):
        self.assertEqual(self.cli('not json'), {'done': False, 'code': 'PLAIN-CHANNEL-REQUEST'})

    def test_without_uci_module_falls_back_to_python(self):
        self.assertEqual(self.cli('{"profile":"wireguard:wg0","action":"up"}', preload=None), {'fallback': True})


class Plumbing(unittest.TestCase):
    def test_rpc_list_acl_and_dispatcher(self):
        rpc_list = json.loads((ROUTER / 'files/usr/share/homensai-vpn/rpc-list.json').read_text(encoding='utf-8'))
        self.assertEqual(rpc_list['plain_channel'], {'profile': '', 'action': ''})
        acl = json.loads((ROUTER / 'files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text(encoding='utf-8'))
        section = acl['luci-app-homensai-vpn']
        self.assertIn('plain_channel', section['write']['ubus']['homensai-vpn'])
        self.assertNotIn('plain_channel', section['read']['ubus']['homensai-vpn'])
        dispatcher = (ROUTER / 'files/usr/libexec/rpcd/homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('call:plain_channel:2)', dispatcher)
        self.assertIn('/usr/bin/lua /usr/lib/homensai-vpn/plain_channel.lua', dispatcher)

    @unittest.skipUnless(agent, 'agent.py needs a Linux Python')
    def test_agent_fallback_method(self):
        import contextlib
        import io
        import types
        out = io.StringIO()
        body = types.SimpleNamespace(buffer=io.BytesIO(b'{"profile":"wireguard:wg0","action":"up"}'))
        with patch.object(sys, 'stdin', body), patch.object(plain_openwrt, 'current_rows', return_value=('gl', [])), \
                contextlib.redirect_stdout(out):
            agent.rpc('plain_channel')
        self.assertEqual(json.loads(out.getvalue()), {'done': False, 'code': 'PLAIN-CHANNEL-GL-FIRMWARE'})


if __name__ == '__main__':
    unittest.main()
