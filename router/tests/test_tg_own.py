# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-108 tg (owner 29.11.2026 22:00 «Почему тут нет данных по времени включения инета? Это нужно сделать.»; 22:05 «когда поднялся канал,
какой и за сколько + информация по ошибкам»; 22:23 the layouts A / B / D): the «Own VPN» part of the Telegram messages (tg_own, Lua twin
lua/tg_own.lua; shared cases tg_own_cases.json), the power-cut notice VPN-OWN-380 with the timeline (telegram_report.ownvpn_notice) and the
periodic report in «Свой VPN» mode without the GL channel lines (telegram_report.deliver / format_report).
Failing before this change: the 380 notice had no times at all; the hourly report in «Свой VPN» mode listed the GL channels with
VPN-SET-049 PROFILE-INACTIVE and no data."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-vpn')
sys.path.insert(0, LIB)
sys.path.insert(0, HERE)
import gen_tg_own_cases as G  # noqa: E402
import tg_own as O  # noqa: E402

with open(os.path.join(HERE, 'tg_own_cases.json'), encoding='utf-8') as _f:
    CASES = json.load(_f)
NOTICE = {c['name']: c['out'] for c in CASES['notice']}
REPORT = {c['name']: c['out'] for c in CASES['report']}


class CasesCurrent(unittest.TestCase):
    def test_the_shared_cases_file_is_current(self):
        self.assertEqual(json.loads(json.dumps(G.build(), ensure_ascii=False)), CASES, 'run python3 router/tests/gen_tg_own_cases.py')


class Notice(unittest.TestCase):
    """The owner's order: every channel - when, which, how fast after the power-on; then the codes; then the rest."""

    def test_compact_layout_a(self):
        out = NOTICE['cut-exact']['compact:ru']
        self.assertEqual(out[:4], ['⚡ Питание пропадало · Свой VPN', '09:54:30 → 09:55:00 включено', '✅ Основной VPN · WG de1538 DE',
                                   '09:56:52 · за 1 м 52 с'])
        self.assertIn('✅ Линия netflix · OVPN es45 ES', out)
        self.assertIn('🌐 Без интернета: до 2 м 22 с', out)
        i = out.index('⚠ Ошибки')
        self.assertEqual(out[i + 1], 'VPN-OWN-002 (005-015-002)', 'perm first')
        self.assertTrue(out[i + 4].startswith('Туннель несколько раз подряд не ответил') and out[i + 4].endswith(' — 2×'))
        self.assertIn('VPN-OWN-380 (005-015-380)', out)
        self.assertNotIn('VPN-OWN-052 (005-015-052)', out, 'an info code is no error')

    def test_lamps_layout_b(self):
        out = NOTICE['cut-exact']['lamps:ru']
        self.assertEqual(out[0], '🟢 GL-MT3000 · Свой VPN · интернет есть')
        self.assertEqual(out[2], '━━━━━ Каналы ━━━━━')
        self.assertEqual(out[3:6], ['🟢 Основной VPN (WireGuard)', 'de1538 · Германия', 'поднялся 09:56:52 · за 1 мин 52 с'])
        self.assertIn('🟢 Линия c2 (WireGuard)', out, 'the verdict of the core, never an own limit')
        self.assertIn('🔴 VPN-OWN-002 (005-015-002)', out)
        self.assertIn('🟡 VPN-OWN-380 (005-015-380)', out)
        self.assertEqual(out[-2], 'Без интернета до 2 мин 22 с · питание 09:55:00')
        self.assertEqual(NOTICE['reboot-noclock']['lamps:en'][0], '🟡 GL-MT3000 · Own VPN · internet: no data')
        self.assertEqual(NOTICE['net-not-yet']['lamps:ru'][0], '🔴 GL-MT3000 · Свой VPN · интернета нет')

    def test_timeline_layout_d(self):
        out = NOTICE['cut-exact']['timeline:ru']
        self.assertEqual(out[:3], ['⚡ GL-MT3000 · Свой VPN · хронология', '09:54:30 последний признак жизни', '09:55:00 питание вернулось'])
        self.assertIn('09:56:10 туннели «Свой VPN» подняты', out)
        i = out.index('09:56:52 ✅ основной VPN WG de1538 DE')
        self.assertEqual(out[i + 1:i + 3], ['за 1 м 52 с', '09:56:52 🌐 интернет через VPN'])
        self.assertIn('09:59:31 ✅ netflix OVPN es45 ES · за 4 м 31 с', out)
        self.assertEqual(out[-2], 'Итог: без интернета до 2 м 22 с')

    def test_unknown_values_say_no_data_with_the_reason(self):
        self.assertIn('нет данных → 09:55:00 включено', NOTICE['no-prev']['compact:ru'])
        self.assertIn('🌐 Без интернета: не меньше 1 м 52 с (нет признака жизни до обрыва)', NOTICE['no-prev']['compact:ru'])
        self.assertIn('🌐 Без интернета: не меньше 1 м 52 с (часы не сверены)', NOTICE['reboot-noclock']['compact:ru'])
        self.assertIn('нет данных (часы не сверены) · за 1 м 52 с', NOTICE['reboot-noclock']['compact:ru'])
        self.assertIn('🌐 Без интернета: нет данных — интернет через VPN ещё не подтверждён', NOTICE['net-not-yet']['compact:ru'])
        self.assertIn('ещё не поднялась', NOTICE['net-not-yet']['compact:ru'])
        self.assertIn('❔ нет данных — «Свой VPN» не публиковал хронологию этой загрузки', NOTICE['no-bt']['compact:ru'])
        self.assertIn('❔ нет данных — «Свой VPN» не публиковал хронологию этой загрузки', NOTICE['other-boot-core']['compact:ru'])
        late = NOTICE['late-start']['compact:ru']
        self.assertIn('❔ нет данных — «Свой VPN» запущен через 15 мин 0 с после включения, не загрузкой', late)
        self.assertIn('🌐 Без интернета: нет данных — интернет через VPN ещё не подтверждён', late)
        self.assertTrue(NOTICE['no-board-no-errors']['lamps:en'][0].startswith('🟢 Router · Own VPN · '))
        self.assertIn('✅ Ошибок нет', NOTICE['no-board-no-errors']['compact:ru'])
        self.assertEqual(NOTICE['no-board-no-errors']['compact:en'][0], '⚠ Crash and reboot · Own VPN')

    def test_the_notice_code_is_named_when_it_is_not_in_the_codes(self):
        self.assertEqual(NOTICE['late-start']['compact:ru'][2][:26], 'VPN-OWN-229 (005-015-229) ')
        self.assertNotIn('VPN-OWN-380 (005-015-380) — ', '\n'.join(NOTICE['cut-exact']['compact:ru']))

    def test_extra_lines_come_last(self):
        for k, v in NOTICE['cut-exact'].items():
            self.assertEqual(v[-1], 'EXTRA ' + k.split(':')[1], k)


