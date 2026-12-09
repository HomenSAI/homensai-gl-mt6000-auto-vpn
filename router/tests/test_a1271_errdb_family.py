"""a12-71 (Nano b48aa0aa/d993c312 X1): the 's' row of the errdb table is keyed by an alias the readers match EXACTLY, so a family
alias 'X-*' must never be the key: the first non-family alias is taken, and a code with none stops the build."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
ROUTER = TESTS.parent
sys.path.insert(0, str(ROUTER))
sys.path.insert(0, str(ROUTER.parent / 'scripts'))
import errdb_build  # noqa: E402
import vendor_errors  # noqa: E402


class FamilyAlias(unittest.TestCase):
    def build(self, edit):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for p in vendor_errors.VENDOR.iterdir():
            shutil.copyfile(p, tmp / p.name)
        path = tmp / 'errors.VPN.json'
        body = json.loads(path.read_text(encoding='utf-8'))
        edit({c['code']: c for c in body['codes']})
        path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding='utf-8')
        stub = mock.Mock()
        stub.check.return_value = []  # the lock is not what is tested here
        stub.lock.return_value = {'version': '1', 'commit': '-', 'files': {'errors.VPN.json': 'x'}}
        with mock.patch.object(errdb_build, '_vendor_module', return_value=stub):
            return errdb_build.build(tmp).decode('utf-8')

    def test_family_alias_first_is_skipped(self):
        def edit(c):
            c['VPN-SRV-057']['aliases'] = ['SERVER-*', 'SERVER-DEAD']
            c['VPN-SRV-070']['aliases'] = ['SERVER-FAMILY-*'] + c['VPN-SRV-070']['aliases']
        rows = [l for l in self.build(edit).splitlines() if l.startswith('s ')]
        self.assertTrue(any(l.startswith('s SERVER-DEAD SERVER-FAILED-REPEATEDLY ') for l in rows), rows)
        self.assertFalse(any('*' in l.split(' ')[1] or '*' in l.split(' ')[2] for l in rows), rows)

    def test_only_family_aliases_stop_the_build(self):
        def edit(c):
            c['VPN-SRV-057']['aliases'] = ['SERVER-*']
        with self.assertRaisesRegex(ValueError, 'ERRDB-SUPERSEDED-FAMILY VPN-SRV-057'):
            self.build(edit)


class HelpHostShared(unittest.TestCase):
    """a12-71: Help (server-switching) named WG-SERVER-SILENT for 'the candidate is already another tunnel's server'; that is
    WG-SERVER-HOST-SHARED. Source, generated Help bundle and generated docs all carry the corrected text."""

    FILES = ('router/help_panel.inc.js', 'router/files/www/luci-static/resources/homensai-vpn/help282.js',
             'docs/BUILTIN-HELP.ru.md', 'docs/BUILTIN-HELP.en.md')

    def test_the_candidate_of_another_tunnel_is_host_shared(self):
        for name in self.FILES:
            text = (ROUTER.parent / name).read_text(encoding='utf-8')
            self.assertNotIn('Тот же код — когда кандидат уже является', text, name)
            self.assertNotIn('same code is used when the candidate is already', text, name)
            self.assertIn('WG-SERVER-HOST-SHARED', text, name)


if __name__ == '__main__':
    unittest.main()
