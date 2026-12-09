"""Item 159 F-16/F-17 (VM OpenWrt 24.10.8, 09.11.2026): after removal nothing of the program may stay behind except the
settings kept on purpose (/etc/config/homensai_vpn, /etc/homensai-vpn).

- F-17: Python's bytecode (/usr/lib/homensai-vpn/__pycache__, 647 KB on the VM) is not a package file; prerm deletes it on
  a removal so opkg can remove the program directories.
- F-16: "Add a VPN channel" files /etc/openvpn/homensai_NAME.ovpn/.auth hold VPN keys. On a removal prerm deletes every such
  file no OpenVPN section names; a file a configured channel still uses stays (deleting it would break that VPN) and a
  plain-text line says so. An upgrade touches none of them.
The removal block of the real prerm runs here in a temporary root (paths rewritten), with a POSIX shell."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROUTER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROUTER))
import package_hooks  # noqa: E402

POSIX = os.name == 'posix' and shutil.which('sh') is not None


def removal_block():
    prerm = package_hooks.scripts('9.9.9-1')['prerm']
    start = prerm.index('    rm -rf /usr/lib/homensai-vpn/__pycache__')
    end = prerm.index('\nfi\nexit 0', start)
    return prerm, prerm[start:end]


class Static(unittest.TestCase):
    def test_block_is_in_the_removal_branch_only(self):
        prerm, block = removal_block()
        branch = prerm.index('if [ "$action" = check ]; then')
        self.assertLess(branch, prerm.index(block))
        self.assertIn('/etc/openvpn/homensai_*.ovpn /etc/openvpn/homensai_*.auth', block)
        self.assertIn('grep -qsF "${f%.*}.ovpn" /etc/config/openvpn', block)
        self.assertTrue(block.isascii(), 'prerm output reaches install-all.sh, which strips non-ASCII (F-01)')

    def test_sdk_fragment_is_regenerated(self):
        self.assertIn('rm -rf /usr/lib/homensai-vpn/__pycache__', (ROUTER/'package-hooks.mk').read_text(encoding='utf-8'))


@unittest.skipUnless(POSIX, 'needs a POSIX shell (Linux CI, emulator containers)')
class Behaviour(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.root = Path(self.t.name)
        for d in ('etc/openvpn', 'etc/config', 'usr/lib/homensai-vpn/__pycache__'):
            (self.root/d).mkdir(parents=True)
        (self.root/'usr/lib/homensai-vpn/__pycache__/agent.cpython-311.pyc').write_bytes(b'x' * 100)
        for n in ('homensai_old.ovpn', 'homensai_old.auth', 'homensai_live.ovpn', 'homensai_live.auth', 'provider.ovpn'):
            (self.root/'etc/openvpn'/n).write_text('key\n')
        # the block's paths are rewritten into the temporary root, so the section names the rewritten path too
        (self.root/'etc/config/openvpn').write_text(
            "config openvpn 'live'\n\toption config '%s/etc/openvpn/homensai_live.ovpn'\n" % self.root)

    def tearDown(self):
        self.t.cleanup()

    def run_block(self):
        _, block = removal_block()
        script = block.replace('/etc/', str(self.root) + '/etc/').replace('/usr/lib/', str(self.root) + '/usr/lib/')
        return subprocess.run(['sh', '-c', 'set -eu\n' + script], capture_output=True, text=True, timeout=30)

    def test_removal_deletes_bytecode_and_unused_key_files(self):
        r = self.run_block()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.root/'usr/lib/homensai-vpn/__pycache__').exists())
        self.assertEqual(sorted(os.listdir(self.root/'etc/openvpn')),
                         ['homensai_live.auth', 'homensai_live.ovpn', 'provider.ovpn'])
        self.assertIn('kept %s/etc/openvpn/homensai_live.ovpn: a configured OpenVPN channel still uses it' % self.root, r.stderr)

    def test_nothing_to_do_is_quiet(self):
        shutil.rmtree(self.root/'etc/openvpn'); (self.root/'etc/openvpn').mkdir()
        r = self.run_block()
        self.assertEqual((r.returncode, r.stderr), (0, ''))



@unittest.skipUnless(POSIX, 'needs a POSIX shell (Linux CI, emulator containers)')
class EmptyDirectories(unittest.TestCase):
    """F-17 on the VM after the prerm fix: opkg left /usr/lib/homensai-vpn/{bin,lua,probe-anchors} and the empty page
    directories. postrm (removal only) deletes the program directories that are empty; anything left inside stays."""
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.root = Path(self.t.name)
        for d in ('usr/lib/homensai-vpn/lua', 'usr/lib/homensai-vpn/bin', 'www/luci-static/resources/view/homensai-vpn/style/css',
                  'www/luci-static/resources/homensai-vpn', 'usr/lib/other'):
            (self.root/d).mkdir(parents=True)
        (self.root/'usr/lib/homensai-vpn/bin/kept-by-someone').write_text('x')

    def tearDown(self):
        self.t.cleanup()

    def run_postrm(self, *args):
        body = package_hooks.scripts('9.9.9-1')['postrm'].replace('/usr/lib/', str(self.root) + '/usr/lib/').replace(
            '/www/', str(self.root) + '/www/')
        return subprocess.run(['sh', '-c', body, 'postrm'] + list(args), capture_output=True, text=True, timeout=30)

    def test_removal_deletes_empty_program_directories_only(self):
        r = self.run_postrm('remove')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.root/'usr/lib/homensai-vpn/lua').exists())
        self.assertFalse((self.root/'www/luci-static/resources/view/homensai-vpn').exists())
        self.assertFalse((self.root/'www/luci-static/resources/homensai-vpn').exists())
        self.assertTrue((self.root/'usr/lib/homensai-vpn/bin/kept-by-someone').exists(), 'a file left inside is never deleted')
        self.assertTrue((self.root/'usr/lib/other').exists())

    def test_upgrade_touches_nothing(self):
        self.run_postrm('upgrade')
        self.assertTrue((self.root/'usr/lib/homensai-vpn/lua').exists())


class Packaged(unittest.TestCase):
    def test_ipk_and_sdk_carry_postrm(self):
        self.assertIn("('postrm', postrm, 0o755)", (ROUTER/'build_ipk.py').read_text(encoding='utf-8'))
        self.assertIn('define Package/homensai-auto-vpn/postrm', (ROUTER/'package-hooks.mk').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
