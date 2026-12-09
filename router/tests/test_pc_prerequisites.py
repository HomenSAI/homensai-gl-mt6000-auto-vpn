"""Computer side of the install kit (owner 07.11.2026, install runs 6A/6B): router-test-kit/pc-prerequisites.sh and .ps1.

- In a fake Linux (PATH with only the shell tools the script uses, stub package managers that "install" stub programs) the
  script prints the plan (what, why, from where) before it changes anything, installs the missing tools and the free
  archivers from the system's own package manager only, updates a tool older than the minimum, uses sudo when not root,
  stops with SUDO-PASSWORD-NEEDED when sudo would need a password in a terminal without a prompt, stays READY with one
  encryptor, and says ARCHIVER-MISSING / PC-PREREQUISITES-NOT-READY when neither 7-Zip nor GnuPG can be installed.
- 02-install.sh keeps a router copy of the settings (sysupgrade -b) before opkg runs: 0700/0600, the last 2, a warning and
  no stop when the flash is too full.
- The guide, the AI prompt and ERROR_CODES carry the new step and codes in EN and RU.
- pc-prerequisites.ps1 (only where pwsh exists): -Check changes nothing, the plan names winget ids and official pages, an
  install calls winget with exact ids from the official source, no winget prints the official download pages.
"""
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROUTER = Path(__file__).resolve().parents[1]
REPO = ROUTER.parent
SH = REPO/'router-test-kit/pc-prerequisites.sh'
PS1 = REPO/'router-test-kit/pc-prerequisites.ps1'
INSTALL = REPO/'router-test-kit/02-install.sh'
POSIX = os.name == 'posix' and shutil.which('sh') is not None

# package -> programs it provides, per package manager family
PKGMAP = {
    'apt-get': {'openssh-client': 'ssh scp ssh-keyscan', 'curl': 'curl', 'ca-certificates': '', 'p7zip-full': '7z',
                '7zip': '7z', 'gnupg': 'gpg', 'zip': 'zip unzip', 'unzip': 'unzip', 'coreutils': 'sha256sum',
                'tar': 'tar', 'gzip': 'gzip'},
    'dnf': {'openssh-clients': 'ssh scp ssh-keyscan', 'curl': 'curl', '7zip': '7z', 'p7zip': '', 'p7zip-plugins': '7z',
            'gnupg2': 'gpg', 'zip': 'zip', 'unzip': 'unzip', 'coreutils': 'sha256sum', 'tar': 'tar', 'gzip': 'gzip'},
}
VERSIONS = {'ssh': 'echo "OpenSSH_$(cat "$STATE/ver.ssh" 2>/dev/null || echo 9.2p1) Debian-2, OpenSSL 3.0" >&2',
            'gpg': 'echo "gpg (GnuPG) 2.2.40"', '7z': 'echo "7-Zip [64] 16.02 : Copyright (c) 1999-2016 Igor Pavlov"',
            'curl': 'echo "curl 7.88.1 (x86_64-pc-linux-gnu)"'}

TOOL_STUB = '#!/bin/sh\n%s\nexit 0\n'
PM_STUB = r'''#!/bin/sh
PATH=/usr/bin:/bin
echo "$(basename "$0") $*" >> "$STATE/calls"
mode=install
for a in "$@"; do
  case "$a" in update|makecache) exit 0;; --only-upgrade|upgrade) mode=upgrade;; esac
done
for p in "$@"; do
  case "$p" in -*|install|upgrade) continue;; esac
  case " $FAIL_PKGS " in *" $p "*) echo "E: Unable to locate package $p" >&2; exit 100;; esac
  line=$(grep "^$p=" "$STATE/pkgmap") || { echo "E: no package $p" >&2; exit 100; }
  for t in ${line#*=}; do
    [ "$mode" = upgrade ] && [ -n "$UPGRADE_SSH_TO" ] && [ "$t" = ssh ] && echo "$UPGRADE_SSH_TO" > "$STATE/ver.ssh"
    cp "$STATE/stub.$t" "$BIN/$t" 2>/dev/null || printf '#!/bin/sh\nexit 0\n' > "$BIN/$t"
    chmod 755 "$BIN/$t"
  done
done
exit 0
'''
SUDO_STUB = r'''#!/bin/sh
echo "sudo $*" >> "$STATE/calls"
if [ "$1" = -n ]; then [ "$SUDO_NOPASS" = 1 ]; exit $?; fi
exec "$@"
'''


