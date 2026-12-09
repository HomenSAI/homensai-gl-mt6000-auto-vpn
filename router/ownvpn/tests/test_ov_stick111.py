# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 stick TRUST (owner 29.11 / 30.11; BACKLOG-110 item 3): ov_stick, both twins.
  SK-1  shared unit cases: SHA-256 / HMAC-SHA256 (pure Lua = hashlib), the PIN (format, hash, 5 wrong -> a pause of 15 min, every next
        twice as long up to 6 h, a new boot starts the pause again in full, a right PIN resets), the reset code (alphabet, the typed form,
        5 errors burn it, 15 min, at most 3 an hour / 10 a day), the trust decision (modes A / C, the first stick, the prepared one,
        usb_warn_new 0 only without a PIN), the stick mark (bound to the serial / size / model / UUIDs and the router key), the history (the
        last 4 characters of a serial only, at most 12), the Telegram answers (owner chat only, not older than the question), the page
        view (never a hash, a salt or a code), INDEX.html (the same bytes in both twins, every value escaped, no secret)
  SK-2  the App, both twins: mode A takes a stick with this router's valid mark by itself (VPN-OWN-620), mode C asks; a foreign / damaged
        mark asks
  SK-3  the PIN on the page: accept without a PIN -> 632, a wrong PIN -> 624 (attempts left), the right one -> 414; 5 wrong -> 625 and the
        pause survives a new boot; refuse needs no PIN
  SK-4  Telegram: with a PIN an unknown stick asks (621 tg=1, tg-ask.json, the ring item usb-ask with the stick words); the owner's answers
        from tg-in.json (a wrong PIN -> 624 where=telegram, the right one -> 414 via=telegram, «no» -> refused; foreign messages -> 628; an
        answer older than the question is not used); the stick is taken at the next look
  SK-5  STATEFUL: the stick in use is swapped while the module writes -> VPN-OWN-622 before the next batch, not one more byte to the stick,
        the logs go to the router, the new stick waits as unknown; no network command runs (the LAN is never touched)
  SK-6  the PIN RPC: Telegram needed to set it, change needs the old PIN, the reset code goes ONLY into the Telegram ring item (never a
        journal line), the reset sets the new PIN; the PIN is never in a journal line or a ring item
  SK-7  the writer: STICK-ID.json and INDEX.html on the stick in use (the key stays on the router), «Безопасно извлечь» unmounts (631)
  SK-8  the wiring: the codes 620-632 in both tables, the notice kinds, the Telegram texts of both twins, NOTE_CODES, MIRROR_DENY, the twin
        file registry, the page module, Help
