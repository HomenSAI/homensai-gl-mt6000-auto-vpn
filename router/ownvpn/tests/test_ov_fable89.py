# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-89: the Fable review of -88 (private/fix-a1270/FABLE-REVIEW-a1288.ru.md; report FIX-89-FABLE.ru.md).
  F88-02 LaneBack   a lane brought back (lane_remove -> «Разрешить из GL» -> «Обновить из GL») attached to the copy's tunnel of the same GL
                    client even when the owner had switched off / removed every server of it (the edit passed: no line named the tunnel):
                    the plan built the peer of a server the owner removed. Now the copy's tunnel / OpenVPN entry is taken only with a
                    switched-on usable server / a host the walk may take (its active one moves to it), else one is built from GL's data
                    where the owner's switches and removals hold; no member = the lane is not added (VPN-OWN-169 still names it)
  F88-03 EnableTruth status.enable said VPN-OWN-310 («waiting») while the worker already ran the enable itself (daemon_start lets the
                    lock go): a second press 40 s later took the first worker's reservation as a stale wait, the first result (a rollback
                    reason too) never reached the status; a killed waiting worker left «waiting» for good. Now VPN-OWN-135 while the
                    enable runs (a press gets «busy»), the result is the worker's; a wait whose worker no longer checks in = VPN-OWN-313
  F88-04 Account    the account of a WireGuard tunnel for the key/account pause (VPN-OWN-095) is the identity of its ACTIVE server
  F88-05 CtLoad     the ct match was probed only with `nft -c`; a kernel refusing it at the real load left the module table down and
                    the VPN-OWN-300 fallback off. Now such a load failure is retried at once without the two rules (ct=false kept for
                    the boot, VPN-OWN-300 said)
Pure calls are replayed on the Lua twin (Twin of test_ov_srv); the App parts run on both twins (ov_driver_enable86.lua,
ov_driver_dnsct86.lua)."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402,F401 (through the twin)
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
import gen_ov_cases as G  # noqa: E402
import test_ov_c72 as C72  # noqa: E402 (module imports: their TestCase classes are not collected twice)
import test_ov_enable86 as EN  # noqa: E402
import test_ov_hold as H  # noqa: E402
import test_ov_lanes86 as L  # noqa: E402

C = ov_codes.code


