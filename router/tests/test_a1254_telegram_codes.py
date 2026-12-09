# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-54 (owner 18.11.2026): every Telegram message names its code as «DB-CODE (numeric) FORMER-CODE — text».

The message kinds of private/TELEGRAM-CODES-DESIGN-20261118.ru.md with a code: vendor notice, writer alarm, boot (Auto did not
resume), outside change, lane country change, lane audit, brief report, report server line, delivery test, restore notice.
Python expectations are written out; the Lua twins (all of the kinds above except the restore notice, which has no Lua twin:
restore_apply runs in Python, kind 13 of the design, excluded from the parity test on purpose) must give the same bytes.
Period summary, boot-carry notice, boot-online notice and experiment progress got database rows in E1 (TELEGRAM-REPORT-PERIOD,
TELEGRAM-BOOT-CARRY, TELEGRAM-BOOT-ONLINE, EXPERIMENT-PROGRESS/FINISHED) and print «Code: ...» (tests: test_a1254_e1_codes.py)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
ROUTER = TESTS.parent
LIB = ROUTER/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import errdb  # noqa: E402
import lane_audit  # noqa: E402
import lane_free  # noqa: E402
import restore_point  # noqa: E402
import telegram_brief  # noqa: E402
import telegram_report  # noqa: E402

TZ = 'CET-1CEST,M3.5.0,M10.5.0/3'
os.environ['TZ'] = TZ
time.tzset()

TABLE = str(ROUTER/'files/www/luci-static/resources/homensai-vpn/errdb.txt')
LUA = shutil.which('lua5.1')
HELD = 'VPN-PAIR-147 (005-001-147) PAIR-OUTSIDE-CHANGE-HELD'
INPUT = {
    'vendor': {'reason': 'VENDOR-BUSY-RTP-LOCK-LIVE', 'busy_seconds': 12, 'vendor_lock_pid': 321, 'vendor_workers': 2},
    'writer': {'code': 'WRITER-UNRESOLVED-ALARM', 'command': 'uci', 'age': 700},
    'boot': 'AUTO-RESUME-UNCONFIRMED',
    'outside': [{'decision': 'HOLD', 'trigger': 'PAIR-EXTERNAL-CONFIG-CHANGE', 'packages': ['x'], 'why': 'FOREIGN-PACKAGES', 'time': 1763200000},
                {'decision': 'ADOPT', 'trigger': 'PAIR-EXTERNAL-CONFIG-CHANGE', 'packages': ['y'], 'why': 'ADOPT-PACKAGES-ONLY', 'time': 1763200000},
                {'decision': 'RELEASE', 'release': 'STOP', 'trigger': 'OWNER-STOP', 'packages': [], 'why': 'OWNER-STOP', 'time': 1763200000}],
    'lane': {'id': 2, 'purpose': 'work', 'change': {'from': 'DE', 'to': 'NL'}},
    'finding': {'code': 'LANE-NO-SPARE-SERVER', 'lane': 1, 'severity': 'yellow', 'detail_en': 'd', 'detail_ru': 'д', 'fix_en': 'f', 'fix_ru': 'ф'},
    'status': {'native_failover': {'state': 'OBSERVING', 'alarm': 'SWITCH-002'},
               'native_history': {'error': True, 'events': []},
               'profiles': [{'name': 'wg', 'protocol': 'wireguard', 'interface': 'wg0', 'role': 'source', 'code': 'VPN-003', 'rtt_ms': 40}]},
    'marker': {'uptime': 95, 'primary': True, 'name': 'wg'}, 'online': 42,
    'start': 1763196400, 'finish': 1763200000}


def python_texts():
    with mock.patch.object(errdb, 'TABLE', TABLE):
        out = [telegram_report.vendor_notice_text(INPUT['vendor']), telegram_report.writer_notice_text(INPUT['writer'])]
        out += [telegram_report.boot_notice_text(INPUT['boot'], lang) for lang in ('en', 'ru', None)]
        out += [telegram_report.outside_text(item, 0, None) for item in INPUT['outside']]
        lane = INPUT['lane']
        out += [lane_free.telegram_text(lane['id'], lane['purpose'], lane['change'], 'srv', lang) for lang in ('en', 'ru', None)]
        out += [lane_audit.telegram_text(INPUT['finding'], lang) for lang in ('en', 'ru', None)]
        out.append(telegram_brief.format_brief(INPUT['status'], INPUT['start'], INPUT['finish'], INPUT['finish']))
        out.append(telegram_report.format_report(INPUT['status'], 60, INPUT['finish'], ['servers'], 'ru'))
        out += [telegram_report.boot_carry_text(INPUT['marker'], lang) for lang in ('en', 'ru', None)]
        out += [telegram_report.online_text(INPUT['online'], lang) for lang in ('en', 'ru', None)]
    return out


