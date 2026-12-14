# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 nanohigh: the HIGH findings of the Nano overnight hunt (private/fix-a1270/nano-max A-hunt / B-twin / F-branches)
that held against integ/a12-111 77b58b3bf (the verdicts: private/fix-a1270/nano-max/HIGH-VERIFIED.ru.md). Every fix in both twins; each
test is the reproducer (it failed before the fix). Python is the reference; the Lua twin through ov_driver_srv.lua (pure calls, the
Twin harness of test_ov_srv) and ov_driver_nanohigh111.lua (App steps).
  H04  ov_glog: a snapshot longer than a record was cut in the middle of its JSON (valid length + CRC, never readable) -> snap_text drops
       q / h / w until it fits, 'cut': 1
  H05  ov_import.merge_new: a server the owner switched off got a SECOND, switched-on record when GL added it to another line
  H07  the RO-idle daemon (read-only flash, a transition it cannot finish) never checked the kill switch -> flash_ro_guard
  H13  ENOSPC (a full tmpfs / flash) raised past the tick or the heartbeat ended the daemon (crash loop, a return nobody asked for)
  H17  a failed enable whose OpenVPN try moved the pair (gl-off failed, the daemon dead) left the pair on the OpenVPN member
  H26  ov_persist.restore: a file of THIS boot with a re-age anchor of an old boot was dropped whole as STALE (the walk memory lost)
  H29  FULL_LIB: a record of what was taken from GL was renamed without a sync (a power cut -> an empty record, GL's rules stay off)
  H34  (FALSE, pinned) ov_news (Lua): a literal U+FFFD in the body is 'format' already (utf8_count), like the py twin
  H38  ov_ovrun.write600 (Lua): a failed write / close returned true (a cut login / key file for openvpn)
  H39  ov_servers.line_empty / ov_model.must_leave (py): fallback [] meant «no country» (Lua, select_server: «any»)"""
import copy
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_glog  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_news  # noqa: E402
import ov_persist  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import SEC, Twin, base, edited, srv, wg  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
TWIN = unittest.skipUnless(LUA, 'lua5.1 missing (the gate image has it)')


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_nanohigh111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def dirs(t):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    return conf, ram


# ---- H04 ----------------------------------------------------------------------------------------------------------------------------
def big_state():
    return {'v': ov_glog.VERSION, 'mode': 'on', 'wan': 'up', 'sync': 1, 'ch': [['c1', 'pair', 't1', 's1']], 'tu': [['t1', 's1', 'ovw1', 1]],
            'w': {'failed_at': {'t1': {'s%d' % i: 100000 + i for i in range(900)}}},
            'h': {'v1': {'held': {'198.51.%d.%d' % (i // 200, i % 200): 5000 + i for i in range(700)}}}, 'q': {'t1': [31, 0]}}


class H04GlogSnapshot(Twin):
    def test_a_too_long_snapshot_is_never_cut_in_its_json(self):
        st = big_state()
        self.assertGreater(len(ov_glog.enc(st)), ov_glog.MAX_BODY)  # the old writer cut this one in the middle of its JSON
        text = self.call('ov_glog.snap_text', st)
        rec = ov_glog.record(1000, 1700000000000, 'ab12cd34', 4321, 7, 'S', text)
        back = json.loads(ov_glog.parse(rec.rstrip('\n'))['p'])
        self.assertEqual(back['cut'], 1)
        self.assertNotIn('w', back)
        self.assertNotIn('q', back)
        self.assertEqual((back['mode'], back['ch'], back['tu']), ('on', st['ch'], st['tu']))
        small = dict(st, w={'failed_at': {'t1': {'s1': 5}}})  # 'h' alone still too long: only q and h go
        back = json.loads(self.call('ov_glog.snap_text', small))
        self.assertEqual((back['cut'], back['w'], 'h' in back), (1, small['w'], False))

    def test_a_snapshot_that_fits_is_unchanged(self):
        st = dict(big_state(), w={'failed_at': {'t1': {'s1': 5}}}, h={})
        self.assertEqual(self.call('ov_glog.snap_text', st), ov_glog.enc(st))


# ---- H05 ----------------------------------------------------------------------------------------------------------------------------
class H05MergeNew(Twin):
    def test_a_switched_off_server_joins_another_line_as_the_same_record(self):
        m = ov_import.upgrade(base())
        m['servers'][0]['enabled'] = False  # the owner switched s1 off
        m['tunnels'][1]['countries'] = None
        f = base()
        f['tunnels'][1].update(servers=['s4', 's5', 's1'], countries=None)  # GL put the same server into the lane's client too
        m2, _s, added = self.call('ov_import.merge_new', m, SEC, f, SEC)
        self.assertEqual(added, ['s1'])
        self.assertEqual(len(m2['servers']), len(m['servers']))  # before: a second record s7 (switched on: the owner's switch walked past)
        self.assertEqual(m2['tunnels'][1]['servers'], ['s4', 's5', 's1'])
        self.assertIs(srv(m2, 's1')['enabled'], False)


# ---- H26 ----------------------------------------------------------------------------------------------------------------------------
W0 = 1700000000.0


def anchored_file(boot='b1'):
    """Written in boot b1 at t=500 BEFORE NTP: s2 failed in this boot (480); s1 and the episode were restored from an older boot whose
    write is W0 (the anchor; never re-aged yet)."""
    return {'v': ov_persist.VERSION, 'boot': boot, 't': 500, 'ctl': {'failed_at': {'t1': {'s1': 100, 's2': 480}}, 'walk_ep': {'t1': 90}},
            'hosts': {}, 'reage': {'w': W0 + 500, 'leaves': [[['ctl', 'failed_at', 't1', 's1'], 100], [['ctl', 'walk_ep', 't1'], 90]]}}


class H26PersistAnchor(Twin):
    def test_the_same_boot_keeps_its_walk_memory(self):
        wall = W0 + 2 * 86400 + 600  # NTP came: the older boot's write was two days before this boot began
        snap, info = self.call('ov_persist.restore', anchored_file(), 'b1', 600, wall, True)
        self.assertIsNotNone(snap, info)  # before: None, VPN-OWN-334 STALE - the whole file (s2 of THIS boot too) lost
        self.assertEqual(snap['ctl']['failed_at']['t1']['s2'], 480)
        self.assertNotEqual(info.get('code'), 'OWN-PERSIST-STALE')
        self.assertEqual(info.get('clock'), 'anchor')  # the anchored values moved by the real gap (reage)
        self.assertNotIn('walk_ep', snap['ctl'])  # a long gap ended the old episode

    def test_another_boot_keeps_the_stale_verdict(self):
        snap, info = self.call('ov_persist.restore', anchored_file(), 'b2', 50, W0 + 2 * 86400 + 600, True)
        self.assertIsNone(snap)
        self.assertEqual((info['code'], info['clock']), ('OWN-PERSIST-STALE', 'anchor'))


# ---- H34 ----------------------------------------------------------------------------------------------------------------------------
class H34NewsReplacementChar(Twin):
    """The Nano finding is FALSE (the Lua utf8_count refuses U+FFFD): this pins that both twins agree."""

    def test_a_literal_replacement_character_is_format_in_both_twins(self):
        good = json.dumps({'v': ov_news.VERSION, 'updated': '2026-12-01', 'items': []})
        bad = json.dumps({'v': ov_news.VERSION, 'updated': '2026-12-01', 'items': [], 'note': 'x�y'}, ensure_ascii=False)
        self.assertEqual(self.call('ov_news.parse_news', bad), [None, 'format', 0])
        self.assertIsNotNone(self.call('ov_news.parse_news', good)[0])


# ---- H39 ----------------------------------------------------------------------------------------------------------------------------
def fallback_model():
    m = edited()
    t2 = next(t for t in m['tunnels'] if t['id'] == 't2')
    t2.update(servers=[], other=['s6'], fallback=[], active='s6')  # the owner cleared the list of fallback countries
    return m


class H39EmptyFallback(Twin):
    def test_an_empty_fallback_list_is_no_limit(self):
        m = fallback_model()
        c2 = next(c for c in m['channels'] if c['id'] == 'c2')
        self.assertIs(self.call('ov_servers.line_empty', m, c2, True), False)  # before (py): True - the edit refused, Lua accepted it
        t2 = next(t for t in m['tunnels'] if t['id'] == 't2')
        self.assertIs(self.call('ov_model.must_leave', m, t2), False)  # before (py): True - the walk would leave s6, Lua stayed


# ---- H29 ----------------------------------------------------------------------------------------------------------------------------
class H29DurableRecords(unittest.TestCase):
    def lua_lib(self):
        lua = (PKG / 'lua' / 'ov_plan.lua').read_text(encoding='utf-8')
        i = lua.index('M.FULL_LIB=[==[') + len('M.FULL_LIB=[==[')
        return lua[i:lua.index(']==]', i)]

    def test_the_twins_have_the_same_text(self):
        self.assertEqual(self.lua_lib(), ov_plan.FULL_LIB)
        self.assertIn('rec_put "$1" || r=1', ov_plan.FULL_LIB)
        self.assertNotIn('"$1.new" && mv "$1.new" "$1"', ov_plan.FULL_LIB)

    @unittest.skipUnless(shutil.which('sh'), 'no sh')
    def test_a_record_is_synced_before_and_after_its_rename(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        stub = os.path.join(d, 'bin')
        os.makedirs(stub)
        log = os.path.join(d, 'sync.log')
        with open(os.path.join(stub, 'sync'), 'w', newline='\n') as f:
            f.write('#!/bin/sh\nfor a in "$@"; do case "$a" in -f) ;; *) [ -e "$a" ] && echo "$a" >>"%s" ;; esac; done\nexit 0\n' % log)
        os.chmod(os.path.join(stub, 'sync'), 0o755)
        rec = os.path.join(d, 'fw-rules').replace('\\', '/')
        script = ov_plan.FULL_LIB + 'r=0\nrec_add "%s" "rule_a 1"\nrec_add "%s" "rule_b -"\necho "r=$r"\n' % (rec, rec)
        env = dict(os.environ, PATH=stub + os.pathsep + os.environ.get('PATH', ''), HV_ROOT=d)
        p = subprocess.run(['sh', '-s'], input=script, capture_output=True, text=True, env=env, timeout=60)
        self.assertIn('r=0', p.stdout, p.stderr)
        with open(rec) as f:
            self.assertEqual(f.read(), 'rule_a 1\nrule_b -\n')
        with open(log) as f:
            synced = [x.strip().replace('\\', '/') for x in f]
        self.assertEqual(synced, [rec + '.new', rec, rec + '.new', rec])  # the data before the rename, the rename after it


# ---- H07 / H13 / H17 / H38: App steps -----------------------------------------------------------------------------------------------
GUARD_CASES = [
    ('nft-gone', {'nft_present': False}, 'nft', True),
    ('ipt-unhooked', {'nft_present': True, 'ipt_hooked': False}, 'ipt', True),
    ('all-there', {'nft_present': True, 'ipt_hooked': True}, 'ipt', False),
    ('unread', None, 'nft', False),
]


def guard_py(conf, ram, observed, fw):
    app = ov_main.App(conf, ram, out=lambda l: None)
    app.save_model(edited())
    rearm = []
    app.kernel = lambda m: {'observed': copy.deepcopy(observed)}
    app.fw_backend = lambda: fw
    app.killswitch_rearm = lambda *a: rearm.append(1) or True
    return app.flash_ro_guard(), len(rearm)


def idle_py(conf, ram):
    """flash_ro_idle with mode enabling, GL's VPN silent: every release round checks the guard too (under the lock)."""
    app = ov_main.App(conf, ram, out=lambda l: None)
    ov_exec.write_json(app.p('mode.json'), {'mode': 'enabling'}, sync=False)
    order = []
    app.heartbeat = lambda ready=False: None
    app.lock = lambda wait=None: order.append('lock') or True
    app.unlock = lambda force=False: order.append('unlock')
    app.flash_ro_release = lambda by: order.append('release:' + by)
    app.flash_ro_guard = lambda: order.append('guard')

    def sleep(s):
        order.append('sleep')
        raise RuntimeError('stop-here')
    app.ctx.sleep = sleep
    try:
        app.flash_ro_idle()
    except RuntimeError:
        pass
    return order


class H07ReadOnlyIdleGuard(unittest.TestCase):
    def test_the_guard_rearms_a_missing_kill_switch(self):
        for name, observed, fw, want in GUARD_CASES:
            conf, ram = dirs(self)
            got, n = guard_py(conf, ram, observed, fw)
            self.assertEqual((got is True, n), (want, 1 if want else 0), name)

    def test_the_idle_loop_checks_it(self):
        conf, ram = dirs(self)
        self.assertEqual(idle_py(conf, ram), ['lock', 'release:flash-ro-enabling', 'guard', 'unlock', 'sleep'])

    @TWIN
    def test_lua_alike(self):
        for name, observed, fw, want in GUARD_CASES:
            conf, ram = dirs(self)
            r = run_lua({'op': 'guard', 'conf': conf, 'ram': ram, 'model': edited(), 'observed': observed, 'fw': fw})
            self.assertEqual((r['got'] is True, r['n']), (want, 1 if want else 0), name)
        conf, ram = dirs(self)
        self.assertEqual(run_lua({'op': 'idle', 'conf': conf, 'ram': ram})['order'], idle_py(*dirs(self)))


class H13NoSpace(unittest.TestCase):
    def test_a_full_tmpfs_never_ends_the_daemon(self):
        conf, ram = dirs(self)
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)

        def full(*a, **k):
            raise OSError(errno.ENOSPC, 'No space left on device')
        with mock.patch.object(ov_main.ov_exec, 'write_json', full):
            app.heartbeat(True)  # before: OSError -> the daemon ended (procd respawn -> the same write -> a crash loop)
        self.assertEqual(app.tick_nospace(), C('OWN-STATE-UNKNOWN'))
        self.assertIsNone(app.tick_nospace())  # once per streak
        self.assertEqual([l.split(' ')[0] for l in lines], [C('OWN-STATE-UNKNOWN')])
        self.assertIn('error=ENOSPC', lines[0])

        def denied(*a, **k):
            raise OSError(errno.EACCES, 'Permission denied')
        with mock.patch.object(ov_main.ov_exec, 'write_json', denied):
            with self.assertRaises(OSError):
                app.heartbeat(True)  # any other error is still raised

    def test_the_daemon_loop_ends_only_the_tick(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        body = py[py.index('    def cmd_daemon(self):'):py.index('    def daemon_retire(self):')]
        self.assertIn("elif e.errno == errno.ENOSPC:\n                        self.tick_nospace()", body)
        self.assertIn('self._nospace = False', body)
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        body = lua[lua.index('function App:cmd_daemon()'):lua.index('function App:daemon_retire()')]
        self.assertIn('if not okt and App.nospace(err) then self:tick_nospace();okt=true end', body)
        self.assertIn('self.nospace_said=nil', body)

    @TWIN
    def test_lua_alike(self):
        conf, ram = dirs(self)
        r = run_lua({'op': 'nospace', 'conf': conf, 'ram': ram})
        self.assertEqual((r['hb_full'], r['hb_other'], r['said']), (True, False, [C('OWN-STATE-UNKNOWN')]))


def enable_model():
    m = edited()
    m['servers'] += [wg('s7', '203.0.113.7')]
    m['tunnels'][0]['servers'] += ['s7']
    return m


ENABLE_CASES = ['gl-off-fails', 'daemon-dead']


def enable_py(conf, ram, case):
    """test_ov_enable102.run_py, cut down: every WireGuard member silent -> the pair moves to v1 (saved) -> the hand-off fails at gl-off /
    the daemon never gets ready (rolled back to GL)."""
    restores = []
    app = ov_main.App(conf, ram, out=lambda l: None)
    app.confirm_daemon = True
    clk = [1000.0]
    app.ctx.clock = lambda: clk[0]
    app.ctx.boot_id = lambda: 'b1'
    app.ctx.sleep = lambda s: clk.__setitem__(0, clk[0] + s)
    app.mode_allowed = lambda: {'ok': True}
    app.gate = lambda boot=False: {'ok': True, 'reasons': []}
    app.model = lambda: ov_exec.read_json(app.p('model.json'))
    app.gl_backup_read = lambda why=None: None
    app.gl_backup = lambda: {}
    app.gl_backup_write = lambda b: True
    app.records_stale = app.gl_before_write = app.boot_notes = app.wan_mtu_read = app.walk_clear = lambda *a: None
    app.gl_backup_retire = lambda *a: None
    app.stale_devs_drop = lambda m: []
    app.lanes_sync = lambda m, force=False: None
    app.dns_ensure = lambda m, lanes=None: None
    app.want = lambda m, only=None: {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}

    def enable_claim(kept):
        app.set_mode('enabling')
        return None
    app.enable_claim = enable_claim

    def converge(m, desired, kind='apply', fail_closed=True, async_devs=None, hs=None):
        if kind != 'boot-pair':
            return {'phase': 'COMMITTED', 'waited': []}
        c = next(x for x in m['channels'] if x['role'] == 'pair')
        t = next(x for x in m['tunnels'] if x['id'] == c['active'])
        return {'phase': 'ROLLED-BACK', 'waited': [[t['dev'], hs, False]]}
    app.converge = converge
    app.gl_ovpn_read = lambda b: None
    app.gl_cool_write = lambda glo: None
    app._full = lambda b, take=False: b

    def restore(reason):
        restores.append(reason)
        app.set_mode('off')
        return C('OWN-RESTORED')
    app.restore = restore

    def daemon_start():
        app.restore('enable-daemon-dead')  # the real one: VPN-OWN-076 and the return under the lock it takes again
        return False, C('OWN-DAEMON-DEAD')
    app.daemon_start = daemon_start
    app._locked = True  # main() holds the module lock for the enable
    app.lock = lambda wait=None: setattr(app, '_locked', True) or True
    app.unlock = lambda force=False: setattr(app, '_locked', False)

    def apply(ctx, plan, *a, **k):
        return {'phase': 'ROLLED-BACK' if case == 'gl-off-fails' else 'COMMITTED', 'code': C('OWN-JOURNAL-ROLLED-BACK')}
    app.save_model(enable_model())
    with mock.patch.object(ov_main.ov_exec, 'apply', apply), mock.patch.object(ov_main.ov_plan, 'gl_off_steps', lambda b: {'steps': []}), \
            mock.patch.object(ov_main.ov_plan, 'gl_full', lambda b: False), mock.patch.object(ov_main.ov_plan, 'gl_taken', lambda b: []):
        code = app.cmd_enable()
    m = ov_exec.read_json(app.p('model.json'))
    return {'code': code, 'mode': app.mode(), 'restores': restores,
            'active': next(c['active'] for c in m['channels'] if c['role'] == 'pair')}


class H17EnableUndo(unittest.TestCase):
    WANT = {'gl-off-fails': {'code': C('OWN-JOURNAL-ROLLED-BACK'), 'mode': 'off', 'restores': ['enable-gl-off-failed'], 'active': 't1'},
            'daemon-dead': {'code': C('OWN-DAEMON-DEAD'), 'mode': 'off', 'restores': ['enable-daemon-dead'], 'active': 't1'}}

    def test_the_pair_goes_back_to_its_wireguard_member(self):
        for case in ENABLE_CASES:
            conf, ram = dirs(self)
            self.assertEqual(enable_py(conf, ram, case), self.WANT[case], case)  # before: active 'v1' (the failed try's member)

    @TWIN
    def test_lua_alike(self):
        for case in ENABLE_CASES:
            conf, ram = dirs(self)
            r = run_lua({'op': 'enable', 'conf': conf, 'ram': ram, 'case': case, 'model': enable_model()})
            self.assertEqual(r, self.WANT[case], case)


@TWIN
class H38LuaWrite600(unittest.TestCase):
    def test_a_failed_write_is_false(self):
        conf, ram = dirs(self)
        r = run_lua({'op': 'w600', 'dir': ram})
        self.assertEqual(r, {'ok': True, 'text': 'user\npass\n', 'full': False, 'close': False})


if __name__ == '__main__':
    unittest.main()
