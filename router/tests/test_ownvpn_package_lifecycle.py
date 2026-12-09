"""A81-03 (architecture review of -81): the package scripts and the firmware keep list know the «own VPN» mode.

prerm (removal): a mode that owns the tunnels is returned to GL (the module's `restore owner`) after the product's last refusal check
(E82-05), a block held for GL's VPN (hold_gl) is waited for a bounded time and then ended (E82-04), else VPN-OWN-233 refuses the removal
and the monitoring service runs again; an upgrade never returns GL - also when the SDK wrapper sources the hook (E82-02). After a removal that goes ahead the module's boot service copy, its links and its NTP
hotplug copy are gone. postinst (upgrade): the copy follows the package file and a mode that is on restarts the module's service (new code).
keep.d: the module's flash state, the boot service copy and its links survive a firmware upgrade that keeps the settings. The boot service
copy without the module's program (firmware upgrade / forced removal): GL's VPN settings come back from the kept copy before netifd, or the
guard (fail closed) when that is impossible. Every stub is run through `sh` (CI mounts /tmp noexec)."""
from pathlib import Path
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from package_hooks import scripts  # noqa: E402

INIT = ROOT / 'files/usr/lib/homensai-ov/service/homensai-ov.init'
KEEP = ROOT / 'files/lib/upgrade/keep.d/homensai-vpn'
OV_MAIN = '/usr/bin/lua /usr/lib/homensai-ov/lua/ov_main.lua'


def write(path, text, mode=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), 'wb') as f:  # LF exactly (Python 3.9 write_text has no newline argument)
        f.write(text.encode('utf-8') if isinstance(text, str) else text)
    if mode is not None:
        path.chmod(mode)
    return path


def can_exec(directory):
    """True when scripts in this directory can be executed directly (CI mounts /tmp noexec)."""
    p = write(Path(directory) / 'exec-probe', '#!/bin/sh\nexit 0\n', 0o755)
    try:
        return subprocess.run([str(p)], timeout=5).returncode == 0
    except OSError:
        return False


# the module's command line: logs its arguments; `restore` writes the mode off (OV_RESTORE=ok) or changes nothing; `mode off` deletes the
# boot service copy (OV_MODEOFF=1) like ov_main.service_set(False).
# E82-04: OV_RESTORE=hold = the return keeps the block (mode restoring + gl-hold.json); every later `restore` is one confirmation check, the
# OV_HOLD_OK-th of them confirms GL's VPN (0 = never); `hold-release` ends the block (OV_RELEASE=ok) or changes nothing
OV_STUB = r'''conf=$2; shift 4
echo "ov:$*" >> "$TRACE"
done_off() { printf '{"mode":"off"}\n' > "$conf/mode.json"; rm -f "$conf/gl-hold.json"
             [ ! -f "$conf/gl-backup.json" ] || mv "$conf/gl-backup.json" "$conf/gl-backup.prev.json"; rm -rf "$conf/gl-neutral"; }
case "$1" in
restore) if [ -f "$conf/gl-hold.json" ]; then n=$(($(cat "$conf/gl-hold.json") + 1)); echo "$n" > "$conf/gl-hold.json"
             if [ "$n" = "${OV_HOLD_OK:-0}" ]; then done_off; echo "VPN-OWN-230"; else echo "VPN-OWN-229"; fi; exit 0; fi
         if [ "$OV_RESTORE" = hold ]; then printf '{"mode":"restoring"}\n' > "$conf/mode.json"; echo 0 > "$conf/gl-hold.json"; echo "VPN-OWN-229"; exit 0; fi
         [ "$OV_RESTORE" = ok ] || { echo "VPN-OWN-139 reason=owner"; exit "${OV_RESTORE_RC:-1}"; }
         done_off; echo "VPN-OWN-058 reason=owner" ;;
hold-release) [ "${OV_RELEASE:-ok}" != ok ] || done_off ;;
mode) [ "$OV_MODEOFF" != 1 ] || rm -f "$OV_INIT_COPY" ;;
esac
exit 0
'''
# /lib/functions.sh default_prerm of the router (OpenWrt 21.02), the info dir replaced; the init scripts of the package list are called
SDK_DEFAULT_PRERM = r'''default_prerm() {
	local root="${IPKG_INSTROOT}"
	local pkgname="$(basename ${1%.*})"
	local ret=0
	if [ -f @INFO@/${pkgname}.prerm-pkg ]; then
		( . @INFO@/${pkgname}.prerm-pkg )
		ret=$?
	fi
	for i in $(grep -s "" @INFO@/${pkgname}.list); do
		if [ "$PKG_UPGRADE" != "1" ]; then
			sh "$i" disable
		fi
		sh "$i" stop
	done
	return $ret
}
'''


def sdk_wrapper():
    import re
    text = (ROOT.parent / 'scripts/check-sdk-evidence.py').read_text(encoding='utf-8')
    m = re.search(r"'prerm':b'(.*?)'\}", text)
    return m.group(1).encode().decode('unicode_escape').encode()


SDK_WRAPPER = sdk_wrapper()


