# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-97: Telegram in «Свой VPN» and the daemon that could stay dead (private/fix-a1270/ANALYSIS-96-RESPAWN-TELEGRAM.ru.md).
  T1 the module writes <ram>/egress.json every tick; the product's Telegram takes its device (whitelist ovwN / ovoN, fresh <= 90 s by
     /proc/uptime) - only through the VPN (owner 10.11), never the WAN                                       -> Egress, ProductEgress
  T2 the new notice kinds (055/159 + the end, 139/144, 354, 355, 335/336, 157 ok=false, safety stops, 230/231) -> Notices, Texts
  T4 the important notices older than 6 h go as one summary instead of being dropped                     -> Summary
  R1 the watchdog's lines reach logger and events.log                                                     -> Watchdog.test_lines_reach_*
  R2 a crash loop = why=crashloop, the return with the reason watchdog-crashloop (VPN-OWN-354)            -> Watchdog, Starts, CrashCode
  R3 a return that did not finish + no daemon = the service started again, at most 3 per hour (VPN-OWN-355) -> Watchdog.test_rearm_*, Rearm
  R4 the respawn values of both procd instances are pinned, the init comment says what procd does         -> Respawn
Every App-level case runs on both twins (ov_driver_tg97.lua); the product's pure functions on telegram_report and telegram.lua."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
VPN = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
LIBLUA = (PKG / 'lua').resolve()
WATCHDOG = PKG / 'service' / 'homensai-ov-watchdog.sh'
INIT = PKG / 'service' / 'homensai-ov.init'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(VPN))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import errdb  # noqa: E402
import telegram_report  # noqa: E402

ERRDB = str(HERE.parent.parent / 'files' / 'www' / 'luci-static' / 'resources' / 'homensai-vpn' / 'errdb.txt')
errdb.TABLE = ERRDB
C = ov_codes.code
LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
DPID = 3999999


def lua_app(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_tg97.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1200:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def tmp(t):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    for x in ('conf', 'ram'):
        os.makedirs(os.path.join(d, x))
    return d


def app_in(d, said=None):
    return ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=(said.append if said is not None else (lambda l: None)))


def where(d):
    return {'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram')}


class Codes(unittest.TestCase):
    def test_new_codes_above_353(self):
        for k, n in (('OWN-DAEMON-CRASHLOOP', '354'), ('OWN-DAEMON-REARM', '355')):
            c = C(k)
            self.assertEqual((c, ov_codes.CODES[c]['number'], ov_codes.CODES[c]['class']), ('VPN-OWN-' + n, '005-015-' + n, 'temp'))
            self.assertTrue(ov_codes.CODES[c]['ru'] and ov_codes.CODES[c]['en'])
        # 339-353 belong to the unmerged branches (trial 340-349, A-17 350-353): nothing of this branch there
        self.assertFalse([c for c in ov_codes.CODES if 339 <= int(c[-3:]) <= 353])

    def test_errdb_knows_them_with_a_title(self):
        for key in ('OWN-DAEMON-CRASHLOOP', 'OWN-DAEMON-REARM', 'OWN-RESTORE-ROLLED-BACK', 'OWN-PERSIST-DAMAGED'):
            for lang in ('ru', 'en'):
                line = errdb.code_line(key, lang)
                self.assertRegex(line, r'^VPN-OWN-\d{3} \(005-015-\d{3}\) %s — .+' % key)


