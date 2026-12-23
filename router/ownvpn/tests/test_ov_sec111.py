# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Security review of -111 (01.12.2026, M-1 and L-1 .. L-7): the fixes, both twins where the code has two.
  SEC-1  M-1  30 processes check a wrong stick PIN at the same moment (a file barrier): the checks run one at a time under the PIN lock
              <ram>/usb-pin.lock - exactly 4 answers «wrong», then the pause; the record on flash holds one pause (locks 1, 15 min) and
              the right PIN is refused during it. Before the fix 30 parallel tries counted as one (the review's PoC).
  SEC-2  M-1  the PIN lock: a lock of a dead holder is taken over; a live holder -> VPN-OWN-633 after the wait, the attempt not counted
  SEC-3  L-1 / L-2 / L-3  the Telegram inbox: only a reply to the bound question message (tg-ask-q.json) is an answer (k = the token);
              another sender, another chat or a group are foreign; every PIN-like message of the owner is deleted, also with no question
              open (read every INBOX_IDLE s while a PIN is set); the window by the uptime, never the wall clock; a group chat never reads
  SEC-4  L-1  the sent question is bound to its message id only while that question is open
  SEC-5  L-6  the removal journal: a cut after the model was saved -> the key leaves secrets.prev.json at the next start; a cut before ->
              the torn-copy recovery keeps the whole previous pair and the journal goes; an edit leaves no journal
  SEC-6  L-4  stale rpc-in.* request files (older than 120 s, regular files only, never through a link) are removed; the plugin traps
  SEC-7  L-7  no name of a private design document in the files the package ships (router/files, the shipped stylesheet)
Python is the reference; the Lua twin must answer alike."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
VPN = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(VPN))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_stick as SK  # noqa: E402
import telegram_report as TR  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
W0 = 1800000000
SALT = '0123456789abcdef0123456789abcdef'
N = 30

PY_GATE = r'''
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import ov_main, ov_stick
case = json.loads(sys.stdin.read())
if case.get('wait') is not None:
    ov_stick.PIN_WAIT = case['wait']
app = ov_main.App(case['conf'], case['ram'], out=lambda _l: None)
if case.get('ready'):
    open(case['ready'], 'w').write('1')
while case.get('go') and not os.path.exists(case['go']):
    time.sleep(0.005)
print(json.dumps({'code': ov_stick.pin_gate(app, case['pin'], 'page')}))
'''


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_sec111.lua'), str(PKG / 'lua'), str(VPN / 'lua')], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('lua driver: rc=%d %s %s' % (r.returncode, r.stdout[-1000:], r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def gate_argv(twin):
    if twin == 'py':
        return [sys.executable, '-B', '-c', PY_GATE, str(PKG / 'py')], dict(os.environ)
    return [LUA, str(HERE / 'ov_driver_sec111.lua'), str(PKG / 'lua'), str(VPN / 'lua')], dict(os.environ, OV_MAIN_LIB='1')


TWINS = ['py'] + (['lua'] if LUA else [])


