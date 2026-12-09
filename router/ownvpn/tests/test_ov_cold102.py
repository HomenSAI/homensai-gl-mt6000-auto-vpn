# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-102: the live evidence of the stand on -101 (power cut c3, uptime s): the stand WAN (a Wi-Fi repeater) came up only at
~123 s; the boot pair waited 10 s for t1's handshake -> VPN-OWN-085 -> rollback; after the WAN came up the walk took s6, s5, s7, s8, s9, s12,
s14 ... with a 10-s handshake wait each (085, 012 ROLLED-BACK = the full rollback that removes ovw1) -> 159 tried=8, 056 strikes, 094; at 288
the restart's `wg set ovw1 peer` failed rc=1 «No such device» -> 065 all_dead, pauses; t1 got WireGuard only at ~484 s through an asynchronous
step on s12 - the same s12 that was «silent» at 222 - while t2's asynchronous steps carried within ~15 s. Both twins (Python reference; the
pure calls replayed on Lua through ov_driver_srv.lua, the App level through ov_driver_cold102.lua):
  1  the cold WAN window (setting wan_cold, 180 s; ov_stops wan_cold / wan_cold_wait): for wan_cold s after the WAN came up (the WAN-down ->
     up turn of decide, or the boot pair that did not come up: ov_main.boot_cold) every WireGuard server step / restart runs asynchronously
     (the answer is awaited up to 30 s), a silence is no verdict (no strike, no block, no silent seconds, not «tried», never the account
     check; VPN-OWN-375 judged=false), the walk still rotates (cold_at orders it), the marks made while the WAN was down are cleared;
  2  a restart whose device is gone from the kernel is the full build (ov_plan.restart_plan -> VPN-OWN-376 + converge), never «No such
     device»."""
import copy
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
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_stops as S  # noqa: E402
from test_ov_srv import LUA, Twin, base, wg  # noqa: E402

C = ov_codes.code
FACTS = {'late': False, 'no_penalty': False, 'sessions': 2}
CFG = {'wan_cold': 180, 'wan_cold_wait': 30, 'pending_wait': 11, 'fails_needed': 3, 'server_order': 'list', 'attempts_per_min': 99,
       'restart': 'off', 'return_primary': 'never', 'bridge': 'off'}


def model():
    """The pair c1 = WireGuard t1 (s1 active, s2, s3, s7, s8) + WireGuard t2 (s4, s5) - like the stand's ovw1 / ovw2."""
    m = base()
    m['servers'] += [wg('s7', '203.0.113.7'), wg('s8', '203.0.113.8')]
    m['servers'][3]['country'] = m['servers'][4]['country'] = 'de'
    m['tunnels'][0]['servers'] = ['s1', 's2', 's3', 's7', 's8']
    m['tunnels'][1].update(countries=['de'], servers=['s4', 's5'])
    m['openvpn'] = []
    m['channels'] = [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None, 'members': ['t1', 't2'],
                      'active': 't1', 'primary': 't1'}]
    return ov_model.effective(ov_import.upgrade(m))