# ---------------------------------------------------------------------------------------------------------------------------- T2
class Notices(unittest.TestCase):
    CALLS = [
        ['VPN-OWN-059', [['channel', 'pair']]],                                            # no «all dead» before: nothing
        ['VPN-OWN-055', [['all_dead', True], ['tunnel', 't1'], ['rule', 'kill_switch']]],  # all-dead (+ the mark)
        ['VPN-OWN-159', [['tunnel', 't1'], ['tried', 3]]],                                 # the hour holds it
        ['VPN-OWN-059', [['channel', 'pair']]],                                            # the end
        ['VPN-OWN-059', [['channel', 'pair']]],                                            # told once
        ['VPN-OWN-139', [['reason', 'watchdog'], ['failed', 5], ['code', 'VPN-OWN-090']]],
        ['VPN-OWN-144', [['reason', 'watchdog'], ['tries', 3]]],                           # the same kind within the hour
        ['VPN-OWN-354', [['reason', 'watchdog-crashloop'], ['starts', 4]]],
        ['VPN-OWN-355', [['n', 2], ['why', '139']]],
        ['VPN-OWN-335', [['why', 'damaged']]],
        ['VPN-OWN-157', [['item', 'hotplug'], ['ok', True]]],                              # taken again: no notice
        ['VPN-OWN-157', [['item', 'hotplug'], ['ok', False]]],
        [C('OWN-GATE-BUSY'), [['rule', 'plan_lock']]],                                      # the normal lock: no notice
        [C('OWN-GATE-BOARD'), [['rule', 'gate_confirm']]],                                  # a safety stop
        ['VPN-OWN-230', [['by', 'tick'], ['dev', 'wgclient1']]],
        ['VPN-OWN-231', [['by', 'owner']]],
    ]
    KINDS = [None, 'all-dead', None, 'all-dead-end', None, 'return-failed', None, 'crash-loop', 'rearm', 'flash', None,
             'gl-retaken-fail', None, 'safety-stop', 'gl-hold-end', None]
    ITEMS = [('all-dead', 'OWN-ALL-DEAD', 't1'), ('all-dead-end', 'OWN-RECOVERED', 'pair'), ('return-failed', 'OWN-RESTORE-ROLLED-BACK', 'watchdog'),
             ('crash-loop', 'OWN-DAEMON-CRASHLOOP', 'watchdog-crashloop'), ('rearm', 'OWN-DAEMON-REARM', '2'), ('flash', 'OWN-PERSIST-DAMAGED', 'damaged'),
             ('gl-retaken-fail', 'OWN-GL-RETAKEN', 'hotplug'), ('safety-stop', 'OWN-GATE-BOARD', 'gate-confirm'),
             ('gl-hold-end', 'OWN-GL-HOLD-CONFIRMED', 'confirmed')]

    def test_kinds_rate_and_the_dead_mark_both_twins(self):
        d = tmp(self)
        app = app_in(d)
        got = [app.notice(c, f) for c, f in self.CALLS]
        self.assertEqual(got, self.KINDS)
        data = ov_exec.read_json(os.path.join(d, 'ram', 'notices.json'))
        self.assertEqual([(x['kind'], x['key'], x['reason']) for x in data['items']], self.ITEMS)
        self.assertNotIn('dead', data)  # the end cleared the mark
        if LUA:
            d2 = tmp(self)
            out = lua_app(dict(where(d2), op='notice', calls=self.CALLS))
            self.assertEqual(out['kinds'], got)
            data2 = ov_exec.read_json(os.path.join(d2, 'ram', 'notices.json'))
            self.assertEqual([(x['kind'], x['key'], x['reason']) for x in data2['items']], self.ITEMS)
            self.assertNotIn('dead', data2)

    def test_the_dead_mark_survives_a_held_notice(self):
        d = tmp(self)
        app = app_in(d)
        self.assertEqual(app.notice('VPN-OWN-159', [['tunnel', 't1']]), 'all-dead')  # 159 is told but sets no mark
        self.assertIsNone(app.notice('VPN-OWN-059', [['channel', 'pair']]))
        self.assertIsNone(app.notice('VPN-OWN-055', [['tunnel', 't1']]))  # held by the hour, the mark is written
        self.assertIsInstance(ov_exec.read_json(os.path.join(d, 'ram', 'notices.json'))['dead'], int)
        self.assertEqual(app.notice('VPN-OWN-059', [['channel', 'pair']]), 'all-dead-end')

    def test_the_ring_keeps_sixteen(self):
        self.assertEqual(ov_main.App.NOTICE_KEEP, 16)


class Texts(unittest.TestCase):
    NEW = ('all-dead', 'all-dead-end', 'return-failed', 'crash-loop', 'rearm', 'flash', 'gl-retaken-fail', 'safety-stop', 'gl-hold-end')

    def test_every_kind_of_the_module_has_a_text_ru_en(self):
        kinds = set(ov_main.App.NOTICE_KINDS.values()) | set(ov_main.App.HOLD_KINDS.values()) | {
            'enabled', 'account-suspect', 'gl-returned', 'auto-return', 'needs-owner', 'gl-hold', 'all-dead-end', 'gl-retaken-fail', 'safety-stop'}
        self.assertEqual(kinds - set(telegram_report.OWNVPN_TEXT), set())
        for k in self.NEW:
            en, ru = telegram_report.OWNVPN_TEXT[k]
            self.assertTrue(en and ru and en != ru)
        item = {'kind': 'return-failed', 'key': 'OWN-RESTORE-ROLLED-BACK', 'reason': 'watchdog'}
        for lang in ('ru', 'en'):
            text = telegram_report.ownvpn_text(item, lang)
            self.assertTrue(text.startswith('VPN-OWN-139 (005-015-139) OWN-RESTORE-ROLLED-BACK — '), text)  # code + numeric + decoding
            self.assertIn('«Own VPN» stopped answering' if lang == 'en' else '«Свой VPN» перестал отвечать', text)  # E-25: plain words

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_lua_texts_are_the_same(self):
        drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local o={}; '
               'for _,k in ipairs({%s}) do o[#o+1]=T.OWNVPN_TEXT[k][1]; o[#o+1]=T.OWNVPN_TEXT[k][2] end; '
               'o[#o+1]=T.OWNVPN_SUMMARY[1]; o[#o+1]=T.OWNVPN_SUMMARY[2]; '
               'local imp={}; for k in pairs(T.OWNVPN_IMPORTANT) do imp[#imp+1]=k end; table.sort(imp); o[#o+1]=table.concat(imp,","); '
               'io.write(table.concat(o,"\\0"))') % (str(VPN / 'lua') + '/?.lua', ','.join('"%s"' % k for k in sorted(telegram_report.OWNVPN_TEXT)))
        r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
        py = []
        for k in sorted(telegram_report.OWNVPN_TEXT):
            py += list(telegram_report.OWNVPN_TEXT[k])
        py += list(telegram_report.OWNVPN_SUMMARY) + [','.join(sorted(telegram_report.OWNVPN_IMPORTANT))]
        self.assertEqual(r.stdout.decode('utf-8').split('\0'), py)


