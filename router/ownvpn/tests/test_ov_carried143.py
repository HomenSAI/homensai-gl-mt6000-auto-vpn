# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-143 B (MT3000 19.12.2026, -142): `VPN-OWN-055 all_dead=true rule=kill_switch` (OWN-ALL-DEAD, numeric 005-015-055: «no server of the
pair answers, no internet») was logged every ~30 min - 15 journal lines, the Telegram limiter held 055:2 - after each OpenVPN retry of the
main pair (a step behind the reserve resets the said note), while the reserve provider's member t5 (Proton) carried the LAN with 6/6 sites.
The LAN was never down: the main provider's «all dead» behind a LIVE reserve is no outage.
  CA-1  ov_provctl (both twins): the reserve carries and answers, every main member dead and walked -> the plan's do='none' all_dead act
        (VPN-OWN-055) says carried=true - the walk (VPN-OWN-012 / VPN-OWN-065 behind=true) keeps its own acts; the owner's manual hold on
        the reserve too. The reserve dies (VPN-OWN-565 OWN-PROVIDER-RESERVE-DOWN, rdown) -> no act says carried: a real all dead.
  CA-2  ov_main.App.cmd_tick (both twins, the REAL tick; only its edges and decide_providers are stubbed - the acts are the ones the real
        decide_providers made in CA-1): carried 055 -> a step behind (restart, the note reset) -> carried 055 again -> the real 055 (the
        reserve died) -> the real 055 again: VPN-OWN-055 is said exactly ONCE, at the first real one (never for a carried one); the note of
        ctl.json is 'carried:VPN-OWN-055' while carried, so the real one right after it is said at once.
