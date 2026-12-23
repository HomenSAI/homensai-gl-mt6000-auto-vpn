# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-119: the move to the reserve PROVIDER waits RESERVE_HS_WAIT s for the handshake (the first Proton server of the MT6000 test
had 40 % loss, its handshake did not grow within 10 s and the move was rolled back); the move back to the primary and every other act keep the setting."""
from pathlib import Path
import sys
import types
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_main  # noqa: E402

App = ov_main.App


def fake(hs_setting=10):
    seen = {}
    f = types.SimpleNamespace(settings={'handshake_wait': hs_setting})
    f.want = lambda m: {'links': []}
    f.save_model = lambda m: None
    f.say = lambda code, fields: code

    def converge(model, desired, kind='apply', fail_closed=True, async_devs=None, hs=None, ready_add=None):
        seen['hs'] = hs
        seen['ready_add'] = ready_add
        return {'phase': 'COMMITTED', 'code': 'X'}
    f.converge = converge
    f.reserve_upped, f._ov, f._ovjob = App.reserve_upped, {}, {}  # a13-149: the kept-up set and the processes to end
    f.reserve_wait_drop = lambda *_a: None  # a13-150: the owner's waiting command (test_ov_fix150)
    f.seen = seen
    return f


FULL = {'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1'], 'reserve': {'members': ['t4'], 'keep': ['t4']}}], 'tunnels': [{'id': 't4', 'dev': 'ovw4'}]}


class ReserveWait(unittest.TestCase):
    def run_move(self, tier, do='tier', setting=10):
        f = fake(setting)
        orig = ov_main.ov_model.switch_tier
        ov_main.ov_model.switch_tier = lambda m, ch, tid: (m, None)
        try:
            App.prov_move(f, FULL, {'do': do, 'tier': tier, 'channel': 'c1', 'tunnel': 't4', 'code': 'VPN-OWN-560'}, {}, 0, {})
        finally:
            ov_main.ov_model.switch_tier = orig
        return f.seen['hs']

    def test_reserve_waits_25(self):
        self.assertEqual(ov_main.RESERVE_HS_WAIT, 25)
        self.assertEqual(self.run_move('reserve'), 25)

    def test_the_reserve_device_is_ready_for_the_wait(self):
        # stand 04.12: a kept reserve whose handshake is older than the wait needs no NEW handshake (VPN-OWN-040 live=false rolled the move back)
        f = fake()
        orig = ov_main.ov_model.switch_tier
        ov_main.ov_model.switch_tier = lambda m, ch, tid: (m, None)
        try:
            App.prov_move(f, FULL, {'do': 'tier', 'tier': 'reserve', 'channel': 'c1', 'tunnel': 't4', 'code': 'VPN-OWN-560'}, {}, 0, {})
            self.assertEqual(f.seen['ready_add'], ['ovw4'])
            App.prov_move(f, FULL, {'do': 'tier', 'tier': 'primary', 'channel': 'c1', 'tunnel': 't1', 'code': 'VPN-OWN-561'}, {}, 0, {})
            self.assertIsNone(f.seen['ready_add'])
        finally:
            ov_main.ov_model.switch_tier = orig

    def test_setting_above_wins(self):
        self.assertEqual(self.run_move('reserve', setting=40), 40)

    def test_back_to_primary_and_keep_use_the_setting(self):
        self.assertIsNone(self.run_move('primary'))
        self.assertIsNone(self.run_move('reserve', do='keep'))


if __name__ == '__main__':
    unittest.main()