class CodeLines(unittest.TestCase):
    """E-24: every code that reaches errdb.code_line in a Telegram message (every VPN-OWN key of a notice / summary and every
    TELEGRAM_TITLES code) carries its RU and EN title; E-27: a superseded code says «invalid, replaced by X» instead of its old title."""
    SUPERSEDED = ('SERVER-DEAD', 'WG-SERVER-NO-ANSWER')

    def test_every_code_has_a_title(self):
        sys.path.insert(0, str(HERE.parent.parent))
        import errdb_build
        keys = [r[1] for r in ov_codes.ROWS]
        sup = set(errdb.table(ERRDB).get('sup', {}))
        missing = []
        for key in keys + [k for k in errdb_build.TELEGRAM_TITLES if errdb.lookup(k, ERRDB)]:
            for lang in ('ru', 'en'):
                line = errdb.code_line(key, lang, ERRDB)
                if not (errdb.title(key, lang, ERRDB) or key in sup) or ' — ' not in line:
                    missing.append((key, lang))
        self.assertEqual(missing, [])

    def test_superseded_codes_name_their_replacement(self):
        for key in self.SUPERSEDED:
            sup = errdb.superseded(key, ERRDB)
            self.assertIsNotNone(sup, key)
            ru, en = errdb.code_line(key, 'ru', ERRDB), errdb.code_line(key, 'en', ERRDB)
            self.assertIn(' — код недействителен, заменён на %s (%s, %s)' % ((sup['by'],) + tuple(sup['by_db'])), ru)
            self.assertIn(' — the code is invalid, replaced by %s' % sup['by'], en)
            old = errdb.title(key, 'ru', ERRDB)
            if old:
                self.assertNotIn(old, ru)  # never the old meaning

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        keys = list(self.SUPERSEDED) + ['OWN-DAEMON-CRASHLOOP', 'OWN-WAN-BACK', 'OWN-HOLD-WAIT', 'OWN-ENABLED', 'CHECK-001', 'NO-SUCH-CODE']
        drv = ('package.path=%r..";"..package.path; local E=require("errdb"); local o={}; '
               'for _,k in ipairs({%s}) do o[#o+1]=E.code_line(k,"ru",%r); o[#o+1]=E.code_line(k,"en",%r) end; io.write(table.concat(o,"\\0"))') % (
            str(VPN / 'lua') + '/?.lua', ','.join('"%s"' % k for k in keys), ERRDB, ERRDB)
        r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
        py = []
        for k in keys:
            py += [errdb.code_line(k, 'ru', ERRDB), errdb.code_line(k, 'en', ERRDB)]
        self.assertEqual(r.stdout.decode('utf-8').split('\0'), py)