# ---------------------------------------------------------------------------------------------------------------------- F88-02
class LaneBack(Twin):
    """The stand's edited copy gets GL's lanes (dst_net676 = WireGuard t3 [s40, s41] + OpenVPN v4 [h60..h67]); the owner removes the lane,
    edits the servers of its tunnels (no line names them now), then «Разрешить из GL» + «Обновить из GL»."""

    def back(self, ops):
        old, osec, _ = L.pair_only()
        m, sec, _a = self.call('ov_import.merge_new', old, osec, L.FRESH, L.FSEC)
        self.assertEqual(L.lanes(m)['dst_net676']['members'], ['t3', 'v4'])
        r = self.call('ov_servers.edit', m, sec, [{'op': 'lane_remove', 'line': 'c2'}], {'mode': 'on'})
        self.assertTrue(r['ok'], r)
        if ops:
            r = self.call('ov_servers.edit', r['model'], r['secrets'], ops, {'mode': 'on'})
            self.assertTrue(r['ok'], r)  # passes: no line names t3 / v4
        r2 = self.call('ov_servers.edit', r['model'], r['secrets'], [{'op': 'restore', 'key': 'lane:dst_net676'}], {'mode': 'off'})
        self.assertTrue(r2['ok'], r2)
        m4, _s, added = self.call('ov_import.merge_new', r2['model'], r2['secrets'], L.FRESH, L.FSEC)
        return m, m4, added

    def test_every_server_of_the_tunnel_switched_off(self):
        m, m4, added = self.back([{'op': 'enable', 'server': x, 'on': False} for x in ('s40', 's41')])
        back = L.lanes(m4)['dst_net676']
        self.assertEqual((back['members'], back['active']), (['v4'], 'v4'))  # before: ['t3', 'v4'] with t3 on the switched-off s40
        self.assertIn('lane:dst_net676', added)
        # no second tunnel of wgclient1 either: GL's servers are the copy's records with the owner's switch (off)
        self.assertEqual([t['id'] for t in m4['tunnels']], [t['id'] for t in m['tunnels']])
        self.assertTrue(all(s.get('enabled') is False for s in m4['servers'] if s['id'] in ('s40', 's41')))

    def test_every_server_of_the_tunnel_removed(self):
        m, m4, _a = self.back([{'op': 'remove', 'server': x} for x in ('s40', 's41')])
        back = L.lanes(m4)['dst_net676']
        self.assertEqual(back['members'], ['v4'])
        self.assertEqual(len(m4['tunnels']), len(m['tunnels']))
        self.assertFalse(any(s.get('del') is not True and s['pub'] in {x['pub'] for x in m['servers'] if x['id'] in ('s40', 's41')}
                             for s in m4['servers']))  # a removed server never comes back

    def test_nothing_switched_on_no_lane(self):
        hosts = ['h%d' % n for n in range(60, 68)]
        _m, m4, added = self.back([{'op': 'enable', 'server': x, 'on': False} for x in ['s40', 's41'] + hosts])
        self.assertEqual(sorted(L.lanes(m4)), ['dst_net8065'])
        self.assertNotIn('lane:dst_net676', added)
        self.assertEqual(len([e for e in m4['openvpn'] if e.get('gl_iface') == 'ovpnclient2']), 1)  # no new entry of switched-off hosts
        self.assertEqual(self.call('ov_import.compare', m4, L.FRESH)['channels'], ['lane:dst_net676'])  # VPN-OWN-169 still names it

    def test_the_active_server_off_moves_to_a_switched_on_one(self):
        _m, m4, _a = self.back([{'op': 'enable', 'server': 's40', 'on': False}, {'op': 'enable', 'server': 'h60', 'on': False}])
        back = L.lanes(m4)['dst_net676']
        self.assertEqual(back['members'], ['t3', 'v4'])
        t3 = next(t for t in m4['tunnels'] if t['id'] == 't3')
        self.assertEqual((t3['active'], t3['identity']), ('s41', 'i1'))
        v4 = next(e for e in m4['openvpn'] if e['id'] == 'v4')
        self.assertEqual(v4['active'], 1)  # h61

    def test_untouched_servers_keep_the_tunnel_as_it_is(self):
        m, m4, _a = self.back([])
        self.assertEqual(L.lanes(m4)['dst_net676']['members'], ['t3', 'v4'])
        t0, t4 = (next((t['servers'], t['active'], t['identity']) for t in x['tunnels'] if t['id'] == 't3') for x in (m, m4))
        self.assertEqual(t4, t0)