def box(d, tag, rec=None):
    conf, ram = os.path.join(d, tag, 'conf'), os.path.join(d, tag, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    with open(os.path.join(conf, 'trans-log.json'), 'w') as f:
        f.write('{"v":1,"open":{},"done":[]}')
    if rec is not False:
        ov_exec.write_json(os.path.join(conf, SK.PIN_FILE), rec or SK.pin_make(SALT, '1234', W0), sync=False)
    return conf, ram


def one_gate(twin, conf, ram, pin, wait=None):
    argv, env = gate_argv(twin)
    case = {'op': 'gate', 'conf': conf, 'ram': ram, 'pin': pin, 'wait': wait}
    r = subprocess.run(argv, input=json.dumps(case), capture_output=True, text=True, encoding='utf-8', timeout=120, env=env)
    if r.returncode != 0:
        raise AssertionError('%s gate: rc=%d %s' % (twin, r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])['code']


class Sec1PinRace(unittest.TestCase):
    """M-1: the review's PoC (30 processes on a barrier) against both twins."""
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def race(self, twin):
        conf, ram = box(self.d, 'race-' + twin)
        go = os.path.join(self.d, 'go-' + twin)
        argv, env = gate_argv(twin)
        procs, readies = [], []
        for i in range(N):
            ready = os.path.join(self.d, 'ready-%s-%d' % (twin, i))
            readies.append(ready)
            case = {'op': 'gate', 'conf': conf, 'ram': ram, 'pin': '%04d' % (5000 + i), 'ready': ready, 'go': go}
            cf = os.path.join(self.d, 'case-%s-%d.json' % (twin, i))
            with open(cf, 'w') as f:
                json.dump(case, f)
            with open(cf) as fin:
                p = subprocess.Popen(argv, stdin=fin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', env=env)
            procs.append(p)
        t0 = time.time()
        while not all(os.path.exists(x) for x in readies):  # every process is up and waits on the barrier
            self.assertLess(time.time() - t0, 240, 'the processes did not start')
            time.sleep(0.05)
        with open(go, 'w') as f:
            f.write('1')
        codes = []
        for p in procs:
            o, e = p.communicate(timeout=240)
            self.assertEqual(p.returncode, 0, e[-2000:])
            codes.append(json.loads(o.strip().splitlines()[-1])['code'])
        rec = ov_exec.read_json(os.path.join(conf, SK.PIN_FILE))
        wrong, locked, busy = (codes.count(C(k)) for k in ('OWN-USB-PIN-WRONG', 'OWN-USB-PIN-LOCKED', 'OWN-USB-PIN-BUSY'))
        self.assertEqual(wrong + locked + busy, N, (twin, codes))
        self.assertEqual(wrong, 4, (twin, codes))  # serialized: the 5th wrong PIN starts the pause, never more tries
        self.assertGreaterEqual(locked, 1, (twin, codes))
        self.assertEqual((rec['fails'], rec['locks'], rec['lock_len']), (0, 1, SK.LOCK_FIRST), (twin, rec))
        self.assertGreater(rec['lock_until'], 0, twin)
        self.assertFalse(os.path.exists(os.path.join(ram, SK.PIN_LOCK)), (twin, 'the lock is released'))
        # the pause holds: the right PIN is refused now (and not counted)
        self.assertEqual(one_gate(twin, conf, ram, '1234'), C('OWN-USB-PIN-LOCKED'), twin)
        self.assertEqual(ov_exec.read_json(os.path.join(conf, SK.PIN_FILE))['locks'], 1, twin)

    def test_py(self):
        self.race('py')

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua(self):
        self.race('lua')


class Sec2PinLock(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_stale_taken_live_busy(self):
        dead = 4194300  # above every pid_max default: no such process
        while os.path.exists('/proc/%d' % dead):
            dead -= 1
        for twin in TWINS:
            conf, ram = box(self.d, 'lock-' + twin)
            lock = os.path.join(ram, SK.PIN_LOCK)
            os.mkdir(lock)
            with open(os.path.join(lock, 'pid'), 'w') as f:
                f.write(str(dead))
            self.assertEqual(one_gate(twin, conf, ram, '0000'), C('OWN-USB-PIN-WRONG'), twin)  # a dead holder never blocks the PIN
            self.assertFalse(os.path.exists(lock), twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, SK.PIN_FILE))['fails'], 1, twin)
            if not os.path.exists('/proc/%d' % os.getpid()):
                continue  # no /proc (not Linux): a live holder cannot be told from a dead one here
            os.mkdir(lock)
            with open(os.path.join(lock, 'pid'), 'w') as f:
                f.write(str(os.getpid()))  # this test process: alive
            self.assertEqual(one_gate(twin, conf, ram, '0000', wait=1), C('OWN-USB-PIN-BUSY'), twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, SK.PIN_FILE))['fails'], 1, (twin, 'a busy attempt is never counted'))
            self.assertEqual(one_gate(twin, conf, ram, '1234', wait=1), C('OWN-USB-PIN-BUSY'), (twin, 'nor accepted'))
            shutil.rmtree(lock)

    def test_stale_taken_over_at_the_wait_limit(self):
        """142 (CI a13142-ea0991ef py39, twice: VPN-OWN-633 for a stale plain file): the Lua twin checked the wait limit BEFORE it took
        a stale lock over, on os.time (whole seconds) - a slow stat crossing a second boundary refused the right PIN although nobody held
        the lock. py takes a stale lock over at once. wait=0 makes the old order fail every time: a stale lock (a plain file of an hour,
        a directory of a dead pid) is taken over once even at the limit, in both twins."""
        dead = 4194300
        while os.path.exists('/proc/%d' % dead):
            dead -= 1
        for twin in TWINS:
            for kind in ('file', 'dead'):
                conf, ram = box(self.d, 'limit-%s-%s' % (kind, twin))
                lock = os.path.join(ram, SK.PIN_LOCK)
                if kind == 'file':
                    with open(lock, 'w') as f:
                        f.write('x')
                    old = time.time() - 3600
                    os.utime(lock, (old, old))
                else:
                    os.mkdir(lock)
                    with open(os.path.join(lock, 'pid'), 'w') as f:
                        f.write(str(dead))
                self.assertIsNone(one_gate(twin, conf, ram, '1234', wait=0), (twin, kind, 'a stale lock is taken over even at the limit'))
                self.assertFalse(os.path.lexists(lock), (twin, kind, 'the lock is released'))

    def test_mkdir_failing_for_another_reason_is_bounded(self):
        """Nano -111 R4: mkdir of the lock fails NOT because a lock directory stands there. A dangling link = «nothing there» (like a
        full / read-only tmpfs): VPN-OWN-633 within the wait, nothing checked. An OLD plain file at the path = a stale lock: taken over
        (py _age, Lua stat) and the PIN checked. Before the fix the Lua twin spun without a sleep or a limit in both (the subprocess
        timeout of one_gate is the bound)."""
        for twin in TWINS:
            for kind in ('file', 'link'):
                conf, ram = box(self.d, 'odd-%s-%s' % (kind, twin))
                lock = os.path.join(ram, SK.PIN_LOCK)
                if kind == 'file':
                    with open(lock, 'w') as f:
                        f.write('x')
                    old = time.time() - 3600
                    os.utime(lock, (old, old))
                else:
                    try:
                        os.symlink(os.path.join(ram, 'nowhere', 'gone'), lock)
                    except (OSError, AttributeError, NotImplementedError):
                        continue  # no symlinks here (Windows without the right)
                t0 = time.monotonic()
                got = one_gate(twin, conf, ram, '1234', wait=1)
                self.assertLess(time.monotonic() - t0, 100, (twin, kind, 'bounded'))
                if kind == 'file':
                    self.assertIsNone(got, (twin, kind, 'a stale plain file is taken over: the right PIN passes'))
                    self.assertFalse(os.path.lexists(lock), (twin, kind, 'the lock is released'))
                else:
                    self.assertEqual(got, C('OWN-USB-PIN-BUSY'), (twin, kind))
                    self.assertEqual(ov_exec.read_json(os.path.join(conf, SK.PIN_FILE))['fails'], 0, (twin, kind, 'never checked'))