class PlainWords(unittest.TestCase):
    """E-25 (review ERRDB-96): the mode is «Свой VPN» / «Own VPN», the reasons are plain words (never the raw key), a missing country or
    line gives the fallback text (never «None-None» / «( = страна-линия)»); both twins."""
    CASES = [  # kind, reason
        ('auto-return', 'watchdog'), ('auto-return', 'setting-off'), ('gl-hold', 'owner'), ('return-failed', 'tick-gate'),
        ('needs-owner', 'something-new'), ('auto-return', ''), ('hold-wait', 'de-main'), ('hold-left', ''), ('hold-back', 'none-none'),
        ('flash', 'damaged'), ('flash', 'write-failed'), ('gl-retaken-fail', 'hotplug'), ('gl-retaken-fail', 'x'), ('safety-stop', 'gate-confirm'),
        ('gl-hold-end', 'released'), ('rearm', '2'), ('rearm', ''), ('enabled', ''), ('all-dead', 't1')]
    RAW = ('watchdog', 'setting-off', 'tick-gate', 'something-new', 'de-main', 'hotplug', 'gate-confirm', 'write-failed', 'none', 'None', 'nil',
           'страна-линия', 'country-line', 'Полное управление', 'Full VPN control', 'full control', 'полное управление', '%(')

    def texts(self):
        out = []
        for kind, reason in self.CASES:
            item = {'kind': kind, 'key': 'OWN-ENABLED', 'reason': reason}
            out += [telegram_report.ownvpn_text(item, 'ru').split('\n', 1)[1], telegram_report.ownvpn_text(item, 'en').split('\n', 1)[1]]
        return out

    def test_no_raw_key_and_the_mode_name(self):
        texts = self.texts()
        for i, t in enumerate(texts):  # even = RU, odd = EN («watchdog» is a plain English word there)
            for raw in self.RAW:
                if not (raw == 'watchdog' and i % 2):
                    self.assertNotIn(raw, t)
        joined = '\n'.join(texts)
        self.assertIn('Домашняя сеть теперь идёт через туннели модуля, VPN в GL выключен', joined)
        self.assertIn('The home network now goes through the module tunnels, the GL VPN is off', joined)
        self.assertIn('Здесь не отвечает ни один сервер: страна DE, линия main.', joined)
        self.assertIn('не было рабочего сервера в своей стране (одна из линий)', joined)
        self.assertIn('Линия снова работает через сервер своей страны (одна из линий)', joined)
        self.assertIn('(причина: «Свой VPN» перестал отвечать)', joined)
        self.assertIn('(причина: настройка «Свой VPN» выключена)', joined)
        self.assertIn('(reason: a failure of the module)', joined)  # an unknown or missing return reason

    def test_the_module_never_builds_none_none(self):
        for code in (C('OWN-HOLD-WAIT'), C('OWN-HOLD-LEFT')):
            self.assertEqual(ov_main.App.notice_kind(code, [['channel', 'main']])[1], '')
            self.assertEqual(ov_main.App.notice_kind(code, [['country', 'DE'], ['channel', 'Main']])[1], 'de-main')
        if LUA:
            d = tmp(self)
            calls = [[C('OWN-HOLD-WAIT'), [['channel', 'main']]], [C('OWN-HOLD-LEFT'), [['country', 'DE'], ['channel', 'Main']]]]
            self.assertEqual(lua_app(dict(where(d), op='notice', calls=calls))['kinds'], ['hold-wait', 'hold-left'])
            items = ov_exec.read_json(os.path.join(d, 'ram', 'notices.json'))['items']
            self.assertEqual([x['reason'] for x in items], ['', 'de-main'])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        cases = ','.join('{"%s","%s"}' % c for c in self.CASES)
        drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local o={}; '
               'for _,c in ipairs({%s}) do for _,l in ipairs({"ru","en"}) do '
               'local t=T.ownvpn_text({kind=c[1],key="OWN-ENABLED",reason=c[2]},l,nil); o[#o+1]=string.match(t,"^[^\\n]*\\n(.*)$") end end; '
               'io.write(table.concat(o,"\\0"))') % (str(VPN / 'lua') + '/?.lua', cases)
        r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
        self.assertEqual(r.stdout.decode('utf-8').split('\0'), self.texts())


# ---------------------------------------------------------------------------------------------------------------------------- T4
NOW = 1_800_000_000


class Summary(unittest.TestCase):
    ITEMS = [
        {'n': 1, 't': NOW - 30000, 'kind': 'crash-loop', 'code': 'VPN-OWN-354', 'key': 'OWN-DAEMON-CRASHLOOP', 'reason': 'watchdog-crashloop'},
        {'n': 2, 't': NOW - 29000, 'kind': 'enabled', 'code': 'VPN-OWN-051', 'key': 'OWN-ENABLED', 'reason': ''},  # old, not important
        {'n': 3, 't': NOW - 25000, 'kind': 'all-dead', 'code': 'VPN-OWN-055', 'key': 'OWN-ALL-DEAD', 'reason': 't1'},
        {'n': 4, 't': NOW - 100, 'kind': 'return-failed', 'code': 'VPN-OWN-139', 'key': 'OWN-RESTORE-ROLLED-BACK', 'reason': 'watchdog'},
    ]

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, 'notices.json')
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump({'v': 1, 'n': 4, 'last': {}, 'items': self.ITEMS}, f)

    def test_old_important_ones_go_as_one_summary_then_the_fresh_one(self):
        first = telegram_report.ownvpn_pending({}, NOW, self.path)
        self.assertEqual((first['kind'], first['t'], first['n']), ('summary', NOW - 25000, 3))
        self.assertEqual([x['n'] for x in first['items']], [1, 3])
        text = telegram_report.ownvpn_text(first, 'en')
        self.assertTrue(text.startswith('Summary of 2 important'), text)
        self.assertIn('VPN-OWN-354 (005-015-354) OWN-DAEMON-CRASHLOOP — ', text)
        self.assertIn('VPN-OWN-055 (005-015-055) OWN-ALL-DEAD', text)
        nxt = telegram_report.ownvpn_pending({'ownvpn_told': '%d:3' % (NOW - 25000)}, NOW, self.path)
        self.assertEqual(nxt['n'], 4)
        self.assertIsNone(telegram_report.ownvpn_pending({'ownvpn_told': '%d:4' % (NOW - 100)}, NOW, self.path))

    def test_only_old_ones_still_make_a_summary(self):
        self.assertEqual(telegram_report.ownvpn_pending({}, NOW + 30000, self.path)['kind'], 'summary')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local errdb=require("errdb"); errdb.TABLE=%r; '
               'local out={}; for _,told in ipairs({"","%d:3","%d:4"}) do local it=T.ownvpn_pending({ownvpn_told=told},%d,%r); '
               'out[#out+1]=it and string.format("%%d:%%d",it.t,it.n) or "nil"; if it then out[#out+1]=T.ownvpn_text(it,"ru",errdb.code_line); '
               'out[#out+1]=T.ownvpn_text(it,nil,errdb.code_line) end end; io.write(table.concat(out,"\\0"))') % (
            str(VPN / 'lua') + '/?.lua', ERRDB, NOW - 25000, NOW - 100, NOW, self.path)
        r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
        py = []
        for told in ('', '%d:3' % (NOW - 25000), '%d:4' % (NOW - 100)):
            it = telegram_report.ownvpn_pending({'ownvpn_told': told}, NOW, self.path)
            py.append('%d:%d' % (it['t'], it['n']) if it else 'nil')
            if it:
                py += [telegram_report.ownvpn_text(it, 'ru'), telegram_report.ownvpn_text(it, None)]
        self.assertEqual(r.stdout.decode('utf-8').split('\0'), py)


