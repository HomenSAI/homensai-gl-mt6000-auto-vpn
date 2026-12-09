# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-91 (stand -88 walk_ovpn_golden83, 10499-10500): the controller ordered a host change of the dead OpenVPN carrier v1;
the executor had no host to start NOW only because the one untried host waited for the account's unclean pause (VPN-OWN-244) - switch()
answered «no candidate» (VPN-OWN-126) without 'wait', and ov_main counted it as a failed attempt (the storm guard, ov_ctl.after(False)).
Now switch() marks that answer 'wait' (+ retry_at), like the refusal of _open: nothing was attempted.          -> SwitchWait
A held host that already had its turn (VPN-OWN-127 only) is no wait: the answer stays a plain «no candidate».   -> NoWait
The executor runs on both twins (ov_driver_small84.lua, op 'walk', answers compared)."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ovpn  # noqa: E402
import test_ov_small84 as W  # noqa: E402

C = ov_codes.code
TLS = W.TLS
GAP = ov_ovpn.CFG['login_gap']


def run(n, steps, waits):
    """-> [answer of every switch] of the Python twin, after checking that the Lua twin answered the same. The product rules (the login
    gap ON; the shared walk harness switches it off)."""
    c = W.case(n, {'wait': waits, 'probe': []}, steps)
    c['cfg'] = {'stops': {}}
    for i, s in enumerate(c['entry']['servers']):
        s.update(proto='udp', port=1194, host='203.0.113.%d' % (20 + i))
    io = W.ov_ovrun.FakeIO(copy.deepcopy(c['script']))
    t = W.ov_ovrun.Tunnel(copy.deepcopy(c['entry']), c['table'], None, c['run'], c['target'], io=io, cfg=copy.deepcopy(c['cfg']),
                          log=lambda code, fields: None)
    got = []
    for now, ep in steps:
        t.ep = ep
        r = t.switch(now)
        got.append({'ok': r.get('ok'), 'code': r.get('code'), 'wait': r.get('wait') is True, 'retry_at': r.get('retry_at')})
    if W.LUA:
        lua = W.lua_case(dict(c, op='walk'))['res']
        norm = [{'ok': x.get('ok'), 'code': x.get('code'), 'wait': x.get('wait') is True, 'retry_at': x.get('retry_at')} for x in lua]
        assert norm == got, 'Lua twin differs:\n%s\n%s' % (norm, got)
    return got


class SwitchWait(unittest.TestCase):
    def test_the_untried_host_waits_for_the_login_gap(self):
        # h1 fails at 1000 (held 30 min); at 1010 h2 (never tried) waits only for the login gap -> a wait, not a failed attempt
        got = run(2, [[1000, 1000], [1010, 1000], [1000 + GAP, 1000]], [TLS, TLS])
        self.assertEqual(got[0]['ok'], False)
        self.assertFalse(got[0]['wait'])  # a real attempt that failed
        self.assertEqual((got[1]['ok'], got[1]['code'], got[1]['wait'], got[1]['retry_at']),
                         (False, C('OWN-OVPN-NO-CANDIDATE'), True, 1000 + GAP))
        self.assertFalse(got[2]['wait'])  # after the gap h2 is attempted


class NoWait(unittest.TestCase):
    def test_every_host_held_after_its_turn_is_no_wait(self):
        # a12-112 (owner 30.11 ~18:50): a failed host is held 180 s now (was 30 min) - the 3rd switch comes while BOTH are still held (h1 until
        # 1180, h2 just failed); after its hold a host is a later round again (test_ov_outage112)
        got = run(2, [[1000, 1000], [1000 + GAP, 1000], [1000 + GAP + 30, 1000]], [TLS, TLS])
        self.assertEqual([x['wait'] for x in got], [False, False, False])
        self.assertEqual((got[2]['ok'], got[2]['code']), (False, C('OWN-OVPN-NO-CANDIDATE')))  # both held: nothing left, no wait


if __name__ == '__main__':
    unittest.main()
