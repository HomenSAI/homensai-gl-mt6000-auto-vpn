"""a12-33 N6 (review 15.11): the package carries no stale files. The source tree keeps the page of every earlier revision
(dashboardNNN.js, uiNNN.css, the lazy modules) and design-only Python modules (build_ipk.NOT_SHIPPED); only the page the
menu names, its stylesheet and the lazy modules it references ship, never a NOT_SHIPPED module, and every shipped program
module of usr/lib/homensai-vpn is named by another shipped file (no orphan). Checked 15.11.2026: nothing stale shipped."""
import re
import sys
import unittest
from pathlib import Path

ROUTER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROUTER))
import build_ipk  # noqa: E402


class NoStaleFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = build_ipk.selected_files()
        cls.names = [name for name, _, _ in cls.files]

    def test_one_page_one_stylesheet(self):
        view = 'www/luci-static/resources/view/homensai-vpn/'
        pages = [n for n in self.names if n.startswith(view) and re.fullmatch(r'dashboard[0-9]*\.js', n[len(view):])]
        sheets = [n for n in self.names if n.startswith(view) and re.fullmatch(r'ui[0-9]+\.css', n[len(view):])]
        self.assertEqual(len(pages), 1, pages)
        self.assertEqual(len(sheets), 1, sheets)
        source = sorted(p.name for p in (ROUTER / 'files' / view).glob('dashboard*.js'))
        self.assertGreater(len(source), 1, 'the source tree keeps earlier pages; the check would prove nothing otherwise')

    def test_at_most_one_lazy_module_of_each_kind(self):
        lazy = 'www/luci-static/resources/homensai-vpn/'
        kinds = {}
        for name in self.names:
            match = re.fullmatch(r'(help|pick|exp|restore|vpnadd|lanes|srv|ownvpn|ovservers)[0-9]+\.js', name[len(lazy):]) if name.startswith(lazy) else None
            if match:
                kinds.setdefault(match.group(1), []).append(name)
        self.assertTrue(kinds)
        for kind, rows in kinds.items():
            self.assertEqual(len(rows), 1, (kind, rows))

    def test_design_only_modules_never_ship(self):
        self.assertTrue(build_ipk.NOT_SHIPPED)
        for name in build_ipk.NOT_SHIPPED:
            self.assertTrue((ROUTER / 'files' / name).is_file(), name)
            self.assertNotIn(name, self.names)

    def test_every_program_module_is_named_by_another_shipped_file(self):
        text = {name: payload.decode('utf-8', 'replace') for name, payload, _ in self.files}
        orphans = []
        for name in text:
            if not (name.startswith('usr/lib/homensai-vpn/') and name.endswith(('.py', '.lua'))):
                continue
            module = name.rsplit('/', 1)[1].rsplit('.', 1)[0]
            pattern = re.compile(r'(?<![A-Za-z0-9_])' + re.escape(module) + r'(?![A-Za-z0-9_])')
            if not any(other != name and pattern.search(body) for other, body in text.items()):
                orphans.append(name)
        self.assertEqual(orphans, [])


if __name__ == '__main__':
    unittest.main()
