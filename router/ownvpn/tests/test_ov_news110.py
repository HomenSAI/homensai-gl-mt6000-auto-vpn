# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 news (owner 30.11.2026 «Макет подходит», private/fix-a1270/news-ticker/NEWS-TICKER-DESIGN.ru.md): the news line
and the update check, both twins.
  NW-1  the parser on hostile files (HTML, long text, foreign links, 1 MB, bad JSON, bad UTF-8, a lone surrogate, deep nesting, bad
        dates / ranges, more than 20 items, duplicates), latest.json, version compare, version ranges, the HTTP / DoH / egress / GL helpers,
        the schedule: shared unit cases, the Lua twin answers alike
  NW-2  never without our VPN: mode on without a live carrier, mode off without an up GL client, mode enabling - not one curl runs
        (VPN-OWN-496 why=no-vpn); mode on through the carrier ovw0, mode off through GL's tunnel device; every curl is bound to it
  NW-3  a good fetch (VPN-OWN-495), RAM + flash copy (the flash at most once a day), ETag 304, an invalid file keeps the last good copy,
        size / http / net failures (496 said once per reason)
  NW-4  the update: VPN-OWN-497 once per version (notices.json kind update, ver), the channel setting (stable only by default)
  NW-5  the rate limit of «Проверить сейчас», the page open only when due, the daemon tick spawns at most every EVERY s; the settings
        news / news_channel through cmd_setting (a value out of range refused); news_get / news_check through the rpc
  NW-6  critic -110: every request `--interface if!<dev>` and -4 (L-1); doh_argv(dev, name) for any plain host name (H-1: the throughput
        probe reuses it); the fetch process hands its codes to the daemon as notes (M-6: one writer of notices.json); the atomic claim of
        the one fetch (M-6); «update available» is never held by the Telegram limit and news-told.json is written only after the notice
        was really queued (M-5)
Python is the reference; the Lua twin must answer alike on the same inputs."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_news as N  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
W0 = 1800000000  # 2027-01-15
INSTALLED = '2.1.0-alpha12-109'


def _norm(x):
    """the twins' JSON alike: an empty list / object = {}, a null value in an object = no key"""
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def H(text):
    """a response body / an argument given as its raw bytes"""
    return {'hex': (text.encode('utf-8') if isinstance(text, str) else text).hex()}


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_news110.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-3000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def item(**kw):
    x = {'id': 'i1', 'kind': 'info', 'date': '2026-11-30T11:30:00Z', 'version': '', 'for': '', 'channel': 'alpha',
         'text': {'ru': 'Ночные тесты пройдены', 'en': 'Night tests passed'}, 'link': 'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn',
         'until': '2027-12-31'}
    x.update(kw)
    return {k: v for k, v in x.items() if v is not Ellipsis}


def news(items, **kw):
    return json.dumps(dict({'v': 1, 'updated': '2026-11-30T11:30:00Z', 'items': items}, **kw), ensure_ascii=False)


READY = item(id='a110-ready', kind='ready', version='2.1.0-alpha12-110', **{'for': '<2.1.0-alpha12-110'},
             text={'ru': 'Версия -110 готова', 'en': 'Version -110 is ready'})
WORK = item(id='a111-work', kind='work', text={'ru': 'В работе -111', 'en': 'In progress -111'})
IMPORTANT = item(id='old-important', kind='important', **{'for': '<=2.1.0'})  # an invalid range: dropped
GOOD_NEWS = news([READY, WORK, item(), IMPORTANT])
LATEST = json.dumps({'v': 1, 'updated': '2026-11-30T11:30:00Z', 'channels': {
    'stable': {'version': '2.0.0-beta5', 'tag': 'v2.0.0-beta5', 'date': '2026-11-02',
               'link': 'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/tag/v2.0.0-beta5', 'sha256': None, 'sig': None},
    'alpha': {'version': '2.1.0-alpha12-110', 'tag': 'v2.1.0-alpha12-110', 'date': '2026-11-30',
              'link': 'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/tag/v2.1.0-alpha12-110', 'sha256': 'AB' * 32,
              'sig': None}}})
LONG_RU = 'Я' * 240

U = []  # the shared unit steps: (function, args)


def u(f, *a):
    U.append({'f': f, 'n': len(a), 'a': [{'nil': True} if x is None else x for x in a]})
    return len(U) - 1


I_GOOD = u('parse_news', H(GOOD_NEWS))
I_HTML = u('parse_news', H(news([item(text={'ru': '<b>жирный</b>', 'en': 'ok'}), item(id='i2', text={'ru': 'a > b'})])))
I_LONG = u('parse_news', H(news([item(text={'ru': LONG_RU}), item(id='i2', text={'ru': LONG_RU + 'Я'})])))
I_LINKS = u('parse_news', H(news([item(id='l%d' % i, link=x) for i, x in enumerate((
    'https://github.com/HomenSAI', 'https://homensai.github.io/news#a', 'https://github.com/evil', 'https://github.com/HomenSAIevil/x',
    'http://github.com/HomenSAI/x', 'https://github.com/HomenSAI/../evil', 'https://github.com/HomenSAI/%2e%2e/evil',
    'https://homensai.github.io.evil.com/', 'javascript:alert(1)', 'https://github.com/HomenSAI@evil.com/', 'https://github.com/HomenSAI/a b',
    'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/tag/v2.1.0-alpha12-110'))])))
