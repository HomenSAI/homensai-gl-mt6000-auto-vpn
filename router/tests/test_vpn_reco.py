"""NordVPN referral recommendation for people without a VPN provider (owner 09.11.2026): one RU/EN text source
(router/vpn_reco.json), the same words on the page module, the installer output, the AI prompt, the Help and the README."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RECO = json.loads((ROOT/'router/vpn_reco.json').read_text(encoding='utf-8'))
URL = 'https://refer-nordvpn.com/liqTkpmetbE'
MODULE = ROOT/'router/files/www/luci-static/resources/homensai-vpn/vpnadd212.js'

RUNNER = r"""
const fs=require('fs');
let src=fs.readFileSync(process.argv[2],'utf8');
src=src.replace(/^\/\/.*\n/,'').replace("'use strict';",'').replace("'require baseclass';",'');
const f=new Function('baseclass',src);
const mod=f({extend:o=>o});
const out={};
for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='en'?en:ru;
  const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  out[lang]=mod.create({t,esc}).reco();
}
console.log(JSON.stringify(out));
"""


class VpnRecommendation(unittest.TestCase):
    def test_source_is_complete_and_parallel(self):
        self.assertEqual(RECO['url'], URL)
        self.assertEqual(set(RECO['ru']), {'lead', 'body', 'link', 'disclosure'})
        self.assertEqual(set(RECO['en']), set(RECO['ru']))
        for lang in ('ru', 'en'):
            for key, value in RECO[lang].items():
                self.assertTrue(value.strip(), (lang, key))
            self.assertIn('NordVPN', RECO[lang]['lead'])
            self.assertIn('.ovpn', RECO[lang]['body'])
            self.assertIn('service credentials', RECO[lang]['body'])
            promise = (RECO[lang]['lead']+RECO[lang]['body']+RECO[lang]['link']).lower()
            for word in ('скидк', 'бонус', 'discount', 'bonus', 'бесплатн', 'free', 'wireguard'):
                self.assertNotIn(word, promise, (lang, word))

    def test_page_module_renders_link_with_adjacent_disclosure(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node absent')
        with tempfile.TemporaryDirectory() as directory:
            runner = Path(directory)/'run.js'
            runner.write_text(RUNNER, encoding='utf-8')
            result = subprocess.run([node, str(runner), str(MODULE)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = json.loads(result.stdout)
        for lang in ('ru', 'en'):
            h = html[lang]
            self.assertIn('href="'+URL+'"', h)
            self.assertIn('target="_blank"', h)
            self.assertIn('rel="noopener noreferrer sponsored"', h)
            self.assertNotIn('<img', h)
            self.assertNotIn('<script', h)
            link_end = h.index('</a>')
            # right after the link paragraph, in normal text size (no small/tiny/mute class)
            self.assertTrue(h[link_end:].startswith('</a></p><p>'+RECO[lang]['disclosure']), lang)
            self.assertNotRegex(h, r'class="[^"]*(small|tiny|mute)')
            self.assertIn(RECO[lang]['lead'], h)
            self.assertIn(RECO[lang]['link'], h)

    def test_installer_output_and_scripts(self):
        for name in ('router-test-kit/00-prerequisites.sh', 'router-test-kit/install-all.sh'):
            text = (ROOT/name).read_text(encoding='utf-8')
            self.assertIn('VPN-RECOMMENDATION', text, name)
            for lang in ('ru', 'en'):
                self.assertIn(RECO[lang]['lead'], text, name)
                self.assertIn(RECO[lang]['disclosure'], text, name)
            self.assertIn(URL, text, name)

    def test_docs_help_readme_and_prompt(self):
        places = {'README.md': ('en',), 'README.ru.md': ('ru',), 'docs/AI-INSTALL.en.md': ('en',), 'docs/AI-INSTALL.ru.md': ('ru',),
                  'docs/ERROR_CODES.md': ('ru', 'en'), 'docs/INSTALL.en.md': ('en',), 'docs/INSTALL.ru.md': ('ru',)}
        for name, langs in places.items():
            text = (ROOT/name).read_text(encoding='utf-8')
            self.assertIn(URL, text, name)
            for lang in langs:
                self.assertIn(RECO[lang]['disclosure'], text, name)
        for name in ('README.md', 'README.ru.md'):
            self.assertIn('('+URL+')', (ROOT/name).read_text(encoding='utf-8'))
        for name, word in (('docs/AI-INSTALL.en.md', 'ONCE'), ('docs/AI-INSTALL.ru.md', 'ОДИН раз')):
            self.assertIn(word, (ROOT/name).read_text(encoding='utf-8'), name)

    def test_page_placeholders_exist_in_both_empty_states(self):
        page = (ROOT/'router/files/www/luci-static/resources/view/homensai-vpn/dashboard212.js').read_text(encoding='utf-8')
        self.assertGreaterEqual(page.count('recoIf()'), 2)  # console channel tab and the simple home (homeA)
        home = page[page.index('function homeA()'):]
        self.assertIn('recoIf()', home[:200])
        self.assertIn('data-reco', page)
        self.assertNotIn(URL, page)  # the text and the link live in the lazy module only
        self.assertLessEqual(len(page.encode('utf-8')), 616914)


if __name__ == '__main__':
    unittest.main()