class ColdWalk(Twin):
    """The c3 sequence on the pure controller (ov_main.run_action emulated: cold -> asynchronous, else a sync step that stays silent)."""

    def run_c3(self, cold, until=330, live_at=300):
        m, cfg, st = model(), dict(CFG, wan_cold=cold), {}
        ev, acts = [], []
        for now in range(100, until):
            up = now >= live_at
            probes = {t: {'ok': up, 'rtt': 20 if up else None, 'gen': st.get('gen') or 0} for t in ('t1', 't2')}
            wan = None if up else now >= 123  # the WAN answers from 123 s (the stand: ~123 s after the power came back)
            act, st = self.call('ov_ctl.decide', m, st, probes, now, cfg, wan, FACTS)
            ev += [(now, e) for e in st['ev']]
            st['ev'] = []
            if act['do'] in ('server', 'restart'):
                c = self.call('ov_ctl.cold', st, now, cfg)
                a = dict(act, cold=True) if c else act
                if c or ov_ctl.asynchronous(act):
                    st = self.call('ov_ctl.start_pending', st, a, now, cfg)
                else:  # the 10-s handshake wait stayed silent (VPN-OWN-085)
                    st = self.call('ov_ctl.after', st, dict(a, failed_now=True, silent=10, diag=C('OWN-HS-SILENT')), False, now, cfg, m)
                acts.append((now, act['tunnel'], act.get('server'), bool(c)))
            ev += [(now, e) for e in st['ev']]
            st['ev'] = []
        return st, ev, acts

    def test_c3_cold_window_never_judges_and_rotates(self):
        st, ev, acts = self.run_c3(180)
        codes = [e['code'] for _, e in ev]
        self.assertEqual(ev[0], (123, {'code': C('OWN-WAN-COLD'), 'seconds': 180, 'cleared': []}))  # the WAN came up: the window starts
        for c in ('OWN-WALK-DONE', 'OWN-ACCOUNT-CHECK', 'OWN-ACCOUNT-SUSPECT', 'OWN-SERVER-SLOW', 'OWN-SERVER-BLOCKED'):
            self.assertNotIn(C(c), codes, c)
        self.assertEqual((st['strikes'], st['blocked'], st['silent'], st.get('failed_at')), ({}, {}, {}, None))
        # every attempt is asynchronous and waits wan_cold_wait (30 s), the walk takes every server once before a second round
        self.assertEqual([(t, tid, sid) for t, tid, sid, _c in acts],
                         [(125, 't1', 's2'), (155, 't1', 's3'), (185, 't1', 's7'), (215, 't1', 's8'), (245, 't1', 's2'), (275, 't1', 's3')])
        self.assertTrue(all(c for _t, _tid, _sid, c in acts))
        unjudged = [(t, e['server']) for t, e in ev if e['code'] == C('OWN-WAN-COLD') and e.get('judged') is False]
        self.assertEqual(unjudged, [(155, 's2'), (185, 's3'), (215, 's7'), (245, 's8'), (275, 's2')])
        self.assertEqual(st['good'].get('t1'), 's3')  # at 300 the servers answer: the attempt of 275 carries, nothing was blamed

    def test_c3_without_the_window_is_the_stand_failure(self):
        # the control: wan_cold 0 = the -101 behaviour - every 10-s silence is a verdict, the walk ends (159) and the account check opens
        st, ev, acts = self.run_c3(0, until=140)
        codes = [e['code'] for _, e in ev]
        self.assertIn(C('OWN-WALK-DONE'), codes)
        self.assertIn(C('OWN-ACCOUNT-CHECK'), codes)
        self.assertNotIn(C('OWN-WAN-COLD'), codes)
        self.assertNotIn('wan_up', st)
        self.assertTrue(st.get('failed_at'))
        self.assertFalse(any(c for _t, _tid, _sid, c in acts))

    def test_marks_made_while_the_wan_was_down_are_cleared(self):
        m, cfg = model(), dict(CFG)
        down = {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}
        st = {'strikes': {'s9': [1, 50], 's2': [1, 105]}, 'blocked': {'s9': 200, 's2': 300}, 'silent': {'s3': [6, 110]},
              'failed_at': {'t1': {'s1': 40, 's7': 112}}, 'cool': {'s8': 130}, 'run': ['s2']}
        _a, st = self.call('ov_ctl.decide', m, st, down, 100, cfg, False, FACTS)
        self.assertEqual((st['wan'], st['wan_dn']), ('down', 100))
        _a, st2 = self.call('ov_ctl.decide', m, st, down, 101, cfg, False, FACTS)
        self.assertEqual(st2['wan_dn'], 100)  # the first WAN-down verdict of the outage stays
        st2.update(strikes={'s9': [1, 50], 's2': [1, 105]}, blocked={'s9': 200, 's2': 300}, silent={'s3': [6, 110]},
                   failed_at={'t1': {'s1': 40, 's7': 112}}, cool={'s8': 130}, run=['s2'])
        act, st3 = self.call('ov_ctl.decide', m, st2, down, 123, cfg, True, FACTS)
        self.assertEqual(act['code'], C('OWN-WAN-BACK'))
        self.assertEqual(st3['ev'][0], {'code': C('OWN-WAN-COLD'), 'seconds': 180, 'cleared': ['s2', 's3', 's7']})
        self.assertEqual((st3['strikes'], st3['blocked'], st3['silent'], st3['failed_at']),
                         ({'s9': [1, 50]}, {'s9': 200}, {}, {'t1': {'s1': 40}}))  # what came before the outage stays
        self.assertEqual((st3['cool'], st3['run'], st3['wan_up']), ({}, [], 123))
        self.assertNotIn('wan_dn', st3)

    def test_pending_waits_and_the_window_end(self):
        m, cfg = model(), dict(CFG)
        st = ov_ctl._st({'wan_up': 100})
        act = {'do': 'server', 'tunnel': 't1', 'server': 's2', 'code': C('OWN-SERVER-CHANGE'), 'cold': True}
        st = self.call('ov_ctl.start_pending', st, act, 270, cfg)  # started inside the window (270 < 100 + 180)
        silent = {'t1': {'ok': False, 'gen': st['gen']}}
        _a, s1 = self.call('ov_ctl.decide', m, st, silent, 290, cfg, True, FACTS)
        self.assertIn('t1', s1['pending'])  # 20 s: an ordinary attempt would have failed after 11 s
        a2, s2 = self.call('ov_ctl.decide', m, s1, silent, 300, cfg, True, FACTS)
        self.assertEqual(a2['resolved'][0]['ok'], False)  # after 30 s (resolved after the window end: still not judged)
        self.assertEqual((s2['strikes'], s2.get('failed_at'), s2['cold_at']), ({}, None, {'t1': {'s2': 300}}))
        st = ov_ctl._st({'wan_up': 100})
        st = self.call('ov_ctl.start_pending', st, dict(act, cold=False), 285, cfg)  # started after the window: 11 s and judged
        a3, s3 = self.call('ov_ctl.decide', m, st, {'t1': {'ok': False, 'gen': st['gen']}}, 296, cfg, True, FACTS)
        self.assertEqual(a3['resolved'][0]['ok'], False)
        self.assertTrue(s3['strikes'] or s3['silent'] or s3.get('failed_at'))
        _a, s4 = self.call('ov_ctl.decide', m, ov_ctl._st({'wan_up': 100, 'cold_at': {'t1': {'s2': 150}}}), {}, 400, cfg, None, FACTS)
        self.assertNotIn('wan_up', s4)  # wan_cold + COLD_KEEP s after the WAN came up the window memory goes
        self.assertNotIn('cold_at', s4)
        self.assertEqual(self.call('ov_ctl.cold', {'wan_up': 100}, 279, cfg), True)
        self.assertEqual(self.call('ov_ctl.cold', {'wan_up': 100}, 280, cfg), False)
        self.assertEqual(self.call('ov_ctl.cold', {'wan_up': 100}, 150, dict(cfg, wan_cold=0)), False)
        self.assertEqual(self.call('ov_ctl.cold', {'wan_up': 100}, 150, {}), False)  # the pure controller's own default: off

    def test_a_cold_restart_is_no_verdict(self):
        st = ov_ctl._st({'wan_up': 100, 'check': None})
        a = {'do': 'restart', 'tunnel': 't1', 'code': C('OWN-TUNNEL-RESTART'), 'cold': True}
        s = self.call('ov_ctl.after', st, a, False, 120, dict(CFG), model())
        self.assertEqual((s['restarts'], s['strikes'], s['check']), ({'t1': 120}, {}, None))
        self.assertEqual(s['ev'], [{'code': C('OWN-WAN-COLD'), 'tunnel': 't1', 'do': 'restart', 'judged': False}])

    def test_the_rules_and_the_setting(self):
        self.assertEqual((S.val('wan_cold'), S.val('wan_cold_wait'), S.lib('wan_cold')), (180, 30, 0))
        self.assertEqual(ov_main.SETTINGS['wan_cold'], 180)
        self.assertIn('wan_cold', ov_main.CTL_KEYS)
        self.assertEqual(ov_main.MAX_SETTING['wan_cold'], 900)
        self.assertEqual(ov_main.stops_now(dict(ov_main.SETTINGS))['wan_cold'], 180)