I_MB = u('parse_news', H(news([item(text={'ru': 'x' * 200}) for _ in range(5)]) + ' ' * (1024 * 1024)))
I_BADJSON = u('parse_news', H('{"v":1,"items":[{"id":"x",}'))
I_HTMLDOC = u('parse_news', H('<!DOCTYPE html><html><body>404</body></html>'))
I_ARRAY = u('parse_news', H('[{"v":1}]'))
I_V2 = u('parse_news', H(news([item()], v=2)))
I_VTRUE = u('parse_news', H('{"v":true,"items":[]}'))
I_ITEMSOBJ = u('parse_news', H('{"v":1,"items":{"a":1}}'))
I_ITEMSEMPTY = u('parse_news', H('{"v":1,"items":{}}'))
I_DEEP = u('parse_news', H('{"v":1,"items":[' + '[' * 40 + ']' * 40 + ']}'))
I_UTF8 = u('parse_news', {'hex': (b'{"v":1,"items":[{"id":"x","kind":"info","date":"2026-11-30T11:30:00Z","text":{"ru":"\xff\xfe"}}]}').hex()})
I_SURR = u('parse_news', H('{"v":1,"items":[{"id":"x","kind":"info","date":"2026-11-30T11:30:00Z","text":{"ru":"\\ud800"}}]}'))
I_FFFD = u('parse_news', H(news([item(text={'ru': 'a�b'})])))
I_DATES = u('parse_news', H(news([item(id='d1', date='2026-02-30T10:00:00Z'), item(id='d2', date='2026-13-01T10:00:00Z'),
                                  item(id='d3', date='2026-11-30T25:00:00Z'), item(id='d4', date='2026-11-30'), item(id='d5', until='2026-02-29'),
                                  item(id='d6', until='2028-02-29'), item(id='d7', date='2024-02-29T23:59:59Z'), item(id='d8', until=5)])))
I_RANGES = u('parse_news', H(news([item(id='r%d' % i, **{'for': x}) for i, x in enumerate((
    '<2.1.0-alpha12-110', '>=2.1.0', '2.0.0..2.1.0-alpha12-200', '2.2.0..2.1.0', '<=2.1.0', '<', '>=x', '2.1.0-ALPHA1', '<2.1.0-alpha12-110 ',
    '>2.1.0'))])))
I_MANY = u('parse_news', H(news([item(id='m%02d' % i) for i in range(25)] + [item(id='late')])))
I_DUP = u('parse_news', H(news([item(), item(text={'ru': 'второй'}), item(kind='urgent', id='k'), item(id='', kind='info'), item(id='a/b'),
                                item(id='ch', channel='beta'), item(id='tx', text='plain'), item(id='te', text={'ru': '', 'en': ''}),
                                item(id='ctl', text={'en': 'a\tb'}), item(id='nul', text={'en': 'a\u0000b'}), item(id='sp', text={'en': '   '}),
                                item(id='emoji', text={'en': '\U0001F680 ready'}), item(id='vers', version='2.1'), 'junk', None])))
I_LATEST = u('parse_latest', H(LATEST))
I_LATEST_BAD = u('parse_latest', H(json.dumps({'v': 1, 'channels': {
    'stable': {'version': 'x', 'tag': 't', 'date': '2026-11-02', 'link': 'https://github.com/HomenSAI'},
    'alpha': {'version': '2.1.0', 'tag': 'v2.1.0', 'date': '2026-11-02', 'link': 'https://evil.example/x', 'sha256': None},
    'beta': {'version': '2.1.0', 'tag': 'v', 'date': '2026-11-02', 'link': 'https://github.com/HomenSAI'}}})))
I_LATEST_SHA = u('parse_latest', H(json.dumps({'v': 1, 'channels': {
    'stable': {'version': '2.1.0', 'tag': 'v2.1.0', 'date': '2026-12-01T10:00:00Z', 'link': 'https://github.com/HomenSAI', 'sha256': 'zz',
               'sig': None},
    'alpha': {'version': '2.1.1-rc1', 'tag': 'v2.1.1-rc1', 'date': '2026-12-01', 'link': 'https://github.com/HomenSAI', 'sha256': None,
              'sig': 'bad sig'}}})))
I_LATEST_ARR = u('parse_latest', H('{"v":1,"channels":[]}'))
for v in ('2.1.0-alpha12-110', '2.0.0-beta5', '2.1.0', '2.1.0-7', '2.1.0-rc2-3', '2.1.0-alpha', '2.1.0-alpha12-', '02.1.0', '2.1', '', None, 5,
          '2.1.0-alpha12345', '2.1.0-alpha1-123456', '12345.1.0'):
    u('version_key', v)
I_CMP = len(U)
for a, b in (('2.1.0-alpha12-110', '2.1.0-alpha12-109'), ('2.1.0-alpha10', '2.1.0-alpha12-109'), ('2.0.0-beta5', '2.1.0-alpha12-109'),
             ('2.1.0', '2.1.0-rc9-99'), ('2.1.0-beta1', '2.1.0-alpha99'), ('2.1.0-alpha12-109', '2.1.0-alpha12-109'), ('x', '2.1.0')):
    u('version_cmp', a, b)
I_RANGE = len(U)
for spec, inst in (('', None), ('<2.1.0-alpha12-110', INSTALLED), ('<2.1.0-alpha12-110', '2.1.0-alpha12-110'), ('>=2.1.0-alpha12-109', INSTALLED),
                   ('2.1.0-alpha12-100..2.1.0-alpha12-109', INSTALLED), ('2.1.0-alpha12-100..2.1.0-alpha12-108', INSTALLED),
                   ('<2.1.0', None), ('bogus', INSTALLED)):
    u('in_range', spec, inst)
for s in ('', '<2.1.0', '>=2.1.0', '2.0.0..2.1.0', '2.1.0..2.0.0', '<=2.1.0', 7):
    u('range_parse', s)
I_HTTP = len(U)
u('http_split', H('HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nETag: W/"abc123"\r\n\r\n{"v":1}'))
u('http_split', H('HTTP/1.1 304 Not Modified\r\netag: "3f2a"\r\n\r\n'))
u('http_split', H('HTTP/1.1 200 OK\r\nETag: "bad etag"\r\n\r\nbody'))
u('http_split', H('HTTP/1.1 404 Not Found\r\n\r\n404: Not Found'))
u('http_split', H('garbage without headers'))
u('http_split', H('HTTP/1.1 200 OK\r\nX: ' + 'y' * 20000 + '\r\n\r\nbody'))
for e in ('"abc"', 'W/"abc"', 'abc', '"a\'b"', '"' + 'a' * 129 + '"', None):
    u('etag_ok', e)
I_DOH = len(U)
u('doh_address', H('{"Status":0,"Answer":[{"type":5,"data":"x."},{"type":1,"data":"10.0.0.1"},{"type":1,"data":"185.199.108.133"}]}'))
u('doh_address', H('{"Status":2,"Answer":[{"type":1,"data":"185.199.108.133"}]}'))
u('doh_address', H('not json'))
for ip in ('185.199.108.133', '127.0.0.1', '192.168.8.1', '100.64.0.1', '172.20.0.1', '010.1.1.1', '256.1.1.1', '8.8.8.8', '224.0.0.1', '1.2.3'):
    u('public_ipv4', ip)
