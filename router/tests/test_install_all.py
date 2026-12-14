"""One-command install (owner 07.11.2026; security review 08.11.2026): router-test-kit/install-all.sh, install-all.ps1,
pc-verify-usign.sh, scripts/signing/kit_sums.py.

- pc-verify-usign.sh accepts a good usign signature, rejects a changed file, a signature of another key and junk, and
  trusts a tool only after the RFC 8032 self-test (a fake "openssl" that says yes to everything is skipped).
- install-all.sh trusts only the key whose fingerprint the person typed (--fingerprint, finding 1): the signed kit list
  must verify with it and every kit file must match the list (KIT-MODIFIED); package, chain head and list are signed by
  that key. It refuses bad input including line breaks (finding 13), a second assignment of a pinned value (finding 5),
  --allow-unsigned, and tells a missing release file (404) from a failed download (finding 2).
- Host key (finding 3): the offered key is never printed inside a ready command; --hostkey is compared with the network
  and with the saved key. Backup (finding 4): without a terminal nothing is saved, the person runs --backup-only.
- Router output reaches the terminal without escape sequences (finding 8); router packages need a router whose opkg
  checks feed signatures (finding 10); a full fake-router run ends INSTALLED.
The full flow against a real OpenWrt userland runs in the emulator (private install runs 6A/6B).
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROUTER = Path(__file__).resolve().parents[1]
REPO = ROUTER.parent
KIT = REPO/'router-test-kit'
SH = KIT/'install-all.sh'
PS1 = KIT/'install-all.ps1'
VERIFY = KIT/'pc-verify-usign.sh'
POSIX = os.name == 'posix' and shutil.which('sh') is not None
sys.path.insert(0, str(REPO/'qa'))
sys.path.insert(0, str(REPO/'scripts/signing'))
import kit_sums  # noqa: E402
import lab_release  # noqa: E402  (qa/lab_release.py: lab-signed fixture, never real keys)
import usign_format  # noqa: E402

PACKAGE = 'homensai-auto-vpn_%s_all.ipk'
OFFERED = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPGRpngFvCYaX91vZ3rfA9HmTeEVa4ooDPLWj21xn7Cb'
OTHER = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHf6c4P5pXb8Y4pRZ0o9kXz7d6YmMmM3c3bQyqC0KJmA'
PUBLISHED_MAIN = 'af551e8dadc9a871670704f85db928788d173773a5770de225098de33d094add'

# A fake router behind fake ssh/scp/ssh-keyscan/ssh-keygen (only for the computer-side logic of install-all.sh).
FAKE_SSH = r'''#!/bin/sh
for last; do :; done
case " $* " in *" -O exit "*) exit 0;; esac
echo "$last" >> "$STATE/ssh.log"
case "$last" in
  true) cp "$3" "$STATE/ssh_config" 2>/dev/null; [ "${LOGIN:-ok}" = ok ];;
  *"ubus call system board"*) printf 'glinet,mt3000-snand\033]0;owned\007\033[31m 4.11.0\n';;
  *"opkg status homensai-auto-vpn"*) cat "$STATE/installed" 2>/dev/null; :;;
  "sha256sum /tmp/"*) echo "$PKG_SHA  /tmp/x";;
  "sh /tmp/00-prerequisites.sh")
    if [ -f "$STATE/pkgs" ]; then echo "== RESULT: READY =="; else
      echo "FAIL  dependency python3 missing"; echo "FIX   opkg update && opkg install python3 "; echo "== RESULT: NOT READY =="; fi;;
  *check_signature*) [ "${FEEDS_SIGNED:-1}" = 1 ];;
  *distfeeds*) exit 1;;
  "opkg update >/dev/null && opkg install python3"*) touch "$STATE/pkgs"; echo "Configuring python3.";;
  "sh /tmp/01-preflight.sh") echo "== RESULT: READY to continue ==";;
  "sh /tmp/02-install.sh /tmp/"*) echo "PREINSTALL-BACKUP-SAVED: /root/homensai-preinstall/backup-1.tar.gz"; echo "opkg exit code: 0"
    v=${last##*/homensai-auto-vpn_}; echo "${INSTALLED_AS:-${v%_all.ipk}}" > "$STATE/installed";;
  "sh /tmp/03-verify.sh wait") echo "PASS  one monitor process"; echo "== RESULT: PASS ==";;
  *) echo "unexpected: $last" >&2; exit 99;;
esac
'''
FAKE_SCP = '#!/bin/sh\necho "scp $*" >> "$STATE/scp.log"\nexit 0\n'
FAKE_KEYSCAN = '#!/bin/sh\necho "keyscan $*" >> "$STATE/keyscan.log"\n[ -n "$OFFER" ] || exit 1\necho "# comment line"\necho "router $OFFER"\n'
FAKE_KEYGEN = r'''#!/bin/sh
if [ "$1" = -F ]; then grep -F "$2 " "$4" 2>/dev/null | while read -r h t k; do [ "$h" = "$2" ] && echo "$h $t $k"; done; exit 0; fi
if [ "$1" = -lf ]; then echo "256 SHA256:FAKEFINGERPRINT router (ED25519)"; exit 0; fi
exit 1
'''


def kit_version():
    return re.search(r'(?m)^EXPECTED_VERSION=(.*)$', (KIT/'02-install.sh').read_text(encoding='utf-8')).group(1).strip()


def write(path, text, mode=0o755):
    path.write_text(text, encoding='utf-8')
    path.chmod(mode)


@unittest.skipUnless(POSIX, 'needs a POSIX shell (Linux CI, emulator containers)')
class VerifierTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.secret = usign_format.SecretKey.generate()
        self.data = os.urandom(70000)
        (self.root/'f').write_bytes(self.data)
        (self.root/'f.sig').write_bytes(self.secret.sign_file(self.data))
        (self.root/'k.pub').write_bytes(self.secret.public_file('t'))

    def verify(self, *names, path=None):
        env = dict(os.environ)
        if path is not None:
            env['PATH'] = path
        r = subprocess.run(['sh', str(VERIFY)] + [str(self.root/n) for n in names], env=env, capture_output=True,
                           text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def test_good_changed_foreign_junk(self):
        rc, out = self.verify('f', 'f.sig', 'k.pub')
        self.assertEqual(rc, 0, out); self.assertIn('SIGNATURE-OK', out)
        changed = bytearray(self.data); changed[100] ^= 1
        (self.root/'g').write_bytes(bytes(changed))
        rc, out = self.verify('g', 'f.sig', 'k.pub')
        self.assertEqual(rc, 1, out); self.assertIn('SIGNATURE-INVALID', out)
        other = usign_format.SecretKey.generate()
        (self.root/'o.sig').write_bytes(other.sign_file(self.data))
        rc, out = self.verify('f', 'o.sig', 'k.pub')
        self.assertEqual(rc, 1, out); self.assertIn('expected key', out)
        (self.root/'j.sig').write_text('untrusted comment: x\nnot base64 !\n')
        rc, out = self.verify('f', 'j.sig', 'k.pub')
        self.assertEqual(rc, 3, out)

    def test_a_tool_that_says_yes_to_everything_is_not_trusted(self):
        fake = self.root/'bin'; fake.mkdir()
        for tool in ('sh', 'sed', 'tr', 'od', 'dd', 'wc', 'mktemp', 'rm', 'cat', 'base64', 'dirname', 'basename'):
            os.symlink(shutil.which(tool), fake/tool)
        write(fake/'openssl', '#!/bin/sh\nexit 0\n')
        write(fake/'signify', '#!/bin/sh\nexit 0\n')
        rc, out = self.verify('f', 'f.sig', 'k.pub', path=str(fake))
        self.assertEqual(rc, 2, out)
        self.assertIn('SIGNATURE-TOOL-MISSING', out)


class KitSumsTests(unittest.TestCase):
    def test_fill_needs_exactly_one_line(self):
        text = b'#!/bin/sh\nEXPECTED_SHA=' + b'0'*64 + b'\nEXPECTED_SIZE=0\n'
        filled = kit_sums.fill_installer(text, 'ab'*32, 12)
        self.assertIn(b'EXPECTED_SHA=' + b'ab'*32 + b'\nEXPECTED_SIZE=12\n', filled)
        with self.assertRaises(ValueError):
            kit_sums.fill_installer(text + b'EXPECTED_SHA=' + b'1'*64 + b'\n', 'ab'*32, 12)

    def test_build_covers_the_kit_and_keys_and_parses_strictly(self):
        files = {name: name.encode() for name in kit_sums.KIT_FILES}
        files[kit_sums.KEY_DIR+'/701cdf098a0f849f'] = b'k'
        files[kit_sums.KEY_DIR+'/README'] = b'not a key'
        sums = kit_sums.parse(kit_sums.build(files))
        self.assertEqual(set(sums), set(kit_sums.KIT_FILES) | {kit_sums.KEY_DIR+'/701cdf098a0f849f'})
        for bad in (b'x'*64 + b'  a\n', b'0'*64 + b'  ../etc/passwd\n', b'0'*64 + b'  /abs\n'):
            with self.assertRaises(ValueError):
                kit_sums.parse(bad)
        with self.assertRaises(ValueError):
            kit_sums.build({})

    @unittest.skipUnless(shutil.which('git') and (REPO/'.git').exists(), 'needs the git checkout')
    def test_build_from_git_lists_this_kit(self):
        try:
            head = subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                  check=True).stdout.strip()
            sums = kit_sums.parse(kit_sums.build_from_git(REPO, head, 'ab'*32, 5))
        except (subprocess.CalledProcessError, ValueError) as error:
            self.skipTest('HEAD has no complete kit yet: %s' % error)
        self.assertIn('router-test-kit/install-all.sh', sums)


@unittest.skipUnless(POSIX, 'needs a POSIX shell (Linux CI, emulator containers)')
class InstallAllTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.version = kit_version()
        self.tag = 'v' + self.version.rsplit('-', 1)[0]
        self.name = PACKAGE % self.version
        self.ipk = self.root/'build'/self.name
        self.ipk.parent.mkdir()
        self.ipk.write_bytes(os.urandom(50000))
        self.secret = usign_format.SecretKey.generate()
        self.fp = lab_release.fingerprint(lab_release.key_text(self.secret))
        self.lab = self.root/'lab'
        lab_release.sign_release(self.ipk, self.lab, self.secret)
        self.src = self.root/'src'
        self.kit = self.src/'router-test-kit'
        shutil.copytree(KIT, self.kit)
        shutil.copytree(REPO/'scripts/signing', self.src/'scripts/signing', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(REPO/kit_sums.KEY_DIR, self.src/kit_sums.KEY_DIR)
        for name in kit_sums.KIT_FILES:            # the documents of the kit list (REVIEW-2 N-3)
            if name.startswith('docs/'):
                (self.src/name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(REPO/name, self.src/name)
        data = self.ipk.read_bytes()
        self.changes = lab_release.patch_kit(self.kit, self.secret, hashlib.sha256(data).hexdigest(), len(data), self.version)
        lab_release.sign_kit(self.src, self.lab, self.secret, self.version)
        self.release = self.lab/'release'
        self.work = self.root/'work'; self.work.mkdir()
        self.home = self.root/'home'; self.home.mkdir()
        self.state = self.root/'state'; self.state.mkdir()
        self.fake = None

    def fake_router(self, **env):
        self.fake = self.root/'fakebin'; self.fake.mkdir(exist_ok=True)
        write(self.fake/'ssh', FAKE_SSH); write(self.fake/'scp', FAKE_SCP)
        write(self.fake/'ssh-keyscan', FAKE_KEYSCAN); write(self.fake/'ssh-keygen', FAKE_KEYGEN)
        self.fake_env = dict(env, PKG_SHA=hashlib.sha256(self.ipk.read_bytes()).hexdigest())

    def run_kit(self, *args, fingerprint=True, extra_env=None, tag=True, skip_pc=True):
        cmd = ['sh', str(self.kit/'install-all.sh')] + (['--skip-pc-prerequisites'] if skip_pc else [])
        if fingerprint:
            cmd += ['--fingerprint', self.fp]
        if tag:
            cmd += ['--tag', self.tag]
        env = dict(os.environ, HOME=str(self.home), STATE=str(self.state))
        if self.fake is not None:
            env['PATH'] = str(self.fake) + os.pathsep + env['PATH']
            env.update(self.fake_env)
        env.update(extra_env or {})
        r = subprocess.run(cmd + list(args), cwd=str(self.work), env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout + r.stderr

    def check(self, *args):
        return self.run_kit('--check', '--from-dir', str(self.release), *args)

    # -- trust root (finding 1) ----------------------------------------------------------------------------------------
    def test_lab_release_checks_out(self):
        self.assertEqual(len(self.changes), 4, self.changes)
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn('has your fingerprint %s' % self.fp, out)
        self.assertRegex(out, r'PASS  the kit list is signed by your key and all \d+ kit files match it')
        self.assertIn('PASS  package and chain head signed by key %s' % self.secret.key_id.hex(), out)
        self.assertIn('== RESULT: CHECKED', out)

    def test_fingerprint_is_required(self):
        rc, out = self.run_kit('--check', '--from-dir', str(self.release), fingerprint=False)
        self.assertEqual(rc, 2, out); self.assertIn('STOP: FINGERPRINT-NEEDED', out)

    def test_a_fingerprint_that_is_not_a_kit_key(self):
        rc, out = self.run_kit('--check', '--from-dir', str(self.release), '--fingerprint', PUBLISHED_MAIN, fingerprint=False)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: KIT-KEYS-MISMATCH', out)

    def test_a_kit_file_changed_after_signing(self):
        with open(self.kit/'00-prerequisites.sh', 'a') as handle:
            handle.write('\n# changed\n')
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn('STOP: KIT-MODIFIED: router-test-kit/00-prerequisites.sh differs', out)

    def test_a_changed_key_file_is_noticed(self):
        key = self.src/kit_sums.KEY_DIR/'701cdf098a0f849f'
        key.write_bytes(key.read_bytes() + b'\n')
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: KIT-MODIFIED', out)

    def test_kit_list_of_another_key_or_changed(self):
        sums = self.release/kit_sums.asset_name(self.version)
        other = usign_format.SecretKey.generate()
        Path(str(sums)+'.sig').write_bytes(other.sign_file(sums.read_bytes()))
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: SIGNATURE-KEY-UNTRUSTED', out)
        Path(str(sums)+'.sig').write_bytes(self.secret.sign_file(sums.read_bytes()))
        sums.write_bytes(sums.read_bytes().replace(b'router-test-kit/00-prerequisites.sh', b'router-test-kit/00-prerequisites.sx'))
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: SIGNATURE-INVALID', out)

    # -- release files -------------------------------------------------------------------------------------------------
    def test_changed_package_is_deleted(self):
        data = bytearray(self.ipk.read_bytes()); data[10] ^= 1
        (self.release/self.name).write_bytes(bytes(data))
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: PACKAGE-HASH-MISMATCH', out)
        self.assertFalse((self.work/('release-'+self.tag)/self.name).exists())

    def test_wrong_or_foreign_package_signature(self):
        (self.release/(self.name+'.sig')).write_bytes(self.secret.sign_file(b'another file'))
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: SIGNATURE-INVALID', out)
        other = usign_format.SecretKey.generate()
        (self.release/(self.name+'.sig')).write_bytes(other.sign_file(self.ipk.read_bytes()))
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: SIGNATURE-KEY-UNTRUSTED', out)

    def test_chain_head_of_another_package(self):
        other = self.root/'other'/self.name
        other.parent.mkdir(); other.write_bytes(b'x'*50000)
        lab_release.sign_release(other, self.root/'other-lab', self.secret)
        shutil.copy(self.root/'other-lab/release/CHAIN.jsonl', self.release/'CHAIN.jsonl')
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: CHAIN-HEAD-MISMATCH', out)

    def test_missing_signature_and_no_allow_unsigned(self):
        (self.release/(self.name+'.sig')).unlink()
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: SIGNATURE-MISSING', out)
        rc, out = self.check('--allow-unsigned')
        self.assertEqual(rc, 2, out); self.assertIn('STOP: INSTALL-USAGE: install-all.sh installs only releases with a signed kit list', out)

    def test_404_and_other_download_errors_differ(self):
        self.fake_router()
        write(self.fake/'curl', '#!/bin/sh\nprintf %s "$CODE"\nexit 22\n')
        rc, out = self.run_kit('--check', extra_env={'CODE': '404'})
        self.assertEqual(rc, 1, out); self.assertIn('STOP: SIGNATURE-MISSING', out)
        rc, out = self.run_kit('--check', extra_env={'CODE': '503'})
        self.assertEqual(rc, 1, out); self.assertIn('STOP: DOWNLOAD-FAILED', out)

    # -- kit values (finding 5) and input (finding 13) -----------------------------------------------------------------
    def test_second_assignment_of_a_pinned_value(self):
        with open(self.kit/'02-install.sh', 'a') as handle:
            handle.write("TRUSTED_KEYS='0123456789abcdef:RWRwHN8Jig+En4PPtK6DnWPE5dVwJZ8fsPcPErBJJkvJb08SqPKov3x3'\n")
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: KIT-INCOMPLETE: 02-install.sh must set TRUSTED_KEYS exactly once', out)

    def test_tag_of_another_release_and_unreleased_kit(self):
        rc, out = self.check('--tag', 'v9.9.9')
        self.assertEqual(rc, 1, out); self.assertIn('STOP: KIT-TAG-MISMATCH', out)
        r = subprocess.run(['sh', str(SH), '--skip-pc-prerequisites', '--check', '--fingerprint', PUBLISHED_MAIN, '--tag', self.tag],
                           cwd=str(self.work), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        out = r.stdout + r.stderr
        # This half is an online test: the repository kit first downloads the PUBLISHED signed kit list of its tag from
        # GitHub (curl, internet) and only then finds the package unavailable. Offline (no curl: PC-PREREQUISITES-NOT-READY;
        # no network: DOWNLOAD-FAILED, e.g. the --network none CI container) that documented answer comes first, so it
        # is reported as a skip with the reason instead of a false failure (08.11.2026). The tag check above always runs.
        if 'STOP: DOWNLOAD-FAILED' in out or 'STOP: PC-PREREQUISITES-NOT-READY: curl' in out:
            self.skipTest('needs curl and the internet (the published kit list is downloaded before KIT-UNAVAILABLE)')
        self.assertEqual(r.returncode, 1, out); self.assertIn('STOP: KIT-UNAVAILABLE', out)

    def test_bad_input_is_refused(self):
        for args in (['--router', '1.2.3.4;reboot'], ['--router', '300.1.1.1'], ['--router', '-oProxyCommand=x'],
                     ['--router', '192.168.8.1\nx'], ['--router', '192.168.8.1', '--port', '0'],
                     ['--router', '192.168.8.1', '--tag', 'v1;x'], ['--router', '192.168.8.1', '--tag', 'v1.2.3\nv1.2.3'],
                     ['--router', '192.168.8.1', '--hostkey', 'ssh-ed25519 AAAA; rm'],
                     ['--router', '192.168.8.1', '--hostkey', OFFERED + '\n' + OTHER],
                     ['--router', '192.168.8.1', '--fingerprint', self.fp + '\n' + self.fp],
                     ['--router', '192.168.8.1', '--fingerprint', 'xyz'], ['--router'], ['--bogus']):
            rc, out = self.run_kit(*args)
            self.assertEqual(rc, 2, (args, out)); self.assertIn('STOP: INSTALL-USAGE', out, args)

    def test_tag_is_required(self):
        rc, out = self.run_kit('--check', '--from-dir', str(self.release), tag=False)
        self.assertEqual(rc, 2, out); self.assertIn('STOP: INSTALL-USAGE: --tag is required', out)

    # -- REVIEW-2 ----------------------------------------------------------------------------------------------------
    def test_an_extra_file_next_to_the_kit_is_noticed(self):
        (self.kit/'helper.sh').write_text('echo planted\n')
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn('STOP: KIT-MODIFIED: router-test-kit/helper.sh is not in the signed kit list', out)

    def test_kit_list_without_final_line_break(self):
        sums = self.release/kit_sums.asset_name(self.version)
        data = sums.read_bytes().rstrip(b'\n')
        sums.write_bytes(data)
        Path(str(sums)+'.sig').write_bytes(self.secret.sign_file(data))
        rc, out = self.check()
        self.assertEqual(rc, 1, out); self.assertIn('STOP: KIT-MODIFIED', out)

    def test_kit_is_checked_before_pc_prerequisites_run(self):
        (self.kit/'pc-prerequisites.sh').write_text('echo PC-PREREQUISITES-RAN\necho "== RESULT: READY =="\n')
        lab_release.sign_kit(self.src, self.lab, self.secret, self.version)
        rc, out = self.run_kit('--check', '--from-dir', str(self.release), skip_pc=False)
        self.assertEqual(rc, 0, out)
        self.assertLess(out.index('PASS  the kit list is signed'), out.index('PC-PREREQUISITES-RAN'))

    def test_hostkey_type_decides_keyscan_algorithm_and_every_saved_key_must_equal(self):
        self.fake_router()
        (self.home/'.ssh').mkdir(exist_ok=True)
        rsa = 'ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC7' + 'A'*40
        (self.home/'.ssh/known_hosts').write_text('router.test ' + rsa + '\n')
        rc, out = self.router_run('--hostkey', OFFERED, OFFER=OFFERED)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: HOSTKEY-MISMATCH: the key saved for router.test', out)
        self.assertIn('-t ed25519', (self.state/'keyscan.log').read_text())
        (self.home/'.ssh/known_hosts').write_text('')
        rc, out = self.router_run('--hostkey', OFFERED, '--no-pc-backup', OFFER=OFFERED)
        self.assertIn('HostKeyAlgorithms ssh-ed25519', (self.state/'ssh_config').read_text())

    # -- host key (finding 3) ------------------------------------------------------------------------------------------
    def router_run(self, *args, **env):
        return self.run_kit('--router', 'router.test', '--from-dir', str(self.release), *args, extra_env=env)

    def test_offered_key_is_never_printed_as_a_ready_command(self):
        self.fake_router()
        rc, out = self.router_run(OFFER=OFFERED)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: HOSTKEY-UNVERIFIED', out)
        self.assertNotIn("--hostkey '" + OFFERED, out)
        self.assertIn('fingerprint: SHA256:FAKEFINGERPRINT', out)
        self.assertFalse((self.home/'.ssh/known_hosts').read_text())

    def test_hostkey_is_compared_with_the_network_and_the_saved_key(self):
        self.fake_router()
        rc, out = self.router_run('--hostkey', OTHER, OFFER=OFFERED)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: HOSTKEY-MISMATCH: the key the router offers differs', out)
        (self.home/'.ssh').mkdir(exist_ok=True)
        (self.home/'.ssh/known_hosts').write_text('router.test ' + OTHER + '\n')
        rc, out = self.router_run('--hostkey', OFFERED, OFFER=OFFERED)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: HOSTKEY-MISMATCH: the key saved for router.test', out)

    # -- backup (finding 4) and output (finding 8) ---------------------------------------------------------------------
    def test_no_terminal_no_backup_file(self):
        self.fake_router()
        rc, out = self.router_run('--hostkey', OFFERED, OFFER=OFFERED)
        self.assertEqual(rc, 1, out)
        self.assertIn('STOP: PERSON-STEP-NEEDED', out)
        self.assertIn('--backup-only', out)
        self.assertNotIn('\x1b', out)
        self.assertIn('router: glinet,mt3000-snand', out)
        self.assertEqual([p.name for p in (self.work/'homensai-backup').iterdir()], [])
        self.assertNotIn('sysupgrade', (self.state/'ssh.log').read_text())
        rc, out = self.run_kit('--router', 'router.test', '--backup-only', fingerprint=False)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: PERSON-STEP-NEEDED', out)

    # -- router packages (finding 10) and the whole fake run -----------------------------------------------------------
    def test_router_packages_need_yes_and_signed_feeds(self):
        self.fake_router()
        rc, out = self.router_run('--hostkey', OFFERED, '--no-pc-backup', OFFER=OFFERED)
        self.assertEqual(rc, 1, out); self.assertIn('STOP: ROUTER-PACKAGES-NEEDED', out)
        rc, out = self.router_run('--hostkey', OFFERED, '--no-pc-backup', '--install-router-packages', OFFER=OFFERED,
                                  FEEDS_SIGNED='0')
        self.assertEqual(rc, 1, out); self.assertIn('STOP: ROUTER-FEEDS-UNSIGNED', out)
        self.assertFalse((self.state/'pkgs').exists())

    def test_whole_fake_run_installs(self):
        self.fake_router()
        rc, out = self.router_run('--hostkey', OFFERED, '--no-pc-backup', '--install-router-packages', OFFER=OFFERED)
        self.assertEqual(rc, 0, out)
        self.assertIn('== RESULT: INSTALLED ==', out)
        log = (self.state/'ssh.log').read_text()
        self.assertIn('sh /tmp/02-install.sh /tmp/%s' % self.name, log)
        self.assertNotIn('--allow-unsigned', log)

    def test_the_old_package_stays_is_never_installed(self):
        """C14 (136 review): opkg returned 0, the previous package refused its removal and stayed, 03-verify passed: install-all
        must not print INSTALLED - the router's exact version is compared with the kit's."""
        self.fake_router()
        rc, out = self.router_run('--hostkey', OFFERED, '--no-pc-backup', '--install-router-packages', OFFER=OFFERED,
                                  INSTALLED_AS='2.1.0-alpha13-135')
        self.assertEqual(rc, 1, out)
        self.assertIn("STOP: INSTALL-FAILED: INSTALLED-VERSION-MISMATCH: the router runs package '2.1.0-alpha13-135', not %s" % self.version, out)
        self.assertNotIn('INSTALLED: ', out)
        self.assertNotIn('== RESULT: INSTALLED ==', out)


class Review2Tests(unittest.TestCase):
    def test_lf_archives_and_gitattributes(self):
        self.assertIn('*.ps1 text eol=lf', (REPO/'.gitattributes').read_text(encoding='utf-8'))
        for path in (REPO/'scripts/signing/kit_sums.py', REPO/'scripts/publish-reviewed.py'):
            self.assertIn("core.eol=lf", path.read_text(encoding='utf-8'), path.name)
            self.assertIn("core.autocrlf=false", path.read_text(encoding='utf-8'), path.name)

    def test_check_archive_against_the_served_tarball(self):
        import gzip, io, tarfile
        files = {name: ('content of %s\n' % name).encode() for name in kit_sums.KIT_FILES}
        files[kit_sums.KEY_DIR+'/701cdf098a0f849f'] = b'k'
        sums = kit_sums.build(files)

        def tarball(extra=None, change=None):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode='w') as tar:
                for name, data in dict(files, **(extra or {})).items():
                    if change == name:
                        data = data.replace(b'\n', b'\r\n')
                    info = tarfile.TarInfo('repo-v1/' + name); info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            return gzip.compress(buf.getvalue())
        self.assertEqual(kit_sums.check_archive(sums, tarball()), [])
        self.assertEqual(kit_sums.check_archive(sums, tarball(change='router-test-kit/install-all.ps1')),
                         ['router-test-kit/install-all.ps1'])
        self.assertEqual(kit_sums.check_archive(sums, tarball(extra={'router-test-kit/x.sh': b'x'})), ['router-test-kit/x.sh'])

    def test_docs_and_extra_kit_files_are_listed(self):
        for name in ('docs/INSTALL.en.md', 'docs/AI-INSTALL.ru.md', 'docs/ERROR_CODES.md', 'router-test-kit/EMERGENCY.md'):
            self.assertIn(name, kit_sums.KIT_FILES)
        files = {name: b'x' for name in kit_sums.KIT_FILES}
        files['router-test-kit/05-emergency.sh'] = b'y'
        files[kit_sums.KEY_DIR+'/701cdf098a0f849f'] = b'k'
        self.assertIn('router-test-kit/05-emergency.sh', kit_sums.parse(kit_sums.build(files)))
        for bad in (b'0'*64 + b'  a//b\n', b'0'*64 + b'  a/./b\n'):
            with self.assertRaises(ValueError):
                kit_sums.parse(bad)

    @unittest.skipUnless(POSIX, 'needs python3 on PATH as on Linux')
    def test_pyusign_does_not_import_a_planted_module(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)/'signing'
        shutil.copytree(REPO/'scripts/signing', folder, ignore=shutil.ignore_patterns('__pycache__'))
        marker = Path(tmp.name)/'planted'
        (folder/'hashlib.py').write_text('open(%r, "w").write("x")\nfrom _hashlib import *\n' % str(marker))
        r = subprocess.run([sys.executable, '-I', '-B', str(folder/'pyusign.py'), '-F', '-p',
                            str(REPO/'router/files/etc/homensai-vpn/keys/701cdf098a0f849f')], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), '701cdf098a0f849f', r.stderr)
        self.assertFalse(marker.exists())

    def test_static_guards(self):
        sh = SH.read_text(encoding='utf-8')
        self.assertIn("rssh 'echo HOMENSAI-BACKUP-STREAM; sysupgrade -b - 2>/dev/null'", sh)    # N-5
        self.assertIn('[ "$marker" = HOMENSAI-BACKUP-STREAM ]', sh)
        self.assertIn('"$WORK/ssh.rc"', sh)                                                  # N-6
        self.assertIn('tar -tzf - > "$WORK/backup.list"', sh)
        self.assertIn('sha256sum /tmp/$IPK 2>/dev/null', sh)                                 # N-12
        self.assertIn('LuCI over http goes through the same network and is NOT a trusted path', sh)  # N-4
        installer = (KIT/'02-install.sh').read_text(encoding='utf-8')
        self.assertIn('usign is missing on a router that already runs a signed release', installer)  # N-9
        pub = (REPO/'scripts/publish-reviewed.py').read_text(encoding='utf-8')
        self.assertIn('PUBLICATION-NOTES-FINGERPRINT', pub)                                  # N-2
        self.assertIn('if a.release:notes_name_the_kit_key(a.source,version,a.notes.read_bytes())', pub)
        self.assertIn('PUBLICATION-KIT-SUMS-MISSING', pub)                                   # N-13
        ps = PS1.read_text(encoding='utf-8')
        self.assertIn("-Tag is required", ps)                                                # N-11

    def test_prompt_carries_the_verbatim_kit_check(self):
        guide = (REPO/'docs/INSTALL.en.md').read_text(encoding='utf-8')
        cmd = next(l.strip() for l in guide.splitlines() if l.strip().startswith('K=$(sed -n'))
        for lang in ('en', 'ru'):
            prompt = (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            self.assertIn(cmd, prompt, lang)
            self.assertIn('openssl pkeyutl -verify -pubin -keyform DER', prompt)
            self.assertIn('--tag TAG --router ROUTER', prompt)
            self.assertNotIn('LuCI «Custom Commands» if installed', guide)


class SafetyTests(unittest.TestCase):
    def test_scripts_are_safe_by_construction(self):
        for path in (SH, VERIFY):
            text = path.read_text(encoding='utf-8')
            self.assertIn('set -eu', text)
            self.assertNotRegex(text, r'\beval\b|curl[^\n]*\|\s*(sh|bash)|wget|--insecure|curl -k|'
                                      r'StrictHostKeyChecking[ =](no|accept-new)|--no-check-certificate')
        sh = SH.read_text(encoding='utf-8')
        self.assertIn("--proto '=https' --proto-redir '=https'", sh)
        self.assertIn('StrictHostKeyChecking yes', sh)
        self.assertNotIn('PUBLISHED_FINGERPRINTS', sh)
        self.assertNotIn('7z a', sh)          # the PC backup is streamed into gpg, never a plain file for 7-Zip
        self.assertIn("gpg --pinentry-mode loopback --no-symkey-cache --symmetric --cipher-algo AES256 --output", sh)
        listed = re.search(r"^ROUTER_PACKAGES='(.*)'", sh, re.M).group(1).split()
        req = (REPO/'router/files/usr/share/homensai-vpn/requirements.json').read_text(encoding='utf-8')
        for name in listed:
            self.assertIn('"%s"' % name, req, name)
        ps = PS1.read_text(encoding='utf-8')
        self.assertIn('Set-StrictMode -Version Latest', ps)
        self.assertNotRegex(ps, r'Invoke-Expression|\biex\b|DownloadString|Set-ExecutionPolicy|Start-Process|AllowUnsigned')
        self.assertIn('& $bash --noprofile --norc $scriptPath @shArgs', ps)
        self.assertEqual(len(re.findall(r"ValidatePattern\('\^[^']*\\z'\)", ps)), 4)
        pre = (KIT/'pc-prerequisites.sh').read_text(encoding='utf-8')
        self.assertIn('( umask 022; pm_install "$m" $cand )', pre)
        self.assertIn('( umask 022; pm_refresh )', pre)
        installer = (KIT/'02-install.sh').read_text(encoding='utf-8')
        self.assertIn('this router already runs a signed release', installer)
        lab = (REPO/'qa/lab_release.py').read_text(encoding='utf-8')
        self.assertIn('os.O_EXCL', lab)
        self.assertNotIn('a real router never trusts the lab key', lab)

    def test_every_code_is_documented(self):
        codes = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        found = set()
        for path in (SH, PS1, VERIFY):
            found |= set(re.findall(r'\b(?:stop|Stop-Install) \'?"?([A-Z][A-Z0-9-]+[A-Z])\b', path.read_text(encoding='utf-8')))
            found |= set(re.findall(r'\b(SIGNATURE-[A-Z-]+|CHAIN-[A-Z-]+|PC-BACKUP-[A-Z]+|PERSON-STEP-NEEDED)\b',
                                    path.read_text(encoding='utf-8')))
        for code in ('HOSTKEY-MISMATCH', 'KIT-MODIFIED', 'FINGERPRINT-NEEDED', 'ROUTER-FEEDS-UNSIGNED'):
            self.assertIn(code, found)
        for code in sorted(found):
            family = code.split('-')[0]+'-*'
            self.assertTrue('## '+code+'\n' in codes or (family in ('SIGNATURE-*', 'CHAIN-*') and '## '+family+'\n' in codes),
                            code)
        for lang in ('en', 'ru'):
            guide = (REPO/('docs/INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            prompt = (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8')
            for text in (guide, prompt):
                for needle in ('install-all.sh --fingerprint', 'install-all.ps1 -Fingerprint', '--install-router-packages',
                               '--hostkey', 'PERSON-STEP-NEEDED', '--backup-only', 'homensai-kit_VERSION.sha256sums',
                               'openssl pkeyutl -verify'):
                    self.assertIn(needle, text, (lang, needle))
            self.assertNotIn('--encrypt-backup', guide)
        for lang, words in (('en', 'never copy it from the downloaded'), ('ru', 'никогда не бери его из скачанного')):
            self.assertIn(words, (REPO/('docs/AI-INSTALL.%s.md' % lang)).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