def desired_and_gone():
    """The desired state of the pair and the kernel after the rollback of a silent walk step removed ovw1 (its link, peer and route)."""
    d = ov_model.desired(model(), None, {})
    obs = ov_plan.after(d)
    gone = dict(obs, links=[x for x in obs['links'] if x['dev'] != 'ovw1'], peers=[x for x in obs['peers'] if x['dev'] != 'ovw1'],
                routes=[x for x in obs['routes'] if x['dev'] != 'ovw1'])
    return d, obs, gone


class RestartRebuild(Twin):
    def test_restart_plan(self):
        d, obs, gone = desired_and_gone()
        peer = next(p for p in d['peers'] if p['dev'] == 'ovw1')
        plan = self.call('ov_plan.restart_plan', peer, 6, d, gone, True)
        self.assertEqual((plan['code'], plan['rebuild']), (C('OWN-TUNNEL-REBUILD'), True))
        argv = [' '.join(s['argv']) for s in plan['steps'] if s['kind'] == 'cmd']
        self.assertEqual(argv[0], 'ip link add dev ovw1 type wireguard')
        self.assertIn('wg set ovw1 private-key /dev/stdin', argv)
        self.assertTrue(any(a.startswith('wg set ovw1 peer ' + peer['pub']) for a in argv))
        self.assertTrue(any(a.startswith('ip route replace default dev ovw1') for a in argv))
        self.assertFalse(any('ovw2' in a for a in argv))  # a diff: the other tunnel is there and stays untouched
        self.assertFalse(any(a.endswith(' remove') for a in argv))  # never the peer remove on a device that is not there
        same = self.call('ov_plan.restart_plan', peer, 6, d, obs, True)  # the device is there: the restart steps as before
        steps = json.loads(json.dumps(ov_plan.restart_steps(peer, 6)))
        self.assertEqual(same, steps)
        self.assertEqual(self.call('ov_plan.restart_plan', peer, 6, d, None, True), steps)  # kernel unread
        self.assertEqual(self.call('ov_plan.dev_gone', gone, 'ovw1'), True)
        self.assertEqual(self.call('ov_plan.dev_gone', obs, 'ovw1'), False)
        self.assertEqual(self.call('ov_plan.dev_gone', {}, 'ovw1'), False)


