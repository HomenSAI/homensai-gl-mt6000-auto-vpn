"""a12-8 FAST BOOT core (owner 11.11.2026, "быстрый интернет после включения"): after a boot with a settled journal (none /
ROLLED-BACK), the owner's Auto wanted (boot_resume.wanted) and boot_mode 'fast' (the default), the supervisor start builds the stock
route policy of the saved order at once (a12-10: pair_auto.boot_fast_carry = early_carry_once -> backend.carry_build) instead of
waiting ~200 s for the resume session. 'same', no resume wish, an owner Stop latch, or a routed kernel: nothing. Never raises.
Lua counterpart: the 'a12-8:' cases of tests/lua/test_boot_held.lua."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import agent  # noqa: E402
import boot_resume  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
import setup_config  # noqa: E402


class Backend:
    """a12-10: boot_fast_carry is a thin wrapper of early_carry_once (carry.lock + early_carry): the stock graph is built by
    carry_build on an unrouted kernel only once a tunnel of the pair is up and passed the quick probe path; health is never used."""
    def __init__(self, mode=None, routed=False, fail=False, up=True):
        self.settings = {} if mode is None else {'boot_mode': mode}
        self.routed, self.fail, self.up, self.rebuilds, self.swaps = routed, fail, up, 0, []

    def policy(self):
        return {'settings': dict(self.settings), 'sections': []}

    def carry_platform(self):
        return True

    def carry_pair(self):
        return [{'id': 'A', 'interface': 'wgclient1'}, {'id': 'B', 'interface': 'wgclient2'}]

    def tunnel_up(self, profile):
        return self.up

    def carry_view(self):
        if not self.routed:
            raise native.Refused('BOOT-CARRY-GRAPH')
        return {'profiles': ['A', 'B'], 'tunnels': ['1', '2'], 'kernel_first': '1'}

    def carry_build(self):
        self.rebuilds += 1
        if self.fail:
            raise native.Refused('COMMAND-FAILED')
        self.routed = True
        return True

    def recheck(self, identifier, seconds):
        return True

    def carry_swap(self, first):
        self.swaps.append(first)

    def health(self, identifier):
        raise AssertionError('early carry never calls health')


class FastBoot(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.lines = []
        self.patches = [patch.object(agent, 'PERSIST', self.dir), patch.object(agent, 'RUNTIME', self.dir),
                        patch.object(pair, 'boot_step', side_effect=self.lines.append), patch.object(pair, '_uptime', return_value=80.0),
                        patch.object(pair, 'carry_boot_id', return_value='boot-1'), patch.object(pair, '_log', create=True),
                        patch.object(pair, 'read_state', return_value={}), patch.object(native, 'journal_read', return_value={})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def want(self, stopped=False):
        (self.dir / boot_resume.MARKER).write_text(json.dumps({'enabled': True, 'time': 1000.0, 'request_source': 'manual'}))
        if stopped:
            (self.dir / 'native-stop.json').write_text(json.dumps({'requested': 2000.0, 'request_source': 'manual'}))

    def test_a128_the_saved_order_is_built_at_once_when_auto_is_wanted(self):
        # a12-10: built (carry_build) when the kernel is unrouted and a tunnel exists; a routed kernel carries without a build
        for kwargs, wanted, stopped, expect, builds in (({}, True, False, True, 1), ({'mode': 'fast'}, True, False, True, 1),
                                                        ({'mode': 'bogus'}, True, False, True, 1), ({'mode': 'same'}, True, False, False, 0),
                                                        ({}, False, False, False, 0), ({}, True, True, False, 0),
                                                        ({'routed': True}, True, False, True, 0), ({'up': False}, True, False, False, 0)):
            with self.subTest(kwargs=kwargs, wanted=wanted, stopped=stopped):
                self.tearDown(); self.setUp()
                if wanted:
                    self.want(stopped)
                b = Backend(**kwargs)
                self.assertIs(pair.boot_fast_carry(b), expect)
                self.assertEqual(b.rebuilds, builds)
                if builds:
                    self.assertTrue(any(line.startswith('fast boot: stock route policy built') for line in self.lines), self.lines)

    def test_a128_a_failed_rebuild_is_logged_never_raised(self):
        self.want()
        b = Backend(fail=True)
        self.assertIs(pair.boot_fast_carry(b), False)
        self.assertEqual(b.rebuilds, 1)
        self.assertEqual(pair.early_carry(Backend(fail=True)), 'COMMAND-FAILED')

    def test_a128_boot_mode_and_its_setting(self):
        self.assertEqual([pair.boot_mode(x) for x in ({}, {'boot_mode': 'same'}, {'boot_mode': 'SAME'}, None)], ['fast', 'same', 'fast', 'fast'])
        main = setup_config.response_payload({'metric': 'icmp-1.1.1.1', 'boot_mode': 'same'})['main']
        self.assertEqual(main['boot_mode'], 'same')
        for bad in ('Same', 'wan', 1, None):
            with self.assertRaises(ValueError):
                setup_config.response_payload({'metric': 'icmp-1.1.1.1', 'boot_mode': bad})

    def test_a128_boot_carry_marker_once_per_boot(self):
        """Owner answer 8: the Telegram boot message reads /var/run/homensai-vpn/boot-carry.json, written once per boot by the
        resume's traffic proof: {profile,name,primary,uptime_proven,boot_id}."""
        with patch.object(agent, 'RUNTIME', self.dir), patch.object(pair, '_uptime', return_value=88.5):
            self.assertTrue(pair.boot_carry({'id': 'wireguard:peer_1', 'name': 'WG NL'}, 'source'))
            row = json.loads((self.dir / pair.BOOT_CARRY_FILE).read_text())
            self.assertEqual({k: row[k] for k in ('profile', 'name', 'primary', 'uptime_proven')},
                             {'profile': 'wireguard:peer_1', 'name': 'WG NL', 'primary': True, 'uptime_proven': 88.5})
            self.assertEqual(row['boot_id'], Path('/proc/sys/kernel/random/boot_id').read_text().strip())
            self.assertFalse(pair.boot_carry({'id': 'openvpn:1_1'}, 'target'), 'once per boot')
            (self.dir / pair.BOOT_CARRY_FILE).write_text(json.dumps(dict(row, boot_id='old')))
            self.assertTrue(pair.boot_carry({'id': 'openvpn:1_1'}, 'target'), 'a new boot writes again')
            row = json.loads((self.dir / pair.BOOT_CARRY_FILE).read_text())
            self.assertEqual((row['name'], row['primary']), ('openvpn:1_1', False))


if __name__ == '__main__':
    unittest.main()