# ---------------------------------------------------------------------------------------------------------------------- F88-04
class Account(Twin):
    def model(self, tunnel_ident, active_ident):
        m = H.model()
        m['identities'].append({'id': 'i2', 'address': ['10.6.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'})
        t2 = H.tun(m, 't2')
        t2['identity'] = tunnel_ident
        next(s for s in m['servers'] if s['id'] == t2['active'])['identity'] = active_ident
        return m

    def test_the_active_server_decides(self):
        self.assertEqual(self.call('ov_ctl.account_of', self.model('i1', 'i2'), 't2'), 'wg:i2')  # before: wg:i1 (the import's field)
        self.assertEqual(self.call('ov_ctl.account_of', self.model('i2', 'i1'), 't2'), 'wg:i1')
        m = self.model('i1', 'i2')
        H.tun(m, 't2')['active'] = 'zz'  # the active server unknown: the tunnel's own field
        self.assertEqual(self.call('ov_ctl.account_of', m, 't2'), 'wg:i1')
        self.assertEqual(self.call('ov_ctl.account_of', m, 'v1'), 'ovpn:v1')

    def test_the_pause_follows_the_active_key(self):
        """The check of t1's account (i1) is suspect: t2 now on a server of account i2 is not held; t2 on an i1 server is (VPN-OWN-095)."""
        st = {'check': {'servers': ['s1', 's2', 's3'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'next': 5030, 'n': 1, 't': 4960},
              'att': [], 'ev': [], 'fails': {}, 'restarts': {}}
        a = {'do': 'restart', 'tunnel': 't2', 'code': C('OWN-TUNNEL-RESTART')}
        full = ov_ctl._cfg({'bridge': 'off', 'return_primary': 'never', 'fails_needed': 2})
        got, held = self.call('ov_ctl.gate', st, a, 5000, full, {}, False, False, self.model('i1', 'i2'))
        self.assertIsNone(held)  # before: held (account_pause) by the tunnel's import-time identity i1
        self.assertEqual(got['tunnel'], 't2')
        got, held = self.call('ov_ctl.gate', st, a, 5000, full, {}, False, False, self.model('i2', 'i1'))
        self.assertEqual((got, held['rule'], held['code']), (None, 'account_pause', C('OWN-ACCOUNT-SUSPECT')))


# ---------------------------------------------------------------------------------------------------------------------- F88-03
class EnableTruthMixin:
    drive = None

    def lab(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return EN.Lab(d.name)

    def alive(self, lab, pid):
        """<root>/proc/<pid>/cmdline of a live `start` worker."""
        d = os.path.join(lab.root, 'proc', str(pid))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'cmdline'), 'wb') as f:
            f.write(b'python3\x00/usr/lib/homensai-ov/py/ov_main.py\x00start\x00op1\x00')

    def test_a_press_during_the_enable_after_a_wait_keeps_the_first_result(self):
        """The wait ends (gate free), the enable runs, daemon_start lets the lock go, the daemon dies 60 s later (> the 40 s beat) and the
        enable rolls back; the owner presses meanwhile: «busy» (VPN-OWN-015), never a new start; the rollback reason reaches the status."""
        lab = self.lab()
        lab.put('enable-op.json', {'id': 'op1', 't': 0}, ram=True)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[EN.BUSY, EN.FREE], press_in_daemon=True, worker_alive=True))
        self.assertEqual(r['in_enable'], C('OWN-ENABLE-STARTED'))  # before: VPN-OWN-310 «waiting» while the enable itself ran
        self.assertEqual(r['press'], [C('OWN-PLAN-NOOP'), False, 'op1'])  # before: [None, True, <a new id>] - the reservation taken
        self.assertEqual(r['code'], C('OWN-DAEMON-DEAD'))
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-DAEMON-DEAD'))  # before: still «waiting»
        self.assertFalse(lab.has('enable-op.json', ram=True))
        self.assertEqual(r['mode'], 'off')

    def test_a_press_without_a_wait_was_already_busy(self):
        lab = self.lab()
        lab.put('enable-op.json', {'id': 'op1', 't': EN.T0}, ram=True)
        lab.put('enable.json', {'code': C('OWN-ENABLE-STARTED'), 't': 1}, ram=True)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[EN.FREE], press_in_daemon=True, worker_alive=True))
        self.assertEqual(r['press'], [C('OWN-PLAN-NOOP'), False, 'op1'])
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-DAEMON-DEAD'))

    def test_a_worker_dead_inside_the_enable_never_blocks_a_new_press(self):
        """Nano n89fable X1: the worker wrote its pid, ran the enable and died inside it (here: its pid is no live worker): the press
        clears the reservation and starts anew at once (before: «busy» until OP_TTL, 900 s, and «enabling» in the status for good)."""
        for gates in ([EN.BUSY, EN.FREE], [EN.FREE]):
            lab = self.lab()
            lab.put('enable-op.json', {'id': 'op1', 't': EN.T0}, ram=True)
            lab.put('enable.json', {'code': C('OWN-ENABLE-STARTED'), 't': 1}, ram=True)  # spawn_start wrote it
            r = self.drive(lab.case('cmd_start', args=['op1'], gates=gates, press_in_daemon=True))
            self.assertEqual(r['press'][:2], [None, True], gates)
            self.assertTrue(r['press'][2] and r['press'][2] != 'op1', gates)
        # the press itself: a dead pid = a new start, a live one = busy
        for pid, busy in ((4242, False), (4243, True)):
            lab = self.lab()
            self.alive(lab, 4243)
            lab.put('enable-op.json', {'id': 'op1', 't': EN.T0 - 10, 'pid': pid}, ram=True)
            lab.put('enable.json', {'code': C('OWN-ENABLE-STARTED'), 't': 1}, ram=True)
            r = self.drive(lab.case('enable_check'))
            if busy:
                self.assertEqual((r['code'], r['extra'], r['op']), (C('OWN-PLAN-NOOP'), False, 'op1'), pid)
            else:
                self.assertEqual((r['code'], r['extra']), (None, True), pid)
                self.assertTrue(r['op'] and r['op'] != 'op1', pid)

    def test_the_status_tells_a_broken_wait(self):
        stale = ov_main.App.ENABLE_BEAT_STALE
        en = {'code': C('OWN-ENABLE-WAITING'), 't': 7, 'wait': 600}
        W = C('OWN-ENABLE-WAITING')

        def lost(why, age):
            return {'code': C('OWN-ENABLE-WAIT-LOST'), 't': 7, 'was': W, 'why': why, 'age': age}
        for op, want in (({'id': 'op1', 't': 0, 'beat': EN.T0 - 5}, en),
                         ({'id': 'op1', 't': 0, 'beat': EN.T0 - stale - 60}, lost('beat', stale + 60)),
                         ({'id': 'op1', 't': 0}, lost('beat', None)),
                         (None, lost('beat', None))):
            lab = self.lab()
            if op is not None:
                lab.put('enable-op.json', op, ram=True)
            r = self.drive(lab.case('enable_view', args=[en]))
            self.assertEqual(r['code'], want, op)
        lab = self.lab()
        self.assertEqual(self.drive(lab.case('enable_view', args=[{'code': C('OWN-ENABLED'), 't': 1}]))['code'],
                         {'code': C('OWN-ENABLED'), 't': 1})

    def test_the_status_tells_a_lost_enable(self):
        """Nano n89fable X1: VPN-OWN-135 («enabling») whose worker is gone -> VPN-OWN-313 too."""
        S = C('OWN-ENABLE-STARTED')
        grace = ov_main.App.ENABLE_START_GRACE
        now_wall = int(time.time())
        for op, en, want in (
                ({'id': 'op1', 't': EN.T0 - 30, 'pid': 4243}, {'code': S, 't': 7}, None),  # the live worker
                ({'id': 'op1', 't': EN.T0 - 30, 'pid': 4242}, {'code': S, 't': 7}, ['dead', 30]),  # its pid is gone
                ({'id': 'op1', 't': EN.T0 - 30}, {'code': S, 't': 7}, None),  # spawned, the worker not in yet
                ({'id': 'op1', 't': EN.T0 - grace}, {'code': S, 't': 7}, ['no-worker', grace]),  # it never came
                (None, {'code': S, 't': 7}, ['no-op', None]),  # it dropped the reservation and died before its result
                (None, {'code': S, 't': now_wall}, None)):  # the drop and the result are a moment apart
            lab = self.lab()
            self.alive(lab, 4243)
            if op is not None:
                lab.put('enable-op.json', op, ram=True)
            r = self.drive(lab.case('enable_view', args=[en]))
            want_v = en if want is None else {'code': C('OWN-ENABLE-WAIT-LOST'), 't': en['t'], 'was': S, 'why': want[0], 'age': want[1]}
            self.assertEqual(r['code'], want_v, op)

    def test_status_reads_through_the_view(self):
        lab = self.lab()
        lab.put('enable.json', {'code': C('OWN-ENABLE-WAITING'), 't': 7, 'wait': 600}, ram=True)
        said = []
        app = ov_main.App(lab.conf, lab.ram, out=said.append)
        app.root = lab.root
        app.ctx.run = lambda argv, *a, **k: (1, '', '')
        app.cmd_status()
        self.assertEqual(json.loads(said[-1])['enable']['code'], C('OWN-ENABLE-WAIT-LOST'))