I_EGR = len(U)
EGR = {'v': 1, 'up': 1000, 'devs': [{'dev': 'eth0', 'ok': 1000}, {'dev': 'ovo1', 'ok': 900}, {'dev': 'ovw2', 'ok': 999.5}]}
u('egress_pick', EGR, 1000)
u('egress_pick', EGR, 1095)
u('egress_pick', dict(EGR, devs={}), 1000)
u('egress_pick', EGR, 980)
u('gl_dev', '{"up":true,"l3_device":"wgclient1"}')
u('gl_dev', '{"up":false,"l3_device":"wgclient1"}')
u('gl_dev', '{"up":true,"l3_device":"bad dev;rm"}')
u('gl_dev', '{"up":true,"device":"ovpnclient1"}')
I_DUE = len(U)
u('due', {}, 100, 'tick')
u('due', {'u': 100, 'why': ''}, 100 + N.EVERY - 1, 'tick')
u('due', {'u': 100, 'why': ''}, 100 + N.EVERY, 'page')
u('due', {'u': 100, 'why': 'no-vpn'}, 100 + N.RETRY_NOVPN, 'tick')
u('due', {'u': 100, 'run': 150}, 160, 'owner')
u('due', {'own': 150}, 160, 'owner')
u('due', {'own': 150}, 210, 'owner')
u('due', {'u': 5000}, 100, 'tick')
u('today', W0)
u('today', 1000)
u('fetch_argv', 'ovw0', N.NEWS_URL, '185.199.108.133', 'W/"abc"')
u('fetch_argv', 'ovw0', N.NEWS_URL, '185.199.108.133', None)
u('doh_argv', 'wgclient1')
I_SHOW = len(U)
NEWS_DATA = {'items': [N.clean_item(x) for x in (READY, WORK, item(id='exp', until='2026-01-01'), item(id='ready-stable', kind='ready',
                                                                                                          version='2.1.0', channel='stable'),
                                                     item(id='old-ready', kind='ready', version='2.1.0-alpha12-100'))]}
u('show_items', NEWS_DATA, INSTALLED, 0, '2026-11-30')
u('show_items', NEWS_DATA, INSTALLED, 1, '2026-11-30')
u('show_items', NEWS_DATA, None, 1, None)
u('show_items', NEWS_DATA, '2.1.0-alpha12-110', 1, '2026-11-30')
LAT_DATA = N.parse_latest(LATEST)[0]
u('update_for', LAT_DATA, INSTALLED, 0)
u('update_for', LAT_DATA, INSTALLED, 1)
u('update_for', LAT_DATA, '2.1.0-alpha12-110', 1)
u('update_for', LAT_DATA, None, 1)
u('update_for', {'channels': {'stable': dict(LAT_DATA['channels']['alpha'], version='2.1.0'), 'alpha': LAT_DATA['channels']['alpha']}}, INSTALLED, 1)
I_NAME = len(U)  # critic -110 H-1: the DoH question of any plain host name
for nm in ('speed.cloudflare.com', 'a', 'x-1.example', '-bad.example', 'bad-.example', 'a..b', 'a.b.', 'a_b.example', 'a b', 'a' * 64 + '.x',
           'a' * 65 + '.x', '1.1.1.1', ''):
    u('doh_url', nm)
u('doh_argv', 'ovw1', 'speed.cloudflare.com')
u('doh_argv', 'ovw1', "x';reboot;'")


def unit_py(steps):
    out = []
    for s in steps:
        a = []
        for x in s['a']:
            if isinstance(x, dict) and set(x) == {'hex'}:
                x = bytes.fromhex(x['hex']).decode('utf-8', 'replace')  # as ov_exec.Ctx.run hands an answer to the Python twin
            elif isinstance(x, dict) and set(x) == {'nil'}:
                x = None
            a.append(x)
        r = getattr(N, s['f'])(*a)
        out.append(list(r) if isinstance(r, tuple) else r)
    return out