class Prerm(unittest.TestCase):
    def run_prerm(self, argument, mode=None, backup=False, neutral=False, restore='ok', modeoff=True, copy=True, guard_fail='',
                  hold_ok=0, release='ok', sdk=False):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        r = Path(d.name)
        self.conf, self.trace, self.copy = r / 'conf', r / 'trace', r / 'init.d/homensai-ov'
        self.conf.mkdir()
        if mode is not None:
            write(self.conf / 'mode.json', mode if mode.startswith(('{', '!')) or mode == '' else json.dumps({'mode': mode}))
        if backup:
            write(self.conf / 'gl-backup.json', '{"schema": 1, "clients": [], "links": [], "up": []}')
        if neutral:
            write(self.conf / 'gl-neutral/network-rules', "network.vpn_leak_block=rule\n")
        self.links = [r / 'rc.d/S19homensai-ov', r / 'rc.d/K89homensai-ov', r / 'ntp/90-homensai-ov']
        if copy:
            write(self.copy, '#!/bin/sh\necho "init:$1" >> ' + shlex.quote(str(self.trace)) + '\n', 0o755)
            for p in self.links:
                write(p, 'x')
        self.maint = write(r / 'maintenance.json', '{}')
        guard = write(r / 'guard', '#!/bin/sh\ncat >/dev/null\necho "guard $2" >> ' + shlex.quote(str(self.trace)) +
                      '\n[ "$2" != "$GUARD_FAIL" ] || { rm -f ' + shlex.quote(str(r / 'maintenance.json')) + '; exit 1; }\nexit 0\n')
        service = write(r / 'service', '#!/bin/sh\necho "vpn:$1" >> ' + shlex.quote(str(self.trace)) + '\nexit 0\n')
        ov = write(r / 'ov', OV_STUB)
        body = scripts()['prerm']
        for old, new in ((OV_MAIN, 'sh ' + shlex.quote(str(ov))), ('/usr/bin/python3', 'sh ' + shlex.quote(str(guard))),
                         ('/etc/init.d/homensai-vpn', 'sh ' + shlex.quote(str(service))), ('/etc/homensai-vpn/maintenance.json', str(self.maint)),
                         ('/etc/homensai-ov', str(self.conf)), ('/etc/init.d/homensai-ov', str(self.copy)), ('/etc/rc.d/', str(r / 'rc.d') + '/'),
                         ('/etc/hotplug.d/ntp/', str(r / 'ntp') + '/'), ('sleep 10', ':'), ('sleep 5;', 'sleep 1;')):
            self.assertIn(old, body)
            body = body.replace(old, new)
        env = dict(os.environ, IPKG_INSTROOT='', TRACE=str(self.trace), OV_RESTORE=restore if restore in ('ok', 'hold') else 'fail',
                   OV_RESTORE_RC='127' if restore == 'crash' else '1', OV_MODEOFF='1' if modeoff else '0', OV_INIT_COPY=str(self.copy),
                   GUARD_FAIL=guard_fail, OV_HOLD_OK=str(hold_ok), OV_RELEASE=release)
        env.pop('PKG_UPGRADE', None)
        if sdk:  # E82-02: the SDK package - the pinned wrapper `default_prerm $0 $@` SOURCES the hook as prerm-pkg (the function below is
            # the router's /lib/functions.sh default_prerm with its opkg info dir and init scripts pointed into this test)
            info = r / 'info'
            write(info / 'homensai-auto-vpn.prerm-pkg', body)
            write(info / 'homensai-auto-vpn.list', str(service) + '\n')
            funcs = write(r / 'functions.sh', SDK_DEFAULT_PRERM.replace('@INFO@', shlex.quote(str(info))))
            wrapper = write(info / 'homensai-auto-vpn.prerm', SDK_WRAPPER.decode().replace('${IPKG_INSTROOT}/lib/functions.sh', shlex.quote(str(funcs))))
            res = subprocess.run(['sh', str(wrapper)] + argument, text=True, capture_output=True, env=env, timeout=30)
        else:
            res = subprocess.run(['sh', '-s', '--'] + argument, input=body, text=True, capture_output=True, env=env, timeout=20)
        self.stderr = res.stderr
        self.exec_ok = can_exec(r)
        return res.returncode, (self.trace.read_text().splitlines() if self.trace.exists() else [])

    def mode_now(self):
        p = self.conf / 'mode.json'
        return p.read_text() if p.exists() else None

    def test_removal_returns_gl_after_the_last_refusal_check_then_removes_the_boot_service(self):
        code, trace = self.run_prerm(['remove'], mode='on')
        self.assertEqual(code, 0, self.stderr)
        ov = [x for x in trace if x.startswith('ov:')]
        self.assertEqual(ov, ['ov:restore owner', 'ov:mode off'])
        # E82-05: both product guards (the second one after the stop) come first - no refusal can follow the return to GL
        self.assertEqual(trace[:5], ['guard check', 'vpn:stop', 'guard check-stopped', 'ov:restore owner', 'vpn:disable'])
        self.assertLess(trace.index('vpn:disable'), trace.index('ov:mode off'))
        self.assertFalse(self.copy.exists())
        self.assertFalse(any(p.exists() for p in self.links))
        self.assertEqual(json.loads(self.mode_now()), {'mode': 'off'})

    def test_every_owning_mode_is_returned(self):
        # the module's notion: an existing mode file owns unless it says off (an unreadable one is not off); a missing one owns while the
        # hand-off's flash marks are there
        for kw in ({'mode': 'enabling'}, {'mode': 'restoring'}, {'mode': 'unknownvalue'}, {'mode': '{"mode": '}, {'mode': ''},
                   {'backup': True}, {'neutral': True}):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                code, trace = self.run_prerm(['remove'], **kw)
                self.assertEqual(code, 0, self.stderr)
                self.assertIn('ov:restore owner', trace)
                self.assertFalse(self.copy.exists())

    def test_a_failed_return_refuses_the_removal_and_the_service_runs_again(self):
        for restore in ('fail', 'crash'):
            for kw in ({'mode': 'on'}, {'mode': 'restoring'}, {'backup': True}):
                with self.subTest(restore=restore, **{k: str(v) for k, v in kw.items()}):
                    code, trace = self.run_prerm(['remove'], restore=restore, **kw)
                    self.assertEqual(code, 1)
                    self.assertIn('VPN-OWN-233', self.stderr)
                    self.assertIn('VPN-OWN-139', self.stderr, 'the module\'s own answer is shown')
                    self.assertEqual([x for x in trace if x.startswith('ov:')], ['ov:restore owner'])
                    # E82-05: the return is the last refusal - the monitoring service stopped for the second guard starts again, nothing disabled
                    self.assertEqual([x for x in trace if x.startswith('vpn:')], ['vpn:stop', 'vpn:start'])
                    self.assertTrue(self.copy.exists())
                    self.assertTrue(all(p.exists() for p in self.links))
                    self.assertFalse(self.maint.exists(), 'the refusal removes the maintenance marker of the first guard')
                    self.assertNotIn('LIFECYCLE-SDK-REARM', self.stderr)

    def test_a_refusal_of_the_second_guard_never_touches_the_own_vpn(self):
        """E82-05: «Свой VPN» is returned only after the product's last refusal check: a refused removal leaves it on as it was."""
        code, trace = self.run_prerm(['remove'], mode='on', guard_fail='check-stopped')
        self.assertEqual(code, 1)
        self.assertIn('LIFECYCLE-REFUSED-AFTER-STOP', self.stderr)
        self.assertFalse([x for x in trace if x.startswith('ov:')], 'no return to GL, no mode off')
        self.assertEqual(json.loads(self.mode_now()), {'mode': 'on'})
        self.assertEqual(trace, ['guard check', 'vpn:stop', 'guard check-stopped', 'vpn:start'])
        self.assertTrue(self.copy.exists())

    def test_a_held_block_is_waited_for_then_the_removal_goes_on(self):
        """E82-04: hold_gl - GL's VPN confirmed at the 2nd check after the return: no release, the removal goes on, no VPN-OWN-233."""
        code, trace = self.run_prerm(['remove'], mode='on', restore='hold', hold_ok=2)
        self.assertEqual(code, 0, self.stderr)
        self.assertEqual([x for x in trace if x.startswith('ov:')], ['ov:restore owner'] * 3 + ['ov:mode off'])
        self.assertNotIn('VPN-OWN-233', self.stderr)
        self.assertNotIn('VPN-OWN-229', self.stderr)
        self.assertFalse((self.conf / 'gl-hold.json').exists())
        self.assertFalse(self.copy.exists())

    def test_a_block_never_confirmed_is_ended_by_the_removal(self):
        """E82-04: GL's VPN never confirmed: the bounded wait (6 checks), then `hold-release` - the owner is never left with a block and no
        module; the removal goes on."""
        from package_hooks import HOLD_TRIES
        code, trace = self.run_prerm(['remove'], mode='on', restore='hold', hold_ok=0)
        self.assertEqual(code, 0, self.stderr)
        self.assertEqual([x for x in trace if x.startswith('ov:')], ['ov:restore owner'] * (1 + HOLD_TRIES) + ['ov:hold-release', 'ov:mode off'])
        self.assertIn('VPN-OWN-229', self.stderr)
        self.assertNotIn('VPN-OWN-233', self.stderr)
        self.assertEqual(json.loads(self.mode_now()), {'mode': 'off'})
        self.assertLess(trace.index('guard check-stopped'), trace.index('ov:restore owner'))

    def test_a_block_that_cannot_be_ended_refuses_with_the_service_running(self):
        code, trace = self.run_prerm(['remove'], mode='on', restore='hold', hold_ok=0, release='fail')
        self.assertEqual(code, 1)
        self.assertIn('VPN-OWN-233', self.stderr)
        self.assertEqual([x for x in trace if x.startswith('vpn:')], ['vpn:stop', 'vpn:start'])
        self.assertTrue(self.copy.exists())

    def test_the_sdk_wrapper_upgrade_is_an_upgrade(self):
        """E82-02: through the SDK wrapper (default_prerm sources the hook: $1 = the wrapper path, $2 = upgrade) an upgrade never returns GL."""
        for kw in ({'mode': 'on'}, {'mode': 'restoring'}, {'mode': 'off'}):
            with self.subTest(**kw):
                code, trace = self.run_prerm(['upgrade', '2.1.0-alpha12-83'], restore='fail', sdk=True, **kw)
                self.assertEqual(code, 0, self.stderr)
                self.assertFalse([x for x in trace if x.startswith(('ov:', 'init:'))], trace)
                self.assertIn('guard upgrade', trace)
                self.assertIn('guard upgrade-stopped', trace)
                self.assertTrue(self.copy.exists())

    def test_the_sdk_wrapper_removal_returns_gl(self):
        code, trace = self.run_prerm(['remove'], mode='on', sdk=True)
        self.assertEqual(code, 0, self.stderr)
        self.assertEqual([x for x in trace if x.startswith('ov:')], ['ov:restore owner', 'ov:mode off'])
        self.assertIn('guard check', trace)

    def test_the_sdk_wrapper_refusal_starts_the_service_again(self):
        """E82-02: after a refusal the wrapper stops (and on a removal disables) the service; the hook armed a re-enable + start."""
        code, trace = self.run_prerm(['remove'], mode='on', restore='fail', sdk=True)
        self.assertEqual(code, 1)
        self.assertIn('LIFECYCLE-SDK-REARM', self.stderr)
        deadline = time.time() + 10
        while time.time() < deadline and trace[-2:] != ['vpn:enable', 'vpn:start']:
            time.sleep(0.3)
            trace = self.trace.read_text().splitlines()
        self.assertEqual(trace[-4:], ['vpn:disable', 'vpn:stop', 'vpn:enable', 'vpn:start'], trace)

    def test_mode_off_removal_only_removes_the_boot_service(self):
        for modeoff in (True, False):  # the module's `mode off`, or the fallback when it left the copy
            with self.subTest(modeoff=modeoff):
                code, trace = self.run_prerm(['remove'], mode='off', modeoff=modeoff)
                self.assertEqual(code, 0, self.stderr)
                self.assertEqual([x for x in trace if x.startswith('ov:')], ['ov:mode off'])
                self.assertFalse(self.copy.exists())
                self.assertFalse(any(p.exists() for p in self.links))
                if not modeoff and self.exec_ok:
                    self.assertEqual([x for x in trace if x.startswith('init:')], ['init:stop', 'init:disable'])

    def test_nothing_of_the_module_nothing_done(self):
        code, trace = self.run_prerm(['remove'], copy=False)
        self.assertEqual(code, 0, self.stderr)
        self.assertEqual(trace, ['guard check', 'vpn:stop', 'guard check-stopped', 'vpn:disable'])

    def test_an_upgrade_never_returns_gl_nor_touches_the_boot_service(self):
        for kw in ({'mode': 'on'}, {'mode': 'restoring'}, {'backup': True}, {'mode': 'off'}):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                code, trace = self.run_prerm(['upgrade', '2.1.0-alpha12-83-1'], restore='fail', **kw)
                self.assertEqual(code, 0, self.stderr)
                self.assertFalse([x for x in trace if x.startswith(('ov:', 'init:'))])
                self.assertTrue(self.copy.exists())
                self.assertTrue(all(p.exists() for p in self.links))
                self.assertTrue(self.maint.exists())