class EnableTruthPy(EnableTruthMixin, unittest.TestCase):
    drive = staticmethod(EN.run_py)


@unittest.skipUnless(EN.LUA, 'lua5.1 not installed (the test image has it)')
class EnableTruthLua(EnableTruthMixin, unittest.TestCase):
    drive = staticmethod(EN.run_lua)

    def test_status_reads_through_the_view(self):
        lab = self.lab()
        lab.put('enable.json', {'code': C('OWN-ENABLE-WAITING'), 't': 7, 'wait': 600}, ram=True)
        r = C72.lua_run('ov_driver_fable89.lua', PKG / 'lua', stdin=json.dumps({'conf': lab.conf, 'ram': lab.ram, 'root': lab.root}),
                        env={'OV_MAIN_LIB': '1'})
        self.assertEqual(r['enable']['code'], C('OWN-ENABLE-WAIT-LOST'))


# ---------------------------------------------------------------------------------------------------------------------- F88-05
CT_LOAD_ERR = ('/dev/stdin:41:1-118: Error: Could not process rule: No such file or directory\n'
               'add rule inet homensai_ov forward iifname != "lo" meta l4proto udp ct direction original ct original proto-dst 53 '
               'udp dport != 5358 counter drop comment "hv_ov_dns53o"\n^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^')