# ---------------------------------------------------------------------------------------------------------------------------- T1
class Egress(unittest.TestCase):
    MODEL = {'channels': [{'id': 'pair', 'role': 'pair', 'active': 't2', 'members': ['t1', 't2', 'v1']},
                          {'id': 'c2', 'role': 'lane', 'active': 't3', 'members': ['t3', 't4']}],
             'tunnels': [{'id': 't1', 'dev': 'ovw1'}, {'id': 't2', 'dev': 'ovw2'}, {'id': 't3', 'dev': 'ovw3'}, {'id': 't4', 'dev': 'wg0'}],
             'servers': [], 'openvpn': [{'id': 'v1', 'kind': 'ovpn'}]}
    OVCHECK = {'v1': {'dev': 'ovo1', 'verdict': 'alive'}}
    DEVS = ['ovw1', 'ovw2', 'ovw3', 'wg0']
    STEPS = [
        {'now': 1000.0, 'devs': DEVS, 'probes': {'t1': {'ok': True}, 't2': {'ok': True}, 't3': {'ok': True}, 't4': {'ok': True}, 'v1': {'ok': True}}},
        {'now': 1050.0, 'devs': DEVS, 'probes': {'t1': {'ok': True}, 't2': {'ok': False}, 't3': {'ok': False}, 'v1': {'ok': False}}},
        {'now': 1100.0, 'devs': ['ovw1', 'ovw2'], 'probes': {'t1': {'ok': False}, 't2': {'ok': False}}},
        {'now': 1200.0, 'devs': DEVS, 'probes': {}},
    ]
    WANT = [
        [('ovw2', 't2', 'pair', 1000.0), ('ovw1', 't1', 'pair', 1000.0), ('ovo1', 'v1', 'pair', 1000.0), ('ovw3', 't3', 'lane', 1000.0)],
        [('ovw2', 't2', 'pair', 1000.0), ('ovw1', 't1', 'pair', 1050.0), ('ovo1', 'v1', 'pair', 1000.0), ('ovw3', 't3', 'lane', 1000.0)],
        [('ovw1', 't1', 'pair', 1050.0)],  # ovw2 and ovo1 > 90 s since their last answer, ovw3 gone from the kernel
        None,                                                               # nothing fresh: an empty list
    ]

    @staticmethod
    def rows(out):
        return [(x['dev'], x['tunnel'], x['role'], x['ok']) for x in out] or None

    def test_carriers_order_keep_and_whitelist_both_twins(self):
        d = tmp(self)
        app = app_in(d)
        app._ovcheck = dict(self.OVCHECK)
        got = [self.rows(app.egress_write(self.MODEL, s['probes'], s['devs'], s['now'])) for s in self.STEPS]
        self.assertEqual(got, self.WANT)
        f = ov_exec.read_json(os.path.join(d, 'ram', 'egress.json'))
        self.assertEqual((f['v'], f['up'], f['devs']), (1, 1200.0, []))
        if LUA:
            d2 = tmp(self)
            out = lua_app(dict(where(d2), op='egress', model=self.MODEL, ovcheck=self.OVCHECK, steps=self.STEPS))
            self.assertEqual([self.rows(x) if x else None for x in out['steps']], self.WANT)

    def test_every_tick_writes_it_after_the_probes(self):
        # a source check of both twins (cmd_tick needs a kernel): the write follows ov_ctl.decide, which follows the adjusted probes
        # a12-111 item 31 (stage D): the decision is ov_provctl.decide_providers (= ov_ctl.decide without a reserve)
        for path, dec, call in ((PKG / 'py' / 'ov_main.py', 'act, st = ov_provctl.decide_providers(model, st, probes, now, cfg, wan, facts)\n',
                                 'self.egress_write(model, probes, devs, now)'),
                                (PKG / 'lua' / 'ov_main.lua', 'act,st=PC.decide_providers(model,st,probes,now,cfg,wan,facts)\n',
                                 'pcall(App.egress_write,self,model,probes,devs,now)')):
            src = path.read_text(encoding='utf-8')
            self.assertEqual(src.count(call), 1, path)
            self.assertLess(src.index(call) - src.index(dec), 200, path)

    def test_the_return_to_gl_removes_the_file(self):
        for twin in ('py', 'lua'):
            text = (PKG / twin / ('ov_main.' + twin)).read_text(encoding='utf-8')
            self.assertEqual(text.count("'egress.json'"), 4, twin)  # 3 removal lists + EGRESS_FILE

    def test_the_return_to_gl_removes_a_stale_rearm_note(self):
        # Nano tg97 X1 (28.11): a rearm.json the watchdog left before a successful return must not turn into a false VPN-OWN-355 at the next start
        for twin, needle in (('py', "'daemon.starts', 'rearm.json'"), ('lua', "'daemon.starts','rearm.json'")):
            text = (PKG / twin / ('ov_main.' + twin)).read_text(encoding='utf-8')
            self.assertEqual(text.count(needle), 3, twin)  # restore, hold_finish, restore_blind