def write(path, text, mode=0o755):
    path.write_text(text, encoding='utf-8')
    path.chmod(mode)


@unittest.skipUnless(POSIX, 'needs a POSIX shell (runs in Linux CI and in the emulator containers)')
class FakeComputerTests(unittest.TestCase):
    def make(self, pm='apt-get', present=('tar', 'gzip', 'sha256sum'), uid=0, sudo=False, sudo_nopass=True,
             fail=(), ssh_ver=None, upgrade_ssh_to='', verifier=True):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.bin, self.state = root/'bin', root/'state'
        self.bin.mkdir(); self.state.mkdir()
        # sh, dirname, od, dd, wc and base64 are used by pc-verify-usign.sh (the signature checker check)
        for tool in ('sed', 'awk', 'head', 'tr', 'mktemp', 'chmod', 'rm', 'cat', 'env', 'sh', 'dirname', 'od', 'dd', 'wc',
                     'base64'):
            real = shutil.which(tool)
            self.assertTrue(real, tool)
            os.symlink(real, self.bin/tool)
        if verifier:   # python3 with the kit's pyusign.py passes the RFC 8032 self-test: a working signature checker
            os.symlink(shutil.which('python3') or sys.executable, self.bin/'python3')
        write(self.bin/'uname', '#!/bin/sh\ncase "$1" in -m) echo x86_64;; *) echo Linux;; esac\n')
        write(self.bin/'id', '#!/bin/sh\necho %d\n' % uid)
        for tool in ('ssh', 'scp', 'ssh-keyscan', 'curl', '7z', 'gpg', 'zip', 'unzip', 'sha256sum', 'tar', 'gzip'):
            write(self.state/('stub.'+tool), TOOL_STUB % VERSIONS.get(tool, ':'))
        for tool in present:
            shutil.copy(self.state/('stub.'+tool), self.bin/tool)
            (self.bin/tool).chmod(0o755)
        if ssh_ver:
            (self.state/'ver.ssh').write_text(ssh_ver)
        (self.state/'pkgmap').write_text(''.join('%s=%s\n' % kv for kv in PKGMAP['dnf' if pm in ('dnf', 'yum') else 'apt-get'].items()))
        write(self.bin/pm, PM_STUB)
        if sudo:
            write(self.bin/'sudo', SUDO_STUB)
        self.env = {'PATH': str(self.bin), 'STATE': str(self.state), 'BIN': str(self.bin), 'FAIL_PKGS': ' '.join(fail),
                    'SUDO_NOPASS': '1' if sudo_nopass else '0', 'UPGRADE_SSH_TO': upgrade_ssh_to, 'HOME': str(root)}

    def run_script(self, *args):
        shell = shutil.which('sh')
        result = subprocess.run([shell, str(SH)] + list(args), env=self.env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=60)
        self.out = result.stdout + result.stderr
        calls = self.state/'calls'
        self.calls = calls.read_text().splitlines() if calls.exists() else []
        return result.returncode

    def test_bare_debian_gets_everything_from_apt_and_ends_ready(self):
        self.make()
        self.assertEqual(self.run_script(), 0, self.out)
        lines = self.out.splitlines()
        first_run = next(i for i, l in enumerate(lines) if l.startswith('RUN'))
        plan = [l for l in lines[:first_run] if l.startswith('PLAN')]
        self.assertIn('official', plan[0])
        for pkg, why in (('openssh-client', 'connect to the router'), ('curl ca-certificates', 'HTTPS'),
                         ('p7zip-full or 7zip', 'encrypt the router backup'), ('gnupg', 'gpg --symmetric')):
            self.assertTrue(any(pkg in l and why in l for l in plan), (pkg, plan))
        self.assertEqual(self.calls[0], 'apt-get -q update')
        installs = [c for c in self.calls if ' install ' in c]
        self.assertEqual(installs, ['apt-get -q install -y openssh-client', 'apt-get -q install -y curl ca-certificates',
                                    'apt-get -q install -y p7zip-full', 'apt-get -q install -y gnupg', 'apt-get -q install -y zip'])
        self.assertIn('BACKUP-ENCRYPT  7z a -p -mhe=on router-backup.7z router-backup.tar.gz', self.out)
        self.assertIn('BACKUP-ENCRYPT  gpg --symmetric --cipher-algo AES256 router-backup.tar.gz', self.out)
        self.assertIn('OK    7z 16.02 (minimum 9.20)', self.out)
        self.assertTrue(lines[-1] == '== RESULT: READY ==', lines[-1])
        self.assertNotRegex(self.out, r'add-apt-repository|ppa:|curl -k|--insecure')

    def test_check_only_changes_nothing(self):
        self.make()
        self.assertEqual(self.run_script('--check'), 1, self.out)
        self.assertEqual(self.calls, [])
        self.assertIn('PLAN  (--check: nothing changed) install: ssh scp ssh-keyscan download 7z gpg zip unzip', self.out)
        self.assertIn('== RESULT: NOT READY (PC-PREREQUISITES-NOT-READY) ==', self.out)
        self.assertIn('ARCHIVER-MISSING', self.out)

    def test_ready_computer_needs_no_change(self):
        self.make(present=('ssh', 'scp', 'ssh-keyscan', 'curl', 'tar', 'gzip', 'sha256sum', 'gpg', '7z', 'zip', 'unzip'))
        self.assertEqual(self.run_script(), 0, self.out)
        self.assertEqual(self.calls, [])
        self.assertNotIn('PLAN', self.out)

    def test_not_root_uses_sudo(self):
        self.make(uid=1000, sudo=True)
        self.assertEqual(self.run_script(), 0, self.out)
        self.assertIn('sudo -n true', self.calls)
        self.assertTrue(any(c.startswith('sudo env DEBIAN_FRONTEND=noninteractive apt-get -q install -y openssh-client') for c in self.calls), self.calls)
        self.assertIn('sudo will ask for YOUR computer password', self.out)

    def test_sudo_password_in_a_terminal_without_prompt_stops_cleanly(self):
        self.make(uid=1000, sudo=True, sudo_nopass=False)
        self.assertEqual(self.run_script(), 1, self.out)
        self.assertIn('SUDO-PASSWORD-NEEDED', self.out)
        self.assertFalse([c for c in self.calls if 'apt-get' in c], self.calls)

    def test_not_root_without_sudo_says_how(self):
        self.make(uid=1000)
        self.assertEqual(self.run_script(), 1, self.out)
        self.assertIn('FIX   run this script as root or install sudo', self.out)
        self.assertEqual(self.calls, [])

    def test_ssh_older_than_minimum_is_updated(self):
        self.make(present=('ssh', 'scp', 'ssh-keyscan', 'curl', 'tar', 'gzip', 'sha256sum', 'gpg', '7z', 'zip', 'unzip'),
                  ssh_ver='6.6p1', upgrade_ssh_to='9.2p1')
        self.assertEqual(self.run_script(), 0, self.out)
        self.assertIn('OLD   ssh 6.6p1 is older than the minimum 7.6', self.out)
        self.assertIn('PLAN  upgrade openssh-client - for ssh', self.out)
        self.assertIn('apt-get -q install -y --only-upgrade openssh-client', self.calls)
        self.assertIn('OK    ssh 9.2p1 (minimum 7.6)', self.out)

    def test_ssh_that_stays_too_old_is_not_ready(self):
        self.make(present=('ssh', 'scp', 'ssh-keyscan', 'curl', 'tar', 'gzip', 'sha256sum', 'gpg', '7z'), ssh_ver='6.6p1')
        self.assertEqual(self.run_script(), 1, self.out)
        self.assertIn('FIX   ssh:', self.out)

    def test_7zip_missing_from_repositories_gnupg_is_enough(self):
        self.make(fail=('p7zip-full', '7zip'))
        self.assertEqual(self.run_script(), 0, self.out)
        self.assertIn('apt-get -q install -y 7zip', self.calls)   # the second candidate was tried
        self.assertIn('WARN  7z not available', self.out)
        self.assertIn('== RESULT: READY ==', self.out)

    def test_no_encryptor_at_all_is_archiver_missing(self):
        self.make(fail=('p7zip-full', '7zip', 'gnupg'))
        self.assertEqual(self.run_script(), 1, self.out)
        self.assertIn('FIX   ARCHIVER-MISSING', self.out)
        self.assertIn('== RESULT: NOT READY (PC-PREREQUISITES-NOT-READY) ==', self.out)

    def test_dnf_names(self):
        self.make(pm='dnf')
        self.assertEqual(self.run_script(), 0, self.out)
        installs = [c for c in self.calls if ' install ' in c]
        self.assertEqual(installs[:4], ['dnf install -y openssh-clients', 'dnf install -y curl', 'dnf install -y 7zip', 'dnf install -y gnupg2'])
        self.assertIn('/etc/yum.repos.d', self.out)

    def test_missing_signature_checker_gets_openssl_from_apt(self):
        real = shutil.which('openssl')
        if not real:
            self.skipTest('no openssl here')
        # The stub hands over to this machine's openssl; the script rightly accepts only OpenSSL 3.0+ (raw Ed25519 verify).
        # On OpenSSL 1.1 (Debian 11 test image) "installed, still MISS" is the correct answer, not this test's premise.
        version = subprocess.run([real, 'version'], capture_output=True, text=True).stdout.split()
        if len(version) < 2 or not version[1][:1].isdigit() or int(version[1].split('.')[0]) < 3:
            self.skipTest('openssl here is %s, the premise needs 3.0+' % ' '.join(version[:2]))
        self.make(present=('ssh', 'scp', 'ssh-keyscan', 'curl', 'tar', 'gzip', 'sha256sum', 'gpg', '7z', 'zip', 'unzip'),
                  verifier=False)
        (self.state/'stub.openssl').write_text('#!/bin/sh\nexec %s "$@"\n' % real)
        with open(self.state/'pkgmap', 'a') as handle:
            handle.write('openssl=openssl\n')
        self.assertEqual(self.run_script(), 0, self.out)
        self.assertIn('MISS  verify (minimum 3.0) - check the usign signature', self.out)
        self.assertIn('PLAN  install openssl - for verify', self.out)
        self.assertIn('apt-get -q install -y openssl', self.calls)
        self.assertRegex(self.out, r'OK    verify [0-9.]+ \(minimum 3.0\)')

    def test_no_package_manager(self):
        self.make()
        (self.bin/'apt-get').unlink()
        self.assertEqual(self.run_script(), 1, self.out)
        self.assertIn('FIX   no known package manager', self.out)