NEW_INIT = '#!/bin/sh /etc/rc.common\necho "newinit:$1" >> "$QA_CALLS"\nexit ${QA_INIT_RC:-0}\nstop_service() {\n\t:\n}\n'
OLD_INIT = '#!/bin/sh /etc/rc.common\necho "oldinit:$1" >> "$QA_CALLS"\nexit ${QA_INIT_RC:-0}\nstop_service() {\n\t:\n}\n'
POSTINST_STUBS = r'''
integrity_test() { printf 'integrity:%s\n' "$1" >> "$QA_CALLS"; return "$QA_INTEGRITY_RC"; }
python_guard() { if [ "$1" = - ]; then cat >/dev/null; printf 'lifecycle\n' >> "$QA_CALLS"; else printf 'python-cache\n' >> "$QA_CALLS"; fi; }
ubus() { if [ "$2" = service ]; then printf '{ "homensai-vpn": {} }\n'; return 0; fi; printf 'BOARD\n'; }
jsonfilter() { cat >/dev/null; printf 'glinet,mt3000-snand\n'; }
uci() { return 1; }
service_test() { printf 'service:%s\n' "$1" >> "$QA_CALLS"; }
rpcd_test() { printf 'rpcd:%s\n' "$1" >> "$QA_CALLS"; }
'''