class Unit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = json.loads(json.dumps(unit_py(U)))

    def ids(self, i):
        x = self.r[i][0]
        return [it['id'] for it in x['items']] if x else None

    def test_good_file(self):
        x, why, n = self.r[I_GOOD]
        self.assertIsNone(why)
        self.assertEqual(n, 4)
        self.assertEqual([it['id'] for it in x['items']], ['a110-ready', 'a111-work', 'i1'], 'the invalid range <= is dropped')
        self.assertEqual(x['items'][0], {'id': 'a110-ready', 'kind': 'ready', 'date': '2026-11-30T11:30:00Z', 'version': '2.1.0-alpha12-110',
                                         'for': '<2.1.0-alpha12-110', 'channel': 'alpha', 'until': '2027-12-31',
                                         'text': {'ru': 'Версия -110 готова', 'en': 'Version -110 is ready'},
                                         'link': 'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn'})

    def test_hostile_items_are_dropped(self):
        self.assertEqual(self.ids(I_HTML), [], 'HTML / < > in a text')
        self.assertEqual(self.ids(I_LONG), ['i1'], '240 characters pass, 241 not (characters, not bytes)')
        self.assertEqual(self.ids(I_LINKS), ['l0', 'l1', 'l11'], 'only github.com/HomenSAI and homensai.github.io, no .. / % / @ / space')
        self.assertEqual(self.ids(I_DATES), ['d6', 'd7'], 'real dates only (leap years)')
        self.assertEqual(self.ids(I_RANGES), ['r0', 'r1', 'r2'])
        self.assertEqual(self.ids(I_MANY), ['m%02d' % i for i in range(20)], 'at most 20 entries are read')
        self.assertEqual(self.r[I_MANY][2], 20)
        self.assertEqual(self.ids(I_DUP), ['i1', 'emoji'], 'duplicates, bad kind / id / channel / text, junk entries')

    def test_hostile_files_are_refused_whole(self):
        for i, why in ((I_MB, 'size'), (I_BADJSON, 'format'), (I_HTMLDOC, 'format'), (I_ARRAY, 'format'), (I_V2, 'format'),
                       (I_VTRUE, 'format'), (I_ITEMSOBJ, 'format'), (I_DEEP, 'format'), (I_UTF8, 'format'), (I_SURR, 'format'),
                       (I_LATEST_ARR, None)):
            self.assertEqual(self.r[i][1], why, i)
        self.assertEqual(self.ids(I_ITEMSEMPTY), [])
        self.assertEqual(self.r[I_FFFD][1], 'format', 'a replacement character = a file that was not UTF-8 (the Lua twin sees the bytes)')

    def test_latest(self):
        x, why = self.r[I_LATEST]
        self.assertIsNone(why)
        self.assertEqual(x['channels']['alpha']['sha256'], 'ab' * 32)
        self.assertEqual(x['channels']['stable']['sig'], '')
        self.assertEqual(self.r[I_LATEST_BAD][0]['channels'], {}, 'bad version / foreign link / unknown channel')
        self.assertEqual(self.r[I_LATEST_SHA][0]['channels'], {})

    def test_versions_and_ranges(self):
        keys = self.r[I_LATEST_ARR + 1:I_CMP]
        self.assertEqual(keys[:5], [[2, 1, 0, 0, 12, 110], [2, 0, 0, 1, 5, 0], [2, 1, 0, 3, 0, 0], [2, 1, 0, 3, 0, 7], [2, 1, 0, 2, 2, 3]])
        self.assertEqual(keys[5:], [None, None, [2, 1, 0, 3, 0, 0]] + [None] * 7, 'bad forms (02.1.0 is a version: up to 4 digits)')
        self.assertEqual(self.r[I_CMP:I_CMP + 7], [1, -1, -1, 1, 1, 0, None])
        self.assertEqual(self.r[I_RANGE:I_RANGE + 8], [True, True, False, True, True, False, False, False])

    def test_http_doh_egress_due(self):
        self.assertEqual(self.r[I_HTTP][:2], [200, 'W/"abc123"'])
        self.assertEqual(self.r[I_HTTP][2], '{"v":1}')
        self.assertEqual(self.r[I_HTTP + 1], [304, '"3f2a"', ''])
        self.assertEqual(self.r[I_HTTP + 2][:2], [200, None])
        self.assertEqual(self.r[I_HTTP + 3][0], 404)
        self.assertEqual(self.r[I_HTTP + 4], [None, None, None])
        self.assertEqual(self.r[I_HTTP + 5], [None, None, None], 'headers longer than HDR_MAX')
        self.assertEqual(self.r[I_DOH:I_DOH + 3], ['185.199.108.133', None, None])
        self.assertEqual(self.r[I_EGR:I_EGR + 8], ['ovw2', None, None, None, 'wgclient1', None, None, 'ovpnclient1'])
        self.assertEqual(self.r[I_DUE:I_DUE + 8], [[True, 0], [False, 2], [True, 0], [True, 0], [False, 111], [False, 51], [True, 0],
                                                   [True, 0]])
        argv = self.r[I_DUE + 10]
        self.assertEqual(argv[argv.index('--interface') + 1], 'if!ovw0')  # critic -110 L-1: a vanished device is never a host name
        self.assertIn('-4', argv)
        self.assertEqual(self.r[I_DUE + 12][self.r[I_DUE + 12].index('--interface') + 1], 'if!wgclient1')
        self.assertIn('If-None-Match: W/"abc"', argv)
        self.assertEqual(argv[argv.index('-A') + 1], 'Mozilla/5.0', 'a generic User-Agent')
        self.assertFalse([a for a in argv if 'alpha12' in a or 'homensai-auto' in a.lower()], 'no version / router id in the request')
        self.assertNotIn('-H', self.r[I_DUE + 11])

    def test_doh_of_any_name(self):
        n = self.r[I_NAME:I_NAME + 13]
        self.assertEqual(n[0], 'https://dns.google/resolve?name=speed.cloudflare.com&type=A')
        self.assertEqual([x is not None for x in n[1:]], [True, True, False, False, False, False, False, False, True, False, True, False])
        a = self.r[I_NAME + 13]
        self.assertEqual(a[-1], 'https://dns.google/resolve?name=speed.cloudflare.com&type=A')
        self.assertEqual(a[a.index('--interface') + 1], 'if!ovw1')
        self.assertEqual(a[a.index('--resolve') + 1], 'dns.google:443:8.8.8.8', 'the resolver itself is pinned: no lookup of its name')
        self.assertIsNone(self.r[I_NAME + 14])
        self.assertEqual(N.DOH_URL, N.doh_url(N.HOST))

    def test_show_and_update(self):
        ids = [[x['id'] for x in r] for r in self.r[I_SHOW:I_SHOW + 4]]
        self.assertEqual(ids[0], ['a111-work', 'ready-stable'], 'stable only: the alpha ready item is not offered')
        self.assertEqual(ids[1], ['a110-ready', 'a111-work', 'ready-stable'])
        self.assertEqual(ids[2], ['a111-work', 'exp', 'ready-stable', 'old-ready'], 'unknown version: only items for everyone')
        self.assertEqual(ids[3], ['a111-work', 'ready-stable'], '-110 installed: its own ready item is gone')
        up = self.r[I_SHOW + 4:I_SHOW + 9]
        self.assertIsNone(up[0], 'stable 2.0.0-beta5 is older than the installed alpha')
        self.assertEqual((up[1]['version'], up[1]['channel']), ('2.1.0-alpha12-110', 'alpha'))
        self.assertEqual(up[2:4], [None, None])
        self.assertEqual((up[4]['version'], up[4]['channel']), ('2.1.0', 'stable'), 'the newest allowed version')

    @unittest.skipUnless(LUA, 'no lua5.1')
    def test_lua_twin_alike(self):
        got = lua({'op': 'unit', 'steps': U})['r']
        self.assertEqual(len(got), len(self.r))
        for i, (a, b) in enumerate(zip(got, self.r)):
            self.assertEqual(_norm(a), _norm(b), 'step %d %s' % (i, U[i]['f']))


# ------------------------------------------------------------------ the App ------------------------------------------------------------
DOH = [0, H('{"Status":0,"Answer":[{"type":1,"data":"185.199.108.133"}]}')['hex']]


def http(status, body='', etag=None):
    head = 'HTTP/1.1 %d X\r\n' % status + ('ETag: %s\r\n' % etag if etag else '') + '\r\n'
    return [0, H(head + body)['hex']]