class Report(unittest.TestCase):
    def test_channels_first_then_codes_then_the_rest(self):
        out = REPORT['own-boot-in']['compact:ru']
        self.assertEqual(out[0], '✅ Основной VPN · WG de1538 DE')
        self.assertEqual(out[1], '09:56:52 · включение питания, за 1 м 52 с · 41 мс · потери 0 %')
        self.assertEqual(out[2], '✅ Линия c2 · WG ro12 RO')
        self.assertEqual(out[4], '❌ Линия netflix · OVPN es45 ES')
        self.assertTrue(out[6].startswith('⚠ Ошибки за период'))
        up = [x for x in out if x.startswith('🌐 Интернет (основной VPN): ')][0]
        self.assertIn('отключений: 3', up)
        self.assertIn('самое долгое 2 м 22 с', up)
        self.assertIn('09:55:00 включение питания: без интернета до 2 м 22 с', out)
        self.assertIn('09:10:00 основной VPN: смена протокола de1538 → es45 (WG → OVPN), 1 м 20 с', out)
        self.assertIn('09:54:20 c2: прерван отключением питания (переход)', out)

    def test_transitions_and_uptime_of_the_period(self):
        out = REPORT['own-60']['compact:en']
        self.assertEqual(out[1], '09:20:00 · server change in 12.4 s · 41 ms · loss 0 %')
        self.assertIn('🌐 Internet (main VPN): 97.4 % · outages: 2 · 1 m 32 s in total · the longest 1 m 20 s · not counted (no time): 1', out)
        self.assertNotIn('bridge on, 3.1 s', ' '.join(x for x in out if x.startswith('🌐')), 'a bridge is no outage')
        self.assertIn('🌐 Internet (main VPN): 100 % · outages: 0', REPORT['own-quiet']['compact:en'])
        self.assertIn('🔀 No transitions', REPORT['own-quiet']['compact:en'])

    def test_152_the_day_is_the_one_of_the_core(self):
        out = REPORT['own-day-core']['compact:ru']
        self.assertIn('🌐 Интернет (основной VPN): 97,5 % · отключений: 32 · всего 35 м 0 с · самое долгое 5 м 3 с', out)
        self.assertIn('Украина: банки', ' '.join(out))
        self.assertIn('данные только за 50 м', ' '.join(REPORT['own-part']['compact:ru']))

    def test_lamps_and_timeline_reports(self):
        b = REPORT['own-60']['lamps:ru']
        self.assertEqual(b[:4], ['━━━━━ Каналы ━━━━━', '🟢 Основной VPN (WireGuard)', 'de1538 · Германия',
                                 'с 09:20:00 · смена сервера за 12,4 с · 41 мс · потери 0 %'])
        self.assertIn('━━━━━ Итог ━━━━━', b)
        d = REPORT['own-boot-in']['timeline:ru']
        self.assertTrue(d[-1].startswith('📶 Сейчас: основной VPN 41 мс · 0 %'))
        self.assertTrue(d[-2].startswith('Итог: интернет (основной VPN) 93,5 %'))

    def test_no_data_lines(self):
        self.assertEqual(REPORT['own-stale']['compact:en'][0][:60], '❔ no data — the module does not answer (its last data came 1')
        self.assertEqual(REPORT['own-nocore']['compact:ru'][0], '❔ нет данных — модуль не публиковал состояние в этой загрузке')

    def test_one_core_state(self):
        """a13-137 F13 (review N-3): Telegram reads the verdicts of the page's core state (core-state.json) only: a fresh core.json without it
        is no current state, and a carrier the page shows as «checking» is never green, whatever its ping"""
        self.assertEqual(REPORT['own-core-without-state']['compact:ru'][0], '❔ нет данных — модуль не публиковал состояние в этой загрузке')
        self.assertEqual(REPORT['own-60']['compact:ru'][0], '✅ Основной VPN · WG de1538 DE')
        self.assertEqual(REPORT['own-state-checking']['compact:ru'][0], '⚠ Основной VPN · WG de1538 DE')
        self.assertEqual(REPORT['own-state-checking']['lamps:ru'][1], '🟡 Основной VPN (WireGuard)')
        self.assertIn('41 мс · потери 0 %', REPORT['own-60']['compact:ru'][1])  # the probe facts of the core state (41.2 ms rounded)


