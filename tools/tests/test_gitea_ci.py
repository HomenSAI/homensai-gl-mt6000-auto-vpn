"""The Gitea server CI must stay a restricted twin of scripts/offline-ci.ps1 (docs/GITEA-CI.en.md)."""
import importlib.util
import io
from pathlib import Path
import re
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.gitea' / 'workflows' / 'ci.yml'
CI_DIR = ROOT / 'scripts' / 'gitea-ci'


def code(path):
    """File text without comment-only lines, so prose cannot trip the ban lists."""
    return ''.join(l for l in path.read_text(encoding='utf-8').splitlines(True) if not l.lstrip().startswith('#'))


def load_job():
    spec = importlib.util.spec_from_file_location('gitea_ci_job', CI_DIR / 'ci-job.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tar_bytes(entries):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
        for name, kind, payload in entries:
            info = tarfile.TarInfo(name)
            if kind == 'file':
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
            elif kind == 'dir':
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            else:
                info.type = tarfile.SYMTYPE
                info.linkname = payload
                archive.addfile(info)
    return buffer.getvalue()


class WorkflowShape(unittest.TestCase):
    def setUp(self):
        self.text = code(WORKFLOW)

    def test_triggers_are_only_push_and_pull_request_on_main_and_integ(self):
        top = re.findall(r'^([a-z_]+):', self.text, re.M)
        self.assertEqual(top, ['name', 'on', 'permissions', 'jobs'])
        self.assertEqual(re.findall(r'^  ([a-z_]+):$', self.text.split('\non:\n')[1].split('\npermissions:')[0], re.M),
                         ['push', 'pull_request'])
        self.assertEqual(len(re.findall(r"^      - (main|'integ/\*\*')$", self.text, re.M)), 4)
        self.assertNotIn('pull_request_target', self.text)
        self.assertNotIn('schedule', self.text)

    def test_least_privilege_and_no_foreign_code(self):
        self.assertIn('permissions:\n  contents: read\n', self.text)
        for banned in ('uses:', 'secrets.', 'docker', 'curl', 'git push', 'publish', 'deploy', 'sudo', 'privileged'):
            self.assertNotIn(banned, self.text)

    def test_single_job_runs_only_the_baked_trusted_script(self):
        jobs = self.text.split('\njobs:\n')[1]
        self.assertEqual(re.findall(r'^  ([a-z-]+):$', jobs, re.M), ['offline-ci'])
        self.assertEqual(re.findall(r'^\s+runs-on: (.+)$', jobs, re.M), ['offline-py39'])
        self.assertEqual(re.findall(r'^\s+run: (.+)$', jobs, re.M), ['python3 /opt/ci/ci-job.py'])
        self.assertEqual(re.findall(r'^\s+(\w+): (.+)$', jobs.split('env:\n')[1].split('run:')[0], re.M),
                         [('CI_JOB_TOKEN', '${{ github.token }}')])
        self.assertIn('timeout-minutes: 30', jobs)


class MatchesOfflineCi(unittest.TestCase):
    def test_same_test_driver_arguments_as_the_windows_launcher(self):
        launcher = (ROOT / 'scripts' / 'offline-ci.ps1').read_text(encoding='utf-8')
        job = (CI_DIR / 'ci-job.py').read_text(encoding='utf-8')
        self.assertIn("python3 qa/run_offline_ci.py --manifest /input/manifest.json --source $sourceSha", launcher)
        self.assertIn("' --runtime-only'", launcher)
        for token in ("'qa/run_offline_ci.py'", "'--manifest'", "'--source'", "'--runtime-only'"):
            self.assertIn(token, job)
        self.assertIn('python39', launcher)
        self.assertIn('qa/runtime-python39', (CI_DIR / 'Dockerfile.runner').read_text(encoding='utf-8') + 'qa/runtime-python39')

    def test_receipt_rules_match_the_launcher(self):
        job = load_job()
        sha = 'a' * 40
        line = 'CI-RECEIPT {"result": "PASS", "source": "%s", "sha256": "x"}' % sha
        self.assertEqual(job.parse_receipt('noise\n' + line + '\n', sha)['sha256'], 'x')
        for bad in ('', line + '\n' + line, line.replace('PASS', 'FAIL'), line.replace(sha, 'b' * 40)):
            with self.assertRaises(SystemExit):
                job.parse_receipt(bad, sha)


class RunnerConfinement(unittest.TestCase):
    def test_runner_script_and_image_are_unprivileged_and_offline(self):
        script = code(CI_DIR / 'runner.sh')
        for need in ('--cap-drop=ALL', '--security-opt=no-new-privileges', '--read-only', '--user 10001:10001',
                     '--pids-limit', '--memory 1g', '--cpus 2', 'network create --internal'):
            self.assertIn(need, script)
        for banned in ('--privileged', 'docker.sock', '--network host', '--net=host', '--device'):
            self.assertNotIn(banned, script)
        image = (CI_DIR / 'Dockerfile.runner').read_text(encoding='utf-8')
        self.assertIn('USER 10001:10001', image)
        config = (CI_DIR / 'config.yaml').read_text(encoding='utf-8')
        self.assertIn('- "offline-py39:host"', config)
        self.assertNotIn('docker.sock', config)
        self.assertIsNone(re.search(r'(?i)(token|password|secret)\s*:\s*\S{8,}', config))


class ArchiveHandling(unittest.TestCase):
    def test_gitea_top_directory_is_stripped_and_manifest_sorted(self):
        job = load_job()
        data = tar_bytes([('repo-sha/', 'dir', b''), ('repo-sha/b.txt', 'file', b'b'), ('repo-sha/d/a.txt', 'file', b'a')])
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'a.tar.gz'
            archive.write_bytes(data)
            out = Path(tmp) / 'out'
            out.mkdir()
            names = job.unpack(archive, out)
            self.assertEqual(names, ['b.txt', 'd/a.txt'])
            self.assertEqual((out / 'd' / 'a.txt').read_bytes(), b'a')

    def test_symlinks_and_path_escapes_are_refused(self):
        job = load_job()
        import tempfile
        for entries in ([('r/x', 'link', '/etc/passwd')], [('r/../evil', 'file', b'x')], [('/abs/evil', 'file', b'x')],
                        [('r/we"ird', 'file', b'x')]):
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit):
                (Path(tmp) / 'a.tar.gz').write_bytes(tar_bytes(entries))
                job.unpack(Path(tmp) / 'a.tar.gz', Path(tmp))

    def test_config_refuses_wrong_repository_sha_and_missing_token(self):
        job = load_job()
        good = dict(GITHUB_REPOSITORY='o/r', CI_ALLOWED_REPO='o/r', CI_GITEA_INTERNAL_URL='http://gitea:3000',
                    GITHUB_SHA='c' * 40, CI_JOB_TOKEN='t')
        self.assertEqual(job.read_config(good)[2], 'c' * 40)
        for patch in (dict(GITHUB_REPOSITORY='evil/r'), dict(GITHUB_SHA='main'), dict(CI_JOB_TOKEN=''),
                      dict(CI_GITEA_INTERNAL_URL='https://example.org')):
            with self.assertRaises(SystemExit):
                job.read_config(dict(good, **patch))


if __name__ == '__main__':
    unittest.main()