class ProductEgress(unittest.TestCase):
    def doc(self, up=1000.0, devs=None):
        return json.dumps({'v': 1, 'up': up, 'devs': devs if devs is not None else [{'dev': 'ovw2', 'tunnel': 't2', 'role': 'pair', 'ok': up}]})

    CASES = [
        ('fresh', 1050.0, None, 'ovw2'),
        ('stale file', 1091.0, None, None),
        ('future', 990.0, None, None),
        ('future within 5 s', 996.0, None, 'ovw2'),
        ('not a module device', 1010.0, [{'dev': 'eth0', 'ok': 1000.0}, {'dev': 'wgclient1', 'ok': 1000.0}], None),
        ('first fresh one', 1080.0, [{'dev': 'ovw1', 'ok': 950.0}, {'dev': 'ovo3', 'tunnel': 'v1', 'ok': 1000.0}], 'ovo3'),
        ('devs not a list', 1010.0, {}, None),
        ('long name', 1010.0, [{'dev': 'ovw123', 'ok': 1000.0}], None),
    ]

    def test_pick(self):
        for name, now, devs, want in self.CASES:
            got = telegram_report.egress_carrier(self.doc(devs=devs), now)
            self.assertEqual(got and got['device'], want, name)
            if got:
                self.assertEqual(got['mark'], 0)
                self.assertTrue(got['profile'].startswith('own:'))
        self.assertIsNone(telegram_report.egress_carrier('{broken', 1000.0))
        self.assertIsNone(telegram_report.egress_carrier(None, 1000.0))

    def test_the_carrier_prefers_the_module_and_never_the_wan(self):
        old = telegram_report.own_egress
        try:
            telegram_report.own_egress = lambda path=None: {'device': 'ovw1', 'mark': 0, 'profile': 'own:t1'}
            self.assertEqual(telegram_report.carrier({'profiles': []})['device'], 'ovw1')
        finally:
            telegram_report.own_egress = old
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(telegram_report.own_egress(os.path.join(d, 'none.json')))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            docs = []
            for i, (name, now, devs, want) in enumerate(self.CASES):
                p = os.path.join(d, '%d.json' % i)
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(self.doc(devs=devs))
                docs.append('{%r,%r}' % (p, now))
            drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local o={}; '
                   'for _,c in ipairs({%s}) do local f=io.open(c[1],"rb"); local s=f:read("*a"); f:close(); local b=T.egress_carrier(s,c[2]); '
                   'o[#o+1]=b and (b.device..":"..b.mark..":"..b.profile) or "nil" end; '
                   'o[#o+1]=T.egress_carrier("{broken",1000) and "x" or "nil"; io.write(table.concat(o,"\\0"))') % (
                str(VPN / 'lua') + '/?.lua', ','.join(docs).replace("'", '"'))
            r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
            self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
            py = []
            for name, now, devs, want in self.CASES:
                b = telegram_report.egress_carrier(self.doc(devs=devs), now)
                py.append('%s:%d:%s' % (b['device'], b['mark'], b['profile']) if b else 'nil')
            py.append('nil')
            self.assertEqual(r.stdout.decode('utf-8').split('\0'), py)

    def test_the_lua_router_asks_the_module_first(self):
        text = (VPN / 'lua' / 'telegram.lua').read_text(encoding='utf-8')
        body = text[text.index('d.carrier=options.carrier or function()'):]
        self.assertLess(body.index('d.own_egress'), body.index('pick_carrier'))
        self.assertNotIn('wan', text[text.index('function M.egress_carrier'):text.index('-- a public unicast IPv4')].lower())


# ---------------------------------------------------------------------------------------------------------------------------- R2 / R3
class Starts(unittest.TestCase):
    TIMES = [100.0, 130.0, 160.0, 900.0, 50.0]  # 50 = another boot (a stamp from the future goes)
    WANT = [1, 2, 3, 1, 1]

    def test_stamps_and_the_window_both_twins(self):
        d = tmp(self)
        app = app_in(d)
        got = []
        for t in self.TIMES:
            app.ctx.clock = (lambda v: (lambda: v))(t)
            app.daemon_note()
            got.append(app.starts_recent(int(t)))
        self.assertEqual(got, self.WANT)
        with open(os.path.join(d, 'ram', 'daemon.starts')) as f:
            self.assertEqual(f.read(), '50\n')
        if LUA:
            d2 = tmp(self)
            self.assertEqual(lua_app(dict(where(d2), op='starts', now0=0, times=self.TIMES))['recent'], self.WANT)
            with open(os.path.join(d2, 'ram', 'daemon.starts')) as f:
                self.assertEqual(f.read(), '50\n')

    def test_keeps_the_last_eight(self):
        d = tmp(self)
        app = app_in(d)
        for t in range(10):
            app.ctx.clock = (lambda v: (lambda: v))(float(t))
            app.daemon_note()
        self.assertEqual(app.starts_read(), list(range(2, 10)))


