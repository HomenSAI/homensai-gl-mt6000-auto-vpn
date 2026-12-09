# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-54 (U1): the countdown «Auto is returning: ~N s» after a power-on (boot_return.py, Lua twin lua/boot_return.lua).

Shared cases: boot_return_cases.json (Python and Lua give the same field). The recorder writes one duration per boot, only inside
the boot window, the newest ten. The page text is checked by test_boot_return_ui.js."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
LIB = TESTS.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import agent  # noqa: E402
import boot_return as B  # noqa: E402

LUA = shutil.which('lua5.1')
ON = {'requested': 'on'}
CASES = json.loads((TESTS/'boot_return_cases.json').read_text(encoding='utf-8'))


class FieldTest(unittest.TestCase):
    def test_shared_cases(self):
        for case in CASES['field']:
            got = B.field(case['uptime'], case['native'], case['fast_boot'], case['auto'], case['durations'])
            self.assertEqual(got, case['expect'], case['name'])
        for case in CASES['estimate']:
            self.assertEqual(B.estimate(case['durations']), case['expect'], case['durations'])

    def test_never_a_negative_number_and_the_texts_name_the_stage(self):
        native = {'state': 'BLOCKED'}
        for up in range(0, B.WINDOW+1, 7):
            got = B.field(up, native, None, {'requested': 'on'}, [])
            self.assertIsNotNone(got)
            self.assertTrue(got['left'] is None or got['left'] > 0)
            self.assertNotIn('-', got['ru'].split('·')[0])
            self.assertEqual(got['longer'], got['left'] is None)
        got = B.field(90, None, None, {'requested': 'on'}, [])
        self.assertTrue(got['ru'].startswith('Auto возвращается: ~110 с · ждём, пока GL.iNet закончит свой запуск'))
        self.assertTrue(got['en'].startswith('Auto is returning: ~110 s · waiting for GL.iNet to finish its start'))
        self.assertIn('Справка', got['ru']);self.assertIn('Help', got['en'])


