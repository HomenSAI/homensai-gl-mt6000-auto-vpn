# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-103 (owner 28.11.2026 «Telegram по режиму»): the mode line of every Telegram message (tg_mode, Lua twin lua/tg_mode.lua), the notices
that fit the mode (telegram_report.deliver / wg_endpoint_notice) and the «Свой VPN» wording of the GL-config notices (wg_endpoint_fix)."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-vpn')
sys.path.insert(0, LIB)
sys.path.insert(0, HERE)
import tg_mode as T  # noqa: E402
import gen_tg_mode_cases as G  # noqa: E402

with open(os.path.join(HERE, 'tg_mode_cases.json'), encoding='utf-8') as _f:
    CASES = json.load(_f)
BY = {g['name']: g for g in CASES['gather']}


def facts(name):
    return BY[name]['facts']


class CasesCurrent(unittest.TestCase):
    def test_the_shared_cases_file_is_current(self):
        self.assertEqual(G.build(), CASES, 'run python3 router/tests/gen_tg_mode_cases.py')


class ModeLine(unittest.TestCase):
    def test_own_wireguard_names_protocol_server_internet_and_lines(self):
        self.assertEqual(BY['own-wg']['line']['ru'], 'Режим: Свой VPN\n• Протокол: WireGuard\n• Сервер: de901.example-vpn.test (DE, Frankfurt)'
                         '\n• Интернет через VPN: да\n• Линий: 2\n• Скорость: ↓ 45 Мбит/с ↑ 9,5 Мбит/с (замер '
                         + '02.12 12:45)')  # the cases are built in UTC
        self.assertEqual(BY['own-wg']['line']['en'], 'Mode: Own VPN\n• Protocol: WireGuard\n• Server: de901.example-vpn.test (DE, Frankfurt)'
                         '\n• Internet via VPN: yes\n• Lines: 2\n• Speed: ↓ 45 Mbit/s ↑ 9.5 Mbit/s (measured '
                         + '02.12 12:45)')

    def test_speed_last_known_only_read_never_measured(self):
        # a12-112 (owner 02.12.2026 13:58): the newest row with a speed; one direction missing = unknown; damaged / none = not measured
        self.assertIn('\n• Скорость: ↓ 7,3 Мбит/с ↑ неизвестно (замер ', BY['gl-speed-down-only']['line']['ru'])
        self.assertIn('\n• Speed: ↓ 7.3 Mbit/s ↑ unknown (measured ', BY['gl-speed-down-only']['line']['en'])
        self.assertTrue(BY['gl-speed-damaged']['line']['ru'].endswith('\n• Скорость: ещё не измерялась'))
        self.assertTrue(BY['own-nothing-known']['line']['en'].endswith('\n• Speed: not measured yet'))
        self.assertIsNone(T.speed_of(lambda p: None))
        self.assertEqual(T.SPEED_FILE, '/etc/homensai-vpn/speed-history.json')
        import inspect
        self.assertNotIn('speed_test', inspect.getsource(T), 'the message never starts a speed test')

    def test_own_openvpn_server_comes_from_the_executor_host(self):
        self.assertIn('• Протокол: OpenVPN\n• Сервер: pl12.example-vpn.test (PL)\n', BY['own-ovpn']['line']['ru'])
        self.assertIn('• Сервер: 192.0.2.9\n', BY['own-ovpn-unknown-host']['line']['ru'])

    def test_a_silent_pair_says_no_internet_and_keeps_the_pair_server(self):
        self.assertIn('de901.example-vpn.test (DE, Frankfurt)\n• Интернет через VPN: нет', BY['own-pair-silent']['line']['ru'])

    def test_unknown_values_say_unknown(self):
        self.assertEqual(BY['own-nothing-known']['line']['ru'], 'Режим: Свой VPN\n• Протокол: неизвестно\n• Сервер: неизвестно\n'
                         '• Интернет через VPN: неизвестно\n• Линий: неизвестно\n• Скорость: ещё не измерялась')
        self.assertIn('• Internet via VPN: unknown', BY['own-egress-stale']['line']['en'])
        self.assertEqual(BY['gl-status-unknown']['line']['ru'], 'Режим: GL\n• VPN GL: неизвестно\n• Auto: выключен\n• Скорость: ещё не измерялась')
        self.assertEqual(BY['gl-missing-file']['line']['en'], 'Mode: GL\n• GL VPN: not up\n• Auto: unknown\n• Speed: not measured yet')
        self.assertEqual(T.mode_line(None, 'ru'), 'Режим: неизвестно')

    def test_gl_and_transitions(self):
        self.assertEqual(BY['gl-auto-off']['line']['ru'], 'Режим: GL\n• VPN GL: wgclient2\n• Auto: выключен\n• Скорость: ещё не измерялась')
        self.assertEqual(BY['enabling']['line']['ru'], 'Режим: переход — включается «Свой VPN»')
        self.assertEqual(BY['restoring']['line']['ru'], 'Режим: переход — возврат на GL')
        self.assertEqual(BY['hold']['line']['ru'], 'Режим: переход — возврат на GL, блокировка держится (ждём VPN GL)')
        self.assertEqual(BY['orphan-hold']['facts']['mode'], 'hold')
        for name in ('damaged-mode', 'empty-mode', 'missing-with-mark', 'strange-mode'):
            self.assertEqual(BY[name]['facts']['mode'], 'unknown', name)
            self.assertEqual(BY[name]['class'], 'transition', name)

    def test_names_are_cleaned(self):
        line = BY['own-hostile-name']['line']['en']
        self.assertNotIn('<', line)
        self.assertEqual(line.count('\n'), 5)  # the header + five bullets: a hostile name never adds a line
        self.assertNotIn('Germany', line)

    def test_gather_never_raises(self):
        def boom(path):
            raise OSError('x')
        f = T.gather(boom, {'profiles': 7}, 'x')
        self.assertEqual(f['mode'], 'gl')
        self.assertEqual(T.gather(lambda p: {}[p], None, None)['mode'], 'gl')