class Rearm(unittest.TestCase):
    def run_both(self, marker):
        out = []
        for twin in ('py', 'lua') if LUA else ('py',):
            d = tmp(self)
            if marker is not None:
                with open(os.path.join(d, 'ram', 'rearm.json'), 'w') as f:
                    f.write(marker)
            if twin == 'py':
                said = []
                app = app_in(d, said)
                first, second = app.rearm_said(), app.rearm_said()
            else:
                r = lua_app(dict(where(d), op='rearm'))
                first, second, said = r['first'], r['second'], r['said']
            self.assertFalse(os.path.exists(os.path.join(d, 'ram', 'rearm.json')))
            out.append((first, second, [l for l in said if l.startswith('VPN-OWN-355')]))
        return out

    def test_said_once(self):
        for first, second, lines in self.run_both('{"n":2,"why":"139"}'):
            self.assertEqual((first, second), ('VPN-OWN-355', None))
            self.assertEqual(len(lines), 1)
            self.assertIn('n=2', lines[0])
            self.assertIn('why=139', lines[0])
        for first, second, lines in self.run_both('{"n":"x; rm","why":"a b"}'):  # filtered, still said once
            self.assertEqual(first, 'VPN-OWN-355')
            self.assertNotIn('rm', lines[0])
        for first, second, lines in self.run_both(None):
            self.assertEqual((first, second, lines), (None, None, []))


class CrashCode(unittest.TestCase):
    def test_the_return_says_354_first(self):
        d = tmp(self)
        with open(os.path.join(d, 'ram', 'daemon.starts'), 'w') as f:
            f.write('300 450 500 900\n')
        said = []
        app = app_in(d, said)
        app.ctx.clock = lambda: 1000.0

        def stop():
            raise RuntimeError('stop-here')
        app.warm_stop = stop
        with self.assertRaises(RuntimeError):
            app.restore('watchdog-crashloop')
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith('VPN-OWN-354'), said)
        self.assertIn('starts=3', said[0])
        with self.assertRaises(RuntimeError):
            app.restore('watchdog')  # an ordinary return says nothing new
        self.assertEqual(len(said), 1)
        if LUA:
            r = lua_app(dict(where(d), op='crashloop', now=1000.0, reason='watchdog-crashloop'))
            self.assertEqual(r['err'], 'stop-here')
            self.assertEqual(len(r['said']), 1)
            self.assertTrue(r['said'][0].startswith('VPN-OWN-354'))
            self.assertIn('starts=3', r['said'][0])


