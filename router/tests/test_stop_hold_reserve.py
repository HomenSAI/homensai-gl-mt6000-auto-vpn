# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Fix 09.11.2026 (MT3000 2.1.0-alpha11): an owner Stop on the reserve under recovery_return_policy hold_reserve left the
pair session HELD for ever (pair_hold_reason never left a working reserve for the Stop's reason PAIR-STOPPED): settings
were refused CONFIG-STOP-AUTO-FIRST, Start TRANSACTION-IN-PROGRESS / PAIR-RECOVERY-REQUIRED, the return request never
reached its handler, a reboot did not help. hold_reserve is a rule of the RUNNING automation: the cleanup of a session the
owner stopped (pair_auto.owner_stop) returns as under healthy_primary, to a primary proven ready, verified by the rollback;
a primary not ready keeps the reserve under VPN-only until it is (K8). Shared cases tests/stop_hold_reserve_cases.json; the
fault-matrix scenarios (Stop on the reserve x hold_reserve x primary healthy/dead x power cut mid-cleanup) run on BOTH
supervisors (tests/trace_driver.py, tests/lua/trace_driver.lua). Lua twin of the unit cases: tests/lua/test_stop_hold_reserve.lua.
"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE))
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
from recovery_settings import normalized  # noqa: E402

CASES = json.loads((HERE / 'stop_hold_reserve_cases.json').read_text(encoding='utf-8'))
NONTERMINAL = ('STARTING', 'RUNNING', 'STOPPING', 'HELD')


class HoldReason(unittest.TestCase):
    def test_shared_cases(self):
        journal = {'source': 'primary', 'target': 'reserve', 'before': ['a', 'b'], 'after': ['b', 'a'], 'hash': 'h' * 64}
        context = {'primary_order': ['a', 'b'], 'session_order': ['a', 'b']}
        for case in CASES['hold_reason']:
            with self.subTest(case=case['name']):
                backend = MagicMock()
                backend.recovery_ready.side_effect = lambda identifier, settings: case['ready']
                recovery = normalized({'recovery_return_policy': case['policy']})
                with patch('pair_policy.role', return_value='source'):
                    held = native.pair_hold_reason(backend, journal, ['b', 'a'], context, case['reason'], ['a', 'b'], {}, recovery,
                                                   case['owner_stop'])
                self.assertEqual(held, case['expect'], case['name'])

    def test_owner_stop_is_the_request_or_a_newer_stop_latch(self):
        self.assertTrue(pair.owner_stop({}, 'f' * 32))
        with patch.object(pair, 'owner_stopped', return_value=True):
            self.assertTrue(pair.owner_stop({}))
        with patch.object(pair, 'owner_stopped', return_value=False):
            self.assertFalse(pair.owner_stop({}))
        with patch.object(pair, 'owner_stopped', side_effect=OSError('flash')):
            self.assertFalse(pair.owner_stop({}), 'an unreadable latch is no Stop (the hold stays: fail-closed)')

    def test_the_legacy_single_switch_journal_follows_the_same_rule(self):
        """finish_committed without a pair context: hold_reserve pins a working reserve, but not after the owner's Stop."""
        backend = MagicMock()
        backend.order.return_value = (['b', 'a'], 'h' * 64)
        backend.policy.return_value = {'settings': {'recovery_return_policy': 'hold_reserve'}}
        backend.health.return_value = True
        backend.recovery_ready.return_value = True
        journal = {'source': 'primary', 'target': 'reserve', 'before': ['a', 'b'], 'after': ['b', 'a'], 'hash': 'h' * 64, 'phase': 'COMMITTED'}
        with patch.object(native, 'bind_policy_context'), patch('pair_policy.metadata', return_value=None), \
                patch.object(native, 'rollback') as rollback, patch.object(native, 'journal_write'), patch.object(native, 'publish'):
            held = dict(journal)
            self.assertFalse(native.finish_committed(backend, held, 'PAIR-STOPPED'))
            self.assertEqual((held['phase'], held['reason']), ('HELD-ON-RESERVE', 'OPERATOR-HOLD-RESERVE'))
            rollback.assert_not_called()
            self.assertTrue(native.finish_committed(backend, dict(journal), 'PAIR-STOPPED', owner_stop=True))
            rollback.assert_called_once()


class Scenarios(unittest.TestCase):
    """The fault matrix on both supervisors (Lua when lua5.1 is present)."""

    def test_shared_scenarios_on_both_supervisors(self):
        from test_trace_fixes import run_both
        for case in CASES['scenarios']:
            with self.subTest(case=case['name']):
                out = run_both(case['events'])
                for runtime, steps in out.items():
                    label = '%s [%s]' % (case['name'], runtime)
                    self.assertEqual([row['end'] for row in steps if row['end'] == 'DOWN' and row['event'] not in ('power', 'crash')], [],
                                     label + ': the supervisor died')
                    for key, value in case['final'].items():
                        self.assertEqual(steps[-1]['obs'][key], value, '%s: final %s' % (label, key))
                    if case.get('vpn_only'):
                        for index, row in enumerate(steps):
                            if row['event'] == 'power':
                                continue      # the cut itself: RAM and nft lost, the recovery follows (accepted recovery-window)
                            obs = row['obs']
                            self.assertFalse(obs['guard'] == 'none' and (obs['kern'] == 'R' or obs['sess'] in NONTERMINAL),
                                             '%s: row %d %s: %s/%s without the guard' % (label, index, row['event'], obs['sess'], obs['kern']))
                if 'lua' in out:
                    for key in case['final']:
                        self.assertEqual(out['python'][-1]['obs'][key], out['lua'][-1]['obs'][key], '%s: parity %s' % (case['name'], key))


if __name__ == '__main__':
    unittest.main()