def _inbox_files(d, tag, ask=None, q=None, st=None, pin=True):
    base = os.path.join(d, tag)
    os.makedirs(base)
    paths = {k: os.path.join(base, k + '.json') for k in ('ask', 'inp', 'st', 'q', 'pin')}
    for k, v in (('ask', ask), ('q', q), ('st', st)):
        if v is not None:
            with open(paths[k], 'w') as f:
                json.dump(v, f)
    if pin:
        with open(paths['pin'], 'w') as f:
            f.write('{}')
    return paths


ASK = {'v': 1, 'token': 'u100', 't': W0, 'c': 100, 'e': 3700}
QB = {'v': 1, 'k': 'u100', 'mid': 77}
ME = {'id': 4242}


def _body(*msgs):
    return json.dumps({'ok': True, 'result': [{'update_id': 500 + i, 'message': m} for i, m in enumerate(msgs)]})


def _msg(mid, text, frm=ME, chat=4242, reply=None):
    m = {'message_id': mid, 'date': W0 - 86400, 'chat': {'id': chat}, 'from': frm, 'text': text}  # the date is never used (L-1)
    if reply is not None:
        m['reply_to_message'] = {'message_id': reply}
    return m


class Sec3Inbox(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def run_inbox(self, twin, tag, body, up, chat='4242', now=W0 + 10, **files):
        p = _inbox_files(self.d, '%s-%s' % (tag, twin), **files)
        config = {'telegram_chat': chat, 'telegram_token': '1:x'}
        if twin == 'py':
            calls = []

            def call(_c, m, payload):
                calls.append([m, payload])
                return json.loads(body) if m == 'getUpdates' else {'ok': True}
            r = TR.ownvpn_inbox(config, now, call=call, ask_path=p['ask'], in_path=p['inp'], state_path=p['st'], q_path=p['q'], up=up,
                                pin_path=p['pin'])
        else:
            o = lua({'op': 'inbox', 'config': config, 'now': now, 'ask': p['ask'], 'inp': p['inp'], 'st': p['st'], 'q': p['q'], 'up': up,
                     'pin': p['pin'], 'body': body})
            r, calls = o['r'], o['calls'] or []  # cjson: an empty list comes as {}
        tgin = ov_exec.read_json(p['inp']) if os.path.exists(p['inp']) else None
        st = ov_exec.read_json(p['st']) if os.path.exists(p['st']) else None
        return r, calls, tgin, st

    def test_inbox_twins(self):
        body = _body(_msg(7, '1234', reply=77), _msg(9, '5555'), _msg(13, '1234', frm={'id': 5555}, reply=77), _msg(14, '4321', chat=-100, reply=77),
                     _msg(15, 'нет', reply=76))
        for twin in TWINS:
            # L-1: only the reply to the question message is an answer, bound to its token; L-2: another sender / a group are foreign;
            # L-3: both PIN messages of the owner go
            r, calls, tgin, st = self.run_inbox(twin, 'ask', body, 200, ask=ASK, q=QB)
            self.assertEqual(r, 'read', twin)
            self.assertEqual([c[0] for c in calls], ['getUpdates', 'deleteMessage', 'deleteMessage'], twin)
            self.assertEqual([c[1]['message_id'] for c in calls[1:]], [7, 9], twin)
            self.assertEqual([str(c[1]['chat_id']) for c in calls[1:]], ['4242', '4242'], twin)
            self.assertEqual(tgin['items'], [{'u': 500, 't': W0 - 86400, 'cmd': 'pin', 'pin': '1234', 'k': 'u100'}], twin)
            self.assertEqual((tgin['foreign'], tgin['unbound']), (2, 2), twin)
            self.assertEqual(st['off'], 505, twin)
            # the daemon side takes only the bound answer
            items, foreign, unbound = SK.in_clean(tgin)
            self.assertEqual(([i['k'] for i in items], foreign, unbound), (['u100'], 2, 2), twin)
            # a binding of another question: nothing is an answer
            r, calls, tgin, _st = self.run_inbox(twin, 'otherq', body, 200, ask=ASK, q=dict(QB, k='u5'))
            self.assertEqual((r, tgin['items'], tgin['unbound']), ('read', [], 3), twin)
            # the window by the uptime: past e = no question; with a PIN set the chat is still read (idle) and the PINs deleted (L-3)
            r, calls, tgin, _st = self.run_inbox(twin, 'idle', body, 3701, ask=ASK, q=QB, st={'v': 1, 'off': 0, 't': W0 + 10 - 400})
            self.assertEqual(r, 'read', twin)
            self.assertEqual([c[1]['message_id'] for c in calls[1:]], [7, 9], twin)
            self.assertEqual((tgin['items'], tgin['unbound']), ([], 3), twin)
            # idle: not again within INBOX_IDLE
            r, calls, _tgin, _st = self.run_inbox(twin, 'idle-soon', body, 3701, ask=ASK, st={'v': 1, 'off': 0, 't': W0 + 10 - 100})
            self.assertEqual((r, calls), (None, []), twin)
            # no question and no PIN: never read
            r, calls, _tgin, _st = self.run_inbox(twin, 'nopin', body, 3701, ask=ASK, pin=False)
            self.assertEqual((r, calls), (None, []), twin)
            # an old ask file without the monotonic window (the wall form) is no question
            r, calls, _tgin, _st = self.run_inbox(twin, 'wallask', body, 200, ask={'v': 1, 'token': 'u100', 't': W0, 'until': W0 + 3600}, q=QB, pin=False)
            self.assertEqual((r, calls), (None, []), twin)
            # L-2: a group chat never reads
            r, calls, _tgin, _st = self.run_inbox(twin, 'group', body, 200, chat='-100', ask=ASK, q=QB)
            self.assertEqual((r, calls), (None, []), twin)

    def test_tg_ready_private_chat_only(self):
        class Ctx:
            def __init__(self, chat):
                self.chat = chat

            def run(self, argv):
                return (0, '1\n', '') if argv[-1].endswith('telegram_enabled') else (0, self.chat + '\n', '')

        class App:
            STICK_TG = None

            def __init__(self, chat):
                self.ctx = Ctx(chat)
        self.assertTrue(SK.tg_ready(App('4242')))
        for chat in ('-1001234', '0', '@chan', ''):
            self.assertFalse(SK.tg_ready(App(chat)), chat)


class Sec4Bind(unittest.TestCase):
    def test_bind_only_the_open_question(self):
        d = tempfile.mkdtemp()
        try:
            ask = os.path.join(d, 'ask.json')
            with open(ask, 'w') as f:
                json.dump(ASK, f)
            for twin in TWINS:
                for n, (item, mid, want) in enumerate(((({'q': 'u100'}), 77, True), ({'q': 'u5'}, 77, False), ({'q': 'u100'}, None, False),
                                                      ({'q': 'u1;0'}, 77, False), ({}, 77, False))):
                    path = os.path.join(d, 'q-%s-%d.json' % (twin, n))
                    if twin == 'py':
                        r = TR.ownvpn_ask_bind(item, mid, path=path, ask_path=ask)
                    else:
                        r = lua({'op': 'bind', 'item': item, 'mid': mid, 'path': path, 'ask': ask})['r']
                    self.assertEqual(r, want, (twin, item, mid))
                    self.assertEqual(os.path.exists(path), want, (twin, item))
                    if want:
                        self.assertEqual(ov_exec.read_json(path), QB, twin)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_send_message_gives_the_message_id(self):
        saved = (TR.carrier, TR.resolve_through, TR.exchange, TR.mode_framed)
        try:
            TR.carrier = lambda: {'device': 'wg0'}
            TR.resolve_through = lambda b: '149.154.167.220'
            TR.mode_framed = lambda t: t
            TR.exchange = lambda b, a, path, payload: (200, b'{"ok":true,"result":{"message_id":77,"chat":{"id":4242}}}')
            self.assertEqual(TR.send_message({'telegram_token': '1:x', 'telegram_chat': '4242'}, 'q'), 77)
            TR.exchange = lambda b, a, path, payload: (200, b'{"ok":true,"result":true}')
            self.assertIsNone(TR.send_message({'telegram_token': '1:x', 'telegram_chat': '4242'}, 'q'))
        finally:
            TR.carrier, TR.resolve_through, TR.exchange, TR.mode_framed = saved

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_classify_gives_the_message_id(self):
        drv = ('package.path=%r..";"..package.path; local T=require("telegram"); '
               'local a,b=T.classify(0,200,\'{"ok":true,"result":{"message_id":77}}\'); local c,e=T.classify(0,200,\'{"ok":true,"result":true}\'); '
               'io.write(tostring(a)," ",tostring(b)," ",tostring(c)," ",tostring(e))') % (str(VPN / 'lua') + '/?.lua')
        r = subprocess.run([LUA, '-e', drv], capture_output=True, text=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(r.stdout, 'true 77 true nil')


class Sec5Forget(unittest.TestCase):
    """L-6: the key of a removed account never stays in secrets.prev.json, whatever moment a cut comes."""
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def world(self, tag, model, model_prev, sec, sec_prev, journal=('key:i2',)):
        conf = os.path.join(self.d, tag)
        os.makedirs(conf)
        for name, obj in (('model.json', model), ('model.prev.json', model_prev), ('secrets.json', sec), ('secrets.prev.json', sec_prev)):
            with open(os.path.join(conf, name), 'w') as f:
                json.dump(obj, f, sort_keys=True)
        if journal is not None:
            with open(os.path.join(conf, ov_main.FORGET_FILE), 'w') as f:
                json.dump({'v': 1, 'keys': list(journal)}, f)
        return conf

    def recover(self, twin, conf):
        return ov_main.store_recover(conf) if twin == 'py' else lua({'op': 'recover', 'conf': conf})['r']

    def test_cut_points(self):
        old_sec = {'key:i1': 'PRIV-1', 'key:i2': 'PRIV-2'}
        new_sec = {'key:i1': 'PRIV-1'}
        for twin in TWINS:
            # cut after the model was saved, before the key left the previous copy: finished at the next start
            conf = self.world('after-' + twin, {'rev': 2}, {'rev': 1}, new_sec, old_sec)
            self.assertFalse(self.recover(twin, conf), twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'secrets.prev.json')), new_sec, twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'secrets.json')), new_sec, twin)
            self.assertFalse(os.path.exists(os.path.join(conf, ov_main.FORGET_FILE)), twin)
            if os.name == 'posix':
                self.assertEqual(os.stat(os.path.join(conf, 'secrets.prev.json')).st_mode & 0o077, 0, twin)
            # cut before the model was saved (the new secrets written): the torn copy goes back whole, the removal never happened
            conf = self.world('before-' + twin, {'rev': 1}, {'rev': 1}, new_sec, old_sec)
            with open(os.path.join(conf, 'store.writing'), 'w') as f:
                f.write('999999 other-boot')  # a13-149: the mark of the cut store_write
            self.assertTrue(self.recover(twin, conf), twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'secrets.json')), old_sec, twin)  # the old model keeps its key
            self.assertFalse(os.path.exists(os.path.join(conf, ov_main.FORGET_FILE)), twin)
            # no journal: nothing changes (the previous behaviour)
            conf = self.world('none-' + twin, {'rev': 2}, {'rev': 1}, new_sec, old_sec, journal=None)
            self.assertFalse(self.recover(twin, conf), twin)
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'secrets.prev.json')), old_sec, twin)

    def test_edit_leaves_no_journal(self):
        import test_ov_acct111 as A
        m, sec = A.proton()
        m['own']['rev'] = 5
        for twin in A.TWINS:
            b = A.Box(self, m, sec)
            ov_exec.write_json(os.path.join(b.conf, 'secrets.prev.json'), sec)
            _said, ans = b.run(twin, 'rpc', method='ownvpn', text=json.dumps({'action': 'edit', 'base': 5, 'rid': 'sec111-%s' % twin,
                                                                               'ops': [{'op': 'remove', 'server': 's40'},
                                                                                       {'op': 'account_remove', 'account': 'i2'}]}))
            self.assertTrue(ans['done'], (twin, ans))
            self.assertNotIn('key:i2', ov_exec.read_json(os.path.join(b.conf, 'secrets.prev.json')), twin)
            self.assertFalse(os.path.exists(os.path.join(b.conf, ov_main.FORGET_FILE)), twin)
            self.assertFalse(os.path.exists(os.path.join(b.conf, 'store.writing')), twin)


