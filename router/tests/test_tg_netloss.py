# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-111 rc2 (owner 01.12.2026 ~16:15 «В Telegram — вариант выбора, что присылать: ТОЛЬКО когда исчезает интернет. Когда всё работает —
тишина. Хочу чётко видеть, сколько раз пропадал интернет, как вела себя система, как переключала, через какое время он появился и какие
шаги были выполнены»): the Telegram side of the contract private/fix-a1270/stick-week/CONTRACT-NETLOSS.md.
tg_own.netloss_lines (Lua twin lua/tg_own.lua; shared cases tg_netloss_cases.json), the `net-loss` notice (telegram_report.ownvpn_notice), the
option telegram_what = all | loss (the silent round, the ledger, the interactive notices that always go, the periodic reports), the setting
saved through setup_config.telegram_payload."""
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
import gen_tg_netloss_cases as G  # noqa: E402
import tg_own as O  # noqa: E402

with open(os.path.join(HERE, 'tg_netloss_cases.json'), encoding='utf-8') as _f:
    CASES = json.load(_f)
OUT = {c['name']: c['out'] for c in CASES['cases']}


class CasesCurrent(unittest.TestCase):
    def test_the_shared_cases_file_is_current(self):
        self.assertEqual(json.loads(json.dumps(G.build(), ensure_ascii=False)), CASES, 'run python3 router/tests/gen_tg_netloss_cases.py')


class Lines(unittest.TestCase):
    """The message: the counters, the time, the duration, the cause with its code, the steps with +mm:ss, the final channel, the drops."""

    def test_one_episode_ru(self):
        out = OUT['episode-full']['ru']
        self.assertEqual(out[0], 'VPN-OWN-670 (005-015-670) OWN-NET-BACK — Интернет вернулся', 'the code line first')
        self.assertEqual(out[1], '🌐 Интернет пропадал — №2 за 24 часа (3 за 7 дней)')
        self.assertEqual(out[2], 'Время: 09:50:00 – 09:56:53 · длилось 6 мин 53 с')
        self.assertEqual(out[3], 'Где: Основной VPN · был WG de1538 DE (WireGuard)')
        self.assertEqual(out[4], 'Причина: не отвечал ни один сервер')
        self.assertEqual(out[5], 'VPN-OWN-054 (005-015-054) OWN-PROBE-FAIL — Проба трафика не прошла', 'the code of the cause')
        self.assertIn('Серверов перебрано: 5 · мост: да', out)
        self.assertIn('+00:04 смена сервера → de1402 DE · VPN-OWN-012 (005-015-012)', out, 'the step names the server it moved to')
        self.assertIn('+00:09 мост включён · VPN-OWN-175 (005-015-175)', out)
        self.assertIn('+00:25 попытка подключиться к серверу OpenVPN → es45 ES · VPN-OWN-290 (005-015-290)', out)
        self.assertIn('+02:01 переход на резервного провайдера · VPN-OWN-560 (005-015-560)', out)
        self.assertIn('+03:05 VPN-OWN-999', out, 'an unknown step code: its bare code when the table has no row')
        self.assertIn('Шагов не показано: 3 (они в журнале на странице)', out, '`more` of the module')
        self.assertEqual(out[-2], 'Итог: снова работает через OVPN es45 ES (OpenVPN)')
        self.assertEqual(out[-1], 'Короткие провалы с прошлого сообщения: 4 (всего 11,1 с)')

    def test_one_episode_en(self):
        out = OUT['episode-full']['en']
        self.assertEqual(out[1], '🌐 Internet was lost — No. 2 in 24 hours (3 in 7 days)')
        self.assertEqual(out[2], 'Time: 09:50:00 – 09:56:53 · lasted 6 min 53 s')
        self.assertIn('+00:04 server change → de1402 DE · VPN-OWN-012 (005-015-012)', out)
        self.assertEqual(out[-2], 'Result: works again through OVPN es45 ES (OpenVPN)')
        self.assertEqual(out[-1], 'Short drops since the last message: 4 (11.1 s in total)')

    def test_handover_to_gl(self):
        out = OUT['episode-gl']['ru']
        self.assertIn('Итог: передано GL', out)
        self.assertIn('Код причины: нет данных', out, 'the module gave no code')
        self.assertIn('Итог: передано GL (режим «Свой VPN» выключен)', OUT['episode-mode-off']['ru'])
        self.assertIn('Result: handed to GL', OUT['episode-gl']['en'])

    def test_lane_and_wan_cause(self):
        self.assertIn('Где: Линия netflix · был WG ro12 RO (WireGuard)', OUT['episode-lane']['ru'])
        self.assertIn('Причина: пропал интернет у самого роутера, ещё до VPN', OUT['episode-wan-short']['ru'])
        self.assertIn('+00:02 пропал интернет у самого роутера · VPN-OWN-060 (005-015-060)', OUT['episode-wan-short']['ru'])

    def test_blips_between_the_previous_episode_and_this_one(self):
        self.assertEqual(OUT['episode-wan-short']['ru'][-1], 'Короткие провалы с прошлого сообщения: 0 (всего 0,0 с)')
        self.assertEqual(OUT['no-blips']['ru'][-1], 'Короткие провалы с прошлого сообщения: 0 (всего 0,0 с)')
        self.assertEqual(OUT['episode-noclock']['ru'][-1], 'Короткие провалы с прошлого сообщения: нет данных')

    def test_overlapping_lane_losses_go_into_the_pair_message(self):
        # owner 01.12: ONE message per loss of the LAN's internet; the lanes that lost theirs meanwhile are a section of it, never a message
        out = OUT['lanes-overlap']['ru']
        i = out.index('Линии, потерявшие интернет в это время:')
        self.assertEqual(out[i + 1], '• Линия netflix: с +00:05, длилось 20,0 с · VPN-сервер перестал отвечать')
        self.assertEqual(out[i + 2], '  VPN-OWN-054 (005-015-054) OWN-PROBE-FAIL — Проба трафика не прошла', 'the cause code line of the lane')
        self.assertIn('  +00:06 смена сервера → ro12 RO · VPN-OWN-012 (005-015-012)', out, 'the lane steps are compact and indented')
        self.assertIn('• Линия netflix: с -00:10, длилось 1 мин 10 с · не отвечал DNS', out, 'a lane that began before the LAN loss')
        self.assertIn('  Шагов не показано: 6 (они в журнале на странице)', out, 'at most 6 steps of a lane')
        self.assertEqual(len([x for x in out if x.startswith('🌐 Интернет пропадал')]), 1, 'one message, one header')
        en = OUT['lanes-overlap']['en']
        self.assertIn('Lines that lost their internet meanwhile:', en)
        self.assertIn('• Line netflix: from +00:05, lasted 20.0 s · the VPN server stopped answering', en)

    def test_a_lane_loss_alone_is_counted_in_the_next_pair_message(self):
        out = OUT['lanes-overlap']['ru']
        self.assertIn('Пропажи на линиях с прошлого сообщения: 1 (всего 8,0 с)', out, 'lane 31 lost its internet while the LAN had it')
        self.assertEqual(out.index('Пропажи на линиях с прошлого сообщения: 1 (всего 8,0 с)') + 1, len(out) - 1, 'right before the short drops line')
        self.assertIn('Losses on the lines since the last message: 1 (8.0 s in total)', OUT['lanes-overlap']['en'])
        for name in ('lanes-none', 'episode-full', 'fold-lanes'):
            ln = [x for x in OUT[name]['ru'] if x.startswith('Пропажи на линиях')]
            self.assertEqual(ln, [] if name != 'fold-lanes' else ['Пропажи на линиях с прошлого сообщения: 1 (всего 8,0 с)'], name)
        self.assertNotIn('Линии, потерявшие', ' '.join(OUT['lanes-none']['ru']), 'a pair loss without a lane overlapping it has no section')

    def test_a_fold_of_pair_losses_does_not_count_lane_ids_as_missing(self):
        out = OUT['fold-lanes']['ru']
        self.assertEqual(out[1], '🌐 2 пропаж интернета за час — сводка', 'ids 31, 33, 34, 35 are lane losses, not pair losses')
        self.assertNotIn('Нет данных по эпизодам', ' '.join(out))
        self.assertEqual(len([x for x in out if x.startswith('🌐 Интернет пропадал')]), 2)

    def test_a_lane_asked_for_alone_still_gets_its_block(self):
        out = OUT['lane-only-request']['ru']
        self.assertIn('Где: Линия netflix · был WG ro12 RO (WireGuard)', out)

    def test_fold_is_one_block_per_episode(self):
        out = OUT['fold']['ru']
        self.assertEqual(out[0], 'VPN-OWN-672 (005-015-672) OWN-NET-FOLDED — Пропажи сведены в одно сообщение')
        self.assertEqual(out[1], '🌐 3 пропаж интернета за час — сводка')
        self.assertEqual(len([x for x in out if x.startswith('🌐 Интернет пропадал')]), 3)
        self.assertEqual(OUT['fold']['en'][1], '🌐 3 internet losses within the hour — summary')
        # the first block of the fold is the same text as its own message, only the code line of the fold is on top
        single = OUT['episode-wan-short']['ru'][1:]
        self.assertEqual(out[3:3 + len(single)], single)

    def test_fold_with_missing_episodes_says_so(self):
        out = OUT['fold-missing']['ru']
        self.assertEqual(out[1], '🌐 4 пропаж интернета за час — сводка')
        self.assertEqual(out[-1], 'Нет данных по эпизодам: 2 (они в журнале на странице)')

    def test_a_long_fold_is_shortened_never_cut(self):
        out = OUT['fold-many']['ru']
        self.assertLessEqual(len('\n'.join(out)), O.NL_FIT)
        self.assertEqual(out[1], '🌐 30 пропаж интернета за час — сводка')
        self.assertEqual(len(out), 32, 'every one of the 30 episodes has its line')
        self.assertTrue(out[2].startswith('№1 · '))
        self.assertTrue(out[-1].startswith('№30 · '))
        self.assertLessEqual(len('\n'.join(OUT['fit-half']['ru'])), 1000)

    def test_missing_or_damaged_data_is_no_data_never_a_crash(self):
        for name in ('no-netloss-file', 'damaged-netloss-file', 'bad-reason', 'reason-none'):
            for lang, want in (('ru', 'нет данных'), ('en', 'no data')):
                out = OUT[name][lang]
                self.assertEqual(out[0], 'VPN-OWN-670 (005-015-670) OWN-NET-BACK — ' + ('Интернет вернулся' if lang == 'ru' else 'The internet came back'))
                self.assertIn(want, ' '.join(out), name)
        self.assertIn('Нет данных по эпизодам', ' '.join(OUT['fold-missing']['ru']))

    def test_missing_pieces_are_said_not_dropped(self):
        out = OUT['episode-minimal']['ru']
        self.assertEqual(out[1], '🌐 Интернет пропадал — счётчик за сутки и неделю: нет данных')
        self.assertEqual(out[2], 'Время: нет данных (часы не сверены) – нет данных (часы не сверены) · длилось нет данных')
        self.assertIn('Причина: нет данных', out)
        self.assertIn('Шаги: нет данных', out)
        self.assertEqual(out[-3], 'Итог: нет данных')
        self.assertEqual(out[-2], 'Пропажи на линиях с прошлого сообщения: 1 (всего 5,5 с)', 'lane 19 lost its internet since the last message')
        noclock = OUT['episode-noclock']['ru']
        self.assertEqual(noclock[1], '🌐 Интернет пропадал — счётчик за сутки и неделю: нет данных')
        self.assertTrue(noclock[2].startswith('Время: нет данных (часы не сверены) – нет данных (часы не сверены) · длилось 30,0 с'))
        self.assertIn('Где: Основной VPN · был WG de1538 DE (WireGuard)', noclock)

    def test_unknown_key_and_missing_code_table(self):
        self.assertEqual(OUT['unknown-key']['ru'][0], 'OWN-NOT-IN-TABLE')
        out = OUT['no-codes-table']['ru']
        self.assertIn('VPN-OWN-054', out, 'the code is named even when the table is gone')
        self.assertTrue(any(x.startswith('+00:04 смена сервера') for x in out))

    def test_hostile_values(self):
        out = OUT['hostile-values']['ru']
        self.assertIn('Причина: нет данных', out)
        self.assertNotIn('\x07', '\n'.join(out))
        self.assertIn('Шагов не показано: 3 (они в журнале на странице)', out)

    def test_never_raises(self):
        def boom(_):
            raise RuntimeError('x')
        out = O.netloss_lines(boom, {'now': 1, 'tz': 0}, 'ru', '5', lambda k, l: k, 'OWN-NET-BACK')
        self.assertEqual(out[0], 'OWN-NET-BACK')
        self.assertIn('нет данных', out[-1])
        self.assertTrue(O.netloss_lines(boom, {}, 'en', None, lambda k, l: 1 / 0, 'K'))


class LuaTwin(unittest.TestCase):
    def run_lua(self, name):
        lua = shutil.which('lua5.1') or shutil.which('lua')
        if lua is None:
            self.skipTest('no lua')
        r = subprocess.run([lua, name], cwd=os.path.join(HERE, 'lua'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout.decode('utf-8', 'replace'))

    def test_lua_twin_gives_the_same_lines(self):
        self.run_lua('test_tg_netloss.lua')

    def test_lua_gating_and_text(self):
        self.run_lua('test_tg_loss.lua')


def _reader(files):
    full = dict(files)

    def read(p):
        if p == '/proc/uptime':
            return '5000.00 1000.0\n'
        if p == '/proc/sys/kernel/random/boot_id':
            return 'x\n'
        return full.get(p)
    return read


NOW = G.NOW
FACTS = {'mode': 'own', 'test': False, 'auto': None, 'gl': None, 'proto': 'WireGuard', 'server': 'de1538 (DE)', 'internet': True, 'lines': 1}


class Rounds(unittest.TestCase):
    """telegram_report.ownvpn_notice: the net-loss message, and telegram_what = loss."""

    def setUp(self):
        import telegram_report
        self.tr = telegram_report
        self.tmp = Path(tempfile.mkdtemp())
        self.ring = self.tmp / 'notices.json'

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_notice(self, items, config=None, state=None, lang='ru', files=None, now=NOW):
        rows = []
        for i, x in enumerate(items, 1):
            rows.append(dict({'t': NOW - 100 + i, 'n': i, 'kind': x[0], 'key': x[1], 'reason': x[2] if len(x) > 2 else ''}, **(x[3] if len(x) > 3 else {})))
        self.ring.write_text(json.dumps({'v': 1, 'n': len(rows), 'items': rows}), encoding='utf-8')
        sent = []
        tr = self.tr
        with mock.patch.object(tr, 'send_message', side_effect=lambda c, t: sent.append(t)), \
                mock.patch.object(tr, 'option', return_value=lang), \
                mock.patch.object(tr.time, 'localtime', return_value=mock.Mock(tm_gmtoff=G.TZ)), \
                mock.patch.object(tr, '_ownvpn_line', side_effect=G.line), \
                mock.patch('telegram_state.load', return_value=({}, None)), mock.patch('telegram_state.save'), \
                mock.patch('auto_control.control_lock', return_value=mock.MagicMock()):
            out = tr.ownvpn_notice(config or {}, state or {}, now, runtime=self.tmp, path=str(self.ring), facts=FACTS, read=_reader(files or G.BASE))
        return out, sent

    ORDINARY = [('all-dead', 'OWN-ALL-DEAD', 'c0'), ('enabled', 'OWN-ENABLED')]

    def test_an_episode_is_one_message_with_its_steps(self):
        state, sent = self.run_notice([('net-loss', 'OWN-NET-BACK', '16')])
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0], '\n'.join(OUT['episode-full']['ru']))
        self.assertEqual(state['ownvpn_told'], '%d:1' % (NOW - 99))
        _, both = self.run_notice([('net-loss', 'OWN-NET-BACK', '16')], lang=None)
        self.assertEqual(both[0], '\n'.join(OUT['episode-full']['en']) + '\n\n' + '\n'.join(OUT['episode-full']['ru']), 'EN, a blank line, RU')

    def test_a_fold_is_one_message_with_all_episodes(self):
        _, sent = self.run_notice([('net-loss', 'OWN-NET-FOLDED', '15-17')], config={'telegram_what': 'loss'})
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0].count('🌐 Интернет пропадал'), 3)
        self.assertIn('3 пропаж интернета за час — сводка', sent[0])

    def test_a_pair_loss_with_a_lane_loss_is_one_message(self):
        # the module queues net-loss for the pair episode 32 only; the lane episodes 31 / 33 / 34 are in its files, never a message of their own
        state, sent = self.run_notice([('net-loss', 'OWN-NET-BACK', '32')], config={'telegram_what': 'loss'}, files=G.LANE_FILES)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0], '\n'.join(OUT['lanes-overlap']['ru']))
        self.assertIn('Линии, потерявшие интернет в это время:', sent[0])
        self.assertIn('Пропажи на линиях с прошлого сообщения: 1', sent[0])
        self.assertEqual(state['ownvpn_told'], '%d:1' % (NOW - 99))

    def test_a_damaged_file_still_sends_no_data(self):
        files = dict(G.BASE, **{G.R + '/netloss.json': '{broken'})
        _, sent = self.run_notice([('net-loss', 'OWN-NET-BACK', '16')], files=files)
        self.assertEqual(len(sent), 1)
        self.assertIn('нет данных', sent[0])
        files.pop(G.R + '/netloss.json')
        _, sent = self.run_notice([('net-loss', 'OWN-NET-BACK', '16')], files=files)
        self.assertIn('нет данных', sent[0])

    def test_an_old_loss_is_never_dropped_for_its_age(self):
        _, sent = self.run_notice([('net-loss', 'OWN-NET-BACK', '16')], now=NOW + 50000)
        self.assertEqual(len(sent), 1)
        _, sent = self.run_notice([('enabled', 'OWN-ENABLED')], now=NOW + 50000)
        self.assertEqual(sent, [], 'an ordinary one older than 6 hours still is not sent')

    def test_all_mode_sends_the_ordinary_notice_as_before(self):
        for config in ({}, {'telegram_what': 'all'}, {'telegram_what': 'bogus'}):
            state, sent = self.run_notice(self.ORDINARY, config=config)
            self.assertEqual(len(sent), 1, config)
            self.assertIn('OWN-ALL-DEAD', sent[0])
            self.assertEqual(state['ownvpn_told'], '%d:1' % (NOW - 99))

    def test_loss_mode_passes_ordinary_notices_over_and_the_ledger_advances(self):
        state, sent = self.run_notice(self.ORDINARY, config={'telegram_what': 'loss'})
        self.assertEqual(sent, [])
        self.assertEqual(state['ownvpn_told'], '%d:2' % (NOW - 98), 'both consumed')
        # switching back to «all»: nothing of the silent time comes in a burst
        state, sent = self.run_notice(self.ORDINARY, config={'telegram_what': 'all'}, state=state)
        self.assertEqual(sent, [])

    def test_loss_mode_sends_the_loss_after_the_ordinary_ones(self):
        state, sent = self.run_notice([self.ORDINARY[0], ('net-loss', 'OWN-NET-BACK', '16'), self.ORDINARY[1]], config={'telegram_what': 'loss'})
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0].startswith('VPN-OWN-670'))
        self.assertEqual(state['ownvpn_told'], '%d:2' % (NOW - 98))
        state, sent = self.run_notice([self.ORDINARY[0], ('net-loss', 'OWN-NET-BACK', '16'), self.ORDINARY[1]], config={'telegram_what': 'loss'}, state=state)
        self.assertEqual(sent, [])
        self.assertEqual(state['ownvpn_told'], '%d:3' % (NOW - 97))

    def test_loss_mode_still_sends_what_the_owner_asked_for(self):
        loss = {'telegram_what': 'loss'}
        _, sent = self.run_notice([('pin-reset', 'OWN-USB-PIN-RESET-SENT', '', {'rc': 'ABCD-EFGH'})], config=loss, lang='en')
        self.assertEqual(len(sent), 1)
        self.assertIn('ABCD-EFGH', sent[0])
        _, sent = self.run_notice([('usb-ask', 'OWN-USB-TRUST-ASK', '', {'stick': 'Kingston 32G'})], config=loss, lang='en')
        self.assertEqual(len(sent), 1)
        self.assertIn('Kingston 32G', sent[0])
        for kind in ('usb-answer', 'pin-set', 'pin-locked', 'trust-mode', 'tg-foreign'):
            self.assertEqual(len(self.run_notice([(kind, 'OWN-USB-PIN-SET', 'set')], config=loss, lang='en')[1]), 1, kind)
        for kind in ('usb-swapped', 'usb-trust-auto', 'fw-changed', 'quality', 'boot', 'power-cut', 'gl-hold'):
            self.assertEqual(self.run_notice([(kind, 'OWN-ENABLED', 'x')], config=loss, lang='en')[1], [], kind)

    def test_old_important_events_in_loss_mode_are_consumed_as_one_summary(self):
        state, sent = self.run_notice([('all-dead', 'OWN-ALL-DEAD', 'c0')], config={'telegram_what': 'loss'}, now=NOW + 50000)
        self.assertEqual(sent, [])
        self.assertEqual(state['ownvpn_told'], '%d:1' % (NOW - 99))


class Deliver(unittest.TestCase):
    """telegram_report.deliver: the silent round and the periodic reports."""

    NOTICES = ('vendor_notice', 'writer_notice', 'boot_notice', 'boot_carry_notice', 'lane_audit_notice', 'wg_endpoint_notice',
               'lane_country_notice', 'dead_server_notice', 'account_notice', 'ext_notice', 'boot_online_notice', 'outside_notice')

    def run_deliver(self, what, jobs, gl=True):
        import agent
        import telegram_report as tr
        tmp = Path(tempfile.mkdtemp())
        called, sent = [], []
        facts = {'mode': 'gl', 'test': False, 'auto': None, 'gl': [], 'internet': None, 'lines': None}
        config = {'telegram_enabled': '1', 'telegram_chat': '12345', 'telegram_token': '123456:' + 'A' * 35, 'telegram_items': 'servers'}
        if what:
            config['telegram_what'] = what

        def stub(name):
            def fn(*args, **kw):
                called.append(name)
                try:
                    tr.send_message(config, 'text of ' + name)  # a notice tries to send
                except Exception:  # noqa: BLE001
                    pass
                state = [a for a in args if isinstance(a, dict) and 'config_fingerprint' in a][0]
                return dict(state, last_code='TELEGRAM-DELIVERED')
            return fn
        try:
            with mock.patch.object(agent, 'RUNTIME', tmp), \
                    mock.patch.object(tr, 'config_snapshot', return_value=config), \
                    mock.patch('report_calendar.prepare', side_effect=lambda c, s, n: (jobs, s, {})), \
                    mock.patch.object(tr, 'mode_facts', return_value=facts), \
                    mock.patch.object(tr, 'carrier', side_effect=RuntimeError('no tunnel')), \
                    mock.patch.object(tr, 'ownvpn_inbox'), \
                    mock.patch.object(tr, 'ownvpn_notice', side_effect=lambda c, s, n, facts=None: (called.append('ownvpn_notice'), s)[1]), \
                    mock.patch.object(tr, 'report_language', return_value='ru'), \
                    mock.patch.object(tr, 'format_report', return_value='REPORT'), \
                    mock.patch.object(tr, 'send_message', wraps=tr.send_message) as send, \
                    mock.patch.multiple(tr, **{n: stub(n) for n in self.NOTICES}):
                send.side_effect = lambda c, t: sent.append(t) if not getattr(tr._MUTE, 'on', False) else None
                out = tr.deliver({'profiles': []}, {}, NOW)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return out, called, sent

    JOB = {'kind': 'interval', 'key': 'interval:1', 'minutes': 60}

    def test_all_mode_runs_every_notice_and_sends_the_report(self):
        (public, state, sent), called, texts = self.run_deliver(None, [self.JOB])
        self.assertTrue(set(self.NOTICES) <= set(called))
        self.assertTrue(sent)
        self.assertIn('REPORT', ''.join(texts[-1:]))

    def test_loss_mode_runs_the_same_notices_silently(self):
        (_, _, _), all_called, _ = self.run_deliver(None, [])
        (public, state, sent), called, texts = self.run_deliver('loss', [])
        self.assertEqual(sorted(all_called), sorted(called), 'the silent round runs the same list as the `all` branch')
        self.assertEqual([t for t in texts if t.startswith('text of')], [], 'nothing of them was sent')
        self.assertNotEqual(state.get('last_code'), 'TELEGRAM-DELIVERED', 'last_code is put back: nothing was delivered')
        self.assertFalse(sent)

    def test_loss_mode_keeps_the_periodic_reports_silent_and_advances_their_schedule(self):
        jobs = [self.JOB, {'kind': 'daily', 'key': 'daily:2027-01-13', 'start': 0, 'end': 1}]
        (public, state, sent), called, texts = self.run_deliver('loss', jobs)
        self.assertFalse(sent)
        self.assertNotIn('REPORT', texts)
        self.assertEqual(state['period_keys'], {'interval': 'interval:1', 'daily': 'daily:2027-01-13'})
        self.assertGreaterEqual(state['sent'], NOW)

    def test_the_mute_never_leaks(self):
        import telegram_report as tr
        self.run_deliver('loss', [])
        self.assertFalse(getattr(tr._MUTE, 'on', False))
        with mock.patch.object(tr, 'carrier', side_effect=RuntimeError('x')):
            with self.assertRaises(tr.DeliveryError):
                tr.send_message({'telegram_token': '123456:' + 'A' * 35, 'telegram_chat': '12345'}, 'x')
        tr._MUTE.on = True
        try:
            self.assertIsNone(tr.send_message({}, 'x'))
        finally:
            tr._MUTE.on = False


class Setting(unittest.TestCase):
    def test_what_is_validated_and_saved(self):
        import setup_config
        base = {'token': '', 'chat': '@example_channel', 'enabled': True, 'interval': 60}
        for value in ('all', 'normal', 'reliability', 'errors', 'loss'):  # a12-112: the five levels
            self.assertEqual(setup_config.telegram_payload(dict(base, what=value))['main']['telegram_what'], value)
        self.assertNotIn('telegram_what', setup_config.telegram_payload(base)['main'])
        for bad in ('xyz', '', None, 1, 'Loss', ['loss']):
            with self.assertRaises(ValueError) as caught:
                setup_config.telegram_payload(dict(base, what=bad))
            self.assertEqual(str(caught.exception), 'TELEGRAM-SETUP-FIELDS')

    def test_the_rpc_argument_is_listed(self):
        text = Path(LIB, 'agent.py').read_text(encoding='utf-8')
        self.assertIn("'items':'','layout':'','what':''}", text)
        self.assertEqual(O.NL_FIT, 3500)

    def test_the_telegram_what_helper(self):
        import telegram_report as tr
        self.assertEqual(tr.telegram_what({'telegram_what': 'loss'}), 'loss')
        for config in ({}, {'telegram_what': 'all'}, {'telegram_what': 'LOSS'}, {'telegram_what': None}, None):
            self.assertEqual(tr.telegram_what(config), 'all')


if __name__ == '__main__':
    unittest.main()
