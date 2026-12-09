# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-71 (Nano ac50b097 X1; private/fix-a1270/MISC-71.ru.md): before the clock sync (CLOCK_GRACE, NTP) a failed server check
is no evidence; the candidate is now held CLOCK_HOLD s in RAM (server_pick.clock_hold) so the monitor does not hand the same
candidate again every round. Shared cases clock_hold_cases.json (Lua twin: lua/test_a1271_clock_hold.lua), plus the
supervisor wiring: a pre-sync probe failure and a pre-sync failed change (server_reject with how.event CLOCK_UNSYNCED)."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import pair_auto  # noqa: E402
import server_pick as S  # noqa: E402

CASES = json.loads((HERE / 'clock_hold_cases.json').read_text(encoding='utf-8'))


def fake_io():
    files = {}

    def read(path):
        return files.get(path)

    def write(path, text):
        files[path] = text
        return True
    return {'runtime': '/rt', 'read': read, 'write': write}, files


class Shared(unittest.TestCase):
    def test_constant(self):
        self.assertEqual(S.CLOCK_HOLD, CASES['hold'])
        self.assertLess(S.CLOCK_HOLD, S.CLOCK_GRACE)

    def test_steps(self):
        io, files = fake_io()
        for i, c in enumerate(CASES['steps']):
            state = json.loads(files.get('/rt/' + S.STATE) or '{}')
            if c['op'] == 'hold':got = S.clock_hold(io, c['tunnel'], c['profile'], c['now'])
            elif c['op'] == 'rejected':got = S.rejected(state, c['tunnel'], c['now'])
            else:got = S.exhausted(state, c['tunnel'], c['now']) is None
            self.assertEqual(got, c['expect'], (i, c))

    def test_hold_is_no_evidence(self):
        io, files = fake_io()
        S.clock_hold(io, 2066, 'wireguard:12_345', 1000.0)
        state = json.loads(files['/rt/' + S.STATE])
        self.assertEqual(sorted(state), ['clock_hold'])
        self.assertEqual(S.rejections(state, 1000.0), {})

    def test_unwritable_runtime_never_raises(self):
        def boom(*_a):
            raise OSError('ro')
        self.assertFalse(S.clock_hold({'runtime': '/rt', 'read': boom, 'write': boom}, 2066, 'wireguard:12_345', 1000.0))


class Supervisor(unittest.TestCase):
    def test_reject_before_sync_holds_only(self):
        io, files = fake_io()
        pending = {'tunnel_id': 2066, 'change': {'to': 'wireguard:12_345'}}
        pair_auto.server_reject(io, pending, 1000.0, {'skip': True, 'event': S.CLOCK_UNSYNCED, 'note': ''})
        state = json.loads(files['/rt/' + S.STATE])
        self.assertEqual(S.rejected(state, 2066, 1000.0), ['wireguard:12_345'])
        self.assertNotIn('rejected', state)

    def test_other_skips_hold_nothing(self):
        io, files = fake_io()
        pending = {'tunnel_id': 2066, 'change': {'to': 'wireguard:12_345'}}
        pair_auto.server_reject(io, pending, 1000.0, {'skip': True, 'event': S.ACCOUNT_LIMIT})
        pair_auto.server_reject(io, pending, 1000.0, {'skip': True})
        self.assertNotIn('/rt/' + S.STATE, files)

    def test_probe_path_calls_hold(self):
        text = (HERE.parent / 'files/usr/lib/homensai-vpn/pair_auto.py').read_text(encoding='utf-8')
        at = text.index("S.event(io,S.CLOCK_UNSYNCED,tunnel,now,change,row['time']")
        self.assertIn("S.clock_hold(io,tunnel['tunnel_id'],row['to'],now)", text[at:at + 300])
        lua = (HERE.parent / 'files/usr/lib/homensai-vpn/lua/pair.lua').read_text(encoding='utf-8')
        at = lua.index('S.event(io_,S.CLOCK_UNSYNCED,tunnel,now,change,row.time')
        self.assertIn('pcall(S.clock_hold,io_,tunnel.tunnel_id,row.to,now)', lua[at:at + 300])


if __name__ == '__main__':
    unittest.main()