OK = {'doh': DOH, 'news': http(200, GOOD_NEWS, 'W/"n1"'), 'latest': http(200, LATEST, '"l1"')}
UCI_GL = "network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.lan=interface\nnetwork.lan.proto='static'\n"


def dirs(t, mode='on', settings=None, installed=INSTALLED):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root):
        os.makedirs(x)
    if mode:
        Path(conf, 'mode.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')
    if settings:
        Path(conf, 'settings.json').write_text(json.dumps(settings), encoding='utf-8')
    if installed:
        p = Path(root + ov_main.App.OPKG_CONTROL)
        p.parent.mkdir(parents=True)
        p.write_text('Package: homensai-auto-vpn\nVersion: %s\n' % installed, encoding='utf-8')
    return conf, ram, root


def kind(argv):
    if argv[0] == 'curl':
        return {N.DOH_URL: 'doh', N.NEWS_URL: 'news', N.LATEST_URL: 'latest'}.get(argv[-1], 'curl?')
    if argv[0] == 'uci':
        return 'uci'
    if argv[0] == 'ubus':
        return 'ubus:' + argv[2]
    return 'other'


def run_py(conf, ram, root, steps):
    said = []
    clock = {'now': 0, 'wall': W0}
    box = {'resp': {}, 'calls': []}

    def run(argv, stdin=None, timeout=None, max_out=None):
        box['calls'].append(list(argv))
        r = box['resp'].get(kind(argv))
        if r is None:
            return 1, '', ''
        raw = bytes.fromhex(r[1])
        if max_out is not None and len(raw) > max_out + 1:
            raw = raw[:max_out + 1]
        return r[0], raw.decode('utf-8', 'replace'), ''

    def mk():
        a = ov_main.App(conf, ram, out=said.append)
        a.root = root
        a.ctx.clock = lambda: clock['now']
        a.ctx.wall = lambda: clock['wall']
        a.ctx.run = run
        return a
    app = mk()
    res = []
    for st in steps:
        clock.update(now=st['now'], wall=st.get('wall', W0))
        box['resp'] = st.get('resp') or {}
        box['calls'] = []
        if 'egress' in st:
            if st['egress'] is None:
                try:
                    os.remove(os.path.join(ram, 'egress.json'))
                except OSError:
                    pass
            else:
                ov_exec.write_json(os.path.join(ram, 'egress.json'), {'v': 1, 'up': st['egress'], 'devs': [
                    {'dev': 'ovw0', 'tunnel': 't1', 'role': 'pair', 'ok': st['egress']}]}, sync=False)
        if 'proc' in st:
            app._news_proc = bool(st['proc'])  # critic -110 M-6: the fetch process mode (its codes are notes)
        if 'claimdir' in st:
            os.makedirs(os.path.join(ram, 'news-run'), exist_ok=True)
            ov_exec.write_json(os.path.join(ram, 'news-run', 't.json'), {'t': st['claimdir']}, sync=False)
        if 'ring' in st:
            _ring(ram, st['ring'])
        op = st['op']
        if op == 'fetch':
            r = app.cmd_news_fetch(st.get('by'))
        elif op == 'check':
            r = app.news_check(st.get('by'))
        elif op == 'view':
            r = app.news_view()
        elif op == 'brief':
            r = app.news_brief()
        elif op == 'tick':
            r = app.news_tick()
        elif op == 'setting':
            r = app.cmd_setting(st['action'], st['value'])
        elif op == 'reinit':
            app = mk()
            r = True
        elif op == 'rpc':
            r = app.rpc(st['method'], json.dumps(st['req']))
        res.append({'r': json.loads(json.dumps(r)), 'calls': box['calls']})
    return {'res': res, 'said': said}


def _ring(ram, how):
    """the Telegram ring before a step: 'full' = the hourly limit spent (6 told notices this hour), 'broken' = cannot be written, 'ok'"""
    path = os.path.join(ram, 'notices.json')
    if os.path.isdir(path):
        os.rmdir(path)
    elif os.path.exists(path):
        os.remove(path)
    if how == 'full':
        ov_exec.write_json(path, {'v': 1, 'n': 6, 'last': {}, 'items': [], 'ah': [int(time.time())] * 6}, sync=False)
    elif how == 'broken':
        os.makedirs(path)


def codes_said(said):
    return [ln.split(' ')[0] for ln in said]


def files(conf, ram, root):
    rd = ov_exec.read_json
    ring = rd(os.path.join(ram, 'notices.json'))
    return {'ram': rd(os.path.join(ram, 'news.json')), 'flash': rd(os.path.join(conf, 'news.json')),
            'state': rd(os.path.join(ram, 'news-state.json')), 'told': rd(os.path.join(conf, 'news-told.json')),
            'spawned': rd(os.path.join(root, 'news-spawned.json')),
            'notes': sorted(os.listdir(os.path.join(ram, 'news-notes'))) if os.path.isdir(os.path.join(ram, 'news-notes')) else [],
            'claim': os.path.isdir(os.path.join(ram, 'news-run')),
            'notices': [(x['kind'], x.get('reason'), x.get('ver')) for x in (ring or {}).get('items') or []]}