class Frame(unittest.TestCase):
    def out(self, f, t, report=False):
        return next(x['out'] for x in CASES['frame'] if x['facts'] == f and x['text'] == t and x['report'] == report)

    def test_code_line_first_then_mode_line_in_every_language(self):
        lines = self.out('own-wg', 'bilingual').split('\n')
        self.assertTrue(lines[0].startswith('VPN-SRV-049 (005-010-049)'))
        self.assertTrue(lines[1].startswith('Mode: Own VPN'))
        self.assertTrue(lines[10].startswith('Режим: Свой VPN'))

    def test_title_then_code_puts_the_mode_after_the_code(self):
        self.assertEqual(self.out('gl-auto-off', 'title-then-code').split('\n')[2:6], ['Mode: GL', '• GL VPN: wgclient2', '• Auto: off', '• Speed: not measured yet'])

    def test_report_note_only_outside_gl(self):
        self.assertIn('describe GL, not the current VPN', self.out('own-wg', 'report', True))
        self.assertNotIn('describe GL', self.out('own-wg', 'report', False))
        self.assertNotIn('describe GL', self.out('gl-auto-off', 'report', True))
        self.assertIn('may be incomplete', self.out('hold', 'report', True))

    def test_test_marker_once(self):
        self.assertTrue(self.out('gl-two-clients-test', 'code-first').startswith('[test] VPN-SRV-048'))
        self.assertEqual(self.out('gl-two-clients-test', 'already-test').count('[тест]'), 1)
        self.assertFalse(self.out('own-wg', 'code-first').startswith('['))

    def test_a_framed_text_is_not_framed_twice(self):
        self.assertEqual(self.out('own-wg', 'already-framed'), CASES['texts']['already-framed'])
        once = T.frame('X-Y (001-001-001) a\nb', facts('own-wg'))
        self.assertEqual(T.frame(once, facts('hold')), once)

    def test_summary_mode_line_after_the_header(self):
        self.assertTrue(self.out('hold', 'summary').split('\n')[1].startswith('Режим: переход'))

    def test_frame_never_raises(self):
        self.assertIsNone(T.frame(None, {}))
        self.assertEqual(T.frame('a', 'not facts'), 'a\nMode: unknown')


