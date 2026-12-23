# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-100: the live findings of the stand on -99 (private/ownvpn/ovtest-83/results/accept99-summary.txt). Both twins (Python
reference; the Lua twin through tests/ov_driver_fix100.lua and telegram.lua):
  1  no false VPN-OWN-158 at the end of a return: the kernel items of the check «GL before = after» (fwkernel, iprules, dnsmasq) that GL
     still builds after its start are compared again once GL settled (`gl-settle <id>` in a process of its own, up to 6 x 15 s) - said only
     when the difference stays; the uci / flash / RAM items are said at once as before;
  2  a WireGuard server change of a member that does not carry kicks the new peer's handshake in the background (VPN-OWN-373,
     ov_plan.WG_KICK_SH: keepalive 0 -> k after 6 s, then every 20 s, at most 7 times, only while the peer is there without a handshake);
  3  VPN-OWN-095 / the Telegram «account suspect» text is softened, and every notice told while the stand's marker /tmp/homensai-ov-test
     exists carries test: true -> the Telegram text starts with «[тест]» / «[test]»."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
VPN = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(VPN))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_plan  # noqa: E402
import errdb  # noqa: E402
import telegram_report  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402

ERRDB = str(HERE.parent.parent / 'files' / 'www' / 'luci-static' / 'resources' / 'homensai-vpn' / 'errdb.txt')
errdb.TABLE = ERRDB
C = ov_codes.code
POSIX = os.name == 'posix' and shutil.which('sh') is not None
NET = ("network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient1.ip4table='1001'\n"
       "network.vpn_leak_block=rule\nnetwork.vpn_leak_block.priority='9910'\n")
FULL = 'I 6000: from all fwmark 0x1000/0xf000 lookup 1001\nF lan_drop_leaked_dns\nD dnsmasq.conf.wgclient1\nE\n'
MISSING = 'F lan_drop_leaked_dns\nE\n'  # stand -99: GL's client rule and its dnsmasq are not built yet at the hold end
PUB1 = 'A' * 43 + '='
PUB2 = 'Bb+/' * 10 + 'xyz='
MODEL = {'channels': [{'id': 'pair', 'role': 'pair', 'active': 't1', 'members': ['t1', 't2']}],
         'tunnels': [{'id': 't1', 'dev': 'ovw1'}, {'id': 't2', 'dev': 'ovw2'}, {'id': 't3', 'dev': 'eth0'}],
         'servers': [{'id': 's1', 'pub': PUB1, 'keepalive': 25}, {'id': 's2', 'pub': PUB2, 'keepalive': 0},
                     {'id': 's3', 'pub': 'not-a-key', 'keepalive': 25}]}


def before(netrules=('vpn_leak_block',)):
    return dict(ov_plan.gl_snap_read(FULL, {'wgclient1': '1001'}), netrules=list(netrules), tables={'wgclient1': '1001'})