Python is the reference; the Lua twin must answer alike."""
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_ov_usb107 import LUA, W0, C, U, _codes, _norm, _setup, app_py, lua
from test_ov_usb109 import _sysfs

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
VPN = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(VPN))
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_stick as SK  # noqa: E402
import telegram_report as TR  # noqa: E402

SN_A, SN_B = '3E7E8D3E655C5D74', '4C530001091022115372'
LABELS = '/dev/sda1: UUID="1234-ABCD" LABEL="HSLOGS" TYPE="vfat"\n'
PARTS = 'major minor  #blocks  name\n\n  31        0      65536 mtdblock0\n   8        0   15155200 sda\n   8        1   15154176 sda1\n'
SALT = '0123456789abcdef0123456789abcdef'
KEY = 'ab' * 32
BOOT1, BOOT2 = '11111111-2222-3333-4444-555555555555', '66666666-7777-8888-9999-000000000000'


def lua_unit(steps):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_stick111.lua'), str(PKG / 'lua'), str(VPN / 'lua')], input=json.dumps(steps and {'steps': steps}),
                       capture_output=True, text=True, encoding='utf-8', timeout=300)
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        if op == 'sha':
            r = SK.sha256_hex(s['text'])
        elif op == 'hmac':
            r = SK.hmac_hex(s['key'], s['msg'])
        elif op == 'pinok':
            r = SK.pin_ok(s.get('pin'))
        elif op == 'pinhash':
            r = SK.pin_hash(s['salt'], s['pin'])
        elif op == 'pinclean':
            r = SK.pin_clean(s.get('x'))
        elif op == 'pinseq':
            rec, r = SK.pin_clean(s['rec']), []
            for pin, boot, now in s['tries']:
                res, rec, n = SK.pin_try(rec, pin, boot, now)
                r.append([res, n, rec])
        elif op == 'lockfor':
            r = SK.lock_for(s['n'])
        elif op == 'rcode':
            r = SK.reset_code(bytes.fromhex(s['raw']))
        elif op == 'rnorm':
            r = SK.reset_norm(s.get('text'))
        elif op == 'rclean':
            x = SK.reset_clean(s.get('x'))
            r = [x['times'], x['code']]
        elif op == 'rrate':
            r = list(SK.reset_rate(s['times'], s['wall']))
        elif op == 'rtry':
            res, x = SK.reset_try(SK.reset_clean(s['x']), s.get('text'), s['now'])
            r = [res, x['times'], x['code']]
        elif op == 'decide':
            r = SK.decide(s.get('k'), s['i'], s['mode'], s['warn'], s['pin'], s['prep'], s['marked'])
        elif op == 'tmode':
            r = SK.trust_mode(s.get('x'))
        elif op == 'mtext':
            r = SK.mark_text(s['key'], s['idn'], s['mid'])
        elif op == 'mok':
            r = SK.mark_ok(s['key'], s['idn'], s.get('text'))
        elif op == 'hadd':
            r = SK.hist_add(s['items'], s['idn'], s['state'], s['how'], s.get('day'))
        elif op == 'hclean':
            r = SK.hist_clean(s.get('x'))
        elif op == 'inclean':
            r = list(SK.in_clean(s.get('x')))
        elif op == 'askclean':
            r = SK.ask_clean(s.get('x'), s['clock'])
        elif op == 'words':
            r = SK.stick_words(s['idn'])
        elif op == 'view':
            r = SK.view(s['mode'], SK.pin_clean(s['pin']) if s.get('pin') else None, SK.reset_clean(s.get('reset')), s['hist'], s.get('known'),
                        s['boot'], s['now'], s.get('ask'))
        elif op == 'index':
            r = SK.index_html(s['info'])
        elif op == 'intext':
            r = TR.inbox_text(s.get('text'))
        elif op == 'inparse':
            r = list(TR.inbox_parse(json.loads(s['body']), s['chat'], s.get('qmid')))
        out.append(r)
    return out


IDA = U.ident_make(SN_A, 'SanDisk', 'Ultra Fit', 14800, '1234-ABCD', 'HSLOGS', {'1': 'AAAA-1111', '2': '1234-ABCD'})
IDB = U.ident_make(SN_B, 'Kingston', 'DataTraveler', 7400, 'BBBB-0001', 'HSLOGS')
PINREC = SK.pin_make(SALT, '1234', W0)


def _unit_steps():
    s = [{'op': 'sha', 'text': t} for t in ('', 'abc', 'a' * 55, 'a' * 56, 'a' * 64, 'a' * 200, 'флешка «HS»')]  # 0..6
    s += [{'op': 'hmac', 'key': k, 'msg': m} for k, m in (('Jefe', 'what do ya want for nothing?'), (KEY, 'x'), ('k' * 100, 'long key'))]  # 7..9
    s += [{'op': 'pinok', 'pin': p} for p in ('1234', '0000', '123', '12345', '12a4', None, ' 1234')]  # 10..16
    s += [{'op': 'pinhash', 'salt': SALT, 'pin': '1234'}]  # 17
    s += [{'op': 'pinclean', 'x': x} for x in (PINREC, dict(PINREC, salt='xyz'), dict(PINREC, v=2), dict(PINREC, fails=1.5, lock_b='a b'), None)]  # 18..22
    tries = [['0000', BOOT1, 100]] * 4 + [['0000', BOOT1, 101], ['1234', BOOT1, 200], ['1234', BOOT2, 300], ['1234', BOOT2, 300 + 900],
                                         ['9', BOOT2, 1300], ['9', BOOT2, 1301], ['9', BOOT2, 1302], ['9', BOOT2, 1303], ['9', BOOT2, 1304],
                                         ['1234', BOOT2, 1304 + 1800], ['1234', BOOT2, 1304 + 1800], ['5555', BOOT2, 5000]]
    s += [{'op': 'pinseq', 'rec': PINREC, 'tries': tries}]  # 23
    s += [{'op': 'lockfor', 'n': n} for n in (0, 1, 2, 3, 4, 5, 9, -1)]  # 24..31
    s += [{'op': 'rcode', 'raw': h} for h in ('00010203041f20ff', '0001', 'ffffffffffffffffff')]  # 32..34
    s += [{'op': 'rnorm', 'text': x} for x in ('7kq2-m9xd', '7KQ2 M9XD', '7KQ2M9X0', '7KQ2M9X', None, 'O1IL2345')]  # 35..40
    code = {'salt': SALT, 'hash': SK.hmac_hex(SALT, 'reset:7KQ2M9XD'), 'until': 1900, 'tries': 0}
    rx = dict(code, v=1, times=[W0 - 90000, W0 - 100, W0 - 50])
    s += [{'op': 'rclean', 'x': x} for x in (rx, {'v': 1, 'times': ['x', 5, -1]}, None)]  # 41..43
    s += [{'op': 'rrate', 'times': tt, 'wall': W0} for tt in ([W0 - 10, W0 - 20], [W0 - 10, W0 - 20, W0 - 30], [W0 - 4000] * 9 + [W0 - 90000])]  # 44..46
    s += [{'op': 'rtry', 'x': rx, 'text': t, 'now': n} for t, n in (('7kq2-m9xd', 1000), ('AAAAAAAA', 1000), ('xx', 1000), ('7KQ2M9XD', 2000))]  # 47..50
    s += [{'op': 'rtry', 'x': dict(rx, tries=4), 'text': 'AAAAAAAA', 'now': 1000}, {'op': 'rtry', 'x': {'v': 1}, 'text': 'x', 'now': 1}]  # 51, 52
    s += [{'op': 'decide', 'k': k, 'i': i, 'mode': m, 'warn': w, 'pin': p, 'prep': pr, 'marked': mk} for k, i, m, w, p, pr, mk in (
        (None, IDB, 'C', 1, True, False, False), ({'forgot': 1}, IDB, 'C', 1, True, False, False), (IDA, IDA, 'C', 1, True, False, False),
        (IDA, IDB, 'C', 1, True, True, False), (IDA, IDB, 'A', 0, False, False, False), (IDA, IDB, 'A', 0, True, False, False),
        (IDA, IDB, 'A', 1, True, False, True), (IDA, IDB, 'C', 1, True, False, True), (IDA, IDB, 'A', 1, False, False, False))]  # 53..61
    s += [{'op': 'tmode', 'x': x} for x in ({'v': 1, 'mode': 'C'}, {'v': 1, 'mode': 'A'}, {'v': 2, 'mode': 'C'}, None)]  # 62..65
    mt = SK.mark_text(KEY, IDA, '0123456789abcdef')
    s += [{'op': 'mtext', 'key': KEY, 'idn': IDA, 'mid': '0123456789abcdef'}]  # 66
    s += [{'op': 'mok', 'key': k, 'idn': i, 'text': t} for k, i, t in (
        (KEY, IDA, mt), ('cd' * 32, IDA, mt), (KEY, dict(IDA, serial=SN_B), mt), (KEY, dict(IDA, parts={'1': 'AAAA-1111', '2': '9999-0000'}), mt),
        (KEY, IDA, mt.replace('"v":1', '"v":2')), (KEY, IDA, 'x' * 2000), (KEY, IDA, None), ('short', IDA, mt), (KEY, IDA, '{"id":1}'))]  # 67..75
    h1 = SK.hist_add([], IDA, 'trusted', 'first', '2026-11-29')
    s += [{'op': 'hadd', 'items': [], 'idn': IDA, 'state': 'trusted', 'how': 'first', 'day': '2026-11-29'},
          {'op': 'hadd', 'items': h1, 'idn': IDB, 'state': 'unknown', 'how': 'seen', 'day': '2026-11-30'},
          {'op': 'hadd', 'items': h1, 'idn': IDA, 'state': 'forgotten', 'how': 'page', 'day': None},
          {'op': 'hadd', 'items': h1, 'idn': IDA, 'state': 'bad', 'how': 'page', 'day': '2026-11-30'}]  # 76..79
    many = []
    for i in range(14):
        many = SK.hist_add(many, U.ident_make('SN%04d' % i, 'V', 'M', 100 + i, '', ''), 'unknown', 'seen', '2026-11-30')
    s += [{'op': 'hclean', 'x': {'v': 1, 'items': many + [{'state': 'x'}]}}, {'op': 'hclean', 'x': None}]  # 80, 81
    # security review 111 L-1: an answer counts only with k (the question it replied to); unbound = PIN-like messages that replied to nothing
    s += [{'op': 'inclean', 'x': {'v': 1, 'items': [{'u': 1, 't': 90, 'cmd': 'pin', 'pin': '1234', 'k': 'u100'}, {'u': 2, 't': 110, 'cmd': 'pin', 'pin': '12', 'k': 'u100'},
                                                   {'u': 3, 't': 120, 'cmd': 'no', 'k': 'u100'}, {'u': 4, 't': 130, 'cmd': 'rm', 'k': 'u100'},
                                                   {'u': 5, 't': 140, 'cmd': 'pin', 'pin': '4321'}, {'u': 6, 't': 150, 'cmd': 'pin', 'pin': '4321', 'k': 'u;1'}],
                                  'foreign': 3, 'unbound': 2}}, {'op': 'inclean', 'x': {'v': 2}}]  # 82, 83
    # L-1: the window by the monotonic clock (c / e), never the wall clock
    s += [{'op': 'askclean', 'x': x, 'clock': w} for x, w in (({'v': 1, 'token': 'u100', 't': W0, 'c': 10, 'e': 20}, 15), ({'v': 1, 'token': 'u100', 't': W0, 'c': 10, 'e': 20}, 21),
                                                              ({'v': 1, 'token': 'u1;x', 't': W0, 'c': 10, 'e': 20}, 15))]  # 84..86
    s += [{'op': 'words', 'idn': i} for i in (IDA, U.ident_make('', '', '', 0, '', ''), dict(IDB, vendor='<b>'))]  # 87..89
    locked = SK.pin_try(dict(PINREC, fails=4), '0000', BOOT1, 100)[1]
    s += [{'op': 'view', 'mode': 'A', 'pin': PINREC, 'reset': rx, 'hist': h1, 'known': dict(IDA, v=1), 'boot': BOOT1, 'now': 1000, 'ask': True},
          {'op': 'view', 'mode': 'C', 'pin': locked, 'reset': None, 'hist': [], 'known': {'forgot': 1}, 'boot': BOOT2, 'now': 200, 'ask': False},
          {'op': 'view', 'mode': 'A', 'pin': None, 'reset': None, 'hist': [], 'known': None, 'boot': BOOT1, 'now': 1}]  # 90..92
    info = {'host': 'GL-MT3000 <x>', 'version': '2.1.0-alpha12-111', 'hour': '2026-11-30 21:00 UTC', 'stick': U.ident_short(IDA), 'trust': 'trusted', 'mode': 'C'}
    s += [{'op': 'index', 'info': info}, {'op': 'index', 'info': {}}]  # 93, 94
    s += [{'op': 'intext', 'text': t} for t in ('1234', ' /pin 5678 ', 'PIN: 0000', 'Нет', 'НЕТ', 'no', '/stick@HomenBot 4321', 'hello', '12345', None, '/Флешка 1111')]  # 95..105
    me, q = {'id': 4242}, {'message_id': 77}
    body = json.dumps({'ok': True, 'result': [
        {'update_id': 500, 'message': {'message_id': 7, 'date': 1000, 'chat': {'id': 4242}, 'from': me, 'text': '1234', 'reply_to_message': q}},
        {'update_id': 501, 'message': {'message_id': 8, 'date': 1001, 'chat': {'id': 999}, 'from': {'id': 999}, 'text': '1234', 'reply_to_message': q}},
        {'update_id': 502, 'message': {'message_id': 9, 'date': 900, 'chat': {'id': 4242}, 'from': me, 'text': '1111'}},
        {'update_id': 504, 'message': {'message_id': 10, 'date': 1002, 'chat': {'id': 4242}, 'from': me, 'text': 'нет', 'reply_to_message': q}},
        {'update_id': 503, 'edited_message': {'message_id': 11}},
        {'update_id': 505, 'message': {'message_id': 12, 'date': 1003, 'chat': {'id': 4242}, 'from': me, 'text': 'hello', 'reply_to_message': q}},
        {'update_id': 506, 'message': {'message_id': 13, 'date': 1004, 'chat': {'id': 4242}, 'from': {'id': 5555}, 'text': '2222', 'reply_to_message': q}},
        {'update_id': 507, 'message': {'message_id': 14, 'date': 1005, 'chat': {'id': -100}, 'from': me, 'text': '3333', 'reply_to_message': q}},
        {'update_id': 508, 'message': {'message_id': 15, 'date': 1006, 'chat': {'id': 4242}, 'from': me, 'text': '4444', 'reply_to_message': {'message_id': 76}}}]})
    s += [{'op': 'inparse', 'body': body, 'chat': '4242', 'qmid': 77}, {'op': 'inparse', 'body': '{"ok":false}', 'chat': '4242', 'qmid': None}]  # 106, 107
    s += [{'op': 'inparse', 'body': body, 'chat': '4242', 'qmid': None}]  # 108: no question bound: nothing is an answer, the PINs still go
    s += [{'op': 'askclean', 'x': x, 'clock': w} for x, w in (({'v': 1, 'token': 'u100', 't': 10, 'until': 20}, 15),  # 109: the old wall form
                                                              ({'v': 1, 'token': 'u100', 'c': 10, 'e': 20}, 9))]  # 110: before its start
    return s


class Sk1Unit(unittest.TestCase):
    def test_py(self):
        r = unit_py(_unit_steps())
        self.assertEqual(r[0], hashlib.sha256(b'').hexdigest())
        for i, t in enumerate(('abc', 'a' * 55, 'a' * 56, 'a' * 64, 'a' * 200, 'флешка «HS»'), 1):
            self.assertEqual(r[i], hashlib.sha256(t.encode()).hexdigest())
        self.assertEqual(r[7], '5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843')  # RFC 4231 case 2
        self.assertEqual(r[10:17], [True, True, False, False, False, False, False])
        self.assertEqual(r[17], hmac.new(SALT.encode(), b'pin:1234', hashlib.sha256).hexdigest())
        self.assertEqual(r[18], PINREC)
        self.assertEqual(r[19:21], [None, None])
        self.assertEqual((r[21]['fails'], r[21]['lock_b']), (0, ''))
        seq = r[23]
        self.assertEqual([x[0] for x in seq[:5]], ['wrong'] * 4 + ['lock'])
        self.assertEqual([x[1] for x in seq[:5]], [4, 3, 2, 1, 900])
        self.assertEqual(seq[5][:2], ['locked', 801])          # the right PIN during the pause: not counted
        self.assertEqual(seq[6][:2], ['locked', 900])          # a new boot: the pause again in full
        self.assertEqual(seq[6][2]['lock_b'], BOOT2)
        self.assertEqual(seq[7][:2], ['ok', 0])                # after the pause
        self.assertEqual((seq[7][2]['fails'], seq[7][2]['locks'], seq[7][2]['lock_len']), (0, 0, 0))
        self.assertEqual([x[0] for x in seq[8:13]], ['wrong'] * 4 + ['lock'])
        self.assertEqual(seq[12][1], 900)                      # a right PIN reset the series: 15 min again
        self.assertEqual(seq[13][0], 'ok')
        self.assertEqual(seq[15][:2], ['wrong', 4])
        self.assertEqual(r[24:32], [900, 1800, 3600, 7200, 14400, 21600, 21600, 900])
        self.assertEqual(r[32], 'ABCDE9A9')  # 0 1 2 3 4 31 32 255 -> % 32
        self.assertIsNone(r[33])
        self.assertEqual(r[35:41], ['7KQ2M9XD', '7KQ2M9XD', None, None, None, None])
        self.assertEqual(r[41][0], [W0 - 90000, W0 - 100, W0 - 50])
        self.assertEqual(r[42], [[5], None])
        self.assertEqual([x[0] for x in r[44:47]], [True, False, True])
        self.assertEqual([x[0] for x in r[47:53]], ['ok', 'wrong', 'format', 'expired', 'burnt', 'none'])
        self.assertIsNone(r[47][2])
        self.assertEqual(r[48][2]['tries'], 1)
        self.assertEqual(r[53:62], ['adopt', 'adopt-said', 'same', 'adopt', 'adopt', 'unknown', 'trust-a', 'unknown', 'unknown'])
        self.assertEqual(r[62:66], ['C', 'A', 'A', 'A'])
        self.assertEqual(r[67:76], [True] + [False] * 8)
        self.assertEqual(r[76][0]['sn'], '5D74')
        self.assertNotIn(SN_A, json.dumps(r[76:82]))
        self.assertEqual([(e['sn'], e['state']) for e in r[77]], [('5372', 'unknown'), ('5D74', 'trusted')])
        self.assertEqual((r[78][0]['state'], r[78][0]['last'], r[78][0]['first']), ('forgotten', '2026-11-29', '2026-11-29'))
        self.assertEqual(r[79], r[76])
        self.assertEqual(len(r[80]), 12)
        self.assertEqual(r[81], [])
        self.assertEqual(r[82], [[{'u': 1, 't': 90, 'cmd': 'pin', 'pin': '1234', 'k': 'u100'}, {'u': 3, 't': 120, 'cmd': 'no', 'k': 'u100'}], 3, 2])
        self.assertEqual(r[83], [[], 0, 0])
        self.assertEqual(r[84], {'token': 'u100', 'c': 10, 'e': 20})
        self.assertEqual(r[85:87], [None, None])
        self.assertEqual(r[87:90], ['SanDisk Ultra Fit 14800 MB HSLOGS ..5D74', '', 'b DataTraveler 7400 MB HSLOGS ..5372'])  # vendor <b> -> b
        v = r[90]
        self.assertEqual((v['mode'], v['pin'], v['tries'], v['reset'], v['ask'], v['known']['sn']), ('A', 1, 5, 900, 1, '5D74'))
        for k in ('hash', 'salt', 'code', 'serial'):
            self.assertNotIn(k, json.dumps(v))
        self.assertEqual((r[91]['locked'], 'known' in r[91]), (900, False))
        self.assertEqual(r[92], {'mode': 'A', 'pin': 0, 'hist': []})
        html = r[93]
        self.assertIn('GL-MT3000 x', html)  # the host name is plain characters only
        self.assertNotIn('<x>', html)
        self.assertIn('..5D74', html)
        self.assertNotIn(SN_A, html)
        self.assertIn('hs-recover.sh --check', html)
        self.assertIn('Восстановление с помощью нейросети', html)
        self.assertNotIn('<script', html)
        self.assertIn('режим <i>mode</i> C', html)
        self.assertEqual(r[95:106], [['pin', '1234'], ['pin', '5678'], ['pin', '0000'], ['no', None], ['no', None], ['no', None], ['pin', '4321'],
                                     None, None, None, ['pin', '1111']])
        # L-1 only replies to message 77; L-2 another chat, another sender and a group are foreign (3); L-3 every PIN of the owner deleted
        self.assertEqual(r[106], [[{'u': 500, 't': 1000, 'cmd': 'pin', 'pin': '1234'}, {'u': 504, 't': 1002, 'cmd': 'no'}], 509, [7, 9, 15], 3, 2])
        self.assertEqual(r[107], [[], None, [], 0, 0])
        self.assertEqual(r[108], [[], 509, [7, 9, 15], 3, 4])
        self.assertEqual(r[109:111], [None, None])

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        steps = _unit_steps()
        py = unit_py(steps)
        lu = lua_unit(steps)
        self.assertEqual(len(py), len(lu))
        for i, (a, b) in enumerate(zip(py, lu)):
            self.assertEqual(_norm(a), _norm(b), 'step %d %s' % (i, json.dumps(steps[i], ensure_ascii=False)[:200]))


def _disk_size():
    return next(d['size_mb'] for d in U.disks(PARTS) if d['name'] == 'sda')


class AppCases(unittest.TestCase):
    """Both twins on the same steps (the -110 stick harness: the daemon d and the writer w on the same files)."""
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def env(self, tag, known=None, serial=SN_B, pin=None, mode=None, mark=None, tg=True):
        base = os.path.join(self.d, tag)
        e = _setup(base)
        with open(e['parts'], 'w') as f:
            f.write(PARTS)
        sf = _sysfs(base, 'on')
        ser = os.path.join(os.path.dirname(os.path.dirname(sf['control'])), 'serial')
        with open(ser, 'w') as f:
            f.write(serial + '\n')
        if known is not None:
            with open(os.path.join(e['conf'], U.STICK_FILE), 'w') as f:
                json.dump(known, f)
        if pin is not None:
            with open(os.path.join(e['conf'], SK.PIN_FILE), 'w') as f:
                json.dump(SK.pin_make(SALT, pin, W0), f)
        if mode is not None:
            with open(os.path.join(e['conf'], SK.TRUST_FILE), 'w') as f:
                json.dump({'v': 1, 'mode': mode}, f)
        with open(os.path.join(e['conf'], SK.KEY_FILE), 'w') as f:
            json.dump({'v': 1, 'k': KEY}, f)
        if mark is not None:
            os.makedirs(e['base'])
            with open(os.path.join(e['base'], SK.MARK), 'w') as f:
                f.write(mark)
        c = dict(e, sysdir=sf['sysdir'], now=100.0, wall=W0, free=900, labels=LABELS)
        c['steps'] = [{'op': 'tgready', 'v': tg}, {'op': 'boot', 'id': BOOT1}]
        return c, ser

    def run_case(self, tag, build):
        """build(env) -> the case; the start files are built twice (Python and Lua) from the same builder."""
        case = build(tag + '-py')
        if LUA:
            lc = build(tag + '-lua')
            py = app_py(case)
            lu = lua(dict(lc, op='app'))
            self.assertEqual(_codes(py['lines']), _codes(lu['lines']), '%s: codes py %s / lua %s' % (tag, _codes(py['lines']), _codes(lu['lines'])))
            pa = json.loads(json.dumps(py['answers']).replace(tag + '-py', 'X'))
            la = json.loads(json.dumps(lu['answers']).replace(tag + '-lua', 'X'))
            self.assertEqual(_norm(pa), _norm(la), tag)
            return py
        return app_py(case)

    # ---- SK-2 the trust modes
    def test_sk2_mode_a_takes_our_marked_stick(self):
        known_a = dict(U.ident_make(SN_A, '', '', _disk_size(), '1234-ABCD', 'HSLOGS'), v=1)
        idn_b = U.ident_make(SN_B, '', '', _disk_size(), '1234-ABCD', 'HSLOGS', {'1': '1234-ABCD'})

        def build(tag, mode, mark):
            c, _ = self.env(tag, known=known_a, mode=mode, mark=mark)
            c['steps'] += [{'op': 'tick'}, {'op': 'stickfile'}, {'op': 'notices'}]
            return c
        good = SK.mark_text(KEY, idn_b, 'fedcba9876543210')
        py = self.run_case('a-good', lambda t: build(t, 'A', good))
        self.assertIn(C('OWN-USB-TRUST-AUTO'), _codes(py['lines']))
        self.assertEqual(py['answers'][2], 'usb')
        self.assertEqual(py['answers'][3]['serial'], SN_B)
        self.assertIn(['usb-trust-auto', '', None, False], py['answers'][4])
        py = self.run_case('c-good', lambda t: build(t, 'C', good))
        self.assertEqual(_codes(py['lines'])[:1], [C('OWN-USB-UNKNOWN')])
        self.assertNotIn(C('OWN-USB-TRUST-ASK'), _codes(py['lines']))  # no PIN: no Telegram question
        self.assertEqual(py['answers'][2], 'internal')
        py = self.run_case('a-foreign', lambda t: build(t, 'A', SK.mark_text('cd' * 32, idn_b, 'fedcba9876543210')))
        self.assertNotIn(C('OWN-USB-TRUST-AUTO'), _codes(py['lines']))
        self.assertEqual(py['answers'][2], 'internal')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'a-foreign-py', 'tmp', 'mountd', 'disk1_part1', 'HomenSAI', 'GL-MT3000', 'events.log')))

    # ---- SK-3 the PIN on the page
    def test_sk3_pin_on_the_page(self):
        known_a = dict(U.ident_make(SN_A, '', '', _disk_size(), '1234-ABCD', 'HSLOGS'), v=1)

        def build(tag):
            c, _ = self.env(tag, known=known_a, pin='1234', tg=False)
            c['steps'] += [{'op': 'tick'}, {'op': 'stick', 'do': 'accept', 'token': '@'}, {'op': 'stick', 'do': 'accept', 'token': '@', 'pin': '9999'},
                           {'op': 'stick', 'do': 'accept', 'token': '@', 'pin': '1234'}, {'op': 'tick', 'now': 105.0}, {'op': 'stickstatus'}, {'op': 'notices'}]
            return c
        py = self.run_case('pin-page', build)
        a = py['answers']
        self.assertEqual(a[3:6], [C('OWN-USB-PIN-NEEDED'), C('OWN-USB-PIN-WRONG'), C('OWN-USB-STICK-SAVED')])
        self.assertEqual(a[6], 'usb')
        self.assertEqual((a[7]['pin'], a[7]['tries'], a[7]['hist'][0]['state'], a[7]['hist'][0]['how']), (1, 5, 'trusted', 'page'))
        self.assertFalse([x for x in a[8] if x[0] in ('usb-ask', 'usb-answer')], 'no Telegram question / answer without Telegram')
        self.assertTrue(any('left 4' in x or "'left', 4" in x or 'left=4' in x for x in py['lines']), [x for x in py['lines'] if '624' in x])
        for x in py['lines']:
            self.assertNotIn('9999', x)

        def build2(tag):
            c, _ = self.env(tag, known=known_a, pin='1234', tg=False)
            c['steps'] += [{'op': 'tick'}] + [{'op': 'stick', 'do': 'accept', 'token': '@', 'pin': '0000'}] * 5 + [
                {'op': 'stick', 'do': 'accept', 'token': '@', 'pin': '1234'}, {'op': 'boot', 'id': BOOT2}, {'op': 'stickstatus'},
                {'op': 'stick', 'do': 'refuse', 'token': '@'}, {'op': 'notices'}]
            return c
        py = self.run_case('pin-lock', build2)
        a = py['answers']
        self.assertEqual(a[3:9], [C('OWN-USB-PIN-WRONG')] * 4 + [C('OWN-USB-PIN-LOCKED')] * 2)
        self.assertEqual(a[10]['locked'], 900)  # the new boot: the pause again in full
        self.assertEqual(a[11], C('OWN-USB-STICK-SAVED'))  # «do not use» lowers the trust: no PIN
        self.assertEqual([x for x in a[12] if x[0] == 'pin-locked'], [['pin-locked', 'page', None, False]])
        rec = ov_exec.read_json(os.path.join(self.d, 'pin-lock-py', 'conf', SK.PIN_FILE))
        self.assertEqual((rec['lock_len'], rec['locks']), (900, 1))

    # ---- SK-4 Telegram
    def test_sk4_telegram_answers(self):
        known_a = dict(U.ident_make(SN_A, '', '', _disk_size(), '1234-ABCD', 'HSLOGS'), v=1)
        # security review 111 L-1: the first answer replied to an older question (k u5): never used, counted as unbound
        tgin = json.dumps({'v': 1, 'items': [{'u': 1, 't': W0 - 100, 'cmd': 'pin', 'pin': '1234', 'k': 'u5'}, {'u': 2, 't': W0 + 10, 'cmd': 'pin', 'pin': '9999', 'k': 'u100'},
                                             {'u': 3, 't': W0 + 11, 'cmd': 'pin', 'pin': '1234', 'k': 'u100'}], 'foreign': 2})

        def build(tag):
            c, _ = self.env(tag, known=known_a, pin='1234')
            ram = c['ram']
            c['steps'] += [{'op': 'tick'}, {'op': 'readjson', 'path': os.path.join(ram, SK.ASK_FILE)}, {'op': 'notices'},
                           {'op': 'ramw', 'name': SK.IN_FILE, 'text': tgin}, {'op': 'dtick', 'now': 110.0},
                           {'op': 'exists', 'path': os.path.join(ram, SK.IN_FILE)}, {'op': 'exists', 'path': os.path.join(ram, SK.ASK_FILE)},
                           {'op': 'tick', 'now': 111.0}, {'op': 'notices'}, {'op': 'stickfile'}]
            return c
        py = self.run_case('tg', build)
        a = py['answers']
        self.assertEqual((a[3]['token'], a[3]['c'], a[3]['e'] - a[3]['c'], a[3]['t']), ('u100', 100, 3600, W0))  # L-1: the monotonic window
        ask = [x for x in a[4] if x[0] == 'usb-ask']
        self.assertEqual(len(ask), 1)
        self.assertIn('..5372', ask[0][2])
        for tw in ('py', 'lua') if LUA else ('py',):
            ring = ov_exec.read_json(os.path.join(self.d, 'tg-' + tw, 'ram', 'notices.json'))
            self.assertEqual([x.get('q') for x in ring['items'] if x['kind'] == 'usb-ask'], ['u100'], tw)  # L-1: the question token for the binding
        cs = _codes(py['lines'])
        i = cs.index(C('OWN-USB-TG-FOREIGN'))
        self.assertEqual(cs[i:i + 4], [C('OWN-USB-TG-FOREIGN'), C('OWN-USB-TG-UNBOUND'), C('OWN-USB-PIN-WRONG'), C('OWN-USB-STICK-SAVED')])  # the old answer is not used
        self.assertEqual(a[7:9], [False, False])  # tg-in.json read and removed, the question closed
        self.assertEqual(a[9], 'usb')
        kinds = [(x[0], x[1]) for x in a[10]]
        for k in (('usb-answer', 'wrong'), ('usb-answer', 'accept'), ('tg-foreign', ''), ('usb-answer', 'unbound')):
            self.assertIn(k, kinds)
        self.assertEqual(a[11]['serial'], SN_B)
        for x in py['lines']:
            self.assertNotIn('9999', x)

        def build_no(tag):
            c, _ = self.env(tag, known=known_a, pin='1234')
            c['steps'] += [{'op': 'tick'}, {'op': 'ramw', 'name': SK.IN_FILE, 'text': json.dumps({'v': 1, 'items': [{'u': 5, 't': W0 + 5, 'cmd': 'no', 'k': 'u100'}]})},
                           {'op': 'dtick', 'now': 110.0}, {'op': 'tick', 'now': 111.0}, {'op': 'why'},
                           {'op': 'ramw', 'name': SK.IN_FILE, 'text': json.dumps({'v': 1, 'items': [{'u': 6, 't': W0 + 6, 'cmd': 'pin', 'pin': '1234', 'k': 'u100'}]})},
                           {'op': 'dtick', 'now': 112.0}, {'op': 'notices'}]
            return c
        py = self.run_case('tg-no', build_no)
        a = py['answers']
        self.assertEqual(a[6], 'refused')
        self.assertIn(('usb-answer', 'refuse'), [(x[0], x[1]) for x in a[9]])
        self.assertIn(C('OWN-USB-STICK-REFUSED'), _codes(py['lines']))  # the later answer: no question open any more

    # ---- SK-5 STATEFUL: the stick swapped during operation
    def test_sk5_swap_while_writing(self):
        known_a = dict(U.ident_make(SN_A, '', '', _disk_size(), '1234-ABCD', 'HSLOGS'), v=1)

        def build(tag):
            c, ser = self.env(tag, known=known_a, serial=SN_A)
            ev = os.path.join(c['base'], 'events.log')
            c['steps'] += [{'op': 'tick'}, {'op': 'event', 'line': 'before'}, {'op': 'flush', 'force': True, 'now': 140.0}, {'op': 'size', 'path': ev},
                           {'op': 'syswrite', 'path': ser, 'text': SN_B + '\n'},
                           {'op': 'event', 'line': 'after'}, {'op': 'flush', 'force': True, 'now': 141.0}, {'op': 'size', 'path': ev}, {'op': 'why'},
                           {'op': 'tick', 'now': 142.0}, {'op': 'why'}, {'op': 'event', 'line': 'later'}, {'op': 'flush', 'force': True, 'now': 175.0},
                           {'op': 'size', 'path': ev}, {'op': 'runs'}, {'op': 'notices'}]
            return c
        py = self.run_case('swap', build)
        a = py['answers']
        self.assertEqual(a[2], 'usb')
        self.assertGreater(a[5], 0)
        self.assertEqual(a[9], a[5], 'not one byte more after the swap')
        self.assertEqual(a[15], a[5])
        self.assertEqual(a[10], 'swapped')
        self.assertEqual(a[12], 'unknown')  # the new stick waits for the owner
        cs = _codes(py['lines'])
        self.assertIn(C('OWN-USB-SWAPPED'), cs)
        self.assertLess(cs.index(C('OWN-USB-SWAPPED')), cs.index(C('OWN-USB-UNKNOWN')))
        net = [x for x in a[16] if isinstance(x, list) and x and x[0] in ('ip', 'nft', 'wg', 'iptables', 'ifup', 'ifdown', 'uci')]
        self.assertEqual(net, [], 'the LAN is never touched')
        self.assertIn(['usb-swapped', '', None, False], a[17])

    # ---- SK-6 the PIN RPC and the reset through Telegram
    def test_sk6_pin_rpc_and_reset(self):
        def build(tag):
            c, _ = self.env(tag, known=None, serial=SN_A, tg=False)
            c['steps'] += [{'op': 'pinrpc', 'req': {'text': 'set', 'name': '2468'}}, {'op': 'tgready', 'v': True},
                           {'op': 'pinrpc', 'req': {'text': 'set', 'name': '24a8'}}, {'op': 'pinrpc', 'req': {'text': 'set', 'name': '2468'}},
                           {'op': 'pinrpc', 'req': {'text': 'set', 'name': '1357'}}, {'op': 'pinrpc', 'req': {'text': 'set', 'name': '1357', 'token': '0000'}},
                           {'op': 'pinrpc', 'req': {'text': 'set', 'name': '1357', 'token': '2468'}}, {'op': 'pinrpc', 'req': {'text': 'reset-ask'}},
                           {'op': 'notices'}, {'op': 'pinrpc', 'req': {'text': 'reset', 'token': 'AAAA-AAAA', 'name': '8642'}},
                           {'op': 'pinreset', 'new': '8642'}, {'op': 'pinreset', 'new': '8642'},
                           {'op': 'pinrpc', 'req': {'text': 'clear', 'token': '1357'}}, {'op': 'pinrpc', 'req': {'text': 'clear', 'token': '8642'}},
                           {'op': 'stickstatus'}, {'op': 'trustrpc', 'mode': 'C'}, {'op': 'stickstatus'}, {'op': 'pinrpc', 'req': {'text': 'bogus'}}]
            return c
        py = self.run_case('pinrpc', build)
        a = py['answers']
        codes = [x.get('code') if isinstance(x, dict) and 'done' in x else x for x in a]
        self.assertEqual(codes[2], C('OWN-USB-PIN-REFUSED'))  # no Telegram
        self.assertEqual(codes[4:10], [C('OWN-USB-PIN-REFUSED'), C('OWN-USB-PIN-SET'), C('OWN-USB-PIN-NEEDED'), C('OWN-USB-PIN-WRONG'),
                                       C('OWN-USB-PIN-SET'), C('OWN-USB-PIN-RESET-SENT')])
        rs = [x for x in a[10] if x[0] == 'pin-reset']
        self.assertEqual(rs, [['pin-reset', '', None, True]])
        self.assertEqual(codes[11:16], [C('OWN-USB-PIN-REFUSED'), C('OWN-USB-PIN-SET'), C('OWN-USB-PIN-REFUSED'), C('OWN-USB-PIN-WRONG'),
                                        C('OWN-USB-PIN-SET')])
        self.assertEqual(a[16]['pin'], 0)
        self.assertEqual((a[17]['done'], a[18]['mode']), (True, 'C'))
        self.assertEqual(codes[19], C('OWN-USB-PIN-REFUSED'))
        joined = '\n'.join(py['lines'])
        for secret in ('2468', '1357', '8642'):
            self.assertNotIn(secret, joined)
        notes = ov_exec.read_json(os.path.join(self.d, 'pinrpc-py', 'ram', 'notices.json'))
        rc = [x['rc'] for x in notes['items'] if x.get('rc')][0]
        self.assertNotIn(rc, joined)
        self.assertNotIn(rc.replace('-', ''), joined)
        for x in notes['items']:
            for secret in ('2468', '1357', '8642'):
                self.assertNotIn(secret, json.dumps(x))

    # ---- SK-7 the writer: mark, INDEX.html, eject
    def test_sk7_mark_index_eject(self):
        known_a = dict(U.ident_make(SN_A, '', '', _disk_size(), '1234-ABCD', 'HSLOGS'), v=1)

        def build(tag):
            c, _ = self.env(tag, known=known_a, serial=SN_A, pin='1234')
            top = os.path.join(c['stick'], 'HomenSAI')
            c['steps'] += [{'op': 'tick'}, {'op': 'exists', 'path': os.path.join(top, 'INDEX.html')}, {'op': 'exists', 'path': os.path.join(c['base'], SK.MARK)},
                           {'op': 'ejectrpc'}, {'op': 'ejectrpc', 'pin': '1234'}, {'op': 'tick', 'now': 110.0}, {'op': 'why'}, {'op': 'runs'}]
            return c
        py = self.run_case('writer', build)
        a = py['answers']
        self.assertEqual(a[2:5], ['usb', True, True])
        self.assertEqual(a[5]['code'], C('OWN-USB-PIN-NEEDED'))
        self.assertTrue(a[6]['done'])
        self.assertIn(C('OWN-USB-EJECTED'), _codes(py['lines']))
        self.assertIn(a[8], ('ejected', 'none', 'unmounted'))
        self.assertIn(['umount', os.path.join(self.d, 'writer-py', 'tmp', 'mountd', 'disk1_part1')], a[9])
        stick = os.path.join(self.d, 'writer-py', 'tmp', 'mountd', 'disk1_part1')
        html = Path(stick, 'HomenSAI', 'INDEX.html').read_text(encoding='utf-8')
        self.assertIn('GL-MT3000', html)
        self.assertIn('..5D74', html)
        idn = U.ident_make(SN_A, '', '', _disk_size(), '1234-ABCD', 'HSLOGS', {'1': '1234-ABCD'})
        self.assertTrue(SK.mark_ok(KEY, idn, Path(stick, 'HomenSAI', 'GL-MT3000', SK.MARK).read_text()))
        for root, _dirs, names in os.walk(stick):
            for n in names:
                data = Path(root, n).read_bytes()
                self.assertNotIn(KEY.encode(), data, n)  # the router key never on the stick
                self.assertNotIn(SALT.encode(), data, n)  # nor the PIN hash / salt


class Sk8Wiring(unittest.TestCase):
    def test_codes_kinds_texts(self):
        keys = {620: 'OWN-USB-TRUST-AUTO', 621: 'OWN-USB-TRUST-ASK', 622: 'OWN-USB-SWAPPED', 623: 'OWN-USB-PIN-SET', 624: 'OWN-USB-PIN-WRONG',
                625: 'OWN-USB-PIN-LOCKED', 626: 'OWN-USB-PIN-REFUSED', 627: 'OWN-USB-PIN-RESET-SENT', 628: 'OWN-USB-TG-FOREIGN',
                629: 'OWN-USB-TRUST-MODE', 630: 'OWN-USB-INDEX-FAILED', 631: 'OWN-USB-EJECTED', 632: 'OWN-USB-PIN-NEEDED',
                633: 'OWN-USB-PIN-BUSY', 634: 'OWN-USB-TG-UNBOUND', 635: 'OWN-RPC-STALE-REMOVED'}  # security review 111
        lua_codes = (PKG / 'lua' / 'ov_codes.lua').read_text(encoding='utf-8')
        for n, k in keys.items():
            self.assertEqual(C(k), 'VPN-OWN-%03d' % n)
            self.assertIn('{"VPN-OWN-%03d","%s"' % (n, k), lua_codes)
        self.assertTrue(SK.NOTE_CODES <= U.NOTE_CODES)
        for f in (SK.PIN_FILE, SK.KEY_FILE):
            self.assertIn(f, U.MIRROR_DENY)
        nk = ov_main.App.notice_kind
        self.assertEqual(nk(C('OWN-USB-TRUST-ASK'), [['tg', 1]]), ('usb-ask', None))
        self.assertEqual(nk(C('OWN-USB-TRUST-ASK'), [['tg', 0]]), (None, None))
        self.assertEqual(nk(C('OWN-USB-STICK-SAVED'), [['do', 'accept'], ['via', 'telegram']]), ('usb-answer', 'accept'))
        self.assertEqual(nk(C('OWN-USB-STICK-SAVED'), [['do', 'accept'], ['via', 'page']]), (None, None))
        self.assertEqual(nk(C('OWN-USB-PIN-LOCKED'), [['where', 'page'], ['new', 1]]), ('pin-locked', 'page'))
        self.assertEqual(nk(C('OWN-USB-PIN-LOCKED'), [['where', 'page'], ['new', 0]]), (None, None))
        self.assertEqual(nk(C('OWN-USB-TRUST-MODE'), [['mode', 'C']]), ('trust-mode', 'c'))
        self.assertEqual(nk(C('OWN-USB-PIN-BUSY'), [['where', 'telegram']]), ('usb-answer', 'busy'))  # security review 111
        self.assertEqual(nk(C('OWN-USB-PIN-BUSY'), [['where', 'page']]), (None, None))
        self.assertEqual(nk(C('OWN-USB-TG-UNBOUND'), [['n', 1], ['open', 1]]), ('usb-answer', 'unbound'))
        for w in ('usb-answer:busy', 'usb-answer:unbound'):
            self.assertIn(w, TR.OWNVPN_WORDS)
        lt = (VPN / 'lua' / 'telegram.lua').read_text(encoding='utf-8')
        for k in ('usb-ask', 'usb-answer', 'pin-reset', 'pin-set', 'pin-locked', 'usb-swapped', 'trust-mode', 'tg-foreign', 'usb-trust-auto'):
            self.assertIn(k, TR.OWNVPN_TEXT)
            self.assertIn('["%s"]={' % k, lt)
        it = {'kind': 'pin-reset', 'key': 'OWN-USB-PIN-RESET-SENT', 'rc': '7KQ2-M9XD'}
        for lang in ('ru', 'en'):
            self.assertIn('7KQ2-M9XD', TR.ownvpn_text(it, lang))
            self.assertIn('..5D74', TR.ownvpn_text({'kind': 'usb-ask', 'key': 'OWN-USB-TRUST-ASK', 'stick': 'SanDisk ..5D74'}, lang))
        self.assertIn('?', TR.ownvpn_text(dict(it, rc='<b>'), 'en'))
        reg = set(ov_exec.TWIN_LISTS) | set(ov_exec.TWIN_PLAIN)
        for f in (SK.TRUST_FILE, SK.PIN_FILE, SK.RESET_FILE, SK.KEY_FILE, SK.HIST_FILE, SK.ASK_FILE, SK.IN_FILE, SK.EJECT_FILE):
            self.assertIn(f, reg)
        ui = (HERE.parent.parent / 'ui' / 'stick.js').read_text(encoding='utf-8')
        for need in ('usb_pin', 'usb_trust', 'usb_eject', 'reset-ask', 'data-stick-page'):
            self.assertIn(need, ui)
        help_src = (HERE.parent.parent / 'help_panel.inc.js').read_text(encoding='utf-8')
        self.assertIn("id:'own-usb-trust'", help_src)
        for n in range(620, 636):
            self.assertIn('VPN-OWN-%03d' % n, help_src)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_telegram_tables(self):
        drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local o={}; '
               'for _,k in ipairs({%s}) do o[#o+1]=T.OWNVPN_TEXT[k][1]; o[#o+1]=T.OWNVPN_TEXT[k][2] end; '
               'for _,k in ipairs({%s}) do o[#o+1]=T.OWNVPN_WORDS[k][1]; o[#o+1]=T.OWNVPN_WORDS[k][2] end; '
               'io.write(table.concat(o,"\\0"))') % (str(VPN / 'lua') + '/?.lua', ','.join('"%s"' % k for k in sorted(TR.OWNVPN_TEXT)),
                                                     ','.join('"%s"' % k for k in sorted(TR.OWNVPN_WORDS)))
        r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
        py = []
        for k in sorted(TR.OWNVPN_TEXT):
            py += list(TR.OWNVPN_TEXT[k])
        for k in sorted(TR.OWNVPN_WORDS):
            py += list(TR.OWNVPN_WORDS[k])
        self.assertEqual(r.stdout.decode('utf-8').split('\0'), py)


class Sk9Inbox(unittest.TestCase):
    """The Telegram round side: only while asked (or, with a PIN set, to delete), only the owner, only a reply to the question message
    (security review 111 L-1 / L-2 / L-3), the PIN message deleted, the offset kept."""
    def test_inbox_round(self):
        d = tempfile.mkdtemp()
        try:
            ask, inp, st, qf, pin = (os.path.join(d, n) for n in ('ask.json', 'in.json', 'st.json', 'q.json', 'pin.json'))
            calls = []

            def call(cfg, method, payload):
                calls.append([method, payload])
                if method == 'getUpdates':
                    return {'ok': True, 'result': [{'update_id': 10, 'message': {'message_id': 3, 'date': 1000, 'chat': {'id': 77}, 'from': {'id': 77},
                                                                                 'text': '1234', 'reply_to_message': {'message_id': 50}}},
                                                   {'update_id': 11, 'message': {'message_id': 4, 'date': 1001, 'chat': {'id': 78}, 'from': {'id': 78},
                                                                                 'text': '1234'}}]}
                return {'ok': True}
            cfg = {'telegram_chat': '77', 'telegram_token': '1:x'}
            self.assertIsNone(TR.ownvpn_inbox(cfg, 1000, call, ask, inp, st, qf, 100, pin))  # nothing asked, no PIN: no request at all
            with open(ask, 'w') as f:
                json.dump({'v': 1, 'token': 'u1', 't': 990, 'c': 90, 'e': 90 + 3600}, f)
            with open(qf, 'w') as f:
                json.dump({'v': 1, 'k': 'u1', 'mid': 50}, f)
            self.assertIsNone(TR.ownvpn_inbox(dict(cfg, telegram_chat='@chan'), 1000, call, ask, inp, st, qf, 100, pin))  # a channel never answers
            self.assertEqual(calls, [])
            self.assertEqual(TR.ownvpn_inbox(cfg, 1010, call, ask, inp, st, qf, 100, pin), 'read')
            self.assertEqual(calls[0], ['getUpdates', {'offset': 0, 'timeout': 0, 'limit': 10, 'allowed_updates': ['message']}])
            self.assertEqual(calls[1], ['deleteMessage', {'chat_id': '77', 'message_id': 3}])
            got = json.loads(Path(inp).read_text())
            self.assertEqual(got, {'v': 1, 'items': [{'u': 10, 't': 1000, 'cmd': 'pin', 'pin': '1234', 'k': 'u1'}], 'foreign': 1, 'unbound': 0})
            self.assertEqual(oct(os.stat(inp).st_mode & 0o777) if os.name != 'nt' else '0o600', '0o600')
            self.assertIsNone(TR.ownvpn_inbox(cfg, 1015, call, ask, inp, st, qf, 100, pin))  # not due (20 s)
            TR.ownvpn_inbox(cfg, 1040, call, ask, inp, st, qf, 100, pin)
            self.assertEqual(calls[2][1]['offset'], 12)
            self.assertIsNone(TR.ownvpn_inbox(cfg, 990 + 3601, call, ask, inp, st, qf, 90 + 3601, pin))  # the question is closed (uptime), no PIN
        finally:
            shutil.rmtree(d, ignore_errors=True)

if __name__ == '__main__':
    unittest.main()