class App(unittest.TestCase):
    def both(self, steps, **kw):
        conf, ram, root = dirs(self, **kw)
        py = run_py(conf, ram, root, steps)
        pf = files(conf, ram, root)
        if LUA:
            conf2, ram2, root2 = dirs(self, **kw)
            lu = lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'root': root2, 'steps': steps})
            self.assertEqual(codes_said(lu['said']), codes_said(py['said']))
            self.assertEqual([ln.split(' ', 1)[1:] for ln in lu['said']], [ln.split(' ', 1)[1:] for ln in py['said']], 'the same fields')
            for i, (a, b) in enumerate(zip(lu['res'], py['res'])):
                self.assertEqual(_norm(a['calls']), _norm(b['calls']), 'step %d calls' % i)
                ra, rb = a['r'], b['r']
                if isinstance(rb, dict) and isinstance(ra, dict):
                    ra, rb = dict(ra), dict(rb)
                    for x in (ra, rb):  # the generic file paths of the two runs differ
                        x.pop('status', None)
                self.assertEqual(_norm(ra), _norm(rb), 'step %d answer' % i)
            lf = files(conf2, ram2, root2)
            for k in ('ram', 'flash', 'state', 'told', 'notices', 'claim'):
                self.assertEqual(_norm(lf[k]), _norm(pf[k]), k)
            self.assertEqual(lf['spawned'] is None, pf['spawned'] is None)
        return py, pf

    def test_no_request_without_our_vpn(self):
        # mode on, the carrier's answer 200 s old / no egress file at all; mode enabling; mode off with GL's client down
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 800, 'resp': OK}, {'op': 'fetch', 'now': 2000, 'egress': None, 'resp': OK, 'by': 'owner'}]
        py, f = self.both(steps)
        self.assertEqual([r['calls'] for r in py['res']], [[], []], 'not one command, not one packet')
        self.assertEqual(codes_said(py['said']), [C('OWN-NEWS-FAILED'), C('OWN-NEWS-FAILED')])
        self.assertIn('why=no-vpn', py['said'][0])
        self.assertIsNone(f['ram'])
        self.assertEqual((f['state']['why'], f['state']['n']), ('no-vpn', 2))
        py, _ = self.both([{'op': 'fetch', 'now': 1000, 'egress': 1000, 'resp': OK}], mode='enabling')
        self.assertEqual(py['res'][0]['calls'], [])
        gl_down = dict(OK, uci=[0, H(UCI_GL)['hex']], **{'ubus:network.interface.wgclient1': [0, H('{"up":false,"l3_device":"wgclient1"}')['hex']]})
        py, _ = self.both([{'op': 'fetch', 'now': 1000, 'resp': gl_down}], mode='off')
        self.assertEqual([c[0] for c in py['res'][0]['calls']], ['uci', 'ubus'], 'only the reads of GL: no curl')
        self.assertIn('why=no-vpn', py['said'][0])

    def test_a_good_fetch_through_our_tunnel_then_etag(self):
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 999, 'resp': OK},
                 {'op': 'fetch', 'now': 1000 + N.EVERY, 'wall': W0 + 600, 'egress': 1000 + N.EVERY,
                  'resp': {'doh': DOH, 'news': http(304), 'latest': http(304)}},
                 {'op': 'view', 'now': 1000 + N.EVERY + 5}]
        py, f = self.both(steps)
        calls = py['res'][0]['calls']
        self.assertEqual([kind(c) for c in calls], ['doh', 'news', 'latest'])
        for c in calls:
            self.assertEqual(c[c.index('--interface') + 1], 'if!ovw0', 'every request bound to our tunnel')
        self.assertEqual(calls[1][calls[1].index('--resolve') + 1], 'raw.githubusercontent.com:443:185.199.108.133', 'the name from the DoH')
        self.assertNotIn('-H', calls[1], 'no ETag before the first copy')
        self.assertIn('If-None-Match: W/"n1"', py['res'][1]['calls'][1])
        self.assertIn('If-None-Match: "l1"', py['res'][1]['calls'][2])
        self.assertEqual(codes_said(py['said'])[:2], [C('OWN-NEWS-FETCHED'), C('OWN-NEWS-FETCHED')])
        self.assertIn('via=own dev=ovw0 news=new latest=new items=3 dropped=1 by=tick', py['said'][0])
        self.assertIn('news=same latest=same', py['said'][2] if codes_said(py['said'])[1] == C('OWN-NEWS-UPDATE') else py['said'][1])
        self.assertEqual([x['id'] for x in f['ram']['items']], ['a110-ready', 'a111-work', 'i1'])
        self.assertEqual(f['ram']['etag'], {'news': 'W/"n1"', 'latest': '"l1"'})
        self.assertEqual((f['ram']['t'], f['ram']['via']), (W0 + 600, 'own'))
        self.assertEqual(f['flash']['w'], W0, 'the flash copy written once (the 304 changed nothing)')
        self.assertEqual(f['flash']['t'], W0)
        v = py['res'][2]['r']
        self.assertEqual([x['id'] for x in v['items']], ['a111-work', 'i1'], 'stable only by default: the alpha ready item is not offered')
        self.assertIsNone(v['update'])
        self.assertEqual((v['t'], v['via'], v['installed'], v['src']), (W0 + 600, 'own', INSTALLED, N.SOURCE))

    def test_an_invalid_file_keeps_the_last_good_copy(self):
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 1000, 'resp': OK},
                 {'op': 'fetch', 'now': 2000, 'egress': 2000, 'by': 'owner',
                  'resp': {'doh': DOH, 'news': http(200, '<html>hacked</html>', 'W/"n2"'), 'latest': http(304)}},
                 {'op': 'fetch', 'now': 3000, 'egress': 3000, 'by': 'owner',
                  'resp': {'doh': DOH, 'news': [63, ''], 'latest': http(200, LATEST, '"l1"')}},
                 {'op': 'fetch', 'now': 4000, 'egress': 4000, 'by': 'owner',
                  'resp': {'doh': DOH, 'news': http(200, GOOD_NEWS + ' ' * 70000), 'latest': http(404, 'nope')}},
                 {'op': 'fetch', 'now': 5000, 'egress': 5000, 'resp': {'doh': DOH, 'news': http(500), 'latest': http(500)}},
                 {'op': 'fetch', 'now': 6000, 'egress': 6000, 'resp': {'doh': DOH, 'news': http(500), 'latest': http(500)}},
                 {'op': 'fetch', 'now': 7000, 'egress': 7000, 'resp': {'news': http(200, GOOD_NEWS)}}]
        py, f = self.both(steps)
        fails = [ln for ln in py['said'] if ln.startswith(C('OWN-NEWS-FAILED'))]
        self.assertIn('why=format where=news', fails[0])
        self.assertIn('why=size where=news', fails[1])
        self.assertIn('why=size where=news', fails[2], 'a body over 32 KB')
        self.assertIn('why=http where=news status=500', fails[3])
        self.assertEqual(len(fails), 5, 'the same reason again (tick) is not said twice')
        self.assertIn('why=net where=dns', fails[4])
        self.assertEqual([x['id'] for x in f['ram']['items']], ['a110-ready', 'a111-work', 'i1'], 'the last good copy')
        self.assertEqual(f['ram']['etag']['news'], 'W/"n1"')
        self.assertEqual(py['res'][6]['calls'][0][-1], N.DOH_URL, 'no DNS answer: no request to GitHub')
        self.assertEqual(len(py['res'][6]['calls']), 1)

    def test_gl_mode_through_gl_tunnel(self):
        gl_up = dict(OK, uci=[0, H(UCI_GL)['hex']], **{'ubus:network.interface.wgclient1': [0, H('{"up":true,"l3_device":"wgclient1"}')['hex']]})
        py, f = self.both([{'op': 'fetch', 'now': 1000, 'resp': gl_up, 'by': 'page'}], mode='off')
        curls = [c for c in py['res'][0]['calls'] if c[0] == 'curl']
        self.assertEqual(len(curls), 3)
        self.assertTrue(all(c[c.index('--interface') + 1] == 'if!wgclient1' for c in curls))
        self.assertIn('via=gl dev=wgclient1', py['said'][0])
        self.assertEqual(f['ram']['via'], 'gl')

    def test_update_once_per_version(self):
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 1000, 'resp': OK},
                 {'op': 'fetch', 'now': 2000, 'egress': 2000, 'by': 'owner', 'resp': OK},
                 {'op': 'view', 'now': 2001}]
        py, f = self.both(steps, settings={'news_channel': 1})
        self.assertEqual(codes_said(py['said']), [C('OWN-NEWS-FETCHED'), C('OWN-NEWS-UPDATE'), C('OWN-NEWS-FETCHED')])
        self.assertIn('version=2.1.0-alpha12-110 channel=alpha installed=2.1.0-alpha12-109', py['said'][1])
        self.assertEqual(f['told'], {'v': 1, 'version': '2.1.0-alpha12-110'})
        self.assertEqual(f['notices'], [('update', 'alpha', '2.1.0-alpha12-110')], 'Telegram: once, code + version + channel')
        v = py['res'][2]['r']
        self.assertEqual(v['update']['version'], '2.1.0-alpha12-110')
        self.assertEqual(v['update']['text'], {'ru': 'Версия -110 готова', 'en': 'Version -110 is ready'})
        self.assertEqual(v['update']['sig'], '')
        self.assertEqual(v['items'][0]['id'], 'a110-ready')
        py, f = self.both(steps)  # the default: stable only
        self.assertNotIn(C('OWN-NEWS-UPDATE'), codes_said(py['said']))
        self.assertIsNone(f['told'])

    def test_the_telegram_text_of_the_update(self):
        sys.path.insert(0, str(PKG.parent / 'homensai-vpn'))
        import errdb
        import telegram_report
        errdb.TABLE = str(HERE.parent.parent / 'files' / 'www' / 'luci-static' / 'resources' / 'homensai-vpn' / 'errdb.txt')  # the generated table
        it = {'kind': 'update', 'key': 'OWN-NEWS-UPDATE', 'reason': 'alpha', 'ver': '2.1.0-alpha12-110'}
        for lang in ('ru', 'en'):
            text = telegram_report.ownvpn_text(it, lang)
            self.assertTrue(text.startswith('VPN-OWN-497 (005-015-497) OWN-NEWS-UPDATE'), text)
            self.assertIn('2.1.0-alpha12-110', text)
            self.assertIn('альфа' if lang == 'ru' else 'alpha, the test versions', text)

    def test_rate_limit_page_and_tick(self):
        steps = [{'op': 'check', 'now': 1000, 'by': 'owner'},
                 {'op': 'check', 'now': 1010, 'by': 'owner'},
                 {'op': 'fetch', 'now': 1020, 'by': 'owner', 'egress': 1020, 'resp': OK},
                 {'op': 'check', 'now': 1030, 'by': 'owner'},
                 {'op': 'check', 'now': 1061, 'by': 'owner'},
                 {'op': 'fetch', 'now': 1065, 'by': 'owner', 'egress': 1065, 'resp': OK},
                 {'op': 'check', 'now': 1070, 'by': 'page'},
                 {'op': 'brief', 'now': 1070},
                 {'op': 'tick', 'now': 1070},
                 {'op': 'tick', 'now': 1065 + N.EVERY},
                 {'op': 'tick', 'now': 1066 + N.EVERY},
                 {'op': 'rpc', 'now': 1067 + N.EVERY, 'method': 'ownvpn_view', 'req': {'action': 'news_get'}},
                 {'op': 'rpc', 'now': 1068 + N.EVERY, 'method': 'ownvpn', 'req': {'action': 'news_check', 'by': 'owner'}}]
        py, f = self.both(steps)
        r = [x['r'] for x in py['res']]
        self.assertEqual((r[0]['done'], r[1]['done'], r[1]['why']), (True, False, 'running'))
        self.assertEqual((r[3]['done'], r[3]['why'], r[3]['wait']), (False, 'rate', 31))
        self.assertTrue(r[4]['done'])
        self.assertEqual((r[6]['done'], r[6]['why']), (False, 'fresh'), 'the page asks only when 6 h passed')
        self.assertEqual(r[7], {'on': True, 'n': 2, 'due': False})
        self.assertEqual(r[8:11], [False, True, False], 'the tick spawns when due, once')
        self.assertTrue(r[11]['done'])
        self.assertEqual([x['id'] for x in r[11]['news']['items']], ['a111-work', 'i1'])
        self.assertEqual((r[12]['done'], r[12]['why']), (False, 'running'), 'the tick\'s fetch runs')
        self.assertTrue(all(x['calls'] == [] for x in py['res'] if x is not py['res'][2] and x is not py['res'][5]),
                        'a check only starts the process: no request inside the RPC')
        self.assertEqual(f['spawned'][-2:], ['news-fetch', 'tick'])

    def test_settings(self):
        steps = [{'op': 'setting', 'now': 10, 'action': 'set:news', 'value': '0'},
                 {'op': 'setting', 'now': 11, 'action': 'set:news_channel', 'value': '2'},
                 {'op': 'setting', 'now': 12, 'action': 'set:news_channel', 'value': '1'},
                 {'op': 'reinit', 'now': 13},
                 {'op': 'view', 'now': 14},
                 {'op': 'check', 'now': 15, 'by': 'owner'},
                 {'op': 'fetch', 'now': 16, 'egress': 16, 'resp': OK},
                 {'op': 'tick', 'now': 17}]
        py, f = self.both(steps, mode='off')
        r = [x['r'] for x in py['res']]
        self.assertEqual(r[:3], [C('OWN-SETTING-SAVED'), C('OWN-SETTING-REFUSED'), C('OWN-SETTING-SAVED')])
        self.assertEqual((r[4]['on'], r[4]['channel'], r[4]['items']), (False, 1, []), 'off: no line')
        self.assertEqual((r[5]['done'], r[5]['why']), (False, 'off'))
        self.assertEqual(py['res'][6]['calls'], [], 'switched off: nothing is fetched')
        self.assertFalse(r[7])
        self.assertIsNone(f['spawned'])
        self.assertEqual((ov_main.SETTINGS['news'], ov_main.SETTINGS['news_channel']), (1, 0), 'on by default, stable only')

    def test_flash_copy_once_a_day(self):
        n2 = news([WORK])
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 1000, 'resp': OK},
                 {'op': 'fetch', 'now': 2000, 'wall': W0 + 3600, 'egress': 2000, 'by': 'owner',
                  'resp': {'doh': DOH, 'news': http(200, n2, 'W/"n2"'), 'latest': http(304)}},
                 {'op': 'fetch', 'now': 3000, 'wall': W0 + 86400, 'egress': 3000, 'by': 'owner',
                  'resp': {'doh': DOH, 'news': http(304), 'latest': http(304)}}]
        py, f = self.both(steps)
        self.assertEqual([x['id'] for x in f['ram']['items']], ['a111-work'])
        self.assertEqual(f['flash']['w'], W0 + 86400, 'the changed content reached the flash a day after the last write')
        self.assertEqual([x['id'] for x in f['flash']['items']], ['a111-work'])

    def test_the_files_are_classified(self):
        self.assertIn('news.json', ov_exec.TWIN_LISTS)
        self.assertIn('news-state.json', ov_exec.TWIN_PLAIN)
        self.assertIn('news-told.json', ov_exec.TWIN_PLAIN)


