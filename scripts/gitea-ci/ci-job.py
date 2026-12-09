#!/usr/bin/env python3
"""Trusted job entry for the Gitea offline CI (Linux twin of scripts/offline-ci.ps1, runtime matrix only).

Baked into the runner image at /opt/ci/ci-job.py. Fetches the exact commit archive through the Gitea API with the
job token, writes a bounded file manifest, extracts the archive into a private tmp dir and runs
qa/run_offline_ci.py --runtime-only (Python 3.9.15 + Lua 5.1/CJSON), then validates the receipt.
Treats every environment value as untrusted input; uses argument lists, never a shell.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

MAX_ARCHIVE = 512 * 1024 * 1024
MAX_FILES = 20000
MAX_UNPACKED = 1024 * 1024 * 1024
TIMEOUT = 25 * 60
SHA = re.compile('[a-f0-9]{40}')
REPO = re.compile('[A-Za-z0-9._-]+/[A-Za-z0-9._-]+')
BAD_PATH = re.compile('[\\r\\n\\x00"\\\\]')


def fail(message):
    print('CI-JOB-REFUSED: ' + message, file=sys.stderr)
    sys.exit(2)


def read_config(env):
    repo = env.get('GITHUB_REPOSITORY', '')
    allowed = env.get('CI_ALLOWED_REPO', '')
    base = env.get('CI_GITEA_INTERNAL_URL', '').rstrip('/')
    sha = env.get('GITHUB_SHA', '')
    token = env.get('CI_JOB_TOKEN') or env.get('GITHUB_TOKEN') or ''
    if not REPO.fullmatch(repo) or not REPO.fullmatch(allowed) or repo != allowed:
        fail('repository is not the allowed one')
    if not base.startswith('http://'):
        fail('internal Gitea URL missing')
    if not SHA.fullmatch(sha):
        fail('GITHUB_SHA is not a full commit SHA')
    if not token:
        names = sorted(k for k in env if k.startswith(('GITHUB_', 'GITEA_', 'ACTIONS_', 'CI_')))
        fail('no job token; variable names present: ' + ', '.join(names))
    return repo, base, sha, token


def fetch_archive(base, repo, sha, token, target):
    """Stream the archive to a file (it is ~220 MB), never into memory."""
    request = urllib.request.Request('%s/api/v1/repos/%s/archive/%s.tar.gz' % (base, repo, sha),
                                     headers={'Authorization': 'token ' + token})
    size = 0
    with urllib.request.urlopen(request, timeout=120) as response, open(target, 'wb') as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_ARCHIVE:
                fail('archive too large')
            out.write(chunk)


def safe_members(archive):
    """Regular files and directories only; strip the single top directory Gitea adds; no escapes."""
    members, total = [], 0
    for member in archive.getmembers():
        if not (member.isreg() or member.isdir()):
            fail('non-regular tar entry: %r' % member.name)
        parts = member.name.strip('/').split('/')
        relative = '/'.join(parts[1:])
        if member.isdir() and not relative:
            continue
        if not relative or member.name.startswith('/') or '..' in parts or BAD_PATH.search(relative):
            fail('unsafe path: %r' % member.name)
        total += member.size
        members.append((member, relative))
    if len(members) > MAX_FILES or total > MAX_UNPACKED:
        fail('archive exceeds limits')
    return members


def unpack(archive_path, destination):
    names = []
    with tarfile.open(str(archive_path), mode='r:gz') as archive:
        for member, relative in safe_members(archive):
            target = destination / relative
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, open(target, 'wb') as out:
                shutil.copyfileobj(source, out)
            os.chmod(target, 0o755 if member.mode & 0o111 else 0o644)
            names.append(relative)
    return sorted(names)


def parse_receipt(output, sha):
    lines = [line for line in output.splitlines() if line.startswith('CI-RECEIPT ')]
    if len(lines) != 1:
        fail('missing or ambiguous CI receipt')
    receipt = json.loads(lines[0][len('CI-RECEIPT '):])
    if receipt.get('result') != 'PASS' or receipt.get('source') != sha:
        fail('CI source/result mismatch')
    return receipt


def main():
    repo, base, sha, token = read_config(os.environ)
    root = os.environ.get('CI_WORK_ROOT', '/data/work')
    os.makedirs(root, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='homensai-ci-', dir=root) as tmp:
        archive_path = Path(tmp) / 'source.tar.gz'
        fetch_archive(base, repo, sha, token, archive_path)
        work = Path(tmp) / 'work'
        work.mkdir()
        names = unpack(archive_path, work)
        archive_path.unlink()
        manifest = Path(tmp) / 'manifest.json'
        manifest.write_text(json.dumps(names, separators=(',', ':')), encoding='utf-8')
        # The job token and server URL are NOT passed to the tests.
        clean_env = {'PATH': os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin'), 'PYTHONDONTWRITEBYTECODE': '1',
                     'HOME': tmp, 'LANG': 'C.UTF-8'}
        command = [sys.executable, 'qa/run_offline_ci.py', '--manifest', str(manifest), '--source', sha, '--runtime-only']
        result = subprocess.run(command, cwd=str(work), env=clean_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                universal_newlines=True, timeout=TIMEOUT)
        sys.stdout.write(result.stdout[-200000:])
        if result.returncode != 0:
            fail('offline checks failed (exit %d)' % result.returncode)
        receipt = parse_receipt(result.stdout, sha)
    print('CI-JOB-PASS source=%s package_sha256=%s' % (sha, receipt.get('sha256')))


if __name__ == '__main__':
    main()
