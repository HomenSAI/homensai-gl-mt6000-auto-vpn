# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-112 (owner 02.12.2026 13:35 «Нужно добавить несколько вариантов, что человек может выбрать, чтобы ему приходило в Telegram …
штук 5: минимальная информация только по надёжности, максимальная и средние уровни, только ошибки»): telegram_what has five levels
(loss | errors | reliability | normal | all; 'all' = «Подробно» stays the default). Per level: which module notice is sent / passed over,
which notice of deliver runs live / silently, which periodic report is sent; the default is unchanged; every module kind has an explicit
class; the Lua twin (lua/telegram.lua) has the same tables."""
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-vpn')
OVPY = os.path.join(HERE, '..', 'files', 'usr', 'lib', 'homensai-ov', 'py')
sys.path.insert(0, LIB)
sys.path.insert(0, HERE)
import telegram_report as tr  # noqa: E402
import test_tg_netloss as N  # noqa: E402

LEVELS = ('loss', 'errors', 'reliability', 'normal', 'all')
# one module notice of each class: (kind, key, reason)
SAMPLE = {'always': ('pin-set', 'OWN-USB-PIN-SET', 'set'), 'loss': ('net-loss', 'OWN-NET-BACK', '16'),
          'error': ('all-dead', 'OWN-ALL-DEAD', 'c0'), 'rel': ('power-cut', 'OWN-TRANS-POWERCUT', ''),
          'normal': ('provider', 'OWN-PROVIDER-FAILOVER', ''), 'detail': ('quality', 'OWN-QUALITY-DEGRADED', 'ovw1')}
EXPECT = {'loss': {'always', 'loss'}, 'errors': {'always', 'error'}, 'reliability': {'always', 'loss', 'error', 'rel'},
          'normal': {'always', 'loss', 'error', 'rel', 'normal'}, 'all': {'always', 'loss', 'error', 'rel', 'normal', 'detail'}}


class Helpers(unittest.TestCase):
    def test_the_default_is_all_and_unknown_values_are_all(self):
        for config in ({}, None, {'telegram_what': None}, {'telegram_what': 'Errors'}, {'telegram_what': 'brief'}, {'telegram_what': 1}):
            self.assertEqual(tr.telegram_what(config), 'all', config)
        for level in LEVELS:
            self.assertEqual(tr.telegram_what({'telegram_what': level}), level)
        self.assertEqual(tr.TELEGRAM_WHAT[0], 'all', 'the default first')
        self.assertEqual(set(tr.TELEGRAM_WHAT), set(LEVELS))

    def test_the_level_sets(self):
        for level in LEVELS:
            self.assertEqual(set(tr.TG_LEVELS[level]), EXPECT[level], level)
            for cls in tr.TG_CLASS_ORDER:
                self.assertEqual(tr.tg_sends({'telegram_what': level}, cls), cls in EXPECT[level], (level, cls))
        for cls in tr.TG_CLASS_ORDER:  # the default sends everything, as before this setting
            self.assertTrue(tr.tg_sends({}, cls))

    def test_the_interactive_kinds_go_in_every_level(self):
        for kind in tr.OWNVPN_LOSS_KINDS - {'net-loss'}:
            self.assertEqual(tr.tg_class(kind), 'always', kind)
        self.assertEqual(tr.tg_class('net-loss'), 'loss')

    def test_special_classes(self):
        self.assertEqual(tr.tg_class('fw-upgrade', 'failed-space'), 'error')
        self.assertEqual(tr.tg_class('fw-upgrade', 'keep'), 'normal')
        self.assertEqual(tr.tg_class('no-such-kind'), 'detail', 'an unknown kind only in «all»')
        self.assertEqual(tr.tg_item_class({'kind': 'summary', 'items': [{'kind': 'quality'}, {'kind': 'all-dead'}, {'kind': 'boot'}]}), 'error')
        self.assertEqual(tr.tg_item_class({'kind': 'summary', 'items': []}), 'detail')
        self.assertEqual(tr.tg_item_class(None), 'detail')

    def test_every_module_kind_has_an_explicit_class(self):
        sys.path.insert(0, OVPY)
        try:
            import ov_main
        finally:
            sys.path.remove(OVPY)
        app = ov_main.App
        kinds = set(app.NOTICE_KINDS.values()) | set(app.HOLD_KINDS.values()) | set(app.STICK_KINDS.values()) | set(app.ALERT_NEVER_HELD)
        kinds |= {'enabled', 'account-suspect', 'gl-returned', 'auto-return', 'needs-owner', 'gl-hold', 'quality', 'slow', 'slow-held',
                  'alert-sum', 'net-loss', 'all-dead-end', 'gl-retaken-fail', 'usb-ask', 'usb-answer', 'pin-locked', 'safety-stop'}
        missing = sorted(k for k in kinds if k not in tr.TG_KIND_CLASS)
        self.assertEqual(missing, [], 'every notice kind of the module needs its class in TG_KIND_CLASS (and in telegram.lua)')
        self.assertEqual(set(tr.TG_NOTICE_CLASS), set(N.Deliver.NOTICES), 'every notice of deliver has its class')


def lua_table(text, name):
    m = re.search(r'M\.' + name + r'=\{(.*?)\}\n', text, re.S)
    assert m, name
    return {(a or b): c for a, b, c in re.findall(r"(?:\['([a-z-]+)'\]|([a-z_]+))='([a-z]+)'", m.group(1))}


class Twin(unittest.TestCase):
    def test_the_lua_tables_are_the_same(self):
        text = Path(LIB, 'lua', 'telegram.lua').read_text(encoding='utf-8')
        self.assertEqual(lua_table(text, 'TG_KIND_CLASS'), tr.TG_KIND_CLASS)
        self.assertEqual(lua_table(text, 'TG_NOTICE_CLASS'), tr.TG_NOTICE_CLASS)
        levels = re.search(r'M\.TG_LEVELS=\{(.*?)\}\n', text, re.S).group(1)
        got = {k: set(re.findall(r"'([a-z]+)'", v)) for k, v in re.findall(r"([a-z]+)=cls_set\(\{([^}]*)\}\)", levels)}
        self.assertEqual(got, {k: set(v) for k, v in tr.TG_LEVELS.items()})
        self.assertIn("M.TELEGRAM_WHAT={'" + "','".join(tr.TELEGRAM_WHAT) + "'}", text)
        self.assertIn("M.TG_CLASS_ORDER={'" + "','".join(tr.TG_CLASS_ORDER) + "'}", text)


class ModuleNotices(unittest.TestCase):
    """ownvpn_notice per level: a notice of each class is sent or passed over (its ledger advances)."""

    setUp = N.Rounds.setUp
    tearDown = N.Rounds.tearDown
    run_notice = N.Rounds.run_notice

    def test_each_class_in_each_level(self):
        for level in LEVELS + (None,):
            for cls, item in SAMPLE.items():
                config = {'telegram_what': level} if level else {}
                state, sent = self.run_notice([item], config=config)
                want = cls in EXPECT[level or 'all']
                self.assertEqual(len(sent), 1 if want else 0, (level, cls))
                self.assertEqual(state.get('ownvpn_told'), '%d:1' % (N.NOW - 99), 'sent or passed over: the ledger advances %s %s' % (level, cls))
                if want:  # the code line first (here without the error table: the key; on the router: code + numeric code + key)
                    self.assertTrue(item[1] in sent[0][:200] or item[0] == 'net-loss', (level, cls, sent[0][:80]))

    def test_errors_level_skips_to_the_error(self):
        state, sent = self.run_notice([SAMPLE['normal'], SAMPLE['loss'], SAMPLE['error']], config={'telegram_what': 'errors'})
        self.assertEqual(len(sent), 1)
        self.assertIn('OWN-ALL-DEAD', sent[0][:200])
        self.assertEqual(state['ownvpn_told'], '%d:3' % (N.NOW - 97))


class Deliver(unittest.TestCase):
    run_deliver = N.Deliver.run_deliver
    NOTICES = N.Deliver.NOTICES
    INTERVAL = {'kind': 'interval', 'key': 'interval:1', 'minutes': 60}
    DAILY = {'kind': 'daily', 'key': 'daily:2027-01-13', 'start': 0, 'end': 1}

    def test_each_level_runs_every_notice_and_sends_only_its_classes(self):
        (_, _, _), all_called, _ = self.run_deliver(None, [])
        for level in LEVELS:
            (public, state, sent), called, texts = self.run_deliver(level, [])
            self.assertEqual(sorted(called), sorted(all_called), 'every level runs the same notices as `all` (%s)' % level)
            live = sorted(t[len('text of '):] for t in texts if t.startswith('text of '))
            want = sorted(n for n in self.NOTICES if tr.TG_NOTICE_CLASS[n] in EXPECT[level])
            self.assertEqual(live, want, level)

    def test_reports_per_level(self):
        for level, want in (('loss', []), ('errors', []), ('reliability', ['daily']), ('normal', ['interval', 'daily']), ('all', ['interval', 'daily'])):
            (public, state, sent), called, texts = self.run_deliver(level if level != 'all' else None, [self.INTERVAL, self.DAILY])
            self.assertEqual(sent, bool(want), level)
            keys = state.get('period_keys', {})
            self.assertEqual(keys.get('daily'), 'daily:2027-01-13', 'sent or silent: the schedule advances (%s)' % level)
            if 'interval' not in want:
                self.assertEqual(keys.get('interval'), 'interval:1', level)
                if not want:
                    self.assertGreaterEqual(state['sent'], N.NOW, 'nothing sent: the interval schedule advanced to now')


class Recipient(unittest.TestCase):
    """a12-112 (owner 02.12.2026, live: the bot's own @username was saved as the recipient -> Telegram 403 TELEGRAM-PERMISSION)."""

    def test_a_bot_name_is_refused_on_the_router(self):
        import setup_config
        base = {'token': '', 'enabled': True, 'interval': 60}
        for bot in ('@my_home_bot', '@HomenSAI_Bot', '@someBOT'):
            self.assertTrue(setup_config.chat_is_bot(bot), bot)
            with self.assertRaises(ValueError) as caught:
                setup_config.telegram_payload(dict(base, chat=bot))
            self.assertEqual(str(caught.exception), 'TELEGRAM-DESTINATION-FORMAT')
        for ok in ('@robotics_news', '123456789', '-1001234567', '@bottle_chan'):
            self.assertFalse(setup_config.chat_is_bot(ok), ok)
            self.assertEqual(setup_config.telegram_payload(dict(base, chat=ok))['main']['telegram_chat'], ok)

    def test_the_decodings_tell_what_to_do(self):
        table = Path(HERE, '..', 'error_table.inc.js').read_text(encoding='utf-8')
        perm = [x for x in table.split('\n') if x.startswith(" ['TELEGRAM-PERMISSION',")][0]
        self.assertIn('нажмите Start в своём боте или проверьте Chat ID (нужен ваш chat id, а не имя бота)', perm)
        fmt = [x for x in table.split('\n') if x.startswith(" ['TELEGRAM-DESTINATION-FORMAT',")][0]
        self.assertIn('это сам бот, а не получатель', fmt)


FIND_BODY = {'ok': True, 'result': [
    {'update_id': 10, 'message': {'chat': {'id': 123456789, 'type': 'private', 'first_name': 'Old'}, 'from': {'is_bot': False}}},
    {'update_id': 12, 'message': {'chat': {'id': -1001234567, 'type': 'supergroup'}, 'from': {'is_bot': False}}},
    {'update_id': 13, 'message': {'chat': {'id': 222222222, 'type': 'private', 'first_name': 'Bot'}, 'from': {'is_bot': True}}},
    {'update_id': 11, 'message': {'chat': {'id': 123456789, 'type': 'private', 'first_name': 'Serhii'}, 'from': {'is_bot': False}}},
    {'update_id': 14, 'message': {'chat': {'id': True, 'type': 'private'}}}, 'junk', {'update_id': 15}]}


class FindChat(unittest.TestCase):
    """a12-112 (owner 02.12.2026): «Найти мой чат» - the newest private chat of a person that wrote to the bot."""

    def test_the_newest_private_person_chat(self):
        self.assertEqual(tr.find_chat_in(FIND_BODY), {'found': True, 'chat': '123456789', 'masked': '12…89', 'name': 'Serhii'})
        for body in ({'ok': True, 'result': []}, {'ok': False}, None, {'ok': True, 'result': 'x'},
                     {'ok': True, 'result': [{'update_id': 1, 'message': {'chat': {'id': 5, 'type': 'group'}}}]}):
            self.assertEqual(tr.find_chat_in(body), {'found': False}, body)
        hostile = {'ok': True, 'result': [{'update_id': 1, 'message': {'chat': {'id': 987654321, 'type': 'private', 'first_name': '<b>x</b>'}}}]}
        self.assertEqual(tr.find_chat_in(hostile)['name'], '')

    def test_several_people_are_never_picked(self):
        # critic B4 T-1 (security): anyone can write to the bot - two distinct private chats -> no choice, the owner types the id
        two = {'ok': True, 'result': [
            {'update_id': 1, 'message': {'chat': {'id': 123456789, 'type': 'private', 'first_name': 'Serhii'}, 'from': {'is_bot': False}}},
            {'update_id': 2, 'message': {'chat': {'id': 555555555, 'type': 'private', 'first_name': 'Serhii'}, 'from': {'is_bot': False}}}]}
        self.assertEqual(tr.find_chat_in(two), {'found': False, 'multiple': 2})
        same = {'ok': True, 'result': [
            {'update_id': 1, 'message': {'chat': {'id': 123456789, 'type': 'private', 'first_name': 'Serhii'}}},
            {'update_id': 2, 'message': {'chat': {'id': 123456789, 'type': 'private', 'first_name': 'Serhii'}}}]}
        self.assertEqual(tr.find_chat_in(same)['chat'], '123456789', 'one person writing twice is one chat')

    def test_the_call_uses_the_saved_token_and_keeps_the_codes(self):
        calls = []

        def call(config, method, payload):
            calls.append((method, payload))
            return FIND_BODY
        token = {'telegram_token': '123456:' + 'A' * 35}
        self.assertEqual(tr.find_chat(token, call)['chat'], '123456789')
        self.assertEqual(calls, [('getUpdates', {'timeout': 0, 'limit': 100, 'allowed_updates': ['message']})], 'no offset: nothing is confirmed')
        self.assertEqual(tr.find_chat({'telegram_token': ''}, call), {'found': False, 'code': 'TELEGRAM-TOKEN-REQUIRED'})

        def fail(config, method, payload):
            raise tr.DeliveryError('TELEGRAM-VPN-WAIT')
        self.assertEqual(tr.find_chat(token, fail), {'found': False, 'code': 'TELEGRAM-VPN-WAIT'})

    def test_wired_as_a_write_method(self):
        import json
        acl = json.loads(Path(HERE, '..', 'files', 'usr', 'share', 'rpcd', 'acl.d', 'luci-app-homensai-vpn.json').read_text())['luci-app-homensai-vpn']
        self.assertIn('telegram_find_chat', acl['write']['ubus']['homensai-vpn'])
        self.assertNotIn('telegram_find_chat', acl['read']['ubus']['homensai-vpn'])
        rpcd = Path(HERE, '..', 'files', 'usr', 'libexec', 'rpcd', 'homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('call:telegram_test:2|call:telegram_find_chat:2)', rpcd)
        self.assertIn('"telegram_find_chat"', Path(HERE, '..', 'files', 'usr', 'share', 'homensai-vpn', 'rpc-list.json').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