class Critic110(unittest.TestCase):
    """NW-6: the critic -110 M-5 / M-6 cases (both twins through App.both)."""
    both = App.both

    def test_notes_to_the_daemon(self):
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 1000, 'resp': OK, 'proc': True},
                 {'op': 'tick', 'now': 1001, 'proc': False}]
        conf, ram, root = dirs(self, settings={'news_channel': 1})
        py = run_py(conf, ram, root, steps[:1])
        f = files(conf, ram, root)
        self.assertEqual(codes_said(py['said']), [], 'the fetch process says nothing itself')
        self.assertEqual(len(f['notes']), 2, '495 + 497 wait for the daemon')
        self.assertIsNone(f['notices'] or None, 'the fetch process never writes the Telegram ring')
        self.assertIsNone(f['told'])
        self.assertFalse(f['claim'])
        py, f = self.both(steps, settings={'news_channel': 1})
        self.assertEqual(codes_said(py['said']), [C('OWN-NEWS-FETCHED'), C('OWN-NEWS-UPDATE')], 'the daemon says them')
        self.assertEqual(f['notes'], [])
        self.assertEqual(f['notices'], [('update', 'alpha', '2.1.0-alpha12-110')])
        self.assertEqual(f['told'], {'v': 1, 'version': '2.1.0-alpha12-110'})

    def test_update_never_held_and_told_only_when_queued(self):
        steps = [{'op': 'fetch', 'now': 1000, 'egress': 1000, 'resp': OK, 'ring': 'broken'},
                 {'op': 'fetch', 'now': 2000, 'egress': 2000, 'by': 'owner', 'resp': OK, 'ring': 'full'}]
        conf, ram, root = dirs(self, settings={'news_channel': 1})
        run_py(conf, ram, root, steps[:1])
        self.assertIsNone(files(conf, ram, root)['told'], 'the notice could not be queued: not marked told')
        py, f = self.both(steps, settings={'news_channel': 1})
        self.assertEqual(codes_said(py['said']).count(C('OWN-NEWS-UPDATE')), 2, 'told again: the first one never reached the ring')
        self.assertEqual(f['notices'], [('update', 'alpha', '2.1.0-alpha12-110')], 'the hourly limit is spent: update is never held')
        self.assertEqual(f['told'], {'v': 1, 'version': '2.1.0-alpha12-110'})

    def test_one_claim(self):
        steps = [{'op': 'check', 'now': 1000, 'by': 'owner', 'claimdir': 995},   # the tick holds the claim (its state not written yet)
                 {'op': 'tick', 'now': 1001},
                 {'op': 'check', 'now': 1000 + N.RUN_STALE, 'by': 'owner'},         # a stale claim is taken over
                 {'op': 'fetch', 'now': 1000 + N.RUN_STALE + 5, 'by': 'owner', 'egress': 1000 + N.RUN_STALE + 5, 'resp': OK},
                 {'op': 'check', 'now': 1300, 'by': 'page'}]
        py, f = self.both(steps)
        r = [x['r'] for x in py['res']]
        self.assertEqual((r[0]['done'], r[0]['why']), (False, 'running'), 'one wins, the other answers running')
        self.assertFalse(r[1], 'the tick neither')
        self.assertTrue(r[2]['done'])
        self.assertEqual(f['spawned'][-2:], ['news-fetch', 'owner'])
        self.assertFalse(f['claim'], 'the fetch released the claim after its last write')
        self.assertEqual((r[4]['done'], r[4]['why']), (False, 'fresh'))


class Codes(unittest.TestCase):
    def test_the_codes(self):
        for key, num, cls in (('OWN-NEWS-FETCHED', '495', 'info'), ('OWN-NEWS-FAILED', '496', 'temp'), ('OWN-NEWS-UPDATE', '497', 'info')):
            c = C(key)
            self.assertEqual((c, ov_codes.CODES[c]['number'], ov_codes.CODES[c]['class']), ('VPN-OWN-' + num, '005-015-' + num, cls))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-NEWS-UPDATE'), [['version', '2.1.0'], ['channel', 'stable']]), ('update', 'stable'))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-NEWS-FETCHED'), []), (None, None), 'fetched: journal only')
        self.assertEqual(ov_main.App.notice_kind(C('OWN-NEWS-FAILED'), [['why', 'net']]), (None, None))


if __name__ == '__main__':
    unittest.main()