class HelpTopicTest(unittest.TestCase):
    """H1: the built-in Help topic the countdown line points to (RU/EN, the measured stage table, GL.iNet start is not our program)."""
    def test_the_topic_is_in_the_source_and_in_the_built_lazy_module(self):
        root = TESTS.parent
        built = next((root/'files/www/luci-static/resources/homensai-vpn').glob('help2*.js'), None)
        version = json.loads((root.parent/'VERSION.json').read_text(encoding='utf-8'))['application']['ui_lazy_modules']
        built = root/'files/www/luci-static/resources'/next(m for m in version if '/help' in m)
        for path in (root/'help_panel.inc.js', built):
            text = path.read_text(encoding='utf-8')
            self.assertIn('auto-return-after-power-on', text, path.name)
            for phrase in ('~3 минуты', '~3 minutes', 'не работа нашей программы', 'not the work of our program', 'from about 72 s',
                           '0–62 с', '76–134 s', '162–169', '176 s', '185–250', 'would overwrite the routes of Auto',
                           'дольше обычного', 'longer than usual'):
                self.assertIn(phrase, text, (path.name, phrase))
        self.assertIn(B.HELP[0].split('«')[1].split('»')[0], (root/'help_panel.inc.js').read_text(encoding='utf-8'))


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp/'run').mkdir();(self.tmp/'etc').mkdir()
        patches = [mock.patch.object(agent, 'RUNTIME', self.tmp/'run'), mock.patch.object(agent, 'PERSIST', self.tmp/'etc')]
        for p in patches:p.start();self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def stored(self):
        path = self.tmp/'etc'/B.FILE
        return json.loads(path.read_text()) if path.exists() else None

    def test_one_duration_per_boot_at_the_first_observing(self):
        self.assertFalse(B.note('BLOCKED', 100.2, ON))
        self.assertTrue(B.note('OBSERVING', 187.9, ON))
        self.assertFalse(B.note('OBSERVING', 300, ON))
        self.assertEqual(self.stored(), {'durations': [187]})
        self.assertEqual(B.history(), [187])

    def test_an_owner_start_later_in_the_boot_is_no_boot_return(self):
        # a12-54 D3-old: Auto was off (or not yet requested) in the first 150 s: the first OBSERVING at 400 s is the owner's Start
        self.assertFalse(B.note('SERVICE-STOPPED', 100, {'requested': 'off'}))
        self.assertFalse(B.note('BLOCKED', 300, ON))   # requested on only after the early part of the boot
        self.assertFalse(B.note('OBSERVING', 400, ON))
        self.assertIsNone(self.stored())
        self.assertFalse(B.note('OBSERVING', 410, ON))

    def test_outside_the_boot_window_only_the_marker_is_written(self):
        self.assertFalse(B.note('BLOCKED', 50, ON))
        self.assertFalse(B.note('OBSERVING', 5000, ON))
        self.assertIsNone(self.stored())
        self.assertFalse(B.note('OBSERVING', 100, ON))  # the boot already had its OBSERVING
        self.assertIsNone(self.stored())

    def test_keeps_the_newest_ten_and_drops_garbage(self):
        (self.tmp/'etc'/B.FILE).write_text(json.dumps({'durations': list(range(100, 112))+['x', -1, 99999]}))
        self.assertEqual(B.history(), list(range(102, 112)))
        self.assertFalse(B.note('BLOCKED', 20, ON))
        self.assertTrue(B.note('OBSERVING', 250, ON))
        self.assertEqual(self.stored()['durations'], list(range(103, 112))+[250])
        (self.tmp/'etc'/B.FILE).write_text('not json')
        self.assertEqual(B.history(), [])

    def test_never_raises(self):
        self.assertFalse(B.note('OBSERVING', None, ON))
        with mock.patch.object(agent, 'atomic_json', side_effect=OSError('full')):
            os.remove(self.tmp/'run'/B.SEEN) if (self.tmp/'run'/B.SEEN).exists() else None
            self.assertFalse(B.note('OBSERVING', 100, ON))

    def test_status_reply_carries_the_field(self):
        status = {'native_failover': {'state': 'BLOCKED'}, 'auto_control': {'requested': 'on'}, 'fast_boot': None}
        with mock.patch.object(agent, 'fast_boot_uptime', lambda: 90.0):
            got = B.field(agent.fast_boot_uptime(), status['native_failover'], status['fast_boot'], status['auto_control'], B.history())
        self.assertEqual(got['left'], 110)


@unittest.skipUnless(LUA, 'lua5.1 is not installed')
class LuaTwinTest(unittest.TestCase):
    def run_lua(self, mode, payload):
        out = subprocess.run([LUA, str(TESTS/'lua/boot_return_fixture.lua'), mode], input=json.dumps(payload), capture_output=True,
                             text=True, encoding='utf-8', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_shared_cases(self):
        got = self.run_lua('cases', CASES)
        self.assertEqual(got['field'], [c['expect'] for c in CASES['field']])
        self.assertEqual(got['estimate'], [c['expect'] for c in CASES['estimate']])

    def test_recorder(self):
        on = {'requested': 'on'}
        got = self.run_lua('note', [{'state': 'BLOCKED', 'uptime': 100, 'auto': on}, {'state': 'OBSERVING', 'uptime': 187.9, 'auto': on}, {'state': 'OBSERVING', 'uptime': 300, 'auto': on}])
        self.assertEqual(got, {'recorded': [False, True, False], 'durations': [187], 'writes': 1})
        got = self.run_lua('note', [{'state': 'BLOCKED', 'uptime': 50, 'auto': on}, {'state': 'OBSERVING', 'uptime': 5000, 'auto': on}, {'state': 'OBSERVING', 'uptime': 100, 'auto': on}])
        self.assertEqual(got, {'recorded': [False, False, False], 'durations': [], 'writes': 0})
        got = self.run_lua('note', [{'state': 'BLOCKED', 'uptime': 300, 'auto': on}, {'state': 'OBSERVING', 'uptime': 400, 'auto': on}])
        self.assertEqual(got, {'recorded': [False, False], 'durations': [], 'writes': 0})  # an owner Start later in the boot


if __name__ == '__main__':
    unittest.main()