CT_LOAD = [{'argv0': 'nft', 'has': ['-f'], 'stdin_has': ['ct original'], 'rc': 1, 'err': CT_LOAD_ERR}]
OTHER_LOAD = [{'argv0': 'nft', 'has': ['-f'], 'stdin_has': ['ct original'], 'rc': 1,
               'err': 'Error: Could not process rule: No such file or directory\nadd chain inet homensai_ov fwd'}]


def converge_py(case):
    said, loads = [], []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: said.append(line.split()[0]))
    calls = []
    run = C72.fake_run(case['rules'], calls)

    def run2(argv, stdin=None, *a, **k):
        if argv[:2] == ['nft', '-f']:
            loads.append(stdin is not None and 'ct original' in stdin)
        return run(argv, stdin)
    app.ctx.run = run2
    app.ctx.sleep = lambda s: None
    app.ctx.boot_id = lambda: 'boot-1'
    app.wan_mtu_read = lambda: None
    app.kernel = lambda model: {'observed': {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None,
                                             'nft_present': False}}
    res = app.converge(case['model'], case['desired'], 'killswitch')
    rec = ov_exec.read_json(app.r(ov_main.App.FW_FILE))
    st = ov_exec.read_json(app.r('state.json'))
    return {'phase': res['phase'] if res else None, 'loads': loads, 'noct': app.fw_noct(),
            'said': [x for x in said if x.startswith('VPN-OWN-')],
            'rec_ct': rec.get('ct') if isinstance(rec, dict) else None,
            'state_noct': isinstance(st, dict) and isinstance(st.get('desired'), dict) and st['desired'].get('noct') is True}