class CodesTest(unittest.TestCase):
    def setUp(self):
        self.texts = python_texts()

    def test_vendor_and_writer_notices(self):
        vendor, writer = self.texts[0], self.texts[1]
        self.assertTrue(vendor.startswith('HomenSAI Auto VPN notice: VPN-SRV-027 (005-010-027) VENDOR-BUSY-RTP-LOCK-LIVE — '))
        self.assertIn('blocked by VPN-SRV-042 (005-010-042) VENDOR-WORKER-BUSY — Router firmware is busy for 12 s.', vendor)
        self.assertTrue(writer.startswith('HomenSAI Auto VPN notice: VPN-PAIR-258 (005-001-258) WRITER-UNRESOLVED-ALARM — '))
        self.assertIn('\nVPN-PAIR-258 (005-001-258) WRITER-UNRESOLVED-ALARM — Команда записи настроек не подтвердила завершение\nПрограмма', writer)

    def test_boot_notice_in_both_languages(self):
        en, ru, both = self.texts[2:5]
        self.assertIn('Last code: VPN-PAIR-014 (005-001-014) AUTO-RESUME-UNCONFIRMED\n', en)
        self.assertIn('Последний код: VPN-PAIR-014 (005-001-014) AUTO-RESUME-UNCONFIRMED\n', ru)
        self.assertEqual(both, en+'\n\n'+ru)

    def test_outside_change(self):
        held, adopted, released = self.texts[5:8]
        self.assertTrue(held.startswith('HomenSAI Auto VPN notice: %s — Settings changed outside the app: your decision is needed\n' % HELD))
        self.assertIn('\n\nУведомление HomenSAI Auto VPN: %s — Настройки изменены вне приложения: нужно ваше решение\n' % HELD, held)
        self.assertTrue(adopted.startswith('HomenSAI Auto VPN notice: VPN-PAIR-146 (005-001-146) PAIR-OUTSIDE-CHANGE-ADOPTED — '))
        # a12-54 E1: RELEASED has its own database row and short title
        self.assertTrue(released.startswith('HomenSAI Auto VPN notice: VPN-PAIR-364 (005-001-364) PAIR-OUTSIDE-CHANGE-RELEASED — The hold of a change made outside the app has ended\n'))

    def test_lanes(self):
        free_en, free_ru, free_both, audit_en, audit_ru, audit_both = self.texts[8:14]
        self.assertTrue(free_en.endswith('Code VPN-PAIR-299 (005-001-299) LANE-COUNTRY-CHANGED — The lane exit country changed.'))
        self.assertTrue(free_ru.endswith('Код VPN-PAIR-299 (005-001-299) LANE-COUNTRY-CHANGED — Страна выхода полосы сменилась.'))
        self.assertEqual(free_both, free_en+'\n\n'+free_ru)
        self.assertIn('\nCode VPN-PAIR-301 (005-001-301) LANE-NO-SPARE-SERVER — Lane: only one server in a protocol. d\n', audit_en)
        self.assertIn('\nКод VPN-PAIR-301 (005-001-301) LANE-NO-SPARE-SERVER — Полоса: в протоколе только один сервер. д\n', audit_ru)
        self.assertEqual(audit_both, audit_en+'\n\n'+audit_ru)

    def test_brief_and_report_server_line(self):
        brief, report = self.texts[14], self.texts[15]
        self.assertIn('Авария: VPN-PAIR-222 (005-001-222) SWITCH-002', brief)
        self.assertIn('Primary channel · wg · wireguard · VPN-MON-047 (005-002-047) VPN-003 — Часть защищённых соединений не проходит · HTTPS 40 ms', report)

    def test_e1_notification_codes(self):
        carry_en, carry_ru, carry_both, online_en, online_ru, online_both = self.texts[16:22]
        self.assertEqual(carry_en.split('\n')[1], 'Code: VPN-TG-028 (005-008-028) TELEGRAM-BOOT-CARRY — Notice: internet is back after a power cut')
        self.assertTrue(carry_ru.split('\n')[1].startswith('Код: VPN-TG-028 (005-008-028) TELEGRAM-BOOT-CARRY — '))
        self.assertEqual(carry_both, carry_en+'\n\n'+carry_ru)
        self.assertTrue(online_en.endswith('\nCode: VPN-TG-029 (005-008-029) TELEGRAM-BOOT-ONLINE — Notice: internet for the devices after power-on'))
        self.assertIn('\nКод: VPN-TG-029 (005-008-029) TELEGRAM-BOOT-ONLINE — ', online_ru)
        self.assertEqual(online_both, online_en+'\n\n'+online_ru)
        self.assertIn('Код: VPN-TG-030 (005-008-030) TELEGRAM-REPORT-PERIOD — Отчёт за период', self.texts[14])
        self.assertIn('Code: VPN-TG-030 (005-008-030) TELEGRAM-REPORT-PERIOD — Отчёт за период', self.texts[15])

    def test_experiment_text_names_its_code(self):
        import experiment
        state = {'spec': {'method': 'm'}, 'started': 1763196400, 'ends': 1763200000, 'status': 'running'}
        rep = {'metrics': {'x': {}}, 'primary': 'x', 'recommend': 'wait'}
        cat = {'metrics': {'x': {'title': ('рус', 'eng')}}}
        with mock.patch.object(errdb, 'TABLE', TABLE), mock.patch.object(experiment, 'fmt_adv', lambda m: 'n/a'):
            progress = experiment.telegram_text(state, rep, 1763198000, cat)
            final = experiment.telegram_text(dict(state, status='finished'), rep, 1763200000, cat, True)
        self.assertIn('Код: VPN-TG-031 (005-008-031) EXPERIMENT-PROGRESS — Эксперимент: промежуточное сообщение', progress)
        self.assertIn('Code: VPN-TG-031 (005-008-031) EXPERIMENT-PROGRESS — Experiment: progress message', progress)
        self.assertIn('Code: VPN-TG-032 (005-008-032) EXPERIMENT-FINISHED — Experiment: final message', final)

    def test_history_001_in_the_report(self):
        with mock.patch.object(errdb, 'TABLE', TABLE):
            text = telegram_report.format_report(INPUT['status'], 60, INPUT['finish'], ['controller_events'], 'en')
        self.assertIn('Controller history unavailable: VPN-SYS-008 (005-014-008) HISTORY-001 — ', text)

    def test_restore_notice_in_both_languages(self):
        with mock.patch.object(errdb, 'TABLE', TABLE):
            text = restore_point.notice_text('n', 's')
        self.assertTrue(text.startswith('HomenSAI Auto VPN notice: VPN-INST-099 (005-003-099) PREINSTALL-RESTORE-STARTED — '))
        self.assertIn('\nVPN-INST-099 (005-003-099) PREINSTALL-RESTORE-STARTED — «Вернуть как было»: восстановление началось\nВладелец нажал', text)
        self.assertIn('(n, s)', text)

    def test_restore_notice_survives_a_percent_in_a_title(self):
        with mock.patch.object(restore_point, '_code_line', lambda code, lang: 'X 100% %s %d'):
            text = restore_point.notice_text('n', 's')
        self.assertIn('X 100% %s %d', text)
        self.assertIn('(n, s)', text)

    def test_delivery_test_text_names_its_code(self):
        # a12-112 (owner 02.12.2026 14:02): the test message speaks the page language (appearance_language), code + numeric + decoding in it
        import agent
        for lang, first in (('ru', 'HomenSAI Auto VPN: проверка доставки. Это не данные измерений роутера.'),
                            ('en', telegram_report.TEST_TEXT), (None, telegram_report.TEST_TEXT)):
            sent = []
            runtime = Path(os.environ.get('TMPDIR', '/tmp'))/('a1254-test-runtime-%s' % lang)
            with mock.patch.object(errdb, 'TABLE', TABLE), mock.patch.object(agent, 'RUNTIME', runtime), \
                    mock.patch.object(telegram_report, 'config_snapshot', lambda lang=lang: {'telegram_enabled': '1', 'appearance_language': lang or ''}), \
                    mock.patch.object(telegram_report, 'send_message', lambda config, text: sent.append(text)):
                runtime.mkdir(parents=True, exist_ok=True)
                try:
                    os.unlink(runtime/'telegram-test.json')
                except OSError:
                    pass
                reply = telegram_report.send_test()
            self.assertEqual(reply['code'], 'TELEGRAM-TEST-DELIVERED')
            self.assertEqual(len(sent), 1, lang)
            self.assertEqual(sent[0].split('\n')[0], first, lang)
            self.assertRegex(sent[0].split('\n')[1], r'^VPN-TG-021 \(005-008-021\) TELEGRAM-TEST-DELIVERED — ', lang)
            if lang == 'ru':
                self.assertEqual(sent[0].split('\n')[1], 'VPN-TG-021 (005-008-021) TELEGRAM-TEST-DELIVERED — Тестовое сообщение доставлено')

    def test_without_the_table_every_message_keeps_its_bare_code(self):
        with mock.patch.object(errdb, 'TABLE', '/nonexistent/errdb.txt'):
            self.assertTrue(telegram_report.vendor_notice_text(INPUT['vendor']).startswith('HomenSAI Auto VPN notice: VENDOR-BUSY-RTP-LOCK-LIVE\n'))
            self.assertIn('Last code: AUTO-RESUME-UNCONFIRMED\n', telegram_report.boot_notice_text('AUTO-RESUME-UNCONFIRMED', 'en'))
            self.assertTrue(restore_point.notice_text('n', 's').startswith('HomenSAI Auto VPN notice: PREINSTALL-RESTORE-STARTED\n'))

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twins_give_the_same_texts(self):
        out = subprocess.run([LUA, str(TESTS/'lua/a1254_codes_fixture.lua'), TABLE], input=json.dumps(INPUT), capture_output=True,
                             text=True, encoding='utf-8', timeout=60, env=dict(os.environ, TZ=TZ))
        self.assertEqual(out.returncode, 0, out.stderr)
        lua = out.stdout.split('\n\x1e\n')
        self.assertEqual(len(lua), len(self.texts))
        for index, (got, want) in enumerate(zip(lua, self.texts)):
            self.assertEqual(got, want, 'message %d' % index)


if __name__ == '__main__':
    unittest.main()