def preinstall_function():
    text = INSTALL.read_text(encoding='utf-8')
    start = text.index('PREBACKUP_DIR=')
    end = text.index('\npreinstall_backup\n', start)
    return text[start:end] + '\npreinstall_backup\n'


@unittest.skipUnless(POSIX, 'needs a POSIX shell')
class RouterCopyTests(unittest.TestCase):
    def run_backup(self, free_kb=50000, works=True, runs=1):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root = Path(tmp.name); bin_ = root/'bin'; bin_.mkdir()
        payload = root/'payload'; (payload/'etc/config').mkdir(parents=True); (payload/'etc/config/network').write_text('x')
        write(bin_/'sysupgrade', '#!/bin/sh\n[ "$1" = -b ] || exit 1\n%s\n' % (
            'tar -czf "$2" -C "%s" etc' % payload if works else 'echo broken > "$2"'))
        write(bin_/'df', '#!/bin/sh\necho "Filesystem 1K-blocks Used Available Use%% Mounted"\necho "overlay 100 0 %d 0%% /"\n' % free_kb)
        env = dict(os.environ, PATH=str(bin_)+':/usr/bin:/bin', HOMENSAI_PREBACKUP_DIR=str(root/'root/homensai-preinstall'))
        out = ''
        for i in range(runs):
            r = subprocess.run(['sh', '-c', 'date() { echo 2026110%d-00000%d; }\n' % (i, i) + preinstall_function()],
                               env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            out += r.stdout
        return out, root/'root/homensai-preinstall'

    def test_copy_saved_private_and_listed(self):
        out, folder = self.run_backup()
        files = list(folder.glob('backup-*.tar.gz'))
        self.assertEqual(len(files), 1)
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(files[0].stat().st_mode), 0o600)
        self.assertIn('PREINSTALL-BACKUP-SAVED: ' + str(files[0]), out)
        self.assertIn('sysupgrade -r %s && reboot' % files[0], out)

    def test_only_the_last_two_are_kept(self):
        out, folder = self.run_backup(runs=3)
        self.assertEqual(len(list(folder.glob('backup-*.tar.gz'))), 2)

    def test_too_little_flash_warns_and_continues(self):
        out, folder = self.run_backup(free_kb=500)
        self.assertIn('WARNING: PREINSTALL-BACKUP-SKIPPED: only 500 KiB free flash', out)
        self.assertFalse(folder.exists())

    def test_broken_archive_is_removed(self):
        out, folder = self.run_backup(works=False)
        self.assertIn('WARNING: PREINSTALL-BACKUP-FAILED', out)
        self.assertEqual(list(folder.glob('backup-*')), [])