class CtLoad(Twin):
    def test_the_refused_load_is_named(self):
        for fc, want in (({'argv': ['nft', '-f', '/dev/stdin'], 'err': CT_LOAD_ERR}, 'ct load: Error: Could not process rule: No such file '
                                                                                     'or directory'),
                         ({'argv': ['nft', '-f', '/tmp/x'], 'err': "Error: Can't parse symbolic invalid expressions\n"
                                                                    'ct original proto-dst 53'}, "ct load: Error: Can't parse symbolic "
                                                                                                 'invalid expressions'),
                         ({'argv': ['nft', '-f', '/dev/stdin'], 'err': OTHER_LOAD[0]['err']}, None),  # not about the ct rule
                         ({'argv': ['nft', '-c', '-f', '/dev/stdin'], 'err': CT_LOAD_ERR}, None),  # a dry run is detect_ct's business
                         ({'argv': ['nft', '-f', '/dev/stdin'], 'err': 'Error: Could not process rule: Device or resource busy\n'
                                                                      'ct original proto-dst'}, None),  # transient: no verdict
                         ({'argv': ['ip', 'rule', 'add'], 'err': CT_LOAD_ERR}, None),
                         ({'argv': ['nft', '-f', '/dev/stdin'], 'err': 'Error: x\nexact original'}, None),  # «ct» must be a word
                         (None, None), ({'argv': ['nft', '-f'], 'err': None}, None)):
            self.assertEqual(self.call('ov_exec.ct_load_refused', fc), want, fc)

    def dirs(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        # the dry-run probe of this boot said yes (nft -c took the rule)
        ov_exec.write_json(os.path.join(ram, ov_main.App.FW_FILE), {'fw': 'nft', 'boot': 'boot-1', 'why': 'nft nat+fib ok', 'ct': True},
                           sync=False)
        return {'conf': conf, 'ram': ram}

    def both(self, case):
        snap = case['ram'] + '.snap'
        shutil.rmtree(snap, True)
        shutil.copytree(case['ram'], snap)
        py = json.loads(json.dumps(converge_py(case)))
        if C72.LUA:
            shutil.rmtree(case['ram'])
            shutil.copytree(snap, case['ram'])
            lua = C72.lua_run('ov_driver_dnsct86.lua', PKG / 'lua', stdin=json.dumps(dict(case, cmd='converge')), env={'OV_MAIN_LIB': '1'})
            for k in py:
                self.assertEqual([] if lua.get(k) == {} else lua.get(k), py[k], k)
        return py

    def case(self, rules, noct=False):
        m = G.model_of(0)
        d = ov_exec.closed(ov_model.desired(m, None, {'dns': 5358, 'noct': noct}))
        return dict(self.dirs(), rules=rules, model=m, desired=d)

    def test_a_refused_ct_load_is_retried_without_the_rules(self):
        r = self.both(self.case(CT_LOAD))
        self.assertEqual(r['phase'], 'COMMITTED')  # before: ROLLED-BACK - the module table never came up
        self.assertEqual(r['loads'], [True, False])  # the same plan once more, without the ct rules
        self.assertIn(C('OWN-DNS-CT-NONE'), r['said'])
        self.assertEqual((r['noct'], r['rec_ct'], r['state_noct']), (True, False, True))  # kept for the boot, every later plan without

    def test_another_load_failure_is_not_retried(self):
        r = self.both(self.case(OTHER_LOAD))
        self.assertNotEqual(r['phase'], 'COMMITTED')
        self.assertEqual(r['loads'], [True])
        self.assertNotIn(C('OWN-DNS-CT-NONE'), r['said'])
        self.assertEqual((r['noct'], r['rec_ct']), (False, True))

    def test_a_plan_already_without_ct_is_not_retried(self):
        r = self.both(self.case([{'argv0': 'nft', 'has': ['-f'], 'rc': 1, 'err': CT_LOAD_ERR}], noct=True))
        self.assertNotEqual(r['phase'], 'COMMITTED')
        self.assertEqual(r['loads'], [False])  # one attempt, no loop
        self.assertNotIn(C('OWN-DNS-CT-NONE'), r['said'])

    def test_a_working_load_is_untouched(self):
        r = self.both(self.case([]))
        self.assertEqual((r['phase'], r['loads'], r['noct'], r['rec_ct'], r['said'].count(C('OWN-DNS-CT-NONE'))),
                         ('COMMITTED', [True], False, True, 0))


class Codes(unittest.TestCase):
    def test_the_new_code(self):
        c = C('OWN-ENABLE-WAIT-LOST')
        self.assertEqual((c, ov_codes.CODES[c]['class'], ov_codes.CODES[c]['number']), ('VPN-OWN-313', 'temp', '005-015-313'))
        self.assertIn('Ничего не изменено, VPN ведёт GL. Нажмите «Включить «Свой VPN»» снова', ov_codes.CODES[c]['ru'])
        self.assertIn('the fallback works', ov_codes.CODES[C('OWN-DNS-CT-NONE')]['en'])


if __name__ == '__main__':
    unittest.main()