class Waits(unittest.TestCase):
    def test_waits_and_timeline_decisions(self):
        got = {c['name']: (c['waits'], c['timeline']) for c in CASES['waits']}
        self.assertEqual(got['wait-net'], (True, True))
        self.assertEqual(got['send-net-known'], (False, True))
        self.assertEqual(got['send-late'], (False, True), 'never held beyond BOOT_WAIT')
        self.assertEqual(got['send-mode-off'], (False, True), 'the boot returned to GL: no internet milestone will come')
        self.assertEqual(got['send-other-boot'], (False, False))
        self.assertEqual(got['send-not-timeline'], (False, False))
        self.assertEqual(got['gl-hold-in-window'], (False, True))
        self.assertEqual(got['gl-hold-later'], (False, False))


class Formatting(unittest.TestCase):
    def test_durations_and_times(self):
        self.assertEqual(O.dur(52, 'ru', True), '52 с')
        self.assertEqual(O.dur(112, 'ru'), '1 мин 52 с')
        self.assertEqual(O.dur(3725, 'en', True), '1 h 2 m')
        self.assertEqual(O.dsec(124, 'ru'), '12,4 с')
        self.assertEqual(O.dsec(805, 'en'), '1 min 20 s')
        self.assertEqual(O.hms(1800000000, {'now': 1800000000, 'tz': 3600}), '09:00:00')
        self.assertEqual(O.hms(1800000000 - 86400, {'now': 1800000000, 'tz': 3600}), '14.01 09:00:00')
        self.assertEqual(O.split_line('VPN-OWN-380 (005-015-380) OWN-TRANS-POWERCUT — Переход'), ('VPN-OWN-380 (005-015-380)', 'Переход'))
        self.assertEqual(O.split_line('OWN-X'), ('OWN-X', ''))
        self.assertEqual(O.layout_of('lamps'), 'lamps')
        self.assertEqual(O.layout_of(None), 'compact')

    def test_never_raises(self):
        def boom(_p):
            raise OSError('x')
        self.assertEqual(O.notice_lines(boom, {'now': 1, 'up': 1, 'boot': 'b'}, 'en', 'lamps', lambda k, l: k, None, ['E'])[-1], 'E')
        self.assertTrue(O.report_lines(boom, {'now': 1, 'up': 1, 'boot': 'b'}, 'ru', 'compact', lambda k, l: k, 60))
        self.assertFalse(O.waits(boom, {'now': 1, 'up': 1, 'boot': 'b'}, {'kind': 'power-cut', 'b': 'b'}))