class Sec6Sweep(unittest.TestCase):
    def test_stale_request_files(self):
        for twin in TWINS:
            d = tempfile.mkdtemp()
            try:
                old = time.time() - 3600
                for name, age in (('rpc-in.AAAAAA', old), ('rpc-in.BBBBBB', None), ('rpc-out.CCCCCC', old), ('other', old)):
                    p = os.path.join(d, name)
                    with open(p, 'w') as f:
                        f.write('{"token":"1234"}')
                    if age:
                        os.utime(p, (age, age))
                os.mkdir(os.path.join(d, 'rpc-in.DIR'))
                os.utime(os.path.join(d, 'rpc-in.DIR'), (old, old))
                target = os.path.join(d, 'other')
                if hasattr(os, 'symlink'):
                    try:
                        os.symlink(target, os.path.join(d, 'rpc-in.LINK'))
                        os.utime(os.path.join(d, 'rpc-in.LINK'), (old, old), follow_symlinks=False)
                    except (OSError, NotImplementedError):
                        pass
                n = ov_exec.rpc_in_sweep(d) if twin == 'py' else lua({'op': 'sweep', 'dir': d})['n']
                self.assertEqual(n, 1, twin)
                left = sorted(os.listdir(d))
                self.assertNotIn('rpc-in.AAAAAA', left, twin)
                for keep in ('rpc-in.BBBBBB', 'rpc-out.CCCCCC', 'other', 'rpc-in.DIR'):
                    self.assertIn(keep, left, twin)
                self.assertTrue(os.path.exists(target), twin)
            finally:
                shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(ov_exec.rpc_in_sweep(os.path.join(tempfile.gettempdir(), 'no-such-dir-sec111')), 0)

    def test_rpc_call_sweeps_and_answers_one_line(self):
        for twin in TWINS:
            d = tempfile.mkdtemp()
            try:
                conf, ram = box(d, 'b', rec=False)
                rd = os.path.join(d, 'rpcdir')
                os.makedirs(rd)
                stale = os.path.join(rd, 'rpc-in.OLD123')
                with open(stale, 'w') as f:
                    f.write('{"action":"usb_pin","token":"1234"}')
                os.utime(stale, (time.time() - 3600, time.time() - 3600))
                if twin == 'py':
                    code = ('import sys, json; sys.path.insert(0, sys.argv[1]); import ov_main; ov_main.App.RPC_DIR = sys.argv[2]; '
                            'app = ov_main.App(sys.argv[3], sys.argv[4]); r = app.rpc("ownvpn", "{}"); print("ANSWER " + json.dumps(r))')
                    r = subprocess.run([sys.executable, '-B', '-c', code, str(PKG / 'py'), rd, conf, ram], capture_output=True, text=True,
                                       encoding='utf-8', timeout=120)
                else:
                    r = subprocess.run([LUA, str(HERE / 'ov_driver_sec111.lua'), str(PKG / 'lua'), str(VPN / 'lua')],
                                       input=json.dumps({'op': 'rpcsweep', 'dir': rd, 'conf': conf, 'ram': ram, 'text': '{}'}), capture_output=True,
                                       text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
                self.assertEqual(r.returncode, 0, (twin, r.stderr[-1500:]))
                out = r.stdout.strip().splitlines()
                self.assertEqual(len(out), 1, (twin, out))  # the sweep's line never reaches stdout (the rpcd answer)
                self.assertTrue(out[0].startswith('ANSWER {'), (twin, out))
                self.assertFalse(os.path.exists(stale), twin)
                log = ''
                for root, _dirs, names in os.walk(d):
                    for n in names:
                        if n.startswith('events.log'):
                            log += Path(root, n).read_text(encoding='utf-8', errors='replace')
                self.assertIn(C('OWN-RPC-STALE-REMOVED'), log, twin)
                self.assertNotIn('1234', log, twin)
            finally:
                shutil.rmtree(d, ignore_errors=True)

    def test_plugin_traps_and_daemon_wiring(self):
        text = (HERE.parent.parent / 'files' / 'usr' / 'libexec' / 'rpcd' / 'homensai-vpn').read_text(encoding='utf-8')
        own = text[text.index('call:ownvpn:2|'):text.index('call:channel_import:2)')]
        imp = text[text.index('call:channel_import:2)'):]
        imp = imp[:imp.index(';;')]
        for part in (own, imp):
            self.assertIn('''trap 'rm -f "$req"' EXIT''', part)
            self.assertIn('''trap 'rm -f "$req"; exit 143' INT TERM HUP''', part)
            self.assertLess(part.index('trap '), part.index('head -c'))
        for src in ((PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8'), (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')):
            self.assertEqual(len(re.findall(r"rpc_sweep\('(?:start|rpc|tick)'\)", src)), 3)


class Sec7NoPrivateNames(unittest.TestCase):
    def test_shipped_files(self):
        root = HERE.parent.parent / 'files'
        css = re.search(r"^STYLESHEET='(ui[0-9]+\.css)'", (HERE.parent.parent / 'build_sidebar_ui.py').read_text(encoding='utf-8'), re.M).group(1)
        bad = []
        for p in root.rglob('*'):
            if not p.is_file() or p.is_symlink() or '__pycache__' in p.parts:
                continue
            if re.fullmatch(r'ui[0-9]+\.css', p.name) and p.name != css:
                continue  # an older stylesheet is never packed (build_ipk)
            try:
                text = p.read_text(encoding='utf-8')
            except (UnicodeDecodeError, OSError):
                continue
            if 'fix-a1270' in text:
                bad.append(str(p.relative_to(root)))
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