Lua parts: lua5.1 (CA-1 by the generic replay driver ov_driver_prov111.lua, CA-2 by ov_driver_carried143.lua); skipped without lua5.1."""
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
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_provctl as PC  # noqa: E402
import ov_exec  # noqa: E402
import ov_stateful111 as H  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
A055 = C('OWN-ALL-DEAD')
CFG = {'bridge': 'off', 'fails_needed': 3, 'provider_bridge': 0, 'provider_failover': 1, 'provider_return_after': 120,
       'provider_bridge_after': 180, 'reserve_plan': 1, 'test': 'off'}
MODS = {'ov_provctl': PC, 'ov_model': ov_model}


def wg_model():
    """ov_stateful111.model_two without OpenVPN: the pair c1 = [t1] (NordVPN w1..w3), the reserve t3 (Proton p1, p2, device ovw2)."""
    m = H.model_two(3, 0, 2, 0)
    m['openvpn'] = []
    for c in m['channels']:
        c['members'] = [x for x in c['members'] if not x.startswith('v')]
        if c.get('reserve'):
            for k in ('members', 'keep'):
                c['reserve'][k] = [x for x in c['reserve'][k] if not x.startswith('v')]
    return m


class Rec:
    """Every call made through it is recorded for the Lua replay (fn, args, out)."""
    def __init__(self):
        self.calls = []

    def __call__(self, fn, *args):
        mod, name = fn.split('.')
        a = json.loads(json.dumps(args))
        out = getattr(MODS[mod], name)(*args)
        self.calls.append({'fn': fn, 'args': a, 'out': json.loads(json.dumps(out))})
        return out


def outage(rec, manual=False):
    """The field run on the provider level: NordVPN dead and walked -> 560 to t3; the reserve answers (the main walk goes on behind it,
    the daemon's bookkeeping after_tier of each failed step); later the reserve dies too. -> [(t, act, rdown)]"""
    m = wg_model()
    st = {'fails': {'t1': 3}, 'walk_ep': {'t1': 100}, 'failed_at': {'t1': {'w1': 101, 'w2': 111, 'w3': 121}}}
    f = {'reserve': {}}
    if manual:
        f['manual'] = {'tier': 'reserve', 'tunnel': 't3'}
    alive = {'t1': {'ok': False}, 't3': {'ok': True}}
    dead = {'t1': {'ok': False}, 't3': {'ok': False}}
    out = []
    for t, pr in [(t, alive) for t in list(range(200, 212)) + list(range(500, 507))] + [(t, dead) for t in range(2000, 2008)]:
        a, st = rec('ov_provctl.decide_providers', m, st, pr, t, CFG, None, f)
        out.append((t, a, bool((st.get('prov') or {}).get('rdown'))))
        if a.get('do') == 'tier':
            m = rec('ov_model.switch_tier', m, 'c1', a['tunnel'])[0]
        elif a.get('do') in ('server', 'restart'):
            st = rec('ov_provctl.after_tier', st, a, False, t, CFG, m)
        st = rec('ov_provctl.clear_ev', st)
    return out


class CA1Provctl(unittest.TestCase):
    def check_run(self, run, first):
        self.assertEqual((run[0][1]['do'], run[0][1]['tunnel']), first)
        carried = [(t, a) for t, a, rdown in run if a.get('carried')]
        self.assertTrue(carried, 'no carried act while the reserve carries: %s' % [(t, a) for t, a, _ in run])
        for t, a in carried:  # only the «all dead» of the main pair, never a step of the walk
            self.assertEqual((a['do'], a['code'], a['all_dead'], a.get('rule')), ('none', A055, True, 'kill_switch'), (t, a))
        alive_none = [a for t, a, rdown in run if t < 2000 and a['do'] == 'none' and a.get('all_dead')]
        self.assertTrue(alive_none)
        self.assertTrue(all(a.get('carried') is True for a in alive_none), alive_none)
        after = [(t, a) for t, a, rdown in run if rdown]
        self.assertTrue(after, 'the reserve never went down')
        self.assertFalse([x for x in after if x[1].get('carried')], after)  # the reserve died: a real all dead
        real = [a for t, a in after if a['do'] == 'none' and a.get('all_dead')]
        self.assertTrue(real, after)
        self.assertEqual((real[0]['code'], real[0].get('rule')), (A055, 'kill_switch'))
        return carried

    def test_reserve_carries_then_dies(self):
        rec = Rec()
        run = outage(rec)
        carried = self.check_run(run, ('tier', 't3'))
        # the field sequence: a step behind the reserve between two carried «all dead» acts
        behind = [t for t, a, _ in run if a.get('behind') and a['do'] == 'restart' and t > carried[0][0]]
        self.assertTrue(behind and any(t > behind[0] for t, _ in carried), run)
        if LUA:
            self.assertEqual(H.lua_replay(rec.calls), [])

    def test_manual_hold_on_the_reserve(self):
        rec = Rec()
        run = outage(rec, manual=True)
        self.check_run(run, ('tier', 't3'))
        if LUA:
            self.assertEqual(H.lua_replay(rec.calls), [])


# -- CA-2: the note branch of the real tick ---------------------------------------------------------------------------------------------
def tick_acts():
    """The acts of the real decide_providers (CA-1), picked by their place in the run (never by the flag under test): the main pair's
    «all dead» while the reserve answers, the restart behind it, the next «all dead», the «all dead» after the reserve died (twice)."""
    run = outage(Rec())
    dead = [(t, a) for t, a, rdown in run if a['do'] == 'none' and a.get('all_dead')]
    behind = next((t, a) for t, a, _ in run if t >= 500 and a.get('behind') and a['do'] == 'restart')
    first = next(a for t, a in dead if t < behind[0])
    again = next(a for t, a in dead if behind[0] < t < 2000)
    real = next(a for t, a, rdown in run if rdown and a['do'] == 'none' and a.get('all_dead'))
    return [first, behind[1], again, real, real]


def case(dd):
    m = ov_model.switch_tier(wg_model(), 'c1', 't3')[0]  # the reserve carries (VPN-OWN-560 done)
    d = ov_model.desired(m, None, {'dns': 5358, 'local': [], 'conntrack': True})
    conf, ram = os.path.join(dd, 'conf'), os.path.join(dd, 'ram')
    os.makedirs(conf, exist_ok=True)
    os.makedirs(ram, exist_ok=True)
    return {'conf': conf, 'ram': ram, 'model': m, 'observed': dict(ov_plan.after(d), nft_present=True), 'acts': tick_acts()}


def py_tick(c):
    """ov_main.App.cmd_tick as the daemon runs it; stubbed: the edges (clock, kernel read, commands, probes, converge, the executor of a
    WireGuard step) and decide_providers, which answers the recorded acts. -> [[ret, [said 055 lines], ctl.json _note, [steps run]]]"""
    said, ran = [], []
    app = ov_main.App(c['conf'], c['ram'], out=lambda line: None)
    app.say = lambda code, fields=None: said.append([code, [[k, v] for k, v in (fields or []) if v is not None]])
    clock = [1000.0]
    app.ctx.clock = lambda: clock[0]
    app.ctx.wall = lambda: 1.8e9 + clock[0]
    app.ctx.sleep = lambda s: None
    app.ctx.run = lambda argv, *a, **k: (0, '', '')
    app.mode = lambda: 'on'
    app.mode_allowed = lambda: {'ok': True, 'bad': False}
    app.model = lambda: copy.deepcopy(c['model'])
    app.own_sync = lambda m: None
    app.own_purge = lambda m: m
    app.fw_backend = lambda: 'nft'
    app.tick_gate = lambda now: None
    app.kernel = lambda m: {'code': C('OWN-PLAN-NOOP'), 'observed': copy.deepcopy(c['observed']), 'handshakes': {}}
    app.settings_changed = lambda m: False
    app.lanes_sync = lambda *a, **k: {}
    app.dns_ensure = lambda *a, **k: None
    app.probe_many = lambda items: {}
    app.wan_up = lambda: True
    app.clock_synced = lambda: True
    app.converge = lambda *a, **k: {'phase': 'COMMITTED', 'code': None}
    app.run_action = lambda full, act, st, now, cfg, asy=False: (ran.append([act['do'], act['tunnel']]), st)[1]
    cur = [None]
    real = PC.decide_providers
    PC.decide_providers = lambda model, st, probes, now, cfg=None, wan=None, facts=None: (copy.deepcopy(cur[0]), st)
    try:
        out = []
        for a in c['acts']:
            clock[0] += 1
            cur[0] = a
            del said[:]
            del ran[:]
            ret = app.cmd_tick()
            out.append([ret, [x for x in said if x[0] == A055], ov_exec.read_json(app.r('ctl.json')).get('_note'), list(ran)])
        return out
    finally:
        PC.decide_providers = real


def lua_tick(c):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_carried143.lua'), str(LIBLUA)], input=json.dumps(c), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    assert r.returncode == 0 and r.stdout.strip(), 'lua driver rc=%d %s' % (r.returncode, r.stderr[-2000:])
    return json.loads(r.stdout.strip().splitlines()[-1])


class CA2Tick(unittest.TestCase):
    WANT_055 = [A055, [['all_dead', True], ['rule', 'kill_switch']]]

    def check(self, rows):
        rows = [[r[0], list(r[1] or []), r[2], [list(x) for x in (r[3] or [])]] for r in rows]  # cjson: an empty array is {}
        said = [r[1] for r in rows]
        self.assertEqual([len(x) for x in said], [0, 0, 0, 1, 0], rows)  # once, at the first REAL all dead
        line = said[3][0]
        self.assertEqual([line[0], [kv for kv in line[1] if kv[0] != 'retry_at']], self.WANT_055)
        self.assertEqual([r[2] for r in rows], ['carried:' + A055, None, 'carried:' + A055, A055, A055], rows)
        self.assertEqual([r[3] for r in rows], [[], [['restart', 't1']], [], [], []], rows)  # the step behind ran (the note reset)

    def test_python(self):
        with tempfile.TemporaryDirectory() as dd:
            c = case(dd)
            self.check(py_tick(c))
            self.assertEqual([a.get('carried') for a in c['acts']], [True, None, True, None, None])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as dd:
            py = py_tick(case(dd))
        with tempfile.TemporaryDirectory() as dd:
            lua = lua_tick(case(dd))
        self.check(H.norm(lua))
        self.assertEqual(H.norm(lua), H.norm(py))


if __name__ == '__main__':
    unittest.main()
