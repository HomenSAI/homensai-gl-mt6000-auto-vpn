"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-40 (Nano round 9, B attempt-pair-return-full-stable): the late recheck of a pair return (native_switch.attempt pair_return=True)
proves the primary with the SAME stability rule as the decider (pair_auto.tick: rescue / priority return = the short check
min(primary_stable, rescue_stable) s over recovery_settings.rescue_settings), not always the full primary_stable, which refused
(SOURCE-NOT-HEALTHY) or delayed a return the decider had already proven. Lua twin: tests/lua/test_auto_transaction.lua (a12-40 block).
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'files/usr/lib/homensai-vpn'))
import native_switch as native  # noqa: E402


class Passed(Exception):
    pass


def selection():
    return {'source': {'id': 's'}, 'target': {'id': 't'}, 'order': ['a', 'b'], 'source_rule': 'a', 'target_rule': 'b',
            'direction': 'first', 'proof_scope': 'router-probed-ipv4'}


class ReturnRecheck(unittest.TestCase):
    def backend(self):
        backend = MagicMock()
        backend.policy.return_value = {'settings': {'recovery_primary_stable': '300', 'recovery_rescue_stable': '10'}}
        backend.attest_policy.return_value = {'verified': True, 'role': 'target', 'kernel_fingerprint': 'a'*64}
        # the primary passed the short check only (as the decider saw it): the full primary_stable would say no
        backend.recovery_ready.side_effect = lambda identifier, settings: settings.get('rescue_return') is True
        return backend

    def run_attempt(self, backend, **extra):
        with patch.object(native, 'key_unaccepted', return_value=None), patch.object(native, 'bind_policy_context'), \
                patch.object(native, 'require_control_revision'), patch.object(native, 'assert_selection'), \
                patch('pair_policy.transition', return_value={'ctx': 1}), patch('pair_policy.desired_order', return_value=['b', 'a']), \
                patch('rtp_boot.assess', side_effect=Passed):
            native.attempt(backend, selection(), 0, False, control_revision=1, pair_destination='source',
                           pair_session_order=['a', 'b'], pair_return=True, **extra)

    def test_rescue_return_rechecks_with_the_short_check(self):
        backend = self.backend()
        with self.assertRaises(Passed):
            self.run_attempt(backend, pair_rescue_check=True)
        settings = backend.recovery_ready.call_args[0][1]
        self.assertTrue(settings.get('rescue_return'))
        self.assertEqual(settings['recovery_primary_stable'], '300', 'fresh policy settings, only the marker added')

    def test_planned_return_keeps_the_full_check(self):
        backend = self.backend()
        with self.assertRaisesRegex(native.Refused, 'SOURCE-NOT-HEALTHY'):
            self.run_attempt(backend)
        self.assertNotIn('rescue_return', backend.recovery_ready.call_args[0][1])

    def test_the_flag_only_with_a_pair_return(self):
        with self.assertRaisesRegex(native.Refused, 'MANUAL-REQUEST-INVALID'):
            native.attempt(MagicMock(), selection(), 0, False, pair_rescue_check=True)
        with self.assertRaisesRegex(native.Refused, 'MANUAL-REQUEST-INVALID'):
            native.attempt(MagicMock(), selection(), 0, False, pair_destination='source', pair_return=True, pair_rescue_check='yes')

    def test_the_decider_passes_its_rule(self):
        python = (HERE.parent/'files/usr/lib/homensai-vpn/pair_auto.py').read_text(encoding='utf-8')
        lua = (HERE.parent/'files/usr/lib/homensai-vpn/lua/pair.lua').read_text(encoding='utf-8')
        self.assertIn("pair_rescue_check=isinstance(ready_settings,dict) and ready_settings.get('rescue_return') is True)", python)
        self.assertIn("pair_rescue_check=type(ready_settings)=='table' and ready_settings.rescue_return==true,", lua)


if __name__ == '__main__':
    unittest.main()