class Postinst(unittest.TestCase):
    def run_postinst(self, mode, copy=OLD_INIT, src=NEW_INIT, init_rc=0, integrity_rc=0):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        r = Path(d.name)
        conf, calls = r / 'conf', r / 'calls'
        conf.mkdir()
        if mode is not None:
            write(conf / 'mode.json', json.dumps({'mode': mode}) if mode != '' else '')
        self.copy = r / 'init.d/homensai-ov'
        if copy is not None:
            write(self.copy, copy, 0o755)
        self.src = write(r / 'pkg/homensai-ov.init', src)
        persist = r / 'persist'
        persist.mkdir()
        body = scripts()['postinst']
        for old, new in (('/usr/bin/python3', 'python_guard'), ('/etc/init.d/homensai-vpn', 'service_test'), ('/etc/init.d/rpcd', 'rpcd_test'),
                         ('/usr/sbin/homensai-vpn-integrity', 'integrity_test'), ('"$ov_init" restart', 'sh "$ov_init" restart'),
                         ('/etc/init.d/homensai-ov', str(self.copy)), ('/usr/lib/homensai-ov/service/homensai-ov.init', str(self.src)),
                         ('/etc/homensai-ov/', str(conf) + '/'), ('/etc/homensai-vpn', str(persist))):
            self.assertIn(old, body)
            body = body.replace(old, new)
        res = subprocess.run(['sh', '-s'], input=POSTINST_STUBS + body, text=True, capture_output=True, timeout=20,
                             env=dict(os.environ, IPKG_INSTROOT='', QA_CALLS=str(calls), QA_INTEGRITY_RC=str(integrity_rc), QA_INIT_RC=str(init_rc)))
        self.stderr = res.stderr
        return res.returncode, (calls.read_text().splitlines() if calls.exists() else [])

    def test_mode_on_refreshes_the_copy_and_restarts_with_the_new_code(self):
        code, calls = self.run_postinst('on')
        self.assertEqual(code, 0, self.stderr)
        self.assertEqual(self.copy.read_text(), NEW_INIT)
        self.assertIn('newinit:restart', calls)
        self.assertNotIn('oldinit:restart', calls)
        self.assertLess(calls.index('service:restart'), calls.index('newinit:restart'))
        self.assertNotIn('VPN-OWN-236', self.stderr)

    def test_no_restart_unless_the_mode_is_on(self):
        for mode in ('off', 'enabling', 'restoring', 'garbage', '', None):
            with self.subTest(mode=mode):
                code, calls = self.run_postinst(mode)
                self.assertEqual(code, 0, self.stderr)
                self.assertEqual(self.copy.read_text(), NEW_INIT, 'the copy follows the package in every mode')
                self.assertFalse([x for x in calls if x.endswith('init:restart')])

    def test_no_copy_nothing_installed_nothing_started(self):
        code, calls = self.run_postinst('on', copy=None)
        self.assertEqual(code, 0, self.stderr)
        self.assertFalse(self.copy.exists(), 'only the confirmation installs the boot service')
        self.assertFalse([x for x in calls if 'init:' in x])

    def test_a_package_file_of_a_wrong_form_is_never_copied(self):
        for bad in (NEW_INIT.replace('stop_service()', 'other()'), NEW_INIT[:-3], '#!/bin/sh\n' + NEW_INIT.split('\n', 1)[1]):
            with self.subTest(bad=bad[-12:]):
                code, calls = self.run_postinst('on', src=bad)
                self.assertEqual(code, 0, self.stderr)
                self.assertEqual(self.copy.read_text(), OLD_INIT)
                self.assertIn('VPN-OWN-236', self.stderr)
                self.assertIn('step=refresh', self.stderr)
                self.assertIn('oldinit:restart', calls)

    def test_a_failed_restart_is_reported_and_the_install_completes(self):
        code, calls = self.run_postinst('on', init_rc=1)
        self.assertEqual(code, 0, self.stderr)
        self.assertIn('VPN-OWN-236', self.stderr)
        self.assertIn('step=restart', self.stderr)
        self.assertIn('rpcd:reload', calls)

    def test_a_rolled_back_install_never_restarts_the_module(self):
        code, calls = self.run_postinst('on', integrity_rc=8)
        self.assertNotEqual(code, 0)
        self.assertFalse([x for x in calls if 'init:' in x])
        self.assertEqual(self.copy.read_text(), OLD_INIT)


class KeepList(unittest.TestCase):
    def test_the_module_state_and_its_boot_service_survive_a_firmware_upgrade(self):
        lines = KEEP.read_text(encoding='utf-8').splitlines()
        text = INIT.read_text(encoding='utf-8')
        start = text.split('\nSTART=', 1)[1].split('\n', 1)[0]
        stop = text.split('\nSTOP=', 1)[1].split('\n', 1)[0]
        for want in ('/etc/homensai-ov/', '/etc/init.d/homensai-ov', '/etc/rc.d/S%shomensai-ov' % start, '/etc/rc.d/K%shomensai-ov' % stop):
            self.assertIn(want, lines)
        self.assertEqual(len(lines), len(set(lines)))
        self.assertTrue(all(x.startswith('/') and ' ' not in x for x in lines))


def lua_with_cjson():
    for name in ('lua5.1', 'lua'):
        exe = shutil.which(name)
        if exe and subprocess.run([exe, '-e', "require('cjson')"], capture_output=True, timeout=5).returncode == 0:
            return exe
    return None


LUA = lua_with_cjson()
SH = shutil.which('sh')
# a tiny uci over a JSON file: get / set / delete / commit / batch (enough for the init's return); every write is logged
UCI_STUB = r'''import json, os, sys
db_path, log = os.environ['UCI_DB'], os.environ['LOG']
db = json.load(open(db_path))
fail_commit = os.environ.get('UCI_FAIL_COMMIT', '').split(',')

def save():
    json.dump(db, open(db_path, 'w'), sort_keys=True)

def split(key):
    p = key.split('.', 2)
    return p + [None] * (3 - len(p))

def one(args):
    if args[0] == 'get':
        c, s, o = split(args[1])
        sec = db.get(c, {}).get(s)
        if sec is None or (o is not None and o not in sec):
            return 1
        print(sec['.type'] if o is None else sec[o])
        return 0
    if args[0] == 'set':
        key, val = args[1].split('=', 1)
        val = val[1:-1] if len(val) > 1 and val[0] == val[-1] == "'" else val
        c, s, o = split(key)
        with open(log, 'a') as f:
            f.write('uci set %s=%s\n' % (key, val))
        if o is None:
            db.setdefault(c, {}).setdefault(s, {})['.type'] = val
        elif s not in db.get(c, {}):
            return 1
        else:
            db[c][s][o] = val
        save()
        return 0
    if args[0] == 'delete':
        c, s, o = split(args[1])
        with open(log, 'a') as f:
            f.write('uci delete %s\n' % args[1])
        sec = db.get(c, {}).get(s)
        if sec is None or (o is not None and o not in sec):
            return 1
        if o is None:
            del db[c][s]
        else:
            del sec[o]
        save()
        return 0
    if args[0] == 'commit':
        with open(log, 'a') as f:
            f.write('uci commit %s\n' % args[1])
        return 1 if args[1] in fail_commit else 0
    return 2

args = [a for a in sys.argv[1:] if a != '-q']
if args[0] == 'batch':
    rc = 0
    for line in sys.stdin.read().splitlines():
        if line.strip():
            rc = one(line.split(' ', 1)) or rc
    sys.exit(rc)
sys.exit(one(args))
'''
STUB_LOG = '#!/bin/sh\necho "%s $*" >>"$LOG"\n%s\nexit 0\n'
HARNESS = ('procd_open_instance() { echo open >>"$LOG"; }\nprocd_set_param() { echo "param $*" >>"$LOG"; }\n'
           'procd_close_instance() { echo close >>"$LOG"; }\nlogger() { shift 2; echo "logger $*" >>"$LOG"; }\n. "$INIT"\nstart_service\n')
BACKUP = {'schema': 1, 'clients': [{'iface': 'ovpnclient2', 'auto': None}, {'iface': 'wgclient1', 'auto': '1'}, {'iface': 'wgclient9', 'auto': '0'}],
          'links': ['K10vpn-client', 'S95vpn-client'], 'up': ['wgclient1'], 'hotplug': True, 'rtp': {'enabled': '1', 'booted': True},
          'rules': ['@rule[3]', 'gone', 'wg_rule'], 'rules_via': {'wg_rule': 'wgclient1', '@rule[3]': 'ovpnclient2', 'gone': 'wgclient1'},
          'lan': ['wgclient1']}
