"""Signed list of the install kit's files (owner 07.11.2026, security review 08.11.2026 finding 1).

The release asset homensai-kit_<package version>.sha256sums lists the sha256 of every file of the source archive that
the person runs or that decides what is trusted: the router-test-kit scripts, the computer scripts, the Python usign
twin and the release public keys. keytool.py sign-release writes it next to the package signature and signs it with the
same release key (<name>.sig). Before running anything from the downloaded archive the person checks the signature
with a key whose fingerprint they got from a channel other than the archive, then `sha256sum -c` the list (guide
section 0); install-all.sh repeats the same check with --fingerprint.

The lines use the bytes of `git archive` (what GitHub serves as the source archive). The kit of the release record
carries the package's EXPECTED_SHA/EXPECTED_SIZE in 02-install.sh; sign-release signs the tested source commit, so it
fills those two lines exactly as the release record does (exactly one line each, else refused).
"""
import hashlib
import io
import re
import subprocess
import tarfile

KIT_FILES = (
    'router-test-kit/00-prerequisites.sh', 'router-test-kit/01-preflight.sh', 'router-test-kit/02-install.sh',
    'router-test-kit/03-verify.sh', 'router-test-kit/04-uninstall.sh', 'router-test-kit/install-all.sh',
    'router-test-kit/install-all.ps1', 'router-test-kit/pc-prerequisites.sh', 'router-test-kit/pc-prerequisites.ps1',
    'router-test-kit/pc-verify-usign.sh', 'router-test-kit/EMERGENCY.md', 'scripts/signing/pyusign.py',
    'scripts/signing/usign_format.py',
    # REVIEW-2 N-3: the documents an AI agent and a person follow are part of what is checked before they are trusted
    'docs/INSTALL.en.md', 'docs/INSTALL.ru.md', 'docs/AI-INSTALL.en.md', 'docs/AI-INSTALL.ru.md', 'docs/ERROR_CODES.md',
)
# REVIEW-2 N-8: every file of this folder is listed, so an extra file planted next to the kit scripts is noticed
KIT_DIR = 'router-test-kit'
KEY_DIR = 'router/files/etc/homensai-vpn/keys'
INSTALLER = 'router-test-kit/02-install.sh'


def asset_name(package_version):
    if not re.fullmatch(r'[0-9A-Za-z.+~-]{1,64}', package_version):
        raise ValueError('KIT-SUMS-VERSION')
    return 'homensai-kit_%s.sha256sums' % package_version


def fill_installer(data, sha256, size):
    """02-install.sh as the release record writes it: exactly one EXPECTED_SHA= and one EXPECTED_SIZE= line."""
    if not re.fullmatch(r'[0-9a-f]{64}', sha256) or not isinstance(size, int) or size <= 0:
        raise ValueError('KIT-SUMS-PACKAGE')
    for key, value in ((b'EXPECTED_SHA', sha256.encode()), (b'EXPECTED_SIZE', str(size).encode())):
        data, count = re.subn(rb'(?m)^' + key + rb'=[^\r\n]*$', key + b'=' + value, data)
        if count != 1:
            raise ValueError('KIT-SUMS-INSTALLER-LINES')
    return data


def files_of_archive(tar_bytes):
    out = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        for member in tar.getmembers():
            if member.isfile():
                out[member.name] = tar.extractfile(member).read()
    return out


def build(files, package_sha256=None, package_size=None):
    """files: {path: bytes} of the archive (paths without a prefix). With package_sha256/size, 02-install.sh is filled
    (signing the tested source commit); without them it is taken as it is (the release record already filled it)."""
    names = list(KIT_FILES) + sorted(n for n in files if n.startswith(KIT_DIR + '/') and n not in KIT_FILES)
    names += sorted(n for n in files if n.startswith(KEY_DIR + '/') and re.fullmatch(r'[0-9a-f]{16}', n.rsplit('/', 1)[1]))
    if not any(n.startswith(KEY_DIR + '/') for n in names):
        raise ValueError('KIT-SUMS-NO-KEYS')
    lines = []
    for name in names:
        if name not in files:
            raise ValueError('KIT-SUMS-MISSING: %s' % name)
        data = files[name]
        if name == INSTALLER and package_sha256 is not None:
            data = fill_installer(data, package_sha256, package_size)
        lines.append('%s  %s\n' % (hashlib.sha256(data).hexdigest(), name))
    return ''.join(lines).encode('ascii')


def build_from_git(root, commit, package_sha256=None, package_size=None):
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('KIT-SUMS-COMMIT')
    # LF exactly as GitHub serves the archive, whatever the eol settings of a Windows clone (REVIEW-2 N-1)
    tar_bytes = subprocess.run(['git', '-C', str(root), '-c', 'core.autocrlf=false', '-c', 'core.eol=lf', 'archive',
                                '--format=tar', commit], check=True, capture_output=True).stdout
    return build(files_of_archive(tar_bytes), package_sha256, package_size)


def check_archive(sums, tar_bytes, prefix_strip=1):
    """REVIEW-2 N-1: before a release is announced, the signed list must match the source archive that GitHub (or Gitea)
    really serves for the tag (a .tar.gz with one top folder). Returns the list of paths that differ or are missing."""
    import gzip
    if tar_bytes[:2] == b'\x1f\x8b':
        tar_bytes = gzip.decompress(tar_bytes)
    files = {}
    for name, data in files_of_archive(tar_bytes).items():
        parts = name.split('/', prefix_strip)
        if len(parts) > prefix_strip:
            files[parts[-1]] = data
    bad = []
    for path, digest in parse(sums).items():
        if path not in files or hashlib.sha256(files[path]).hexdigest() != digest:
            bad.append(path)
    listed = set(parse(sums))
    bad += sorted(n for n in files if n.startswith(KIT_DIR + '/') and n not in listed)
    return bad


def parse(data):
    """{path: sha256} of a sums file; strict format, every path exactly once, no absolute or parent paths."""
    out = {}
    for line in data.decode('ascii').splitlines():
        m = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*)', line)
        if not m or m.group(2) in out or len(m.group(2)) > 200 or {'.', '..'} & set(m.group(2).split('/')):
            raise ValueError('KIT-SUMS-FORMAT')
        out[m.group(2)] = m.group(1)
    return out


if __name__ == '__main__':
    # python -B scripts/signing/kit_sums.py check-archive SUMS ARCHIVE.tar.gz  -> exit 0 when the served archive matches
    import sys
    if len(sys.argv) == 4 and sys.argv[1] == 'check-archive':
        problems = check_archive(open(sys.argv[2], 'rb').read(), open(sys.argv[3], 'rb').read())
        print('KIT-ARCHIVE-OK' if not problems else 'KIT-ARCHIVE-MISMATCH: ' + ' '.join(problems))
        raise SystemExit(1 if problems else 0)
    print('usage: kit_sums.py check-archive SUMS ARCHIVE.tar.gz', file=sys.stderr)
    raise SystemExit(2)