class LuaTwin(unittest.TestCase):
    def test_lua_twin_gives_the_same_answers(self):
        lua = shutil.which('lua5.1') or shutil.which('lua')
        if lua is None:
            self.skipTest('no lua')
        r = subprocess.run([lua, 'test_tg_own.lua'], cwd=os.path.join(HERE, 'lua'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout.decode('utf-8', 'replace'))


def _reader(files):
    full = G.repo_read(files)

    def read(p):
        if p == '/proc/uptime':
            return '%d.00 1000.0\n' % G.UP
        if p == '/proc/sys/kernel/random/boot_id':
            return G.BOOT + '\n'
        return full(p)
    return read


class NoticeEndToEnd(unittest.TestCase):
    """telegram_report.ownvpn_notice: the 380 notice of this boot goes out with the timeline (failing before: no time at all)."""

    def setUp(self):
        import telegram_report
        self.tr = telegram_report
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'boot-kind.json').write_text(json.dumps({'kind': 'power-cut'}), encoding='utf-8')
        self.ring = self.tmp / 'notices.json'

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_notice(self, item, files=None, layout='compact', lang='ru'):
        self.ring.write_text(json.dumps({'v': 1, 'n': item['n'], 'items': [item]}), encoding='utf-8')
        sent = []
        tr = self.tr
        with mock.patch.object(tr, 'send_message', side_effect=lambda c, t: sent.append(t)), \
                mock.patch.object(tr, 'option', return_value=lang), \
                mock.patch.object(tr.time, 'localtime', return_value=mock.Mock(tm_gmtoff=G.TZ)), \
                mock.patch('telegram_state.load', return_value=({}, None)), mock.patch('telegram_state.save'), \
                mock.patch('auto_control.control_lock', return_value=mock.MagicMock()):
            state = tr.ownvpn_notice({'telegram_layout': layout}, {}, G.NOW, runtime=self.tmp, path=str(self.ring),
                                     facts=CASES['facts'], read=_reader(files or G.BASE))
        return state, sent

    def test_380_notice_carries_when_which_and_how_fast(self):
        item = dict(CASES['texts'][0]['item'])
        state, sent = self.run_notice(item)
        self.assertEqual(len(sent), 1)
        text = sent[0]
        self.assertTrue(text.startswith('⚡ Питание пропадало · Свой VPN\n09:54:30 → 09:55:00 включено\n✅ Основной VPN · WG de1538 DE\n'
                                        '09:56:52 · за 1 м 52 с'), text)
        self.assertIn('🌐 Без интернета: до 2 м 22 с', text)
        self.assertTrue(text.endswith('• Линий: 3\n• Скорость: ещё не измерялась'), 'the mode line last (+ the speed, owner 02.12 13:58)')
        self.assertEqual(state['ownvpn_told'], '%d:%d' % (item['t'], item['n']))

    def test_layouts_follow_the_setting(self):
        item = dict(CASES['texts'][0]['item'])
        self.assertTrue(self.run_notice(item, layout='lamps')[1][0].startswith('🟢 GL-MT3000 · Свой VPN · интернет есть'))
        self.assertTrue(self.run_notice(item, layout='timeline')[1][0].startswith('⚡ GL-MT3000 · Свой VPN · хронология'))
        self.assertTrue(self.run_notice(item, layout='bogus')[1][0].startswith('⚡ Питание пропадало'))

    def test_a_notice_of_this_boot_waits_for_the_internet_milestone(self):
        files = dict(G.BASE, **{G.R + '/core.json': G.core(bt={'v': 1, 'b': G.BOOT, 'start': 41, 'ch': {}})})
        state, sent = self.run_notice(dict(CASES['texts'][0]['item']), files)
        self.assertEqual(sent, [])
        self.assertNotIn('ownvpn_told', state)

    def test_another_kind_keeps_the_plain_text(self):
        item = {'n': 7, 't': G.NOW - 50, 'kind': 'all-dead', 'code': 'VPN-OWN-055', 'key': 'OWN-ALL-DEAD', 'reason': 'c1', 'b': G.BOOT}
        sent = self.run_notice(item)[1]
        self.assertTrue(sent[0].startswith('OWN-ALL-DEAD') or sent[0].startswith('VPN-OWN-055'), sent[0][:80])