def lab(d, mode='restoring'):
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root):
        os.makedirs(x)
    for name, data in (('mode.json', {'mode': mode}),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    return {'conf': conf, 'ram': ram, 'root': root}


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as f:
        f.write(text)


def run_py(case):
    out = {'said': [], 'lines': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.root = case['root']
    clk = {'t': 1000.0, 'sleeps': 0}
    app.ctx.clock = lambda: clk['t']
    app.ctx.wall = lambda: 1700000000.0 + clk['t']

    def sleep(s):
        clk['t'] += s
        clk['sleeps'] += 1
        if case.get('flip_after') == clk['sleeps']:
            app.set_mode('on')
    app.ctx.sleep = sleep
    snaps = list(case.get('snaps') or [])
    runs = []

    def run(argv, stdin=None, *a, **k):
        if argv[:2] == ['sh', '-s'] and stdin == ov_plan.GL_SNAP_READ:
            s = snaps.pop(0) if len(snaps) > 1 else snaps[0]
            return 0, s, ''
        if argv == ['uci', '-q', 'show', 'network']:
            return 0, NET, ''
        if argv[:2] == ['ubus', 'call'] and argv[-1] == 'status':
            return 0, '{"up": %s}' % ('true' if argv[2].split('.')[-1] in case.get('up', []) else 'false'), ''
        if argv[:2] == ['sh', '-c']:
            runs.append(argv)
            return 0, '', ''
        return 1, '', ''
    app.ctx.run = run
    op = case['op']
    if op == 'settle':
        out['diff'] = app.gl_check(None, 'owner', 'hold-end', True)
        if case.get('end_mode'):
            app.set_mode(case['end_mode'])
        out['sid'] = app.gl_settle_start()
        out['spawned'] = ov_exec.read_json(os.path.join(case['root'], 'spawned-settle.json'))
        out['rec'] = ov_exec.read_json(os.path.join(case['ram'], 'gl-settle.json'))
        t0 = clk['t']
        out['code'] = app.cmd_gl_settle(case.get('sid', out['sid']))
        out['waited'] = clk['t'] - t0
        out['left'] = os.path.exists(os.path.join(case['ram'], 'gl-settle.json'))
    elif op == 'kick':
        out['argv'] = [app.wg_kick(case['model'], t, s) for t, s in case['calls']]
        out['runs'] = runs
    elif op == 'notice':
        out['kinds'] = [app.notice(c, f) for c, f in case['calls']]
        data = ov_exec.read_json(os.path.join(case['ram'], 'notices.json'))
        out['items'] = data['items'] if isinstance(data, dict) else []
    out['said'] = [x.split()[0] for x in out['lines']]
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix100.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'diff', 'runs', 'items', 'kinds', 'argv'):
        if k in out and out[k] == {}:
            out[k] = []
    for k in ('sid', 'spawned', 'rec'):
        out.setdefault(k, None)
    if isinstance(out.get('rec'), dict) and out['rec'].get('items') == {}:
        out['rec']['items'] = []
    return out


class Mixin:
    drive = None

    def case(self, op, mode='restoring', **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = dict(lab(d, mode), op=op)
        c.update(kw)
        put(os.path.join(c['root'], 'usr/bin/rtp2.sh'), '')
        return c

    def settle_case(self, snaps, netrules=('vpn_leak_block',), **kw):
        c = self.case('settle', snaps=snaps, up=['wgclient1'], end_mode=kw.pop('end_mode', 'off'), **kw)
        put(os.path.join(c['conf'], 'gl-before.json'), json.dumps(before(netrules)))
        return c

    # ------------------------------------------------------------------------------------------------------------------- 1
    def test_1_stand99_a_rule_gl_builds_late_is_no_difference(self):
        r = self.drive(self.settle_case([MISSING, MISSING, FULL]))
        self.assertEqual(r['diff'], ['iprules', 'dnsmasq'])  # seen at once ...
        self.assertNotIn(C('OWN-GL-RESTORE-DIFF'), r['said'])  # ... but never said: GL built them 30 s later
        self.assertEqual(r['code'], C('OWN-PLAN-NOOP'))
        self.assertEqual(r['waited'], 30.0)
        self.assertFalse(r['left'])
        self.assertEqual(r['spawned'][-2:], ['gl-settle', r['sid']])
        self.assertEqual((r['rec']['items'], r['rec']['when'], r['rec']['reason'], r['rec']['deep']), (['iprules', 'dnsmasq'], 'hold-end', 'owner', True))

    def test_1_a_difference_that_stays_is_said_after_the_settle(self):
        r = self.drive(self.settle_case([MISSING]))
        self.assertEqual(r['code'], C('OWN-GL-RESTORE-DIFF'))
        self.assertEqual(r['waited'], 6 * 15.0)
        line = [x for x in r['lines'] if x.startswith(C('OWN-GL-RESTORE-DIFF'))]
        self.assertEqual(len(line), 1)
        self.assertIn('items=iprules,dnsmasq', line[0])
        self.assertIn('when=hold-end', line[0])
        self.assertIn('settled_s=90', line[0])
        self.assertFalse(r['left'])

    def test_1_uci_items_are_said_at_once(self):
        r = self.drive(self.settle_case([MISSING, FULL], netrules=('vpn_leak_block', 'novpn_to_main')))
        line = [x for x in r['lines'] if x.startswith(C('OWN-GL-RESTORE-DIFF'))]
        self.assertEqual(len(line), 1)  # netrules at once; the kernel items settled
        self.assertIn('items=netrules ', line[0] + ' ')
        self.assertEqual(r['diff'], ['netrules', 'iprules', 'dnsmasq'])

    def test_1_no_settle_while_the_return_is_not_complete(self):
        r = self.drive(self.settle_case([MISSING], end_mode=None))  # the mode stays 'restoring' (the hold waits): nothing spawned
        self.assertEqual((r['sid'], r['spawned'], r['rec'], r['code']), (None, None, None, C('OWN-PLAN-NOOP')))
        self.assertEqual(r['said'], [])

    def test_1_a_new_enable_ends_the_settle_silently(self):
        r = self.drive(self.settle_case([MISSING], flip_after=1))
        self.assertEqual((r['code'], r['said'], r['left']), (C('OWN-PLAN-NOOP'), [], False))
        self.assertEqual(r['waited'], 15.0)

    def test_1_another_id_does_nothing(self):
        r = self.drive(self.settle_case([MISSING], sid='1-other'))
        self.assertEqual((r['code'], r['waited'], r['left']), (C('OWN-PLAN-NOOP'), 0, True))
        self.assertNotIn(C('OWN-GL-RESTORE-DIFF'), r['said'])

    # ------------------------------------------------------------------------------------------------------------------- 2
    def test_2_the_member_that_does_not_carry_gets_its_handshake_kicked(self):
        r = self.drive(self.case('kick', model=MODEL, calls=[['t2', 's2'], ['t1', 's1'], ['t2', 's3'], ['t3', 's1'], ['t9', 's1']]))
        want = ['sh', '-c', ov_plan.WG_KICK_SH, 'sh', 'ovw2', PUB2, '25']  # keepalive 0 -> the proof value 25
        self.assertEqual(r['argv'], [want, None, None, None, None])  # the carrier / a bad key / not our device / unknown: nothing
        self.assertEqual(r['runs'], [want])
        self.assertEqual(r['said'], [C('OWN-WG-KICK')])
        self.assertIn('tunnel=t2 server=s2 dev=ovw2 rc=0', r['lines'][0])

    # ------------------------------------------------------------------------------------------------------------------- 3
    def test_3_notices_carry_the_test_mark_only_with_the_marker(self):
        c = self.case('notice', calls=[[C('OWN-ACCOUNT-SUSPECT'), [['tunnel', 't1']]]])
        r = self.drive(c)
        self.assertEqual(r['kinds'], ['account-suspect'])
        self.assertNotIn('test', r['items'][0])
        c = self.case('notice', calls=[[C('OWN-ACCOUNT-SUSPECT'), [['tunnel', 't1']]]])
        put(os.path.join(c['root'], 'tmp/homensai-ov-test'), '')
        r = self.drive(c)
        self.assertIs(r['items'][0].get('test'), True)


class AppPython(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class AppLua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


class Plans(Twin):
    def test_2_kick_argv(self):
        for dev, pub, ka in (('ovw2', PUB2, 0), ('ovw12', PUB1, 30), ('ovw2', PUB2, None), ('wg0', PUB1, 25), ('ovw2', 'short=', 25),
                             ('ovw2', 'A' * 44, 25), ('ovw2; reboot', PUB1, 25), (None, PUB1, 25)):
            self.call('ov_plan.wg_kick_argv', dev, pub, ka)  # Twin compares Python == Lua
        self.assertEqual(ov_plan.wg_kick_argv('ovw12', PUB1, 30)[-3:], ['ovw12', PUB1, '30'])
        self.assertIsNone(ov_plan.wg_kick_argv('wg0', PUB1, 25))
        self.assertTrue(ov_plan.WG_KICK_SH.endswith(' ) </dev/null >/dev/null 2>&1 &'))  # in the background, never holding the tick


@unittest.skipUnless(POSIX, 'needs a POSIX sh')
class KickShell(unittest.TestCase):
    """The loop itself with a stub `wg` / `sleep`: kicks only while the peer is there without a handshake, at most 7 times."""

    def run_loop(self, hs_after=None, peer=True):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        b = os.path.join(d, 'bin')
        os.makedirs(b)
        put(os.path.join(b, 'sleep'), '#!/bin/sh\necho "sleep $1" >>"$LOG"\n')
        put(os.path.join(b, 'wg'), '#!/bin/sh\n'
            'case "$1 $3" in\n'
            '  "show peers") [ -e "$D/peer" ] && echo "$PUB" ;;\n'
            '  "show latest-handshakes") n=$(grep -c "^set .* persistent-keepalive [1-9]" "$LOG"); '
            'if [ -n "$HS" ] && [ "$n" -ge "$HS" ]; then printf "%s\\t1700000000\\n" "$PUB"; else printf "%s\\t0\\n" "$PUB"; fi ;;\n'
            '  *) echo "$*" >>"$LOG" ;;\n'
            'esac\n')
        for x in ('sleep', 'wg'):
            os.chmod(os.path.join(b, x), 0o755)
        if peer:
            put(os.path.join(d, 'peer'), '')
        log = os.path.join(d, 'log')
        put(log, '')
        env = dict(os.environ, PATH=b + ':' + os.environ.get('PATH', ''), LOG=log, D=d, PUB=PUB2, HS=str(hs_after or ''))
        r = subprocess.run(['sh', '-c', ov_plan.WG_KICK_LOOP, 'sh', 'ovw2', PUB2, '25'], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(log) as f:
            return [x for x in f.read().split('\n') if x]

    def test_kicks_until_the_handshake(self):
        lines = self.run_loop(hs_after=2)
        sets = [x for x in lines if x.startswith('set ')]
        self.assertEqual(sets, ['set ovw2 peer %s persistent-keepalive 0' % PUB2, 'set ovw2 peer %s persistent-keepalive 25' % PUB2] * 2)
        self.assertEqual(lines[0], 'sleep 6')

    def test_at_most_seven_kicks(self):
        lines = self.run_loop()
        self.assertEqual(len([x for x in lines if x.endswith('persistent-keepalive 25')]), 7)
        self.assertEqual([x for x in lines if x.startswith('sleep')], ['sleep 6'] + ['sleep 20'] * 6)

    def test_a_peer_that_is_gone_is_never_created_again(self):
        lines = self.run_loop(peer=False)
        self.assertEqual([x for x in lines if x.startswith('set ')], [])


class Texts(unittest.TestCase):
    def test_3_account_suspect_softened(self):
        en, ru = telegram_report.OWNVPN_TEXT['account-suspect']
        self.assertIn('Скорее всего, дело в аккаунте VPN, ключе или интернете роутера, а не в серверах', ru)
        self.assertIn('Most likely the reason is the VPN account, the key or the internet of the router, not the servers', en)
        row = ov_codes.CODES[C('OWN-ACCOUNT-SUSPECT')]
        self.assertIn('Вероятно, дело в ключе, аккаунте или интернете роутера, а не в серверах', row['ru'])  # a13-149 texts: «likely», never a verdict
        self.assertIn('Most likely the key, the account or the router internet is the reason, not the servers', row['en'])

    ITEM = {'n': 1, 't': 1800000000, 'kind': 'account-suspect', 'code': 'VPN-OWN-095', 'key': 'OWN-ACCOUNT-SUSPECT', 'reason': '', 'test': True}

    def texts(self):
        plain = dict(self.ITEM)
        plain.pop('test')
        summ = {'kind': 'summary', 't': 1800000000, 'n': 2, 'key': 'OWN-ACCOUNT-SUSPECT', 'items': [self.ITEM, dict(plain, n=2)]}
        out = []
        for it in (self.ITEM, plain, summ):
            out += [telegram_report.ownvpn_text(it, 'ru'), telegram_report.ownvpn_text(it, 'en')]
        return out

    def test_3_test_mark_in_front(self):
        t = self.texts()
        self.assertTrue(t[0].startswith('[тест] VPN-OWN-095 (005-015-095) OWN-ACCOUNT-SUSPECT — '), t[0])
        self.assertTrue(t[1].startswith('[test] VPN-OWN-095 '), t[1])
        self.assertTrue(t[2].startswith('VPN-OWN-095 ') and t[3].startswith('VPN-OWN-095 '))
        self.assertEqual(t[4].count('[тест] '), 1)  # the summary: only the line of the test notice
        self.assertEqual(t[5].count('[test] '), 1)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_3_lua_twin(self):
        items = json.dumps(self.ITEM)
        drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local errdb=require("errdb"); errdb.TABLE=%r; '
               'local json=require("cjson"); local it=json.decode(%r); local plain=json.decode(%r); plain.test=nil; '
               'local p2=json.decode(%r); p2.test=nil; p2.n=2; '
               'local summ={kind="summary",t=1800000000,n=2,key="OWN-ACCOUNT-SUSPECT",items={it,p2}}; local o={}; '
               'for _,x in ipairs({it,plain,summ}) do o[#o+1]=T.ownvpn_text(x,"ru",errdb.code_line); o[#o+1]=T.ownvpn_text(x,"en",errdb.code_line) end; '
               'io.write(table.concat(o,"\\0"))') % (str(VPN / 'lua') + '/?.lua', ERRDB, items, items, items)
        r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
        self.assertEqual(r.stdout.decode('utf-8').split('\0'), self.texts())


class Sources(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(C('OWN-WG-KICK'), 'VPN-OWN-373')
        self.assertEqual(ov_codes.CODES['VPN-OWN-373']['class'], 'info')
        self.assertIn('not all GL VPN settings are as before', ov_codes.CODES['VPN-OWN-158']['en'])  # a13-149 texts
        self.assertIn('не все настройки VPN в GL как прежде', ov_codes.CODES['VPN-OWN-158']['ru'])

    def test_the_settle_runs_without_the_lock_and_the_kick_follows_a_committed_change(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("if cmd in ('status', 'daemon', 'gl-settle', 'gl-lan-watch', 'usb-writer', 'fwcheck'):", py)  # a12-103: + the watch after the return; a12-107: + the stick writer
        self.assertIn("if cmd=='status' or cmd=='daemon' or cmd=='gl-settle' or cmd=='gl-lan-watch' or cmd=='usb-writer' or cmd=='fwcheck' then", lua)
        self.assertIn("self.save_model(m2)\n            self.wg_kick(m2, tid, act['server'])", py)
        self.assertIn("self:save_model(m2)\n    self:wg_kick(m2,tid,act.server)", lua)


if __name__ == '__main__':
    unittest.main()