class WiringTests(unittest.TestCase):
    def test_install_script_makes_the_copy_before_opkg(self):
        text = INSTALL.read_text(encoding='utf-8')
        self.assertLess(text.index('\npreinstall_backup\n'), text.index('opkg install "$IPK"'))
        self.assertIn('PREBACKUP_DIR=${HOMENSAI_PREBACKUP_DIR:-/root/homensai-preinstall}', text)

    def test_scripts_are_safe_by_construction(self):
        sh = SH.read_text(encoding='utf-8')
        self.assertIn('set -eu', sh)
        self.assertIn("trap 'rm -rf \"$WORK\"' EXIT", sh)
        self.assertNotRegex(sh, r'\beval\b|curl[^\n]*\|\s*(sh|bash)|wget[^\n]*\|\s*(sh|bash)|--insecure|curl -k')
        ps = PS1.read_text(encoding='utf-8')
        self.assertIn('Set-StrictMode -Version Latest', ps)
        self.assertIn("$ErrorActionPreference = 'Stop'", ps)
        self.assertNotRegex(ps, r'Invoke-Expression|\biex\b|DownloadString|Set-ExecutionPolicy')
        self.assertIn("'--id', $k, '--exact', '--source', 'winget'", ps)

    def test_guide_prompt_and_codes(self):
        for lang in ('en', 'ru'):
            guide = (REPO/('docs/INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            prompt = (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            self.assertIn('## 0. ' + ('Computer preparation' if lang == 'en' else 'Компьютер: подготовка'), guide)
            for text in (guide, prompt):
                for needle in ('sh router-test-kit/pc-prerequisites.sh', 'pc-prerequisites.ps1', '== RESULT: READY ==',
                               "--proto '=https'", 'tar -xzf source.tar.gz --strip-components=1',
                               'apt-get install -y curl ca-certificates', '--symmetric --cipher-algo AES256',
                               'SUDO-PASSWORD-NEEDED', '/root/homensai-preinstall'):
                    self.assertIn(needle, text, (lang, needle))
            for needle in ('7z t router-backup.7z', '7z a -p -mhe=on router-backup.7z', 'gpg --symmetric --cipher-algo AES256', 'sysupgrade -r /root/homensai-preinstall/backup-DATE.tar.gz && reboot',
                           'tar -tzf /root/homensai-preinstall/backup-DATE.tar.gz', 'PREINSTALL-BACKUP-SAVED',
                           'PC-PREREQUISITES-NOT-READY', 'ARCHIVER-MISSING', '7zip.7zip', 'Git.Git',
                           '/releases/download/TAG/'):
                self.assertIn(needle, guide, (lang, needle))
            self.assertLess(guide.index('## 0. '), guide.index('## 1. '))
            self.assertIn('PC-PREREQUISITES-NOT-READY', prompt)
        codes = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        for code in ('PC-PREREQUISITES-NOT-READY', 'ARCHIVER-MISSING', 'SUDO-PASSWORD-NEEDED', 'PREINSTALL-BACKUP-SAVED',
                     'PREINSTALL-BACKUP-SKIPPED', 'PREINSTALL-BACKUP-FAILED'):
            self.assertIn('## '+code+'\n', codes, code)
        lazy = (REPO/'qa/export_lazy_titles.js').read_text(encoding='utf-8')
        self.assertIn('PC-PREREQUISITES-|ARCHIVER-MISSING|SUDO-PASSWORD-NEEDED|PREINSTALL-BACKUP-', lazy)

    def test_every_code_the_scripts_print_is_documented(self):
        codes = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        for path in (SH, PS1, INSTALL):
            for code in set(re.findall(r'\b(PC-PREREQUISITES-NOT-READY|ARCHIVER-MISSING|SUDO-PASSWORD-NEEDED|PREINSTALL-BACKUP-[A-Z]+)\b',
                                       path.read_text(encoding='utf-8'))):
                self.assertIn('## '+code+'\n', codes, (path.name, code))


PWSH = shutil.which('pwsh') or shutil.which('pwsh.exe')


@unittest.skipUnless(PWSH and os.name == 'nt', 'pwsh on Windows only (the script calls winget and Windows paths)')
class WindowsScriptTests(unittest.TestCase):
    def run_ps(self, *args, winget=True):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root = Path(tmp.name); pf = root/'pf'; pf.mkdir(); fake = root/'fakebin'; fake.mkdir()
        log = root/'winget.log'
        if winget:
            # a fake winget: logs its arguments and "installs" 7-Zip and Git into the fake Program Files
            (fake/'winget.cmd').write_text(
                '@echo off\r\necho %*>>"{log}"\r\n'
                'echo %* | findstr /c:"7zip.7zip" >nul && (mkdir "{pf}\\7-Zip" 2>nul & echo x>"{pf}\\7-Zip\\7z.exe")\r\n'
                'echo %* | findstr /c:"Git.Git" >nul && (mkdir "{pf}\\Git\\bin" 2>nul & mkdir "{pf}\\Git\\usr\\bin" 2>nul & echo x>"{pf}\\Git\\bin\\bash.exe" & echo x>"{pf}\\Git\\usr\\bin\\gpg.exe")\r\n'
                'exit /b 0\r\n'.format(log=log, pf=pf), encoding='ascii')
        sysroot = os.environ.get('SystemRoot', r'C:\Windows')
        env = {k: v for k, v in os.environ.items() if k.upper() not in ('PROGRAMFILES', 'PATH')}
        env.update(ProgramFiles=str(pf), PATH=str(fake)+';'+sysroot+r'\System32;'+str(Path(PWSH).parent))
        r = subprocess.run([PWSH, '-NoProfile', '-NonInteractive', '-File', str(PS1), '-ProgramFilesRoot', str(pf)] + list(args), env=env,
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        return r.returncode, r.stdout + r.stderr, (log.read_text() if log.exists() else '')

    def test_check_changes_nothing_and_names_the_official_packages(self):
        rc, out, log = self.run_ps('-Check')
        self.assertEqual(log, '')
        self.assertIn('winget id 7zip.7zip', out)
        self.assertIn('https://www.7-zip.org/download.html', out)
        self.assertIn('winget id Git.Git', out)

    def test_install_uses_exact_ids_from_the_official_source(self):
        rc, out, log = self.run_ps()
        self.assertIn('install --id 7zip.7zip --exact --source winget --silent', log)
        self.assertIn('install --id Git.Git --exact --source winget --silent', log)
        plan = out.index('PLAN  from the official winget source'); run = out.index('RUN   winget')
        self.assertLess(plan, run)
        self.assertIn('BACKUP-ENCRYPT  & "', out)
        self.assertIn('7-Zip\\7z.exe" a -p -mhe=on router-backup.7z', out)

    def test_without_winget_official_pages(self):
        rc, out, log = self.run_ps(winget=False)
        self.assertIn('winget is not available', out)
        self.assertIn('https://git-scm.com/download/win', out)


if __name__ == '__main__':
    unittest.main()