class PeriodReport(unittest.TestCase):
    """The hourly report in «Свой VPN» mode: the module's section instead of the GL channels (failing before: GL lines without data)."""

    def status(self):
        return {'profiles': [{'name': 'de1681', 'protocol': 'openvpn', 'interface': 'ovpnclient1', 'role': 'target', 'code': 'PROFILE-INACTIVE'},
                             {'name': 'de1402', 'protocol': 'wireguard', 'interface': 'wgclient1', 'role': 'source', 'code': 'PROFILE-INACTIVE'}],
                'events': [], 'accounting': {}, 'native_failover': {}, 'native_history': {}}

    def test_format_report_replaces_the_gl_lines(self):
        import telegram_report as tr
        own = O.report_lines(_reader(G.BASE), dict(G.D, up=4000), 'ru', 'compact', lambda k, l: k, 60)
        text = tr.format_report(self.status(), 60, G.NOW, ['servers'], 'ru', own)
        self.assertNotIn('Currently connected servers', text)
        self.assertNotIn('Reserve channel', text)
        self.assertIn('«Свой VPN»:\n', text)
        gl = tr.format_report(self.status(), 60, G.NOW, ['servers'], 'ru')
        self.assertIn('Reserve channel · de1681', gl, 'GL mode keeps its lines')

    def test_deliver_in_own_mode(self):
        import telegram_report as tr
        import agent
        tmp = Path(tempfile.mkdtemp())
        sent = []
        job = {'kind': 'interval', 'key': 'interval:1', 'minutes': 60}
        facts = dict(CASES['facts'])
        try:
            with mock.patch.object(agent, 'RUNTIME', tmp), \
                    mock.patch.object(tr, 'config_snapshot', return_value={'telegram_enabled': '1', 'telegram_chat': '12345',
                                                                           'telegram_token': '123456:' + 'A' * 35, 'telegram_items': 'servers',
                                                                           'telegram_layout': 'lamps'}), \
                    mock.patch('report_calendar.prepare', side_effect=lambda c, s, n: ([job], s, {})), \
                    mock.patch.object(tr, 'mode_facts', return_value=facts), \
                    mock.patch.object(tr, 'send_message', side_effect=lambda c, t: sent.append(t)), \
                    mock.patch.object(tr, 'report_language', return_value='ru'), \
                    mock.patch.object(tr, '_read_small', side_effect=_reader(G.BASE)), \
                    mock.patch.object(tr.time, 'localtime', return_value=mock.Mock(tm_gmtoff=G.TZ)), \
                    mock.patch.multiple(tr, writer_notice=lambda c, st, s, n: s, boot_carry_notice=lambda c, s, n: s,
                                        wg_endpoint_notice=lambda c, s, n, f: s, ext_notice=lambda c, st, s, n: s,
                                        ownvpn_notice=lambda c, s, n, facts=None: s, boot_online_notice=lambda c, s, n: s):
                tr.deliver(self.status(), {}, G.NOW)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(len(sent), 1)
        text = sent[0]
        self.assertNotIn('Reserve channel', text)
        self.assertNotIn('PROFILE-INACTIVE', text)
        self.assertIn('━━━━━ Каналы ━━━━━\n🟢 Основной VPN (WireGuard)\nde1538 · Германия', text)


if __name__ == '__main__':
    unittest.main()