# ---- the App level (both twins): run_action in the cold window, restart with a gone device, boot_cold ------------------------------------
def lab(d, settings=None):
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    for x in (conf, ram):
        os.makedirs(x)
    for name, data in (('mode.json', {'mode': 'on'}),
                       ('settings.json', dict({'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION},
                                              **(settings or {})))):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    return conf, ram


def run_py(case):
    out = {'lines': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.ctx.clock = lambda: case['now']
    app.want = lambda m, only=None: copy.deepcopy(case['d'])
    app.kernel = lambda m: {'observed': copy.deepcopy(case['observed'])}
    app.wan_up = lambda: case['wan']
    app.save_model = lambda m: None
    app.wg_kick = lambda *a: None
    app.proof_outcome = lambda *a: None
    rec = {'converge': [], 'apply': [], 'restart': []}

    def converge(m, desired, kind='apply', fail_closed=True, async_devs=None, hs=None):
        rec['converge'].append([kind, sorted(async_devs or [])])
        return copy.deepcopy(case['res'])

    def apply(ctx, plan, desired, committed, journal, kind, fail_closed, sync=True, wait_opts=None, model=None):
        rec['apply'].append([kind, [' '.join(s['argv'][:4]) for s in plan['steps'] if s['kind'] == 'cmd'],
                             ','.join(sorted((wait_opts or {}).get('async') or []))])
        return copy.deepcopy(case['res'])
    app.converge = converge
    orig = ov_main.ov_exec.apply
    ov_main.ov_exec.apply = apply
    try:
        if case['op'] == 'restart':
            out['ret'] = app.restart(case['model'], 't1', case['async'])
        elif case['op'] == 'run_action':
            if 'stub_restart' in case:
                def restart(m, tid, asynchronous=False):
                    rec['restart'].append(asynchronous)
                    return case['stub_restart']
                app.restart = restart
            st = app.run_action(case['model'], case['act'], ov_ctl._st(case['st']), case['now'], ov_ctl._cfg(case['cfg']), False)
            out['st'] = {k: st.get(k) for k in ('pending', 'strikes', 'restarts', 'cold_at')}
            out['ev'] = st['ev']
        elif case['op'] == 'boot_cold':
            out['ret'] = app.boot_cold()
            out['ctl'] = ov_exec.read_json(app.r('ctl.json'))
    finally:
        ov_main.ov_exec.apply = orig
    out.update(rec)
    out['said'] = [line.split()[0] for line in out['lines'] if line.strip()]
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_cold102.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('lines', 'said', 'converge', 'apply', 'restart', 'ev'):
        if out.get(k) == {}:
            out[k] = []
    return out


class AppLevel(unittest.TestCase):
    def both(self, case, settings=None):
        outs = []
        for run in ([run_py] + ([run_lua] if LUA else [])):
            d = tempfile.mkdtemp()
            try:
                conf, ram = lab(d, settings)
                outs.append(run(dict(case, conf=conf, ram=ram)))
            finally:
                shutil.rmtree(d)
        return outs

    def same(self, outs, keys):
        if len(outs) > 1:
            for k in keys:
                self.assertEqual(json.loads(json.dumps(outs[1].get(k))), json.loads(json.dumps(outs[0].get(k))), 'Lua twin differs: ' + k)

    def case(self, **k):
        d, obs, gone = desired_and_gone()
        out = {'model': model(), 'd': d, 'observed': obs, 'wan': True, 'now': 130, 'async': False,
               'res': {'code': C('OWN-PLAN-READY'), 'phase': 'COMMITTED', 'failed': None, 'waited': [['ovw1', 3.5, True]]}}
        out.update(k)
        if out.pop('gone', False):
            out['observed'] = gone
        return out

    def test_restart_rebuilds_a_gone_device(self):
        for asy in (False, True):
            outs = self.both(self.case(op='restart', gone=True, **{'async': asy}))
            for o in outs:
                self.assertEqual(o['ret'], 'pending' if asy else True)
                self.assertEqual(o['converge'], [['restart', ['ovw1', 'ovw2'] if asy else ['ovw2']]])
                self.assertEqual(o['apply'], [])
                self.assertIn(C('OWN-TUNNEL-REBUILD'), o['said'])
            self.same(outs, ('ret', 'converge', 'apply', 'said'))
        outs = self.both(self.case(op='restart', gone=True, res={'phase': 'ROLLED-BACK', 'waited': [['ovw1', 10, False]]}))
        self.assertEqual([o['ret'] for o in outs], [False] * len(outs))

    def test_restart_with_the_device_there_is_unchanged(self):
        outs = self.both(self.case(op='restart'))
        for o in outs:
            self.assertEqual(o['ret'], True)
            self.assertEqual(o['converge'], [])
            self.assertEqual(o['apply'][0][0], 'restart')
            self.assertEqual(o['apply'][0][1], ['wg set ovw1 peer', 'wg set ovw1 peer'])
            self.assertNotIn(C('OWN-TUNNEL-REBUILD'), o['said'])
        self.same(outs, ('ret', 'converge', 'apply', 'said'))

    def test_run_action_in_the_cold_window(self):
        act = {'do': 'restart', 'tunnel': 't1', 'code': C('OWN-TUNNEL-RESTART'), 'channel': 'c1', 'all_dead': False}
        # the stand at 288: a restart in the window (WAN up at 123 s here 165 s ago... inside 180 s) -> asynchronous, judged later
        outs = self.both(self.case(op='run_action', act=act, st={'wan_up': 123}, now=288, cfg={'wan_cold': 180}, stub_restart='pending'))
        for o in outs:
            self.assertEqual(o['restart'], [True])
            self.assertEqual(o['st']['pending']['t1'][0], 'restart')
            self.assertIn('cold=true', ' '.join(o['lines']).replace('True', 'true'))
        # a synchronous restart that failed inside the window: no verdict (VPN-OWN-375 judged=false), only its clock
        outs = self.both(self.case(op='run_action', act=act, st={'wan_up': 123}, now=200, cfg={'wan_cold': 180}, stub_restart=False))
        for o in outs:
            self.assertEqual(o['st']['restarts'], {'t1': 200})
            self.assertEqual(o['ev'], [{'code': C('OWN-WAN-COLD'), 'tunnel': 't1', 'do': 'restart', 'judged': False}])
        self.same(outs, ('restart', 'ev'))
        # a server step in the window: the plan never waits for t1 (asynchronous), the pending record is cold
        sact = {'do': 'server', 'tunnel': 't1', 'server': 's2', 'code': C('OWN-SERVER-CHANGE'), 'channel': 'c1', 'all_dead': True}
        outs = self.both(self.case(op='run_action', act=sact, st={'wan_up': 123}, now=150, cfg={'wan_cold': 180}))
        for o in outs:
            self.assertEqual(o['converge'], [['server', ['ovw1', 'ovw2']]])
            self.assertEqual(o['st']['pending']['t1'][:3], ['server', 's2', 150])
        self.same(outs, ('converge', 'restart'))
        # outside the window: the old synchronous step (t1 waited for)
        outs = self.both(self.case(op='run_action', act=sact, st={'wan_up': 123}, now=400, cfg={'wan_cold': 180}))
        for o in outs:
            self.assertEqual(o['converge'], [['server', ['ovw2']]])
            self.assertEqual(o['st']['pending'], {})
        self.same(outs, ('converge',))

    def test_boot_cold(self):
        outs = self.both(self.case(op='boot_cold', now=31, wan=False), {'wan_cold': 180})
        for o in outs:
            self.assertEqual({k: o['ctl'].get(k) for k in ('wan', 'wan_up', 'wan_dn', 'wan_since')},
                             {'wan': 'down', 'wan_up': 31, 'wan_dn': 31, 'wan_since': 31})
            self.assertIn(C('OWN-WAN-COLD'), o['said'])
        self.same(outs, ('ctl', 'said'))
        outs = self.both(self.case(op='boot_cold', now=31, wan=True), {'wan_cold': 180})
        for o in outs:  # walkfix M1: the WAN answers already - no window (the same rules as without a reboot)
            self.assertEqual((o['ret'], o['ctl'], o['said']), (None, None, []))
        outs = self.both(self.case(op='boot_cold', now=31, wan=False), {'wan_cold': 0})
        for o in outs:
            self.assertEqual((o['ret'], o['ctl'], o['said']), (None, None, []))
        # the next tick with the WAN up: the controller's WAN-down -> up turn starts the window from the WAN-up
        m = model()
        st = {'wan': 'down', 'wan_up': 31, 'wan_dn': 31, 'wan_since': 31}
        act, st2 = ov_ctl.decide(m, st, {'t1': {'ok': False}, 't2': {'ok': False}}, 123, dict(CFG), True, FACTS)
        self.assertEqual((act['code'], st2['wan_up']), (C('OWN-WAN-BACK'), 123))


if __name__ == '__main__':
    unittest.main()
