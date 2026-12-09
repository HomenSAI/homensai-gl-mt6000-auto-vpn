"""Item 159 F-10 (VM OpenWrt 24.10.8): pressing Down while a check of that channel ran recorded SYSTEM-001 "unsupported firmware
or missing tool" in the history, 15 s before VPN-001. The device vanished under the sockets: the probe's error path now
looks at the route binding again and reports VENDOR-IDENTITY-CHANGED when it changed (as the success path already did);
a real I/O error with an unchanged binding stays SYSTEM-001. Python agent.probe and Lua live_probe.measure."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
LIB = HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import agent  # noqa: E402

BOUND = {'code': None, 'device': 'wgtest', 'mark': 0, 'table': '254', 'ifindex': 5}


def run_probe(after):
    calls = iter([dict(BOUND), after])
    def binding(_logical, reads=None):
        value = next(calls)
        if isinstance(value, Exception):
            raise value
        return dict(value)
    def broken_dns(*args, **kwargs):
        raise subprocess.SubprocessError('device gone')
    with mock.patch.object(agent, 'route_binding', binding), mock.patch.object(agent, 'dns_probe', broken_dns), \
            mock.patch.object(agent, 'https_for_probe', lambda *a, **k: None):
        return agent.probe({'id': 'wireguard:wgtest', 'interface': 'wgtest', 'administrative_state': 'enabled'}, seconds=3)


class Python(unittest.TestCase):
    def test_device_gone_is_a_changed_binding(self):
        result = run_probe({'code': 'VPN-001', 'device': None, 'mark': 0, 'table': '254', 'ifindex': None})
        self.assertEqual(result['code'], 'VENDOR-IDENTITY-CHANGED')
        self.assertNotIn('https_success', result)

    def test_new_ifindex_is_a_changed_binding(self):
        self.assertEqual(run_probe(dict(BOUND, ifindex=9))['code'], 'VENDOR-IDENTITY-CHANGED')

    def test_unchanged_binding_stays_system_001(self):
        self.assertEqual(run_probe(dict(BOUND))['code'], 'SYSTEM-001')

    def test_unreadable_binding_stays_system_001(self):
        self.assertEqual(run_probe(OSError('no ip'))['code'], 'SYSTEM-001')


class Lua(unittest.TestCase):
    def test_error_path_checks_the_binding(self):
        text = (LIB/'lua/live_probe.lua').read_text(encoding='utf-8')
        start = text.index('local ok,answers,dns_data=pcall(io_.probe_io')
        block = text[start:text.index('return conclude(ctx,answers,dns_data)', start)]
        self.assertIn('pcall(io_.route_binding,profile.interface)', block)
        self.assertIn("result.code='VENDOR-IDENTITY-CHANGED'", block)
        self.assertLess(block.index("result.code='SYSTEM-001'"), block.index("result.code='VENDOR-IDENTITY-CHANGED'"))


if __name__ == '__main__':
    unittest.main()
