# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-111 rc4 reserve (stand MT3000 02.12 12:24): a move of the pair channel onto the reserve provider's tunnel (Proton WireGuard t3 /
ovw3; 562 why=bridge, 560 failover) was ROLLED BACK by VPN-OWN-040 live=false required=true seconds=10.1 although the reserve worked
(prov.ready, every probe ok, curl through ovw3 answered): the plan's handshake wait (ov_plan required=true -> ov_exec.wait_handshake)
takes a tunnel without a NEW handshake only when its device is in wait_opts.ready, and the tick built that list from the pair members and
the lane members only - never from the reserve's kept-up members (ov_model.reserve_up). An idle peer makes its next handshake only at
the rekey (~120 s), so the 10 s window failed ~92 % of the moves.
Fix: ov_ctl.reserve_ready (both twins) - the reserve's kept-up members ready by the pair members' criterion (WireGuard: answered THIS
tick; OpenVPN: last check alive; never one on a server the owner took away) - joins App._ready in cmd_tick.
Checked here: the helper (py), its Lua twin on the same cases, the REAL daemon tick (provtick111 harness) puts the reserve device into
_ready only while it answers, and wait_handshake with ready commits on the existing handshake / without ready still waits (no regression)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_stateful111 as sf  # noqa: E402
import test_ov_provtick111 as pt  # noqa: E402

LUA = shutil.which('lua5.1')


def model(up=('t3',)):
    m = sf.model_two(3, 1, 2, 1)
    pair = next(c for c in m['channels'] if c.get('role') == 'pair')
    pair['reserve']['up'] = list(up)
    return m


CASES = [
    ('wg up + probe ok', dict(model=model(), probes={'t3': {'ok': True, 'rtt': 20}}, ovalive={}, gone=[]), ['ovw2']),
    ('wg up, probe failed', dict(model=model(), probes={'t3': {'ok': False, 'rtt': None}}, ovalive={}, gone=[]), []),
    ('wg up, not probed', dict(model=model(), probes={}, ovalive={}, gone=[]), []),
    ('wg up + ok, gone', dict(model=model(), probes={'t3': {'ok': True}}, ovalive={}, gone=['t3']), []),
    ('wg not kept up', dict(model=model(up=()), probes={'t3': {'ok': True}}, ovalive={}, gone=[]), []),
    ('ovpn up + alive', dict(model=model(up=('v2',)), probes={}, ovalive={'v2': 'ovo2'}, gone=[]), ['ovo2']),
    ('ovpn up, not alive', dict(model=model(up=('v2',)), probes={'v2': {'ok': True}}, ovalive={}, gone=[]), []),
    ('pair member alive is not the reserve', dict(model=model(up=()), probes={'t1': {'ok': True}}, ovalive={'v1': 'ovo1'}, gone=[]), []),
]


class Helper(unittest.TestCase):
    def test_py(self):
        for name, c, want in CASES:
            self.assertEqual(ov_ctl.reserve_ready(c['model'], c['probes'], c['ovalive'], c['gone']), want, name)

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin(self):
        r = subprocess.run([LUA, str(HERE / 'ov_driver_rsvready111.lua'), str(LIBLUA)], input=json.dumps([c for _n, c, _w in CASES]),
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
        got = [x or [] for x in json.loads(r.stdout)]
        for (name, c, want), g in zip(CASES, got):
            self.assertEqual(g, ov_ctl.reserve_ready(c['model'], c['probes'], c['ovalive'], c['gone']), name)
            self.assertEqual(g, want, name)

    def test_twins_wire_it_into_the_tick(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('ov_ctl.reserve_ready(model, probes, ov_mode.alive_devs(self._ovcheck), gone)', py)
        self.assertIn('Ctl.reserve_ready(model,probes,ovalive,gone)', lua)


class Tick(pt.ProvTick):
    """The REAL cmd_tick (provtick111 harness): the reserve t3 (ovw2) is kept up and probed every tick."""
    test_outage_reserve_and_return = test_power_cut_on_the_reserve = test_reserve_wg_never_beside_ovpn = None

    def test_reserve_in_ready_only_while_it_answers(self):
        self.settle_on_main()
        self.tick(2)
        self.assertIn('ovw2', self.app._ready)  # kept up + answered this tick: a move onto it needs no new handshake
        self.w.alive -= {s['host'] for s in self.model['servers'] if s['provider'] == 'proton'}
        self.tick(1)
        self.assertNotIn('ovw2', self.app._ready)  # no answer this tick: a move onto it waits for its own handshake (as before)


class Ctx:
    """The clock and the kernel's handshake stamps (one per read, the last one repeats)."""

    def __init__(self, stamps):
        self.t, self.stamps = 0.0, list(stamps)

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def stamp(self):
        return self.stamps.pop(0) if len(self.stamps) > 1 else self.stamps[0]


class Wait(unittest.TestCase):
    def setUp(self):
        hs = ov_exec._handshake
        ov_exec._handshake = lambda ctx, dev, pub: ctx.stamp()
        self.addCleanup(setattr, ov_exec, '_handshake', hs)

    def test_ready_commits_on_the_existing_handshake(self):
        ok, waited = ov_exec.wait_handshake(Ctx([1000]), 'ovw2', 'PUB=', 10, ready=True)
        self.assertEqual((ok, waited), (True, 0.0))

    def test_not_ready_still_waits_for_a_new_one(self):
        ok, waited = ov_exec.wait_handshake(Ctx([1000]), 'ovw2', 'PUB=', 10, ready=False)
        self.assertFalse(ok)
        self.assertGreaterEqual(waited, 10)

    def test_not_ready_takes_a_new_one(self):
        ok, _w = ov_exec.wait_handshake(Ctx([1000, 1000, 1000, 1005]), 'ovw2', 'PUB=', 10, ready=False)
        self.assertTrue(ok)


if __name__ == '__main__':
    unittest.main()