@unittest.skipUnless(SH, 'sh not installed')
class Watchdog(unittest.TestCase):
    def setUp(self):
        self.d = tmp(self)
        self.conf, self.ram = os.path.join(self.d, 'conf'), os.path.join(self.d, 'ram')
        self.proc = os.path.join(self.d, 'proc')
        os.makedirs(self.proc)
        self.put('mode.json', {'mode': 'on'})
        self.uptime(1010.5)
        self.put('heartbeat.json', {'t': 1000.2, 'up': 1000.2, 'pid': DPID, 'ready': True}, ram=True)  # no such process: no-daemon
        self.log = os.path.join(self.d, 'log')
        self.bin = os.path.join(self.d, 'bin')
        os.makedirs(self.bin)
        self.logger = self.stub('logger', 'echo "logger $*" >>"%s"\n' % self.log)
        self.init = self.stub('init', 'echo "init $*" >>"%s"\n' % self.log)

    def stub(self, name, body):
        p = os.path.join(self.bin, name)
        with open(p, 'w') as f:
            f.write('#!/bin/sh\n' + body)
        os.chmod(p, 0o755)
        return p

    def put(self, name, data, ram=False):
        with open(os.path.join(self.ram if ram else self.conf, name), 'w') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def read(self, name, ram=True):
        p = os.path.join(self.ram if ram else self.conf, name) if not os.path.isabs(name) else name
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return f.read()

    def uptime(self, v):
        with open(os.path.join(self.proc, 'uptime'), 'w') as f:
            f.write('%.2f 100.00\n' % v)

    def wd(self, cmd='echo CMD', init=None):
        env = dict(os.environ, OV_CONF=self.conf, OV_RAM=self.ram, OV_PROC=self.proc, OV_STALE='90', OV_CMD=cmd,
                   OV_LOGGER=self.logger, OV_INIT=init if init is not None else self.init)
        return subprocess.run([SH, str(WATCHDOG)], env=env, capture_output=True, text=True, timeout=60).stdout

    def wait_log(self, text):
        for _ in range(50):
            if text in (self.read(self.log) or ''):
                return True
            time.sleep(0.1)
        return False

    def test_lines_reach_the_system_log_and_events_log(self):
        self.assertIn('strike=1 why=no-daemon', self.wd())
        self.assertIn('logger -t homensai-ov VPN-OWN-057 watchdog=strike strike=1 why=no-daemon', self.read(self.log))
        self.assertIn('1010.50 VPN-OWN-057 watchdog=strike strike=1 why=no-daemon', self.read('events.log'))
        self.put('heartbeat.json', {'t': 1000.2, 'up': 1000.2, 'pid': os.getpid(), 'ready': True}, ram=True)
        os.makedirs(os.path.join(self.proc, str(os.getpid())))
        with open(os.path.join(self.proc, str(os.getpid()), 'cmdline'), 'wb') as f:
            f.write(b'/usr/bin/lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0daemon\0')
        self.assertIn('watchdog=ok', self.wd())
        self.assertNotIn('watchdog=ok', self.read('events.log'))  # the routine lines stay on stdout

    def test_a_crash_loop_returns_with_its_own_reason(self):
        self.put('daemon.starts', '950 980 1005\n', ram=True)
        self.assertIn('strike=1 why=crashloop', self.wd())
        out = self.wd()
        self.assertIn('watchdog=restore why=crashloop', out)
        self.assertIn('CMD restore watchdog-crashloop', out)

    def test_old_starts_are_no_crash_loop(self):
        self.put('daemon.starts', '100 200 300 1005\n', ram=True)
        self.wd()
        out = self.wd()
        self.assertIn('watchdog=restore why=no-daemon', out)
        self.assertIn('CMD restore watchdog', out)
        self.assertNotIn('crashloop', out)

    def test_rearm_after_a_return_that_did_not_finish_at_most_three_per_hour(self):
        cmd = self.stub('restore', 'echo "VPN-OWN-139 rolled back $*"\n')
        outs = []
        for i in range(4):
            self.put('watchdog.strikes', '1', ram=True)
            self.uptime(1010.5 + 60 * i)
            outs.append(self.wd(cmd='sh ' + cmd))
        for i in range(3):
            self.assertIn('VPN-OWN-355 watchdog=rearm n=%d why=139' % (i + 1), outs[i])
        self.assertIn('VPN-OWN-355 watchdog=rearm-limit n=3 why=139', outs[3])
        self.assertTrue(self.wait_log('init start'))
        self.assertEqual(json.loads(self.read('rearm.json')), {'n': 3, 'why': '139'})
        self.assertIn('VPN-OWN-355 watchdog=rearm n=1 why=139', self.read('events.log'))
        # an hour later the budget is back
        self.put('watchdog.strikes', '1', ram=True)
        self.uptime(1010.5 + 3900)
        self.assertIn('watchdog=rearm n=1', self.wd(cmd='sh ' + cmd))

    def test_no_rearm_when_the_return_finished_or_no_init(self):
        off = self.stub('restore-off', 'printf \'{"mode":"off"}\' >"%s"; echo "VPN-OWN-058 restored $*"\n' % os.path.join(self.conf, 'mode.json'))
        self.put('watchdog.strikes', '1', ram=True)
        out = self.wd(cmd='sh ' + off)
        self.assertIn('VPN-OWN-058', out)
        self.assertNotIn('VPN-OWN-355', out)
        self.put('mode.json', {'mode': 'on'})
        self.put('watchdog.strikes', '1', ram=True)
        out = self.wd(init=os.path.join(self.d, 'no-such-init'))
        self.assertNotIn('VPN-OWN-355', out)
        self.assertIsNone(self.read('rearm.json'))

    def test_the_paused_return_without_output_is_still_rearmed(self):
        # VPN-OWN-144 is said once; the next paused return prints nothing - the mode `on` alone decides
        self.put('watchdog.strikes', '1', ram=True)
        self.assertIn('VPN-OWN-355 watchdog=rearm n=1 why=mode-on', self.wd(cmd='true'))


class Respawn(unittest.TestCase):
    def test_both_instances_are_pinned(self):
        text = INIT.read_text(encoding='utf-8')
        daemon = text[text.index('procd_set_param command $OV_RUN --conf "$OV_CONF" --ram "$OV_RAM" daemon'):text.index('procd_open_instance watchdog')]
        watchdog = text[text.index('procd_open_instance watchdog'):text.index('stop_service()')]
        self.assertIn('procd_set_param respawn 60 2 5\n', daemon)
        self.assertIn('procd_set_param respawn 3600 10 0\n', watchdog)
        self.assertEqual(text.count('procd_set_param respawn'), 2)

    def test_the_comment_says_what_procd_does(self):
        head = INIT.read_text(encoding='utf-8')[:3000]
        self.assertNotIn('does not respawn it', head)
        self.assertIn('procd restarts ANY exit', head)
        self.assertIn('respawn 60 2 5', head)


if __name__ == '__main__':
    unittest.main()