UCI = {'network': {'wgclient1': {'.type': 'interface', 'proto': 'wgclient', 'auto': '0'},
                   'ovpnclient2': {'.type': 'interface', 'proto': 'ovpnclient', 'auto': '0'}, 'lan': {'.type': 'interface'}},
       'route_policy': {'global': {'.type': 'global', 'enabled': '0'}, 'wg_rule': {'.type': 'rule', 'via': 'wgclient1', 'enabled': '0'},
                        '@rule[3]': {'.type': 'rule', 'via': 'wgclient5', 'enabled': '0'}}}
NETRULES = "network.vpn_leak_block=rule\nnetwork.vpn_leak_block.priority='9910'\nnetwork.vpn_block_wgclient1_leak=rule\n"


@unittest.skipUnless(SH, 'sh not installed')
class OrphanedBootService(unittest.TestCase):
    """The installed boot service copy whose module program is gone (firmware upgrade with kept settings, or a forced removal)."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(self.reap_background)  # runs first (LIFO): no orphan loop / deferred reload may write into the dir while it is removed
        self.pgids = []
        self.base = Path(d.name)
        self.conf, self.ram, self.root = self.base / 'conf', self.base / 'ram', self.base / 'root'
        for p in (self.conf, self.ram, self.root):
            p.mkdir()
        self.log = self.base / 'log'
        self.uci_db = self.base / 'uci.json'
        write(self.uci_db, json.dumps(UCI))
        write(self.base / 'uci.py', UCI_STUB)
        write(self.base / 'sysctl', STUB_LOG % ('sysctl', '[ "$1" = "-n" ] && echo 1'))
        write(self.base / 'nft', STUB_LOG % ('nft', 'cat >/dev/null'))
        write(self.base / 'run', STUB_LOG % ('run', ''))
        # a12-83 R82-05: busybox ping through a GL client (the hold until GL's VPN): answers for the devices in $PING_OK
        write(self.base / 'ping', '#!/bin/sh\necho "ping $*" >>"$LOG"\nfor d in $PING_OK; do case " $* " in *" -I $d "*) exit 0 ;; esac; done\nexit 1\n')
        # a12-98 G-03: netifd's ubus (the orphan hold pings and raises GL's VPN only once netifd answers its interface dump)
        write(self.base / 'ubus', '#!/bin/sh\n[ "$1" = -t ] && shift 2\ncase "$2 $3" in "network.interface dump") '
              '[ -e "$NET_DOWN" ] && exit 4; echo \'{"interface": [{"interface": "lan", "up": true}]}\'; exit 0 ;; esac\n'
              'echo "ubus $*" >>"$LOG"\nexit 0\n')
        # GL's vpn-client: `enable` makes the links (a state file), `enabled` reads them
        self.vc_state = self.base / 'vpn-client.enabled'
        write(self.base / 'vpn-client', '#!/bin/sh\necho "vpn-client $*" >>"$LOG"\n'
              'case "$1" in enabled) [ -e "$VC_STATE" ]; exit $? ;; enable) : >"$VC_STATE" ;; esac\nexit 0\n')
        self.hp = self.root / 'etc/hotplug.d/iface/99-vpn-client-tunnel-switch'
        self.hp.parent.mkdir(parents=True)
        # a12-101: `ip` for the stage of a GL client in the orphan loop (no IP_COUNT: no route, no rule = stage 1). With IP_COUNT every
        # `route` call counts; wgclient1 gets its default route from the 5th call and its ip rule from the 9th (the client coming up)
        write(self.base / 'ip', '#!/bin/sh\n[ -n "$IP_COUNT" ] || exit 0\nc=$(cat "$IP_COUNT" 2>/dev/null || echo 0)\n'
              'case "$*" in *route*) c=$((c + 1)); echo $c >"$IP_COUNT"; '
              '[ $c -lt 5 ] || echo "default via 10.0.0.1 dev wgclient1 table 1001 proto static" ;; '
              '*rule*) [ $c -lt 9 ] || echo "6000: from all fwmark 0x1000/0xf000 lookup 1001" ;; esac\nexit 0\n')

    def start(self, mode, backup=BACKUP, lua=None, vc_enabled=1, main_present=False, fail_commit='', ping_ok='wgclient1 ovpnclient2',
              raise_every='60', first='0', late='300', ip_count=''):
        if mode is not None:
            write(self.conf / 'mode.json', json.dumps({'mode': mode}) if mode != '!' else '{"mode": ')
        if backup is not None and not (self.conf / 'gl-backup.json').exists():
            write(self.conf / 'gl-backup.json', backup if isinstance(backup, str) else json.dumps(backup))
        main = self.base / ('ov_main.lua' if main_present else 'absent/ov_main.lua')
        if main_present:
            write(main, '-- present\n')
        env = dict(os.environ, LOG=str(self.log), INIT=str(INIT), OV_CONF=str(self.conf), OV_RAM=str(self.ram), OV_MAIN=str(main),
                   OV_RUN='sh ' + str(self.base / 'run'), OV_SYSCTL='sh ' + str(self.base / 'sysctl'), OV_NFT='sh ' + str(self.base / 'nft'),
                   OV_LUA=lua or LUA or '/nonexistent/lua', OV_UCI='%s %s' % (sys.executable, self.base / 'uci.py'), UCI_DB=str(self.uci_db),
                   UCI_FAIL_COMMIT=fail_commit, OV_GLVPN='sh ' + str(self.base / 'vpn-client'), OV_ROOT=str(self.root), OV_GLBOOT_DELAY='0',
                   VC_STATE=str(self.vc_state), OV_PING='sh ' + str(self.base / 'ping'), PING_OK=ping_ok, OV_ORPHAN_RAISE=raise_every,
                   OV_ORPHAN_STEP='1', OV_UBUS='sh ' + str(self.base / 'ubus'), NET_DOWN=str(self.base / 'net-down'),
                   OV_ORPHAN_FIRST=first, OV_ORPHAN_LATE=late, OV_IP='sh ' + str(self.base / 'ip'), IP_COUNT=ip_count)
        self.env = env
        if vc_enabled == 0:
            write(self.vc_state, '')
        if self.log.exists():
            self.log.unlink()
        # own session: the detached loops/reloads started by the init share its process group, so the cleanup can reap them all
        p = subprocess.Popen([SH, '-c', HARNESS], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=hasattr(os, 'killpg'))
        self.pgids.append(p.pid)
        try:
            out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            raise
        self.assertEqual(p.returncode, 0, err)
        return self.read_log()

    def reap_background(self):
        if not hasattr(os, 'killpg'):
            return
        for pg in self.pgids:
            for _ in range(100):
                try:
                    os.killpg(pg, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    break
                time.sleep(0.05)

    def read_log(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def uci(self):
        return json.loads(self.uci_db.read_text())

    def mode(self):
        return json.loads((self.conf / 'mode.json').read_text())['mode']

    def assert_guard(self, log, why):
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', log)
        self.assertIn('nft -f %s/guard-forward.nft' % self.ram, log)  # a12-106: a file of the RAM dir (GL 4.11 has no /dev/stdin)
        self.assertNotIn('nft -f -', log)
        self.assertEqual(json.loads((self.ram / 'guard.json').read_text())['why'], why)
        self.assertTrue(any('VPN-OWN-235' in x for x in log), log)
        self.assertFalse([x for x in log if x == 'open' or x.startswith('run ')], 'no daemon, no early: the program is gone')

    def wait_log(self, text, seconds=15):
        for _ in range(seconds * 10):
            if any(text in x for x in self.read_log()):
                return self.read_log()
            time.sleep(0.1)
        self.fail('never logged: %s %s' % (text, self.read_log()))

    def assert_no_guard(self, log):
        """No guard of a failed orphan (VPN-OWN-235), no daemon. a12-83 R82-05: the hold until GL's VPN (VPN-OWN-262) may stand - then it
        is lifted (here at once: the stub ping answers through a GL client)."""
        self.assertFalse([x for x in log if x.startswith('run ') or x == 'open'], log)
        self.assertFalse(any('VPN-OWN-235' in x for x in log), log)
        if any('VPN-OWN-262 orphan=hold ' in x for x in log):
            self.wait_log('VPN-OWN-262 orphan=hold-end')
            for _ in range(50):
                if not (self.ram / 'guard.json').exists():
                    break
                time.sleep(0.1)
        else:
            self.assertFalse([x for x in log if x.startswith(('sysctl', 'nft'))], log)
        self.assertFalse((self.ram / 'guard.json').exists())

    def release(self):
        r = subprocess.run([SH, '-c', 'logger() { shift 2; echo "logger $*" >>"$LOG"; }\n. "$INIT"\nhold_release\n'], env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.read_log()

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_the_block_stays_until_gls_vpn_answers(self):
        # a12-83 R82-05 (review -82): GL's VPN service starts only with its boot action - before, the LAN went by GL's rules ~70 s
        # without GL's VPN. The GL clients GL brings up by itself (BACKUP: wgclient1 carries the LAN and was up, ovpnclient2 autostarts).
        # a12-98 G-03 (owner 28.11 ~14:05, ONE rule: never a direct way out): no time limit - the shell raises GL's VPN again and waits.
        log = self.start('on', ping_ok='', raise_every='2')
        self.assertTrue(any('VPN-OWN-262 orphan=hold mode=on devs=ovpnclient2,wgclient1 wait=none' in x for x in log), log)
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', log)
        self.assertEqual(json.loads((self.ram / 'guard.json').read_text())['why'], 'orphan-hold-on')
        self.assertEqual(self.mode(), 'off')  # the return itself is complete (VPN-OWN-234)
        mark = (self.conf / 'orphan-hold').read_text()
        self.assertIn('devs=ovpnclient2 wgclient1\n', mark)  # on flash: a reboot keeps the block
        self.assertIn('mode=on\n', mark)
        log = self.wait_log('orphan=raise mode=on n=2')
        self.assertIn('ubus call network.interface.wgclient1 up', log)
        self.assertIn('ubus call network.interface.ovpnclient2 up', log)
        self.assertIn('vpn-client start', log)
        self.assertFalse(any('orphan=hold-end' in x for x in log), log)  # never released by time
        self.assertTrue((self.ram / 'guard.json').exists())
        log = self.release()  # the owner: /etc/init.d/homensai-ov hold_release
        self.assertTrue(any('orphan=hold-end dev=- why=owner' in x for x in log), log)
        self.assertIn('nft delete table inet homensai_ov_guard', log)
        self.assertFalse((self.conf / 'orphan-hold').exists())
        self.wait_log('why=released')  # the loop sees the mark gone and ends

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_a_gl_client_coming_up_is_never_raised(self):
        # a12-101 (stand -99, the module's hold: the raise every 120 s pushed a GL client that was coming up by itself back to the start):
        # the orphan loop raises only when no GL client went up a stage during the last OV_ORPHAN_RAISE s. The stub ip: wgclient1 gets its
        # default route at the look of w=2 and its ip rule at w=4 (two `route` calls per look: ovpnclient2, wgclient1), ovpnclient2 never.
        # Without the rule the first raise came at w=3; now 3 s after the last progress (w=4) -> w=7.
        log = self.start('on', ping_ok='', raise_every='3', late='0', ip_count=str(self.base / 'ip-count'))
        log = self.wait_log('orphan=raise mode=on n=1')
        self.assertTrue(any('orphan=raise mode=on n=1 waited=7 devs=ovpnclient2,wgclient1' in x for x in log), log)
        self.release()
        self.wait_log('why=released')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_a_gl_client_far_up_gets_the_late_wait(self):
        # a12-101: before the first raise a client that has its route and its rule (stage 3: GL builds its firewall / waits for the answer)
        # gets OV_ORPHAN_LATE s without progress
        write(self.base / 'ip-count', '100')
        log = self.start('on', ping_ok='', raise_every='1', late='5', ip_count=str(self.base / 'ip-count'))
        log = self.wait_log('orphan=raise mode=on n=1')
        self.assertTrue(any('orphan=raise mode=on n=1 waited=5 ' in x for x in log), log)
        self.release()
        self.wait_log('why=released')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_no_orphan_raise_before_the_first_wait(self):
        # a12-101: no raise at all before OV_ORPHAN_FIRST s of the wait (netifd + GL get their fair chance first)
        log = self.start('on', ping_ok='', raise_every='1', first='4')
        log = self.wait_log('orphan=raise mode=on n=1')
        self.assertTrue(any('orphan=raise mode=on n=1 waited=4 ' in x for x in log), log)
        self.release()
        self.wait_log('why=released')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_the_block_comes_back_after_a_reboot_and_waits_for_netifd(self):
        write(self.base / 'net-down', '')  # netifd not ready: no ping, no raise
        log = self.start('on', ping_ok='wgclient1', raise_every='1')
        time.sleep(2.5)
        log = self.read_log()
        self.assertFalse([x for x in log if x.startswith('ping ') or 'orphan=raise' in x], log)
        # the reboot (RAM gone, the loop of the old boot gone): the mode is off, the mark is on flash
        for f in self.ram.iterdir():
            f.unlink()
        log = self.start(None, backup=None, ping_ok='wgclient1')
        self.assertTrue(any('VPN-OWN-262 orphan=hold-boot mode=on devs=ovpnclient2,wgclient1' in x for x in log), log)
        self.assertEqual(json.loads((self.ram / 'guard.json').read_text())['why'], 'orphan-hold-boot')
        self.assertFalse([x for x in log if x == 'open'], 'mode off: no daemon')
        (self.base / 'net-down').unlink()
        log = self.wait_log('orphan=hold-end mode=on dev=wgclient1')
        self.assertFalse((self.conf / 'orphan-hold').exists())
        for _ in range(50):
            if not (self.ram / 'guard.json').exists():
                break
            time.sleep(0.1)
        self.assertFalse((self.ram / 'guard.json').exists())

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_fw3_rules_go_back_and_the_firewall_reloads_after_the_boot(self):
        # a12-98 G-05: S19firewall read the rules still off - one reload after the boot puts them in the kernel
        write(self.base / 'firewall', '#!/bin/sh\necho "firewall $*" >>"$LOG"\n')
        db = json.loads(self.uci_db.read_text())
        db['firewall'] = {'explict_vpn_drop_wan_leaked': {'.type': 'rule', 'enabled': '0'}}
        write(self.uci_db, json.dumps(db))
        write(self.conf / 'gl-neutral/fw-rules', 'explict_vpn_drop_wan_leaked 1\n')
        os.environ['OV_FW'] = 'sh ' + str(self.base / 'firewall')
        try:
            self.start('on')
        finally:
            del os.environ['OV_FW']
        self.assertEqual(self.uci()['firewall']['explict_vpn_drop_wan_leaked']['enabled'], '1')
        self.wait_log('firewall reload')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_the_block_goes_when_a_gl_client_answers(self):
        log = self.start('on', ping_ok='wgclient1')
        log = self.wait_log('VPN-OWN-262 orphan=hold-end')
        self.assertTrue(any('orphan=hold-end mode=on dev=wgclient1 why=confirmed waited=0' in x for x in log), log)
        self.assertTrue([x for x in log if x.startswith('ping ') and '-I wgclient1' in x], log)
        self.assertLess(log.index('vpn-client boot'), log.index([x for x in log if x.startswith('ping ')][0]))  # after GL's boot action

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_no_hold_without_a_gl_vpn_or_with_the_setting_off(self):
        off = dict(BACKUP, clients=[{'iface': 'wgclient1', 'auto': '0'}], up=[], lan=[], rules_via={})
        log = self.start('on', backup=off)
        self.assertFalse([x for x in log if x.startswith(('sysctl', 'nft')) or 'VPN-OWN-262' in x], log)
        self.assertEqual(self.mode(), 'off')
        for f in ('gl-backup.prev.json', 'mode.json'):
            (self.conf / f).unlink()
        write(self.conf / 'settings.json', '{"hold_gl":false,"probe_targets":["9.9.9.9"]}')
        log = self.start('on')
        self.assertFalse([x for x in log if x.startswith(('sysctl', 'nft')) or 'VPN-OWN-262' in x], log)
        self.assertEqual(self.mode(), 'off')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_gl_settings_come_back_from_the_kept_copy(self):
        write(self.conf / 'gl-neutral/network-rules', NETRULES)
        write(self.conf / 'gl-neutral/99-vpn-client-tunnel-switch', 'GL failover\n')
        write(self.conf / 'gl-journal.json', '{"journal": {"phase": "APPLYING"}}')
        log = self.start('on')
        self.assertFalse((self.conf / 'gl-journal.json').exists(), 'the old boot\'s journal is never replayed by a reinstall')
        self.assertTrue((self.conf / 'gl-journal.orphan.json').exists())
        self.assert_no_guard(log)
        u = self.uci()
        self.assertEqual(u['network']['wgclient1']['auto'], '1')
        self.assertNotIn('auto', u['network']['ovpnclient2'], 'an absent option at the copy is deleted again')
        self.assertNotIn('wgclient9', u['network'], 'a client that no longer exists is skipped')
        self.assertEqual(u['route_policy']['wg_rule']['enabled'], '1')
        self.assertEqual(u['route_policy']['@rule[3]']['enabled'], '0', 'a rule that now goes through another client stays as it is')
        self.assertNotIn('gone', u['route_policy'])
        self.assertEqual(u['route_policy']['global']['enabled'], '1')
        self.assertEqual(u['network']['vpn_leak_block'], {'.type': 'rule', 'priority': '9910'})
        self.assertIn('vpn_block_wgclient1_leak', u['network'])
        self.assertFalse((self.conf / 'gl-neutral/network-rules').exists())
        self.assertEqual(self.hp.read_text(), 'GL failover\n')
        self.assertIn('uci commit network', log)
        self.assertIn('uci commit route_policy', log)
        self.assertIn('vpn-client enable', log)
        self.assertEqual(self.mode(), 'off')
        self.assertFalse((self.conf / 'gl-backup.json').exists())
        self.assertTrue((self.conf / 'gl-backup.prev.json').exists())
        self.assertTrue(any('VPN-OWN-234 orphan=gl-returned mode=on' in x for x in log), log)
        for _ in range(50):  # GL's own boot action, once, after this boot (delay 0 in the test)
            if 'vpn-client boot' in self.read_log():
                break
            time.sleep(0.1)
        self.assertIn('vpn-client boot', self.read_log())
        log = self.start(None)  # the next boot: the mode is off - nothing but (a12-108 fw) the kept copy removing itself (VPN-OWN-469)
        self.assertEqual(log, ['logger VPN-OWN-469 fw=service-gone mode=off'])

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_after_a_firmware_upgrade_the_firmware_files_win(self):
        # the new firmware brought GL's hotplug file and the vpn-client links back (they are not kept): never overwritten, never enabled twice
        write(self.conf / 'gl-neutral/99-vpn-client-tunnel-switch', 'old copy\n')
        write(self.hp, 'firmware\n')
        b = dict(BACKUP)
        del b['rules_via']  # a copy without the clients of the rules: exactly the rules that were on
        log = self.start('restoring', backup=b, vc_enabled=0)
        self.assert_no_guard(log)
        self.assertEqual(self.hp.read_text(), 'firmware\n')
        self.assertFalse((self.conf / 'gl-neutral/99-vpn-client-tunnel-switch').exists())
        self.assertFalse([x for x in log if x in ('vpn-client enable', 'vpn-client boot')])
        u = self.uci()
        self.assertEqual((u['route_policy']['wg_rule']['enabled'], u['route_policy']['@rule[3]']['enabled']), ('1', '1'))
        self.assertEqual(self.mode(), 'off')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_a_failed_write_keeps_the_guard_and_the_next_boot_retries(self):
        log = self.start('on', fail_commit='route_policy')
        self.assert_guard(log, 'orphan-on')
        self.assertEqual(self.mode(), 'on')
        self.assertTrue((self.conf / 'gl-backup.json').exists(), 'the copy stays for the next boot')
        (self.ram / 'guard.json').unlink()  # RAM: a reboot
        log = self.start(None)
        self.assert_no_guard(log)
        self.assertEqual(self.mode(), 'off')
        self.assertEqual(self.uci()['route_policy']['global']['enabled'], '1')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_an_unusable_copy_is_the_guard(self):
        for i, bad in enumerate(('{"schema": 1, "clients": ', json.dumps(dict(BACKUP, schema=2)),
                                 json.dumps(dict(BACKUP, clients=[{'iface': 'wgclient1; reboot', 'auto': '1'}])), '[]')):
            with self.subTest(i=i):
                if (self.conf / 'gl-backup.json').exists():
                    (self.conf / 'gl-backup.json').unlink()
                if (self.ram / 'guard.json').exists():
                    (self.ram / 'guard.json').unlink()
                before = self.uci()
                log = self.start('on', backup=bad)
                self.assert_guard(log, 'orphan-on')
                self.assertEqual(self.mode(), 'on')
                self.assertEqual(self.uci(), before, 'nothing written')

    def test_no_copy_with_a_touched_gl_is_the_guard(self):
        for mode in ('on', 'restoring'):
            with self.subTest(mode=mode):
                if (self.ram / 'guard.json').exists():
                    (self.ram / 'guard.json').unlink()
                log = self.start(mode, backup=None)
                self.assert_guard(log, 'orphan-' + mode)
                self.assertEqual(self.mode(), mode)

    def test_no_copy_before_the_hand_off_is_just_off(self):
        # the copy is written before the first change of GL: an interrupted enabling or an unreadable mode without a copy never touched GL
        for mode in ('enabling', '!'):
            with self.subTest(mode=mode):
                log = self.start(mode, backup=None)
                self.assert_no_guard(log)
                self.assertEqual(self.mode(), 'off')
                self.assertTrue(any('VPN-OWN-234 orphan=off' in x for x in log), log)

    def test_without_the_firmware_lua_the_guard(self):
        log = self.start('on', lua='/nonexistent/lua')
        self.assert_guard(log, 'orphan-on')
        self.assertEqual(self.mode(), 'on')

    def test_mode_off_or_missing_starts_nothing(self):
        # integ a12-82: ov_owner (A81-10) is the one truth table - a MISSING mode file is off only without a takeover mark, so the
        # «missing» half runs without the copy of GL (with a copy it is `unknown`: test_a_missing_mode_with_a_copy_returns_gl)
        # a12-108 fw: the program is absent in this class (main_present=False): the kept copy removes itself, nothing else runs
        self.assertEqual(self.start('off'), ['logger VPN-OWN-469 fw=service-gone mode=off'])
        (self.conf / 'mode.json').unlink()
        (self.conf / 'gl-backup.json').unlink()
        self.assertEqual(self.start(None, backup=None), ['logger VPN-OWN-469 fw=service-gone mode=off'])
        self.assertEqual(self.start('off', main_present=True), [])  # the program present and the mode off: nothing at all

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_a_missing_mode_with_a_copy_returns_gl(self):
        # A81-10: a missing mode file with a takeover mark is `unknown` (the module's side), never «never enabled»: the orphan returns GL
        log = self.start(None)
        self.assert_no_guard(log)
        self.assertTrue(any('VPN-OWN-234 orphan=gl-returned mode=unknown' in x for x in log), log)
        self.assertEqual(self.mode(), 'off')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_a_damaged_first_copy_uses_the_second_copy(self):
        # A81-08: two copies of GL; the orphan reads the first complete one and retires both
        write(self.conf / 'gl-backup.json', '{"schema": 1, "clients": ')
        write(self.conf / 'gl-backup.2.json', json.dumps(BACKUP))
        log = self.start('on')
        self.assert_no_guard(log)
        self.assertEqual(self.uci()['network']['wgclient1']['auto'], '1')
        self.assertEqual(self.mode(), 'off')
        self.assertFalse((self.conf / 'gl-backup.json').exists())
        self.assertFalse((self.conf / 'gl-backup.2.json').exists())
        self.assertEqual(json.loads((self.conf / 'gl-backup.prev.json').read_text()), BACKUP)

    def test_only_a_parked_gl_file_without_a_copy_is_the_guard(self):
        # A81-10: GL's parked file is a takeover mark - GL was touched, so no copy means no blind return (the guard), never «off»
        write(self.conf / 'gl-neutral/network-rules', NETRULES)
        log = self.start('enabling', backup=None)
        self.assert_guard(log, 'orphan-enabling')

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_gls_vpn_family_comes_back_from_its_records(self):
        # a12-84: the rest of GL's VPN family the mode took (records in gl-neutral, copy-independent): the flash part goes back before GL
        # boots - the exact init links (a service that ran starts after the boot), the fw3 VPN rules' uci value, the mptun cron file; the
        # kernel records of the boot that is gone are dropped
        g = self.conf / 'gl-neutral'
        write(g / 'services', 'link K50tor\nlink S50tor\nrun tor\nlink S90gone\nlink S1bad;x\n')
        write(g / 'fw-rules', 'explict_vpn_drop_wan_leaked 1\nguest_drop_leaked_dns -\nmissing_drop_leaked_dns 1\n')
        write(g / 'cron/.taken', '')
        write(g / 'cron/etc.aw_arp_scan', '*/1 * * * * . /lib/functions/mptun.sh; get_arp_scan_ret\n')
        write(g / 'cron/root.lines', 'x\n')
        write(g / 'ipt-hooks', 'iptables mangle 1 -A PREROUTING -j VPN_PREROUTING_HOOK\n')
        write(g / 'ipt-fw', 'iptables filter 2 -A zone_wan_output -j zone_wan_dest_DROP\n')
        write(self.root / 'etc/init.d/tor', '#!/bin/sh\necho "tor $*" >>"$LOG"\n', 0o755)
        (self.root / 'etc/rc.d').mkdir(parents=True)
        u = self.uci()
        u['firewall'] = {'explict_vpn_drop_wan_leaked': {'.type': 'rule', 'enabled': '0'}, 'guest_drop_leaked_dns': {'.type': 'rule', 'enabled': '0'}}
        write(self.uci_db, json.dumps(u))
        log = self.start('on')
        self.assert_no_guard(log)
        self.assertTrue(any('VPN-OWN-234 orphan=gl-returned mode=on full=ok' in x for x in log), log)
        self.assertEqual(sorted(os.listdir(str(self.root / 'etc/rc.d'))), ['K50tor', 'S50tor'])
        self.assertEqual(os.readlink(str(self.root / 'etc/rc.d/S50tor')), '../init.d/tor')
        fw = self.uci()['firewall']
        self.assertEqual(fw['explict_vpn_drop_wan_leaked']['enabled'], '1')
        self.assertNotIn('enabled', fw['guest_drop_leaked_dns'], 'an absent option at the take is absent again')
        self.assertNotIn('missing_drop_leaked_dns', fw)
        self.assertIn('get_arp_scan_ret', (self.root / 'etc/gl_crontabs/crontabs.d/aw_arp_scan').read_text())
        self.assertEqual(sorted(os.listdir(str(g))), [])
        self.wait_log('tor start')  # it ran at the hand-off: started after this boot (delay 0 in the test)

    @unittest.skipUnless(LUA, 'Lua 5.1 with cjson absent')
    def test_a_cron_record_cut_before_its_marker_still_comes_back(self):
        # Nano n84 X2: GL's moved mptun cron file without the marker (a power cut of an older build) is given back by its presence
        g = self.conf / 'gl-neutral'
        write(g / 'cron/etc.aw_arp_scan', '*/1 * * * * . /lib/functions/mptun.sh; get_arp_scan_ret\n')
        log = self.start('on')
        self.assert_no_guard(log)
        self.assertIn('get_arp_scan_ret', (self.root / 'etc/gl_crontabs/crontabs.d/aw_arp_scan').read_text())
        self.assertFalse((g / 'cron').exists())

    def test_with_the_program_present_the_normal_start(self):
        log = self.start('on', main_present=True)
        self.assertTrue(log[0].startswith('run ') and log[0].endswith(' early'), log)
        self.assertIn('open', log)
        self.assertEqual(self.mode(), 'on')
        self.assertTrue((self.conf / 'gl-backup.json').exists())


if __name__ == '__main__':
    unittest.main()