class MarkSentRace(unittest.TestCase):
    """Review X1: another process appends and trims the ring (NOTICE_KEEP) between pending_notice() and mark_sent()."""
    def setUp(self):
        import tempfile
        import wg_endpoint_fix
        self.w = wg_endpoint_fix
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        patcher = mock.patch.object(wg_endpoint_fix, 'NOTICES_PATH', os.path.join(self.dir, 'n.json'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def ring(self, items):
        self.w._write(self.w.NOTICES_PATH, {'v': 1, 'items': items})

    def items(self):
        return self.w._read(self.w.NOTICES_PATH)['items']

    @staticmethod
    def entry(n):
        return {'code': 'WG-ENDPOINT-CORRECTED', 'key': 'k%d' % n, 'at': 1000 + n, 'name': 'n%d' % n}

    def test_the_ring_shifted_marks_the_same_notice(self):
        self.ring([self.entry(i) for i in range(8)])
        index, item = self.w.pending_notice()
        self.assertEqual((index, item['key']), (0, 'k0'))
        self.ring([self.entry(i) for i in range(2, 10)])  # trimmed by two: k0 gone; index 0 is now k2
        self.assertFalse(self.w.mark_sent(index, item), 'the gone notice is a no-op')
        self.assertFalse(any(x.get('sent') for x in self.items()), 'no other notice was marked')
        self.ring([self.entry(i) for i in range(1, 9)])  # k1 moved from index 1 to index 0
        index, item = 1, self.entry(1)
        self.assertTrue(self.w.mark_sent(index, item))
        self.assertEqual([x['key'] for x in self.items() if x.get('sent')], ['k1'])

    def test_the_index_form_still_works(self):
        self.ring([self.entry(0), self.entry(1)])
        self.assertTrue(self.w.mark_sent(1))
        self.assertEqual([x['key'] for x in self.items() if x.get('sent')], ['k1'])


class LuaTwin(unittest.TestCase):
    def test_lua_twin_gives_the_same_answers(self):
        lua = shutil.which('lua5.1') or shutil.which('lua')
        if lua is None:
            self.skipTest('no lua')
        r = subprocess.run([lua, 'test_tg_mode.lua'], cwd=os.path.join(HERE, 'lua'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
                           env=dict(os.environ, TZ='UTC'))  # a12-112: the cases are UTC (the speed time)
        self.assertEqual(r.returncode, 0, r.stdout.decode('utf-8', 'replace'))


class Notices(unittest.TestCase):
    """The mode decides which notices fit (telegram_report)."""
    def setUp(self):
        import telegram_report
        self.tr = telegram_report

    def test_gates(self):
        tr = self.tr
        self.assertTrue(tr.gl_only(facts('gl-auto-off')))
        self.assertFalse(tr.auto_advice(facts('gl-auto-off')))
        self.assertTrue(tr.auto_advice(facts('gl-missing-file')))
        for name in ('own-wg', 'enabling', 'hold', 'damaged-mode'):
            self.assertFalse(tr.gl_only(facts(name)), name)
            self.assertFalse(tr.auto_advice(facts(name)), name)
        self.assertTrue(tr.gl_only(None), 'unknown facts suppress nothing')

    def run_notice(self, mode_name, item):
        import wg_endpoint_fix
        sent, marked = [], []
        with mock.patch.object(wg_endpoint_fix, 'pending_notice', return_value=(0, item)), \
                mock.patch.object(wg_endpoint_fix, 'mark_sent', side_effect=lambda i, it=None: marked.append(i)), \
                mock.patch.object(self.tr, 'send_message', side_effect=lambda c, t: sent.append(t)), \
                mock.patch.object(self.tr, 'option', return_value='ru'), \
                mock.patch('auto_control.control_lock') as lock:
            lock.return_value.__enter__ = lambda s: None
            lock.return_value.__exit__ = lambda s, *a: False
            state = self.tr.wg_endpoint_notice({}, {}, 100, facts(mode_name))
        return state, sent, marked

    def test_fw_zone_missing_in_a_transition_is_dropped(self):
        state, sent, marked = self.run_notice('hold', {'code': 'FW3-TUNNEL-ZONE-MISSING', 'interface': 'wgclient2'})
        self.assertEqual((sent, marked, state), ([], [0], {}))

    def test_other_gl_notices_wait_in_a_transition(self):
        state, sent, marked = self.run_notice('restoring', {'code': 'WG-ENDPOINT-CORRECTED', 'name': 'a', 'old': 'b', 'new': 'c'})
        self.assertEqual((sent, marked), ([], []))

    def test_own_mode_wording_and_gl_wording_have_no_auto_advice(self):
        _, sent, _ = self.run_notice('own-wg', {'code': 'FW3-TUNNEL-ZONE-MISSING', 'interface': 'wgclient2'})
        self.assertEqual(len(sent), 1)
        self.assertIn('Сейчас VPN ведёт «Свой VPN»', sent[0])
        self.assertNotIn('Auto', sent[0])
        _, sent, _ = self.run_notice('gl-auto-off', {'code': 'FW3-TUNNEL-ZONE-MISSING', 'interface': 'wgclient2'})
        self.assertNotIn('Auto', sent[0])
        self.assertIn('Пересоздайте линию в GL', sent[0])
        _, sent, _ = self.run_notice('own-wg', {'code': 'WG-ENDPOINT-ROLLBACK', 'interface': 'wgclient1'})
        self.assertIn('важно после возврата на GL', sent[0])

    def test_send_message_frames_with_the_mode(self):
        captured = []
        tr = self.tr
        with mock.patch.object(tr, 'carrier', return_value={'device': 'wgclient1', 'mark': 0, 'profile': 'p'}), \
                mock.patch.object(tr, 'resolve_through', return_value='149.154.167.220'), \
                mock.patch.object(tr, 'exchange', side_effect=lambda b, a, p, payload: (captured.append(payload), (200, b'{"ok":true}'))[1]), \
                mock.patch.object(tr, 'mode_facts', return_value=facts('own-wg')):
            tr.send_message({'telegram_token': '1:abc', 'telegram_chat': '-100'}, 'VPN-X-1 (001-001-001) X — t\nbody')
        text = json.loads(captured[0])['text']
        block = BY['own-wg']['line']['en']
        self.assertEqual('\n'.join(text.split('\n')[1:1 + block.count('\n') + 1]), block)  # a13-119: the mode block is several lines


if __name__ == '__main__':
    unittest.main()
