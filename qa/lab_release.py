"""Lab-signed release of the install kit, for tests and emulator install runs only (never the real release keys).

  python -B qa/lab_release.py --ipk PACKAGE.ipk --out DIR [--source DIR]

A released kit pins the package (EXPECTED_SHA/SIZE in 02-install.sh) and trusts the release keys of TRUSTED_KEYS; the
release carries a signed list of the kit files (scripts/signing/kit_sums.py). An unreleased build has none of this, so
a test install of it needs a fixture. This tool makes one, openly:
  - a fresh random lab key (DIR/lab-key.sec, created with mode 0600 in one step), never a real key;
  - DIR/release/: the package, its .sha256, its usign signature, a one-entry CHAIN.jsonl and the kit list
    homensai-kit_<version>.sha256sums with its signature, all signed with the lab key;
  - DIR/source/: a copy of the source tree (default: this checkout, without .git) where exactly four lines of
    router-test-kit/02-install.sh differ: EXPECTED_SHA, EXPECTED_SIZE, EXPECTED_VERSION and TRUSTED_KEYS (the lab key);
  - DIR/source.tar.gz (stand-in of the release's source archive) and DIR/FIXTURE.txt with the lab key fingerprint (the
    value a test person passes as --fingerprint) and the changed lines.
Warning: on a FIRST installation 02-install.sh trusts the keys of the kit it runs, so a router installed from this
fixture trusts the lab key until the package's own keys replace it. Use it only on emulators and test routers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO/'scripts/signing'))
import chain  # noqa: E402
import kit_sums  # noqa: E402
import usign_format  # noqa: E402

SKIP_DIRS = {'.git', '__pycache__', 'private', '.playwright-mcp', 'node_modules'}


def key_text(secret):
    return secret.public_file('lab').decode('ascii').splitlines()[1]


def fingerprint(text):
    return hashlib.sha256(text.encode('ascii')).hexdigest()


def write_private(path, data):
    """Create a new file with mode 0600 in one step (no window with wider rights)."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)


def sign_release(ipk_path, out, secret, source_commit='0'*40):
    data = Path(ipk_path).read_bytes()
    name = Path(ipk_path).name
    match = re.fullmatch(r'homensai-auto-vpn_(.+)_all\.ipk', name)
    if not match:
        raise SystemExit('expected homensai-auto-vpn_<version>_all.ipk')
    package_version = match.group(1)
    digest = hashlib.sha256(data).hexdigest()
    release = Path(out)/'release'
    release.mkdir(parents=True, exist_ok=True)
    (release/name).write_bytes(data)
    (release/(name+'.sha256')).write_text('%s  %s\n' % (digest, name), encoding='ascii')
    (release/(name+'.sig')).write_bytes(secret.sign_file(data))
    entry = chain.next_entry([], name, re.sub(r'-[0-9]+$', '', package_version), package_version, digest, len(data),
                             source_commit, time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), secret.key_id.hex())
    (release/'CHAIN.jsonl').write_bytes(chain.make_line(entry, secret)+b'\n')
    return name, package_version, digest, len(data)


def patch_kit(kit, secret, digest, size, package_version):
    """Changes exactly the pinned lines of 02-install.sh in a kit folder; returns the list of changed lines."""
    kid = secret.key_id.hex()
    changes = []
    installer = Path(kit)/'02-install.sh'
    s = installer.read_bytes().decode('utf-8')
    for pattern, value in ((r'(?m)^EXPECTED_SHA=.*$', 'EXPECTED_SHA='+digest),
                           (r'(?m)^EXPECTED_SIZE=.*$', 'EXPECTED_SIZE=%d' % size),
                           (r'(?m)^EXPECTED_VERSION=.*$', 'EXPECTED_VERSION='+package_version),
                           (r"(?m)^TRUSTED_KEYS='.*'$", "TRUSTED_KEYS='%s:%s'" % (kid, key_text(secret)))):
        s, n = re.subn(pattern, value.replace('\\', r'\\'), s)
        if n != 1:
            raise SystemExit('02-install.sh: %s not found once' % pattern)
        changes.append('router-test-kit/02-install.sh: '+value)
    installer.write_bytes(s.encode('utf-8'))
    return changes


def sign_kit(source, out, secret, package_version):
    """The signed kit list of a source folder (the lab stand-in of keytool.py sign-release)."""
    files = {}
    for name in kit_sums.KIT_FILES:
        files[name] = (Path(source)/name).read_bytes()
    for path in sorted((Path(source)/kit_sums.KIT_DIR).iterdir()):
        if path.is_file():
            files[kit_sums.KIT_DIR+'/'+path.name] = path.read_bytes()
    for path in sorted((Path(source)/kit_sums.KEY_DIR).iterdir()):
        files[kit_sums.KEY_DIR+'/'+path.name] = path.read_bytes()
    sums = kit_sums.build(files)
    release = Path(out)/'release'
    release.mkdir(parents=True, exist_ok=True)
    name = kit_sums.asset_name(package_version)
    (release/name).write_bytes(sums)
    (release/(name+'.sig')).write_bytes(secret.sign_file(sums))
    return name


def copy_source(source, target):
    def ignore(directory, names):
        return [n for n in names if n in SKIP_DIRS]
    shutil.copytree(source, target, ignore=ignore)


def make_tar(folder, tar_path, prefix):
    with tarfile.open(tar_path, 'w:gz') as tar:
        for path in sorted(Path(folder).rglob('*')):
            rel = path.relative_to(folder).as_posix()
            info = tar.gettarinfo(str(path), arcname=prefix+'/'+rel)
            info.uid = info.gid = 0
            info.uname = info.gname = 'root'
            if path.is_file():
                info.mode = 0o755 if path.suffix == '.sh' else 0o644
                with open(path, 'rb') as handle:
                    tar.addfile(info, handle)
            else:
                info.mode = 0o755
                tar.addfile(info)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--ipk', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--source', default=str(REPO))
    a = p.parse_args(argv)
    out = Path(a.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit('--out must be a new or empty folder')
    out.mkdir(parents=True, exist_ok=True)
    secret = usign_format.SecretKey.generate()
    write_private(out/'lab-key.sec', secret.to_file('lab key (tests only)'))
    (out/'lab-key.pub').write_bytes(secret.public_file('lab key (tests only)'))
    name, package_version, digest, size = sign_release(a.ipk, out, secret)
    copy_source(a.source, out/'source')
    changes = patch_kit(out/'source/router-test-kit', secret, digest, size, package_version)
    sums = sign_kit(out/'source', out, secret, package_version)
    make_tar(out/'source', out/'source.tar.gz', 'homensai-gl-mt6000-auto-vpn-lab')
    fp = fingerprint(key_text(secret))
    (out/'FIXTURE.txt').write_text('\n'.join(['LAB RELEASE (tests only): key %s, fingerprint %s' % (secret.key_id.hex(), fp),
                                              'package %s sha256 %s size %d' % (name, digest, size),
                                              'signed kit list %s' % sums, 'changed lines:'] + changes) + '\n',
                                   encoding='utf-8')
    print(json.dumps({'key_id': secret.key_id.hex(), 'fingerprint': fp, 'package': name, 'sha256': digest, 'size': size,
                      'kit_sums': sums, 'source_tar': str(out/'source.tar.gz'),
                      'source_tar_sha256': hashlib.sha256((out/'source.tar.gz').read_bytes()).hexdigest()}))


if __name__ == '__main__':
    main()
