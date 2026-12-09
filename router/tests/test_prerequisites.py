"""router-test-kit/00-prerequisites.sh (install run 1, owner 07.11.2026): the read-only prerequisite check without python.

- its REQUIREMENTS table equals router/files/usr/share/homensai-vpn/requirements.json (single source), and the package
  Depends (Makefile, build_ipk.py) equal the json's 'depends' packages;
- in a fake router (ROOT prefix, fake opkg/ubus/jsonfilter/lua/python3 on PATH, a fake /proc/mounts) it prints the exact
  FAIL and FIX lines: a stock router without python3/libubox-lua shows only the dependency lines (G1), an old version
  gets an upgrade command, a newer one a WARN, a read-only /etc/config and a package absent from the feeds FAIL.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROUTER = Path(__file__).resolve().parents[1]
REPO = ROUTER.parent
SCRIPT = REPO/'router-test-kit/00-prerequisites.sh'
PREFLIGHT = REPO/'router-test-kit/01-preflight.sh'
INSTALL = REPO/'router-test-kit/02-install.sh'
REQUIREMENTS = ROUTER/'files/usr/share/homensai-vpn/requirements.json'


def parts(text):
    return [(1, int(x), '') if x.isdigit() else (0, 0, x) for x in re.findall(r'[0-9]+|[A-Za-z]+', text)]


def ver_cmp(a, b):
    pa, pb = parts(a), parts(b)
    for i in range(max(len(pa), len(pb))):
        if i >= len(pa):
            return 'lt'
        if i >= len(pb):
            return 'gt'
        x, y = pa[i], pb[i]
        if x[0] and y[0]:
            if x[1] != y[1]:
                return 'lt' if x[1] < y[1] else 'gt'
        else:
            sx, sy = x[2] or str(x[1]), y[2] or str(y[1])
            if sx != sy:
                return 'lt' if sx < sy else 'gt'
    return 'eq'


def expected_table(data):
    rows = []
    for p in data['packages']:
        tested = p['reference_21_02_7']
        if p['tested_router'] and ver_cmp(p['tested_router'], tested) == 'gt':
            tested = p['tested_router']
        rows.append('|'.join([p['kind'], p['package'], ','.join(p.get('alternatives', [])), p.get('install', ''), p['check'],
                              p['target'], p['minimum'] or '', tested]))
    return rows


def script_table(text):
    block = text.split("REQUIREMENTS='\n", 1)[1].split("\n'", 1)[0]
    return block.splitlines()


class SingleSourceTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(REQUIREMENTS.read_text(encoding='utf-8'))
        self.text = SCRIPT.read_text(encoding='utf-8')

    def test_script_table_equals_requirements_json(self):
        self.assertEqual(script_table(self.text), expected_table(self.data))

    def test_vpn_packages_equal(self):
        found = re.search(r"^VPN_PACKAGES='([^']*)'", self.text, re.M).group(1).split()
        self.assertEqual(found, self.data['firmware']['plain_openwrt']['vpn_packages'])
        allow = re.search(r"^ROUTER_PACKAGES='(.*)'", (REPO/'router-test-kit/install-all.sh').read_text(encoding='utf-8'), re.M).group(1).split()
        self.assertLessEqual(set(found), set(allow), 'install-all.sh may run the VPN FIX line (with consent)')

    def test_python_modules_equal(self):
        found = re.search(r"^PYTHON_MODULES='([^']*)'", self.text, re.M).group(1).split()
        self.assertEqual(found, self.data['python_modules'])

    def test_package_depends_equal_the_json_depends(self):
        wanted = [p['package'] for p in self.data['packages'] if p['kind'] == 'depends']
        make = re.search(r'DEPENDS:=(.*)', (ROUTER/'Makefile').read_text()).group(1).split()
        self.assertEqual([x.lstrip('+') for x in make], wanted)
        control = re.search(r"Depends: ([^\\]*)\\n", (ROUTER/'build_ipk.py').read_text()).group(1).split(', ')
        self.assertEqual(control, wanted)

    def test_every_lua_module_the_code_requires_is_declared(self):
        """G4: every require() of a module that is not a file of the package names a declared package."""
        lib = ROUTER/'files/usr/lib/homensai-vpn'
        # the package's own Lua files and its own C module (canon_c.so in /usr/lib/lua, optional: pcall)
        local = {p.stem for p in (lib/'lua').glob('*.lua')}|{p.name.split('.')[0] for p in (ROUTER/'files/usr/lib/lua').glob('*.so')}
        names = set()
        for path in list(lib.rglob('*.lua')):
            for name in re.findall(r"require\s*[(,]?\s*'([A-Za-z0-9_.]+)'", path.read_text(encoding='utf-8')):
                names.add(name.split('.')[0])
        external = names-local
        declared = {p['target'] for p in self.data['packages'] if p['check'] == 'lua'}
        self.assertEqual(external, declared)

    def test_python_modules_cover_the_stdlib_imports(self):
        lib = ROUTER/'files/usr/lib/homensai-vpn'
        own = {p.stem for p in lib.glob('*.py')}
        found = set()
        for path in lib.glob('*.py'):
            for line in path.read_text(encoding='utf-8').splitlines():
                m = re.match(r'\s*(?:from\s+([A-Za-z0-9_]+)|import\s+([A-Za-z0-9_., ]+))', line)
                if not m or line.strip().startswith(('from the', 'import the')):
                    continue
                for name in (m.group(1) or m.group(2)).split(','):
                    name = name.strip().split(' ')[0].split('.')[0]
                    if name and name not in own and name not in ('os', 'sys', 'time', '_socket', '__future__'):
                        found.add(name)
        listed = {m.split('.')[0] for m in self.data['python_modules']}
        self.assertEqual(found-listed, set())


FAKES = {
    'opkg': r'''#!/bin/sh
case "$1" in
  status) f="$QA_PKG/$2"; [ -f "$f" ] || exit 0
          printf 'Package: %s\nVersion: %s\nStatus: install user installed\n' "$2" "$(cat "$f")";;
  info) case " $QA_FEED " in *" $2 "*) printf 'Package: %s\n' "$2";; esac;;
esac
''',
    'ubus': '#!/bin/sh\nprintf \'{"board_name":"%s"}\\n\' "$QA_BOARD"\n',
    'jsonfilter': '#!/bin/sh\ncat >/dev/null\nprintf \'%s\\n\' "$QA_BOARD"\n',
    # `uci -q show <config>`: the file $QA_UCI/<config> (the channel count); `uci -q get ...monitor_only`: $QA_MONITOR_ONLY
    'uci': '#!/bin/sh\nif [ "$2" = show ]; then [ -f "$QA_UCI/$3" ] && cat "$QA_UCI/$3"; exit 0; fi\n'
           '[ -n "$QA_MONITOR_ONLY" ] || exit 1\nprintf \'%s\\n\' "$QA_MONITOR_ONLY"\n',
}
LUA_FAKE = r'''#!/bin/sh
m=$(printf '%s' "$2" | sed -n "s/^require('\([a-z]*\)')$/\1/p")
case " $QA_LUA " in *" $m "*) exit 0;; esac
exit 1
'''
PYTHON_FAKE = r'''#!/bin/sh
m=${2#import }
case " $QA_PY_MISSING " in *" $m "*) exit 1;; esac
exit 0
'''
ALL_LUA = 'cjson uci ubus uloop nixio'


@unittest.skipUnless(os.name == 'posix' and shutil.which('sh') and shutil.which('awk'), 'POSIX shell and awk required')
class FakeRouterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp/'root'
        self.bin = self.tmp/'bin'
        self.pkg = self.tmp/'pkg'
        for d in (self.bin, self.pkg, self.root/'etc/config', self.root/'overlay', self.root/'tmp', self.root/'var/opkg-lists'):
            d.mkdir(parents=True)
        for name, body in FAKES.items():
            self.write_exec(self.bin/name, body)
        if not os.access(str(self.bin/'opkg'), os.X_OK):
            self.skipTest('temporary directory is mounted noexec')
        (self.root/'etc/glversion').write_text('4.11.0\n')
        (self.root/'etc/openwrt_release').write_text("DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='21.02-SNAPSHOT'\n")
        self.mounts = self.tmp/'mounts'
        self.mounts.write_text('overlayfs:/overlay / overlay rw,noatime 0 0\ntmpfs /tmp tmpfs rw,nosuid 0 0\n')
        self.data = json.loads(REQUIREMENTS.read_text(encoding='utf-8'))
        self.versions = {row.split('|')[1]: row.split('|')[7] for row in expected_table(self.data)}

    def write_exec(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        path.chmod(0o755)

    def install(self, package, version=None, row=None):
        """opkg lists the package and its file/command exists (the fake router has it)."""
        row = row or next(p for p in self.data['packages'] if p['package'] == package)
        (self.pkg/package).write_text(version or self.versions[package])
        if row['check'] in ('cmd', 'file'):
            body = LUA_FAKE if package == 'lua' else PYTHON_FAKE if package == 'python3' else '#!/bin/sh\n'
            self.write_exec(self.root/row['target'].lstrip('/'), body)

    def full_router(self, skip=(), kinds=('depends', 'system', 'auto', 'optional')):
        for row in self.data['packages']:
            if row['kind'] in kinds and row['package'] not in skip:
                self.install(row['package'], row=row)

    def run_check(self, lua=ALL_LUA, py_missing='', feed='', board='glinet,mt3000-snand', monitor_only=''):
        env = dict(os.environ, PATH='%s:%s' % (self.bin, os.environ.get('PATH', '/usr/bin:/bin')), HOMENSAI_ROOT=str(self.root),
                   HOMENSAI_KIT=str(self.tmp/'kit'), HOMENSAI_MOUNTS=str(self.mounts), QA_PKG=str(self.pkg), QA_BOARD=board,
                   QA_LUA=lua, QA_PY_MISSING=py_missing, QA_FEED=feed, QA_MONITOR_ONLY=monitor_only, QA_UCI=str(self.tmp/'uci'))
        result = subprocess.run(['sh', str(SCRIPT)], capture_output=True, text=True, timeout=60, env=env)
        report = (self.tmp/'kit/prerequisites.txt').read_text()
        self.assertEqual(result.stdout, report)
        return result.returncode, report

    @staticmethod
    def lines(report, level):
        return [line[6:] for line in report.splitlines() if line.startswith(level+'  ')]

    def test_complete_router_is_ready(self):
        self.full_router()
        code, report = self.run_check()
        self.assertEqual(code, 0, report)
        self.assertEqual(self.lines(report, 'FAIL'), [])
        self.assertIn('== RESULT: READY ==', report)
        self.assertIn('PASS  configuration storage /etc/config is writable', report)
        self.assertIn('PASS  python3 3.9.16-1 (minimum 3.9, known up to 3.9.16-1)', report)

    def test_stock_router_without_python_and_uloop_shows_only_dependency_lines(self):
        """G1 + G4: no python3 and no libubox-lua -> exactly two dependency FAILs and one FIX command; writability passes."""
        self.full_router(skip=('python3', 'libubox-lua'))
        code, report = self.run_check(lua='cjson uci ubus nixio')
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(report, 'FAIL'), [
            'dependency python3 missing (/usr/bin/python3) -> opkg update && opkg install python3',
            'dependency libubox-lua missing (Lua module uloop) -> opkg update && opkg install libubox-lua'])
        self.assertIn('FIX   opkg update && opkg install python3 libubox-lua', report)
        self.assertIn('== RESULT: NOT READY ==', report)

    def test_old_version_gets_an_upgrade_command_and_newer_a_warning(self):
        self.full_router(skip=('python3', 'curl'))
        self.install('python3', '3.8.10-1')
        self.install('curl', '8.5.0-1')
        code, report = self.run_check()
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(report, 'FAIL'), ['python3 3.8.10-1 is older than the minimum 3.9 -> opkg update && opkg upgrade python3'])
        self.assertIn('FIX   opkg update && opkg upgrade python3', report)
        self.assertIn('WARN  curl 8.5.0-1 is newer than the highest known version 7.83.1-4.1: not yet verified, expected to work', report)

    def test_many_newer_packages_are_one_warning(self):
        """Item 159 F-03: OpenWrt 24.10 printed ~20 'newer than the highest known version' WARN lines; now one line."""
        self.full_router(skip=('curl', 'jsonfilter'))
        self.install('curl', '8.5.0-1')
        self.install('jsonfilter', '2025.04.18-1')
        code, report = self.run_check()
        newer = [l for l in self.lines(report, 'WARN') if 'newer than the highest known' in l]
        self.assertEqual(len(newer), 1, report)
        self.assertTrue(newer[0].startswith('2 packages are newer than the highest known versions (not yet verified, expected to work): '), newer)
        self.assertIn('curl 8.5.0-1', newer[0]); self.assertIn('jsonfilter 2025.04.18-1', newer[0])

    def test_read_only_config_storage_fails(self):
        self.full_router()
        self.mounts.write_text('overlayfs:/overlay / overlay ro,noatime 0 0\n')
        code, report = self.run_check()
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(report, 'FAIL'), [
            'configuration storage /etc/config is read-only or not writable (overlay full or damaged): free space; never remount or repair the flash by force'])

    def test_python_part_missing_names_the_full_package(self):
        self.full_router()
        code, report = self.run_check(py_missing='ssl ctypes')
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(report, 'FAIL'), [
            'python3 modules missing: ctypes ssl -> opkg update && opkg install python3 (the full package pulls every part)'])

    def test_package_absent_from_the_feeds_points_to_the_official_fallback(self):
        self.full_router(skip=('libubox-lua',))
        (self.root/'var/opkg-lists/openwrt_base').write_text('x')
        code, report = self.run_check(lua='cjson uci ubus nixio', feed='python3 curl')
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith('not in the configured package feeds: libubox-lua') for line in self.lines(report, 'FAIL')), report)

    def test_auto_and_optional_packages_never_block(self):
        self.full_router(kinds=('depends', 'system'))
        code, report = self.run_check()
        self.assertEqual(code, 0, report)
        self.assertTrue(any(line.startswith('nftables missing') for line in self.lines(report, 'WARN')))
        self.assertTrue(any(line.startswith('wireguard-tools not installed') for line in self.lines(report, 'INFO')))

    def uci(self, config, text):
        (self.tmp/'uci').mkdir(exist_ok=True)
        (self.tmp/'uci'/config).write_text(text)

    def plain(self, release='21.02.7'):
        (self.root/'etc/glversion').unlink()
        (self.root/'etc/openwrt_release').write_text("DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='%s'\n" % release)

    def wireguard(self):
        self.write_exec(self.root/'usr/bin/wg', '#!/bin/sh\n')
        (self.root/'sys/module/wireguard').mkdir(parents=True)

    def test_plain_openwrt_is_monitoring_only_and_ready(self):
        """ROADMAP item 7 (replaces E-1 NOT-SUPPORTED): stock OpenWrt 21.02-24.10 without GL.iNet firmware is accepted for
        monitoring only, on any board; with WireGuard and two channels the report is READY."""
        self.full_router()
        self.plain()
        self.wireguard()
        self.uci('network', "network.lan=interface\nnetwork.lan.proto='static'\nnetwork.wg0=interface\nnetwork.wg0.proto='wireguard'\n"
                            "network.wg1=interface\nnetwork.wg1.proto='wireguard'\n")
        code, report = self.run_check(board='linux,dummy-virt')
        self.assertEqual(code, 0, report)
        self.assertEqual(self.lines(report, 'FAIL'), [])
        self.assertTrue(any('PLAIN-OPENWRT-MONITOR-ONLY' in line for line in self.lines(report, 'PASS')), report)
        self.assertIn('INFO  PLATFORM=plain-openwrt', report)
        self.assertIn('PASS  VPN channels configured: 2', report)
        # owner 09.11.2026: a visible WARN (RU+EN) that the configuration is emulation-only, before anything is installed
        warn = [line for line in self.lines(report, 'WARN') if 'PLAIN-OPENWRT-MONITOR-ONLY' in line]
        self.assertEqual(len(warn), 1, report)
        for text in ('tested only in emulation', 'NOT been tested on a real empty router', 'at your own risk',
                     'проверена только в эмуляции', 'НЕ проверена на настоящем пустом роутере', 'Установка на ваш риск'):
            self.assertIn(text, warn[0])
        self.assertIn('PASS  WireGuard present', report)
        # the fake ubus answers get_proto_handlers without "wireguard": netifd would not know the new proto yet
        self.assertTrue(any(line.startswith('WIREGUARD-NETIFD-RESTART-NEEDED') for line in self.lines(report, 'WARN')), report)
        self.assertIn('== RESULT: READY ==', report)

    def test_plain_openwrt_without_vpn_software_offers_the_vpn_packages(self):
        """Owner decision 08.11.2026: no WireGuard and no OpenVPN -> VPN-PACKAGES-MISSING with one FIX line for both sets
        (install-all.sh runs it only with --install-router-packages = consent); no channel -> NO-VPN-CHANNELS (a warning)."""
        self.full_router(skip=('wireguard-tools', 'openvpn-openssl'))
        self.plain('23.05.5')
        code, report = self.run_check(board='linux,dummy-virt')
        self.assertEqual(code, 1)
        fails = self.lines(report, 'FAIL')
        self.assertEqual(len(fails), 1, report)
        self.assertTrue(fails[0].startswith('VPN-PACKAGES-MISSING'), report)
        vpn = json.loads(REQUIREMENTS.read_text(encoding='utf-8'))['firmware']['plain_openwrt']['vpn_packages']
        self.assertIn('FIX   opkg update && opkg install ' + ' '.join(vpn), report)
        self.assertTrue(any(line.startswith('NO-VPN-CHANNELS') for line in self.lines(report, 'WARN')), report)
        self.assertTrue(any('newer than the tested 21.02' in line for line in self.lines(report, 'WARN')), report)

    def test_plain_openwrt_openvpn_only_one_channel(self):
        self.full_router()
        self.plain()
        self.write_exec(self.root/'usr/sbin/openvpn', '#!/bin/sh\n')
        self.uci('openvpn', "openvpn.custom_config=openvpn\nopenvpn.custom_config.enabled='0'\n"
                            "openvpn.sample_server=openvpn\nopenvpn.sample_server.mode='server'\n"
                            "openvpn.office=openvpn\nopenvpn.office.enabled='1'\n"
                            "openvpn.srv=openvpn\nopenvpn.srv.server='10.8.0.0 255.255.255.0'\n")
        code, report = self.run_check(board='linux,dummy-virt')
        self.assertEqual(code, 0, report)
        self.assertTrue(any(line.startswith('ONE-VPN-CHANNEL') for line in self.lines(report, 'WARN')), report)

    def test_gl_channel_count(self):
        self.full_router()
        code, report = self.run_check()
        self.assertTrue(any(line.startswith('NO-VPN-CHANNELS') for line in self.lines(report, 'WARN')), report)
        self.uci('wireguard', "wireguard.global=global\nwireguard.peer_1=peers\nwireguard.peer_1.name='A'\n")
        self.uci('ovpnclient', "ovpnclient.globals=globals\novpnclient.12_34=clients\n")
        code, report = self.run_check()
        self.assertEqual(code, 0, report)
        self.assertIn('PASS  VPN channels configured: 2', report)
        self.assertNotIn('VPN-PACKAGES-MISSING', report)

    def test_not_openwrt_and_apk_are_not_supported(self):
        """No OpenWrt release file (FIRMWARE-NOT-OPENWRT) or an apk-based OpenWrt (PLAIN-OPENWRT-NOT-SUPPORTED): one
        NOT-SUPPORTED line, no FIX line, READY impossible."""
        (self.root/'etc/glversion').unlink()
        (self.root/'etc/openwrt_release').unlink()
        code, report = self.run_check(lua='', board='linux,dummy-virt')
        self.assertEqual(code, 1)
        fails = self.lines(report, 'FAIL')
        self.assertEqual(len(fails), 1, report)
        self.assertIn('FIRMWARE-NOT-OPENWRT', fails[0])
        self.assertNotIn('FIX ', report)
        self.assertIn('== RESULT: NOT SUPPORTED ==', report)
        (self.root/'etc/openwrt_release').write_text("DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='25.12.0'\n")
        (self.bin/'opkg').unlink()
        self.write_exec(self.bin/'apk', '#!/bin/sh\n')
        code, report = self.run_check(lua='', board='linux,dummy-virt')
        self.assertEqual(code, 1)
        self.assertTrue(any('PLAIN-OPENWRT-NOT-SUPPORTED' in line for line in self.lines(report, 'FAIL')), report)
        self.assertIn('== RESULT: NOT SUPPORTED ==', report)

    def test_other_board_with_gl_firmware(self):
        self.full_router()
        code, report = self.run_check(board='glinet,gl-ax1800')
        self.assertEqual(code, 1)
        self.assertEqual(len(self.lines(report, 'FAIL')), 1, report)
        self.assertTrue(self.lines(report, 'FAIL')[0].startswith("NOT-SUPPORTED board 'glinet,gl-ax1800'"))
        self.assertIn('MONITOR-ONLY-DEPLOYMENT', report)
        self.assertIn('== RESULT: NOT SUPPORTED ==', report)
        # an existing monitor-only installation (set after installation by an administrator) keeps its warning
        code, report = self.run_check(board='glinet,gl-ax1800', monitor_only='1')
        self.assertEqual(code, 0, report)
        self.assertTrue(any('monitor-only mode is set' in line for line in self.lines(report, 'WARN')))

    def run_preflight(self, board, monitor_only=''):
        """01-preflight.sh with its absolute paths moved into the fake root (it runs 00-prerequisites.sh next to it)."""
        kit = self.tmp/'kitdir'
        kit.mkdir(exist_ok=True)
        text = PREFLIGHT.read_text(encoding='utf-8').replace('KIT=/tmp/homensai-kit', 'KIT=%s' % (self.tmp/'kit'))
        for path in ('/etc/glversion', '/etc/openwrt_release', '/etc/config/homensai_vpn', '/etc/homensai-vpn/', '/var/run/homensai-vpn/'):
            text = text.replace(path, str(self.root)+path)
        (kit/'01-preflight.sh').write_text(text)
        shutil.copy(str(SCRIPT), str(kit/'00-prerequisites.sh'))
        for name in ('nft', 'ip', 'sha256sum'):
            if name != 'sha256sum' or not shutil.which('sha256sum'):
                self.write_exec(self.bin/name, '#!/bin/sh\nexit 1\n')
        env = dict(os.environ, PATH='%s:%s' % (self.bin, os.environ.get('PATH', '/usr/bin:/bin')), HOMENSAI_ROOT=str(self.root),
                   HOMENSAI_MOUNTS=str(self.mounts), QA_PKG=str(self.pkg), QA_BOARD=board, QA_LUA=ALL_LUA, QA_PY_MISSING='', QA_FEED='',
                   QA_MONITOR_ONLY=monitor_only)
        result = subprocess.run(['sh', str(kit/'01-preflight.sh')], capture_output=True, text=True, timeout=60, env=env)
        return result.returncode, result.stdout

    def test_preflight_agrees_with_the_prerequisites(self):
        """E-5 (emulator install run 3): no strict board/firmware FAIL where the prerequisites only warn, and the next step
        names what failed instead of always "install the dependency lines"."""
        self.full_router()
        (self.root/'etc/glversion').write_text('4.8.1\n')
        code, out = self.run_preflight('glinet,gl-ax1800', monitor_only='1')
        self.assertIn("WARN  board_name='glinet,gl-ax1800' is not a supported model; monitor-only mode is set", out)
        self.assertIn("WARN  GL.iNet firmware='4.8.1' is not the tested 4.11.0", out)
        self.assertIn('PASS  prerequisites READY', out)
        self.assertNotIn('\nFAIL  board', out)
        (self.root/'etc/glversion').unlink()
        code, out = self.run_preflight('linux,dummy-virt', monitor_only='1')
        self.assertIn("PASS  board_name='linux,dummy-virt' plain OpenWrt without GL.iNet firmware: monitoring only", out)
        self.assertNotIn('NOT-SUPPORTED', out)
        (self.root/'etc/openwrt_release').unlink()
        code, out = self.run_preflight('linux,dummy-virt', monitor_only='1')
        self.assertEqual(code, 1)
        self.assertIn('NOT-SUPPORTED (FIRMWARE-NOT-OPENWRT)', out)
        self.assertIn('FAIL  prerequisites NOT SUPPORTED: this router is not supported', out)
        self.assertIn('== RESULT: NOT SUPPORTED (this router; nothing to fix or install) ==', out)
        self.assertNotIn('dependency lines', out)
        (self.root/'etc/openwrt_release').write_text("DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='21.02-SNAPSHOT'\n")
        (self.root/'etc/glversion').write_text('4.11.0\n')
        (self.pkg/'python3').unlink()
        (self.root/'usr/bin/python3').unlink()
        code, out = self.run_preflight('glinet,mt3000-snand')
        self.assertIn('FAIL  prerequisites NOT READY: run the FIX command(s) above', out)

    def test_untested_gl_firmware_warns_only(self):
        self.full_router()
        (self.root/'etc/glversion').write_text('4.8.1\n')
        code, report = self.run_check()
        self.assertEqual(code, 0, report)
        self.assertIn('WARN  GL.iNet firmware 4.8.1 is not the tested 4.11.0', report)

    def test_version_compare_matches_the_reference(self):
        text = SCRIPT.read_text(encoding='utf-8')
        function = text[text.index('ver_cmp() {'):text.index('\n}\n', text.index('ver_cmp() {'))+3]
        cases = [('3.9', '3.9.16-1'), ('3.9.16-1', '3.9'), ('3.9.16-1', '3.9.16-1'), ('3.8.10-1', '3.9'), ('3.11.7-1', '3.9.16-1'),
                 ('5.1.5-9', '5.1.5'), ('2021-06-30-4fc532c8-2', '2021-05-16-b14c4688-2'), ('7.83.1-4.1', '8.5.0-1'), ('21.02', '21.02'),
                 ('22.03', '21.02'), ('git-20.234.06894-c4a4e43', 'git-22.335.71649-0ecaf74')]
        script = function+''.join('ver_cmp "%s" "%s"\n' % case for case in cases)
        out = subprocess.run(['sh', '-c', script], capture_output=True, text=True, timeout=20).stdout.split()
        self.assertEqual(out, [ver_cmp(a, b) for a, b in cases])
        self.assertEqual(out[:4], ['lt', 'gt', 'eq', 'lt'])


class GuideTests(unittest.TestCase):
    """Owner 07.11.2026: the install guide (generated from router/ai_prompt.inc.js) lists every package with its versions,
    the AI prompt runs the prerequisite check, and every problem G1-G13 of the install run 1 is described."""
    def setUp(self):
        self.data = json.loads(REQUIREMENTS.read_text(encoding='utf-8'))

    def test_guide_table_lists_every_package_with_its_versions(self):
        for lang in ('en', 'ru'):
            text = (REPO/('docs/INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            for p in self.data['packages']:
                self.assertIn('| `'+p['package'], text, (lang, p['package']))
                self.assertIn(p['reference_21_02_7'], text, (lang, p['package']))
                if p['minimum']:
                    self.assertIn(p['minimum'], text, (lang, p['package']))
                if p['tested_router']:
                    self.assertIn(p['tested_router'], text, (lang, p['package']))
            deps = ' '.join(p['package'] for p in self.data['packages'] if p['kind'] in ('depends', 'system'))
            self.assertIn('opkg update && opkg install '+deps, text)

    def test_ai_prompt_runs_the_prerequisite_check(self):
        for lang in ('en', 'ru'):
            text = (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            for need in ('00-prerequisites.sh', 'requirements.json', 'RESULT: READY', 'downloads.openwrt.org', 'TRUSTED_KEYS', 'dropbearkey'):
                self.assertIn(need, text, (lang, need))

    def test_every_install_run_problem_is_documented(self):
        for lang in ('en', 'ru'):
            text = (REPO/('docs/INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            for n in range(1, 14):
                self.assertIn('| `G%d: ' % n, text, (lang, n))
            for code in ('LUA-MODULE-MISSING', 'PREREQUISITES-NOT-READY', 'LIFECYCLE-INSTALL-READY', 'RPC-INVENTORY-UNAVAILABLE', '?wizard=1',
                         'post-quantum', 'OpenSSH', '7z.exe', 'gpg --symmetric', "|| echo 'homensai-auto-vpn: not installed'"):
                self.assertIn(code, text, (lang, code))


    def test_supported_scope_is_the_same_everywhere(self):
        """E-1 (emulator install run 3): the intro promised that plain OpenWrt "installs and monitors" while section 14 said
        "not supported". Now every generated text says plain OpenWrt is not supported, names the code, and the problems of
        runs 3-4 (E-1..E-9) are documented; no text recommends rpcd reload for "not found" (E-3)."""
        for lang in ('en', 'ru'):
            guide = (REPO/('docs/INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            prompt = (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            helptext = (REPO/('docs/BUILTIN-HELP.%s.md' % lang)).read_text(encoding='utf-8')
            for text in (guide, prompt, helptext):
                self.assertIn('PLAIN-OPENWRT-NOT-SUPPORTED', text, lang)
                for stale in ('the program installs and monitors when every package', 'Plain OpenWrt 21.02 to 24.10 (opkg) installs and monitors',
                              'программа устанавливается и ведёт мониторинг, если есть все пакеты', 'Обычный OpenWrt от 21.02 до 24.10 (opkg): программа ставится',
                              'rpcd reload is allowed', 'можно /etc/init.d/rpcd reload', 'run `/etc/init.d/rpcd reload`', 'выполните `/etc/init.d/rpcd reload`'):
                    self.assertNotIn(stale, text, (lang, stale))
            for n in range(1, 10):
                self.assertIn('| `E-%d: ' % n, guide, (lang, n))
            self.assertIn('== RESULT: NOT SUPPORTED ==', guide)
            self.assertIn('ONBOARDING-SAVE-PENDING', guide)
        self.assertIn('Plain OpenWrt support', (REPO/'docs/ROADMAP.md').read_text(encoding='utf-8'))
        codes = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        for code in ('PLAIN-OPENWRT-NOT-SUPPORTED', 'ONBOARDING-SAVE-PENDING'):
            self.assertIn('## '+code+'\n', codes)

    def test_ai_prompt_run_1_problems_p1_to_p10_are_documented(self):
        """AI-prompt test run 1 (07.11.2026): ten problems of an agent that followed only the prompt. EN and RU must say the same."""
        for lang in ('en', 'ru'):
            prompt = (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            guide = (REPO/('docs/INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            for text in (prompt, guide):
                # P1 one shell, Git's ssh by full path; P2 gpg from Git Bash; P5 compare only the key field and save it once
                self.assertIn(r'Program Files\Git\usr\bin\ssh.exe', text, (lang, 'P1'))
                # P2 since the security review 08.11.2026: the backup is streamed into gpg, never stored unencrypted
                self.assertIn('--symmetric --cipher-algo AES256', text, (lang, 'P2'))
                self.assertIn("'sysupgrade -b -' | gpg --pinentry-mode loopback --no-symkey-cache --symmetric", text, (lang, 'P2'))
                self.assertIn("grep -v '^#' | awk '{print $2,$3}'", text, (lang, 'P5'))
                self.assertIn('ssh root@ROUTER exit' if text is prompt else 'ssh root@ROUTER_ADDRESS exit', text, (lang, 'P5'))
                # P9 both release keys; P10 cost before the yes; P6 timeout; P3 vendor hash warning
                self.assertIn('a1c06016584475fa', text, (lang, 'P9'))
                self.assertIn('34', text, (lang, 'P10'))
                self.assertIn('10 minutes' if lang == 'en' else '10 минут', text, (lang, 'P6'))
                self.assertIn('VENDOR-CODE-CHANGED', text, (lang, 'P3'))
            self.assertIn('WARN vendor hash differs', guide, (lang, 'P3'))
            self.assertIn("sed \"s/.*a1c06016584475fa:", guide, (lang, 'P9'))
            self.assertIn('keys/a1c06016584475fa | tr -d', guide, (lang, 'P9'))
            # P7 the guide ties no fix to a version number that may change and does not call a version upcoming
            for stale in ('fixed from 2.1.0-alpha11', 'Before 2.1.0-alpha11', 'upcoming', 'исправлены начиная с 2.1.0-alpha11', 'До 2.1.0-alpha11', 'готовится'):
                self.assertNotIn(stale, guide, (lang, stale))
        codes = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        for code in ('KIT-UNAVAILABLE', 'SIGNATURE-MISSING', 'VENDOR-CODE-CHANGED', 'SIGNATURE-*', 'CHAIN-*'):
            self.assertIn('## '+code+'\n', codes, code)
        self.assertIn('install may continue', codes.split('## VENDOR-CODE-CHANGED')[1].split('\n## ')[0].replace('The installation may continue', 'install may continue'))
        kit = (REPO/'router-test-kit/02-install.sh').read_text(encoding='utf-8')
        self.assertIn('echo "NEXT: sh /tmp/03-verify.sh wait"', kit)  # P8


class KitWiringTests(unittest.TestCase):
    def test_preflight_runs_the_prerequisites_and_no_python_writability(self):
        text = PREFLIGHT.read_text(encoding='utf-8')
        self.assertIn('00-prerequisites.sh', text)
        self.assertNotIn('python3 -c', text)

    def test_install_requires_the_ready_report(self):
        text = INSTALL.read_text(encoding='utf-8')
        self.assertIn("grep -qx '== RESULT: READY ==' \"$KIT/prerequisites.txt\"", text)
        self.assertIn('PREREQUISITES-NOT-READY', text)
        self.assertIn("grep -q '^FAIL  NOT-SUPPORTED' \"$KIT/prerequisites.txt\"", text)
        self.assertIn('NOT-SUPPORTED router', text)

class PlainWarningInstallerTexts(unittest.TestCase):
    """The installer scripts and the AI prompt carry the same plain-OpenWrt warning (RU+EN); GL paths do not."""
    ROOT = Path(__file__).resolve().parents[2]

    def test_installers_print_the_warning_only_for_plain_openwrt(self):
        for name in ('router-test-kit/install-all.sh', 'router-test-kit/02-install.sh'):
            text = (self.ROOT/name).read_text(encoding='utf-8')
            self.assertIn("INFO  PLATFORM=plain-openwrt", text, name)
            for part in ('tested only in emulation (virtual machines with OpenWrt 21.02 to 24.10)', 'NOT been tested on a real empty router',
                         'at your own risk', 'проверена только в эмуляции', 'НЕ проверена на настоящем пустом роутере', 'Установка на ваш риск'):
                self.assertIn(part, text, name)
            self.assertEqual(text.count('WARN  PLAIN-OPENWRT-MONITOR-ONLY'), 2, name)

    def test_ai_prompt_and_docs_demand_a_plain_yes(self):
        for name, markers in (('docs/AI-INSTALL.en.md', ('NOT been tested on a real empty router', 'plain yes', 'Never accept it for me')),
                              ('docs/AI-INSTALL.ru.md', ('НЕ проверена на настоящем пустом роутере', 'простого «да»', 'Не соглашайся за меня')),
                              ('README.md', ('NOT been tested on a real empty router',)), ('README.ru.md', ('НЕ проверена на настоящем пустом роутере',)),
                              ('docs/ERROR_CODES.md', ('NOT been tested on a real empty router', 'НЕ проверена на настоящем пустом роутере'))):
            text = (self.ROOT/name).read_text(encoding='utf-8')
            for marker in markers:
                self.assertIn(marker, text, name)



class AsciiOutputTests(unittest.TestCase):
    """F-01 (item 159, VM OpenWrt 24.10.8, 09.11.2026): install-all.sh shows router output through clean() (LC_ALL=C
    tr -cd '[:print:]'), which removes every non-ASCII byte, so a Russian page name printed by a router script became
    "page  VPN-". Every non-comment line of the router-side kit scripts must be ASCII; the channel warnings name the page
    "Add a VPN channel" exactly as docs/ERROR_CODES.md does."""
    KIT_SCRIPTS = ('00-prerequisites.sh', '01-preflight.sh', '02-install.sh', '03-verify.sh', '04-uninstall.sh')

    def test_router_kit_output_lines_are_ascii(self):
        for name in self.KIT_SCRIPTS:
            previous = ''
            for number, line in enumerate((REPO/'router-test-kit'/name).read_text(encoding='utf-8').splitlines(), 1):
                if line.lstrip().startswith('#'):
                    continue
                # a Russian twin right after its complete English line with the same CODE: prefix (the owner's warning)
                code = line.split(':', 1)[0]
                if not line.isascii() and code.isascii() and previous.isascii() and previous.split(':', 1)[0] == code:
                    previous = line
                    continue
                previous = line
                # Bilingual lines (the owner's plain-OpenWrt warning 82a706f6, the VPN recommendation be464805) are read
                # over SSH in both languages; install-all.sh strips the Russian half, so the complete English text must
                # come first, before ' / ' (install-all.sh repeats the plain-OpenWrt warning in Russian itself).
                if ' / ' in line and line.split(' / ', 1)[0].isascii():
                    continue
                self.assertTrue(line.isascii(), '%s:%d is not ASCII: %r' % (name, number, line))
        install_all = (REPO/'router-test-kit/install-all.sh').read_text(encoding='utf-8')
        self.assertIn('say "WARN  PLAIN-OPENWRT-MONITOR-ONLY: эта конфигурация', install_all)

    def test_channel_warnings_name_the_page_as_the_catalog(self):
        text = SCRIPT.read_text(encoding='utf-8')
        catalog = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        self.assertIn('page "Add a VPN channel"', catalog)
        for code in ('NO-VPN-CHANNELS', 'ONE-VPN-CHANNEL'):
            line = next(l for l in text.splitlines() if 'warn "%s:' % code in l)
            # single quotes: the line is a double-quoted shell string (inner double quotes would vanish)
            self.assertIn("page 'Add a VPN channel'", line)


    def test_plain_openwrt_skips_gl_vendor_hashes(self):
        """F-03 (item 159): plain OpenWrt has no GL.iNet vendor files; the preflight says so in one INFO line instead of
        four 'vendor file missing' warnings; with /etc/glversion (GL firmware) every vendor hash is still checked."""
        text = PREFLIGHT.read_text(encoding='utf-8')
        block = text[text.index('# 5. Vendor files'):text.index('# 6. Acceleration')]
        self.assertIn('if [ -z "$GLV" ]; then', block)
        self.assertIn('GL.iNet vendor files not checked: plain OpenWrt has none', block)
        self.assertEqual(block.count('check_hash /'), 4)
        self.assertLess(block.index('if [ -z "$GLV" ]'), block.index('check_hash /usr/bin/rtp2.sh'))
        self.assertLess(text.index('GLV=$(cat /etc/glversion'), text.index('# 5. Vendor files'))


if __name__ == '__main__':
    unittest.main()
