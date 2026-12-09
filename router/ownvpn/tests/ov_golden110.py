# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 stage 2 of the owner's golden-rule hunt (owner 30.11: «главное - золотое правило; матрица -> Nano -> Sonnet ->
Opus -> Fable; найти все ошибки, чтобы было надёжно»). Nano wrote two scenario matrices (100 scenarios each, private/fix-a1270/golden-hunt/
parsed-matrix-gr-*.json); this module turns them into EXECUTABLE checks: a data table of scenarios (the merged, de-duplicated matrix, the
riskiest first), every scenario a deterministic event sequence run through the REAL controller by the stateful harness (ov_stateful110.Run:
ov_ctl / ov_ovpn / ov_persist / ov_trans on a 1-s tick) and judged by
  * trace_conform.py (the golden-rule journal checker: G-WG / G-OV / P-ORDER / B-* / T-*) and the direct invariants I-NODIRECT / I-GONE,
  * the checks of this module (CHECKS below): the golden rule as the owner wrote it - G1/G2 every server of the failed protocol once before
    the other protocol (allown), the walk ORDER of the list setting with the wrap (order), G5 a failed server not tried again in the round
    even across a power cut (once_boots), G4 the OpenVPN login gap (pace), the way back only after its stability window (ret_window /
    bb_window), the WAN (nowan), the owner's edits (adduse), and the end state (finalown / recover),
  * the Lua twin: every scenario's controller calls are replayed on the Lua twin (ov_driver_stateful110.lua, same as test_ov_twin110):
    the same action and state after every call.
One scenario table row = one scenario family; every row runs in the variants named by `vary` (carrier WireGuard / OpenVPN, bridge on / off:
the same event sequence translated with own_* / oth_* = the protocol of the carrier / the other one) - the number of runs is the size of
the matrix. A scenario the product fails is listed in KNOWN with its finding and runs as an expected failure (never silently dropped: the
moment it passes the test says so). Default run <= 60 s; HS_TEST_NIGHTLY=1 = longer runs.
Matrix rows of Nano that this harness cannot express are listed in NOT_MODELLED with the reason (candidates for stand tests)."""
import json
import re
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402  (first: it puts the module's py/ on the path)
import ov_ctl  # noqa: E402
import trace_conform as TC  # noqa: E402

NIGHTLY = S.NIGHTLY
RET_AFTER = ov_ctl.CFG['return_after']
BRIDGE_CONFIRM = ov_ctl.CFG['bridge_confirm']
LOGIN_GAP = S.OCFG['login_gap']
FAILED_MEMORY = ov_ctl.CFG['failed_memory']

# -- the scenario table ------------------------------------------------------------------------------------------------------------------
# (id, nano ids (ds = dsflash matrix, gl = glm53 matrix), title, events, vary, options, checks)
#   events: (t, kind, arg) with the translated kinds own_all / oth_all (arg dead|alive), own_dead / own_alive / oth_dead / oth_alive (arg i = the
#           i-th server, 1-based), bridge / order (arg flip = the other value), and the harness kinds as they are (wan_down, powercut, gone,
#           gone_now, add, ov_refuse, cfg, wg_dead s2 ...)
#   vary: cb = both carriers x bridge on/off (4 runs), c = both carriers, bridge off (2), b = carrier WireGuard, bridge on/off (2),
#         cbon = both carriers, bridge on (2), v = carrier OpenVPN, bridge on/off (2), w = WireGuard carrier, bridge off (1), x = the options alone (1)
SCN = []


def sc(sid, nano, title, events, vary='cb', checks=('allown',), **opt):
    SCN.append(dict(id=sid, nano=nano, title=title, events=events, vary=vary, checks=tuple(checks), opt=opt))


# A. the basic walks (G1 / G2: all servers of the protocol once, then the other protocol; G4: never direct)
sc('A01', 'ds M001 M002 M031 M032 gl M001 M002 M076', 'the carrier protocol dies completely, the other lives: every server once, then the other protocol',
   [(30, 'own_all', 'dead')], 'cb', ('allown', 'once_boots'), n=5, m=4, ticks=420)
sc('A02', 'ds M004 gl M040', 'only the carrier server dies: the next server of the same protocol carries, the other protocol is not used for good',
   [(30, 'own_dead', 1)], 'cb', ('finalown', 'once_boots'), n=4, m=3, ticks=420)
sc('A03', 'ds M007 gl M027 M079', 'both protocols all dead: the LAN stays dark (kill switch), no direct, rounds go on',
   [(30, 'own_all', 'dead'), (30, 'oth_all', 'dead')], 'cb', ('once_boots', 'g3'), n=3, m=3, ticks=600)
sc('A04', 'ds M086 gl M027 M028', 'all dead, then the own protocol answers again: the LAN comes back on it',
   [(30, 'own_all', 'dead'), (30, 'oth_all', 'dead'), (300, 'own_alive', 2)], 'cb', ('once_boots', 'g3'), n=3, m=3, ticks=900)
sc('A05', 'ds M087 gl M028', 'all dead, then ONE server of the other protocol answers: the LAN comes back on it',
   [(30, 'own_all', 'dead'), (30, 'oth_all', 'dead'), (300, 'oth_alive', 1)], 'cb', ('once_boots',), n=3, m=3, ticks=900)
sc('A06', 'ds M003 M043 gl M005 M007 M042', 'the carrier stands on the LAST server of the list: the wrap goes to the first one (list order)',
   [(30, 'own_all', 'dead')], 'cb', ('allown', 'order', 'once_boots'), n=5, m=4, ticks=420, start=4, order='list')
sc('A07', 'gl M005 M006 M043 M080', 'the carrier stands on the last server, the order setting is the fastest (no latency data = the list order)',
   [(30, 'own_all', 'dead')], 'cb', ('allown', 'order', 'once_boots'), n=5, m=4, ticks=420, start=4, order='fastest')
sc('A08', 'ds M090 gl M007', 'the carrier stands in the MIDDLE of the list, the walk goes to the end and wraps to the head',
   [(30, 'own_all', 'dead')], 'cb', ('allown', 'order', 'once_boots'), n=6, m=5, ticks=480, start=2, order='list')
sc('A09', 'ds M004 gl M040', 'a list of ONE server of the carrier protocol: one attempt (none: no other server), then the other protocol',
   [(30, 'own_all', 'dead')], 'b', ('allown',), n=1, m=3, ticks=420)
sc('A10', 'ds M042 gl M040', 'a list of ONE OpenVPN host: its single attempt is no walk; then WireGuard',
   [(30, 'own_all', 'dead')], 'v', ('allown',), n=3, m=1, ticks=420, carrier='v1')
sc('A11', 'ds M006 M091 M092 gl M041', 'the OTHER protocol is empty (no OpenVPN profile): the WireGuard walk repeats, the LAN waits dark, no crash',
   [(30, 'wg_all', 'dead')], 'b', ('once_boots',), n=3, m=0, ticks=420)
sc('A12', 'ds M005 gl M094', 'a single server in BOTH protocols, both die',
   [(30, 'own_all', 'dead'), (30, 'oth_all', 'dead')], 'cb', ('once_boots', 'g3'), n=1, m=1, ticks=600)
sc('A13', 'ds M064 gl M064 M082', 'a long list (8 servers / 7 hosts): no budget or time cap ends the walk before every server was tried',
   [(30, 'own_all', 'dead')], 'cb', ('allown', 'once_boots'), n=8, m=7, ticks=NIGHTLY and 1200 or 700)
sc('A14', 'gl M100', 'regression sentinel: ONE server fails - never an attempt at the other protocol while its own servers live',
   [(30, 'own_dead', 1)], 'cb', ('finalown',), n=3, m=3, ticks=420)

# B. a server comes back / flaps during the walk (G5: not tried twice in the round; a live one is taken)
sc('B01', 'ds M008 gl M025', 'a server that failed in this walk answers again before the round ends: not tried again in the same round',
   [(30, 'own_all', 'dead'), (35, 'own_alive', 2)], 'cb', ('once_boots',), n=5, m=4, ticks=420)
sc('B02', 'ds M088 gl M026', 'a flapping server (dead / alive / dead / alive) during the walk',
   [(30, 'own_all', 'dead'), (38, 'own_alive', 2), (44, 'own_dead', 2), (52, 'own_alive', 2)], 'cb', ('once_boots',), n=5, m=4, ticks=420)
sc('B03', 'ds M009 gl M060', 'a server found dead earlier answers again before its turn: it is taken (the live one carries)',
   [(5, 'own_dead', 2), (30, 'own_dead', 1), (33, 'own_alive', 2)], 'cb', ('once_boots',), n=4, m=3, ticks=420)
sc('B04', 'ds M071 gl M025', 'all dead, one server of the carrier protocol comes back in the middle of the walk: it carries',
   [(30, 'own_all', 'dead'), (45, 'own_alive', 3)], 'cb', ('once_boots',), n=5, m=4, ticks=480)
sc('B05', 'gl M060 M061', 'a server answers for one tick and dies again (the probe passes, the tunnel does not)',
   [(30, 'own_all', 'dead'), (36, 'own_alive', 3), (38, 'own_dead', 3)], 'cb', ('once_boots',), n=5, m=4, ticks=420)
sc('B06', 'ds M089 gl M085 M086', 'churn: all dead, one back, dies again, another one of the other protocol back',
   [(30, 'own_all', 'dead'), (30, 'oth_all', 'dead'), (120, 'own_alive', 1), (150, 'own_dead', 1), (200, 'oth_alive', 2)], 'cb',
   ('once_boots',), n=3, m=3, ticks=700)
sc('B07', 'gl M090', 'the sweep: own walk, other protocol dies too, one own server returns, stable',
   [(30, 'own_all', 'dead'), (100, 'oth_all', 'dead'), (250, 'own_alive', 2)], 'cb', ('once_boots',), n=4, m=3, ticks=900)

# C. the owner edits the lists during a walk (G6: a removed / disabled server is never tried)
sc('C01', 'ds M010 M011 gl M016', 'the owner removes the next candidate before the walk reaches it',
   [(25, 'gone', 's2'), (30, 'own_all', 'dead')], 'b', ('allown', 'once_boots'), n=5, m=3, ticks=420, carrier='t1')
sc('C02', 'ds M010 M011 gl M016 M069', 'the owner removes several candidates, only two servers stay',
   [(25, 'gone', 's3'), (26, 'gone', 's4'), (27, 'gone', 's5'), (30, 'wg_all', 'dead')], 'b', ('allown', 'once_boots'), n=5, m=3, ticks=420)
sc('C03', 'ds M012 gl M018', 'the owner ADDS a live server while the walk goes on: tried before the other protocol',
   [(30, 'wg_all', 'dead'), (33, 'add', 's9')], 'b', ('allown', 'adduse', 'once_boots'), n=3, m=3, ticks=420)
sc('C04', 'ds M100 gl M017', 'the owner removes the server the carrier stands on (it answers): never tried again, the carrier leaves it',
   [(30, 'gone_now', 's1')], 'b', ('finalown',), n=4, m=3, ticks=420)
sc('C05', 'gl M017 M070', 'the owner removes the carrier server while the whole protocol is dead',
   [(30, 'wg_all', 'dead'), (31, 'gone_now', 's1')], 'b', ('once_boots',), n=4, m=3, ticks=420)
sc('C06', 'gl M019', 'a removed server is added back (the owner re-enables it) while the walk goes on',
   [(20, 'gone_now', 's3'), (30, 'wg_all', 'dead'), (34, 'add', 's3')], 'b', ('adduse', 'once_boots'), n=4, m=3, ticks=420)
sc('C07', 'ds M010 gl M069', 'the owner removes the carrier server and the next candidate while it walks',
   [(30, 'wg_all', 'dead'), (32, 'gone', 's3'), (32, 'gone_now', 's1')], 'b', ('once_boots',), n=5, m=3, ticks=420)

# D. the owner changes a setting during a walk (the bridge, the order)
sc('D01', 'ds M015 M016 gl M023 M024', 'the bridge setting flips during the walk of the carrier protocol',
   [(30, 'own_all', 'dead'), (40, 'bridge', 'flip')], 'cb', ('allown', 'once_boots'), n=5, m=4, ticks=480)
sc('D02', 'ds M017 M048 gl M023', 'the bridge setting flips twice during the walk (on / off / on)',
   [(30, 'own_all', 'dead'), (36, 'bridge', 'flip'), (44, 'bridge', 'flip')], 'cb', ('allown', 'once_boots'), n=5, m=4, ticks=480)
sc('D03', 'ds M013 M014 gl M053 M054', 'the order setting changes during the walk (list <-> fastest)',
   [(30, 'own_all', 'dead'), (37, 'order', 'flip')], 'cb', ('allown', 'once_boots'), n=6, m=5, ticks=480, order='list')
sc('D04', 'ds M013 gl M053', 'the order setting changes during the walk (fastest -> list)',
   [(30, 'own_all', 'dead'), (37, 'order', 'list')], 'cb', ('allown', 'once_boots'), n=6, m=5, ticks=480, order='fastest')

# E. the WAN (G5: nobody is blamed for the outage; no direct)
sc('E01', 'ds M023 M024 M046 gl M013 M014', 'the WAN goes down in the middle of the walk and comes back',
   [(30, 'own_all', 'dead'), (36, 'wan_down', 20)], 'cb', ('once_boots', 'nowan'), n=5, m=4, ticks=520)
sc('E02', 'gl M067', 'the WAN goes down exactly when the last server of the protocol was tried',
   [(30, 'own_all', 'dead'), (49, 'wan_down', 15)], 'cb', ('once_boots', 'nowan'), n=3, m=3, ticks=520)
sc('E03', 'gl M068 M099', 'short WAN blips during the whole walk',
   [(30, 'own_all', 'dead'), (31, 'wan_down', 4), (41, 'wan_down', 4), (55, 'wan_down', 4)], 'cb', ('once_boots', 'nowan'), n=5, m=4, ticks=520)
sc('E04', 'gl M068', 'a WAN outage with NOTHING dead: no walk, no switch, no attempt',
   [(30, 'wan_down', 40)], 'cb', ('quiet',), n=3, m=3, ticks=300)
sc('E05', 'gl M092', 'the WAN is down 5 minutes during the walk, a server answers when it is back',
   [(30, 'own_all', 'dead'), (36, 'wan_down', 300), (340, 'own_alive', 2)], 'cb', ('once_boots', 'recover', 'nowan'), n=4, m=3, ticks=800)

# F. power cuts (G5 across the cut: the walk memory is on flash; G4: the kill switch at boot)
sc('F01', 'ds M025 gl M010 M012', 'a power cut in the middle of the walk of the carrier protocol',
   [(30, 'own_all', 'dead'), (38, 'powercut', None)], 'cb', ('once_boots',), n=6, m=5, ticks=520)
sc('F02', 'ds M025 gl M012', 'a power cut right when the walk of the protocol ends (159)',
   [(30, 'own_all', 'dead'), (49, 'powercut', None)], 'cb', ('once_boots',), n=4, m=3, ticks=520)
sc('F03', 'ds M027 M065 gl M045 M084', 'a power cut while the LAN is on the other protocol (bridge or the final switch)',
   [(30, 'own_all', 'dead'), (110, 'powercut', None)], 'cb', ('once_boots',), n=4, m=3, ticks=520)
sc('F04', 'ds M026 M047 gl M011 M095', 'a power cut in the middle of an OpenVPN walk with the login pace running',
   [(30, 'ov_all', 'dead'), (75, 'powercut', None)], 'v', ('once_boots',), n=3, m=5, ticks=620, carrier='v1')
sc('F05', 'gl M047 M084', 'two power cuts during one walk',
   [(30, 'own_all', 'dead'), (38, 'powercut', None), (90, 'powercut', None)], 'cb', ('once_boots',), n=8, m=6, ticks=620)
sc('F06', 'ds M028 gl M046 M074', 'a power cut while both protocols are dead, then one server answers',
   [(30, 'own_all', 'dead'), (30, 'oth_all', 'dead'), (100, 'powercut', None), (300, 'own_alive', 2)], 'cb', ('once_boots',),
   n=3, m=3, ticks=800)
sc('F07', 'gl M012', 'a power cut between the protocol stages (the first protocol is exhausted, the other one is being tried)',
   [(30, 'own_all', 'dead'), (30, 'oth_dead', 1), (52, 'powercut', None), (240, 'oth_alive', 1)], 'cb', ('once_boots',), n=3, m=3, ticks=700)

# G. OpenVPN specifics (the account: refusals, the login pace, identical IPs)
sc('G01', 'ds M034 M035 M036 M094 gl M020 M021', 'a host refuses the login (AUTH_FAILED): the next distinct host is tried, no WireGuard before all hosts',
   [(30, 'ov_dead', 1), (30, 'ov_refuse', 1)], 'v', ('finalown', 'once_boots'), n=3, m=4, ticks=700, carrier='v1')
sc('G02', 'ds M030 M098 M099 gl M022 M087', 'EVERY host refuses (account protection): the LAN waits dark or on the bridge, never direct',
   [(30, 'ov_all', 'dead'), (30, 'ov_refuse', 1), (30, 'ov_refuse', 2), (30, 'ov_refuse', 3)], 'v', ('once_boots',),
   n=3, m=3, ticks=NIGHTLY and 1600 or 900, carrier='v1')
sc('G03', 'ds M003 M037 M039 M096 M097 gl M003 M051', 'the login gap between two OpenVPN logins of the account (pace) during a walk',
   [(30, 'own_all', 'dead')], 'v', ('pace', 'ovall', 'once_boots'), n=3, m=6, ticks=NIGHTLY and 1000 or 700, carrier='v1')
sc('G04', 'ds M033 M093 gl M004', 'identical IPs: several profiles of ONE host - the host is tried once per round',
   [(30, 'own_all', 'dead')], 'v', ('pace', 'ovall', 'once_boots'), n=3, m=5, ticks=700, carrier='v1', dup={3: 2, 4: 2})
sc('G05', 'ds M043 gl M042', 'OpenVPN: the carrier stands on the last host, the walk wraps to the first',
   [(30, 'own_all', 'dead')], 'v', ('ovall', 'order', 'once_boots'), n=3, m=5, ticks=700, carrier='v1', start=4, order='list')
sc('G06', 'ds M095 gl M065', 'a refused host and the account pause end, a later round takes the host again',
   [(30, 'ov_all', 'dead'), (30, 'ov_refuse', 1), (400, 'ov_accept', 1), (400, 'ov_alive', 1)], 'v', ('once_boots', 'recover'),
   n=3, m=3, ticks=NIGHTLY and 1800 or 1000, carrier='v1')

# H. the way back (G7: only after the stability window) and the bridge (G4)
sc('H01', 'ds M078 M081 gl M029 M097', 'return to the primary after the carrier answers for the return window (setting return_primary=always)',
   [(30, 'own_all', 'dead'), (150, 'own_all', 'alive')], 'b', ('ret_window', 'recover'), n=3, m=3, ticks=NIGHTLY and 1200 or 900, carrier='t1',
   cfg={'return_primary': 'always'})
sc('H02', 'ds M079 M080 gl M030', 'return to the primary: it flaps inside the window - no early return',
   [(30, 'own_all', 'dead'), (150, 'own_all', 'alive'), (170, 'own_all', 'dead'), (200, 'own_all', 'alive')], 'b', ('ret_window',), n=3, m=3,
   ticks=NIGHTLY and 1200 or 900, carrier='t1', cfg={'return_primary': 'always'})
sc('H03', 'ds M081 gl M031 M008', 'the bridge goes back to the walked tunnel after bridge_confirm of answers (034 bridge=back)',
   [(30, 'own_all', 'dead'), (100, 'own_alive', 3)], 'cbon', ('bb_window', 'once_boots'), n=4, m=3, ticks=520)
sc('H04', 'ds M082 gl M032', 'the bridge way back: the walked tunnel flaps during the confirm window',
   [(30, 'own_all', 'dead'), (100, 'own_alive', 3), (110, 'own_dead', 3), (130, 'own_alive', 3)], 'cbon', ('bb_window', 'once_boots'), n=4, m=3,
   ticks=620)
sc('H05', 'ds M029 gl M033', 'the bridge carrier itself dies while it carries the LAN: never direct',
   [(30, 'own_all', 'dead'), (60, 'oth_all', 'dead')], 'cbon', ('once_boots',), n=4, m=3, ticks=520)
sc('H06', 'ds M072 M073 gl M044', 'both carriers of the pair fail at the same moment (their servers; the others live)',
   [(30, 'own_dead', 1), (30, 'oth_dead', 1)], 'cb', ('recover', 'once_boots'), n=4, m=3, ticks=520)
sc('H07', 'ds M015 gl M008 M024', 'the bridge is switched ON while the walk is dark (the other protocol lives)',
   [(30, 'own_all', 'dead'), (45, 'bridge', 'flip')], 'cb', ('allown', 'once_boots'), n=5, m=4, ticks=480)

# I. the cfg settings of the owner (behaviour follows the settings)
sc('I01', 'ds F3 F4', 'server_first = off (the owner turned the golden rule off): a documented setting, the walk follows it',
   [(30, 'own_all', 'dead')], 'cb', ('once_boots',), n=4, m=3, ticks=420, cfg={'server_first': 'off'}, skip_rules=('P-ORDER',))

# -- what the harness cannot express (candidates for stand tests) -------------------------------------------------------------------------
NOT_MODELLED = {
    'hold country (ds M018-M022 M049 M050 M057 M058, gl M037-M039 M088)': 'the country hold is applied by ov_model.hold_view / hold_track from the owner page '
        'state and the countries of the servers; the harness model has one country (de) and no hold flag. Covered by test_ov_hold / test_ov_hold101 (pure calls); '
        'the walk-order consequence is a stand test',
    'lanes (ds M051-M077 M083-M085, gl M034-M036 M055-M057 M084 M093 M098)': 'covered by ov_lane110.LaneRun (run by test_ov_golden110.Lanes) where decide_lanes takes the pure state (the '
        'lane walk in the pair-free model); the interplay with the executor (shared host, pace across channels) needs the daemon -> stand',
    'ovpn_refuse 111 / 113 codes (ds M035 M036, gl M021)': 'the harness feeds ov_ovpn.auth_failed (the account pause); the code 111 vs 113 is chosen from '
        'the executor logs (ov_ovrun) -> test_ov_ovacct',
    'owner disables / removes an OpenVPN host mid-walk (ds M044 M045, gl M089 M096)': 'the harness has no event that edits the OpenVPN profile list under a running '
        'executor (ov_main own_gone of the executor host); the pure side is pinned by test_ov_hold101 / test_ov_a82',
    'flash write failure / corrupted walk-memory file / clock not synced / nft fallback / mode file unreadable (gl M048-M050 M072-M075)': 'storage, clock '
        'and kernel faults of the daemon; the pure restore of a corrupted file is test_ov_persist96, the rest is the stand',
    'ds M095 (30-min skip expiry), gl M047 (walk memory older than a day)': 'needs > 1800 s of simulated time per scenario (the nightly mode runs them: HS_TEST_NIGHTLY=1)',
    'DNS / HTTPS through the tunnel fails (gl M062), probe passes but handshake fails (gl M061 = B05 approximates)': 'the harness probe is one boolean per tunnel',
    'two lanes + the pair failing at once with a shared host (ds M076 M077, gl M057 M058 M059)': 'host sharing is decided by the executor of the daemon (stand)',
}

# -- the checks -----------------------------------------------------------------------------------------------------------------------


def _ev(run):
    return [p for p in (TC.parse_line(ln) for ln in run.journal) if p is not None]


def _other(c):
    return 'v1' if c == 't1' else 't1'


def _move_time(run, ev):
    """the time of the first FINAL move of the channel from the carrier to the other protocol (034, no bridge field), None if none"""
    c, o = run.spec['carrier'], _other(run.spec['carrier'])
    for t, code, f, _ in ev:
        if code == 'VPN-OWN-034' and f.get('from') == c and f.get('to') == o and 'bridge' not in f:
            return t
    return None


def chk_allown(run, ev):
    """G1 / G2: the channel moves to the other protocol (final move) only after EVERY server of the carrier's protocol except the one it stood on
    was attempted (distinct OpenVPN hosts once)"""
    sp = run.spec
    mt = _move_time(run, ev)
    if mt is None:
        return []
    c = sp['carrier']
    st = sp.get('start') or 0
    if c == 't1':
        n = sp['n']
        removed = set(run.gone)
        need = {run.ids[i] for i in range(n)} - {run.ids[st % n]} - removed
        got = {x[2] for x in run.attempts if x[1] == 't1' and x[0] <= mt}
        # a server the owner added is needed only when it was added before the move
        added = {e[2] for e in sp['events'] if e[1] == 'add' and e[0] <= mt}
        need |= added
    else:
        m = sp['m']
        hosts = [h['host'] for h in run.ent['servers']]
        need = set(hosts) - {hosts[st % m]}
        got = {x[2] for x in run.attempts if x[1] == 'v1' and x[0] <= mt}
    miss = need - got
    return ['G1/G2: the channel moved to the other protocol at %.0f but %s of the carrier protocol were never attempted (%d of %d tried: %s)'
            % (mt, sorted(miss), len(need & got), len(need), sorted(got))] if miss else []


def chk_finalown(run, ev):
    """the end state: the channel stands on its own protocol's live tunnel (a live server of it was there all the time)"""
    t = run.timeline[-1]
    c = run.spec['carrier']
    return [] if (t[1] == c and t[2]) else ['end state: carrier %s ok=%s, expected %s answering' % (t[1], t[2], c)]


def chk_recover(run, ev):
    t = run.timeline[-1]
    return [] if t[2] else ['end state: carrier %s does not answer (a server of a protocol answers since the last event)' % t[1]]


def chk_pace(run, ev):
    """the login gap of the account: two OpenVPN attempts are at least login_gap s apart"""
    ts = sorted(x[0] for x in run.attempts if x[1] == 'v1')
    return ['G4/pace: OpenVPN attempts at %.0f and %.0f are %.0f s apart (< login_gap %d)' % (a, b, b - a, LOGIN_GAP)
            for a, b in zip(ts, ts[1:]) if b - a < LOGIN_GAP - 0.001][:2]


def chk_ovall(run, ev):
    """G1 for OpenVPN: before the channel moves to WireGuard (final move) every distinct host was attempted once"""
    sp = run.spec
    mt = _move_time(run, ev)
    if sp['carrier'] != 'v1' or mt is None:
        return []
    hosts = {h['host'] for h in run.ent['servers']} - {run.ent['servers'][(sp.get('start') or 0) % sp['m']]['host']}
    got = {x[2] for x in run.attempts if x[1] == 'v1' and x[0] <= mt}
    return ['G1: moved to WireGuard at %.0f, hosts never attempted: %s' % (mt, sorted(hosts - got))] if hosts - got else []


def chk_order(run, ev):
    """the walk order of the first round: the list successors of the carrier's server with the wrap (no latency data -> the same for fastest)"""
    sp = run.spec
    c = sp['carrier']
    st = sp.get('start') or 0
    end = None
    for t, code, f, _ in ev:
        if code == 'VPN-OWN-159' and f.get('tunnel') == c:
            end = t
            break
    if c == 't1':
        exp = [run.ids[(st + k) % sp['n']] for k in range(1, sp['n'])]
        got = [x[2] for x in run.attempts if x[1] == 't1' and (end is None or x[0] < end)]
    else:
        hosts = [h['host'] for h in run.ent['servers']]
        exp = []
        for k in range(1, sp['m']):
            h = hosts[(st + k) % sp['m']] if sp.get('order') == 'list' else hosts[(k - 1) if (k - 1) < (st % sp['m']) else k]
            if h not in exp and h != hosts[st % sp['m']]:
                exp.append(h)
        got = [x[2] for x in run.attempts if x[1] == 'v1' and (end is None or x[0] < end)]
    got = got[:len(exp)]
    return ['order: the first round tried %s, the list order after %s with the wrap is %s' % (got, st, exp[:len(got)])] if got != exp[:len(got)] else []


def chk_once_boots(run, ev):
    """G5 ACROSS A POWER CUT (trace_conform starts every boot with an unknown state): a server that failed in the walk of the carrier's tunnel
    before the cut is not attempted again after the boot before that walk ends (159 / a success) - the walk memory comes back from flash.
    WireGuard: the ROLLED-BACK attempts; OpenVPN: the failed 290 lines. (Inside one boot the same rule is trace_conform's G-WG / G-OV; a dead
    RESERVE tunnel is repaired in rounds that are not logged - only the tunnel that carries the channel is judged.)"""
    out = []
    cuts = sorted(float(m.group(1)) for m in (re.search(r'boot b\d+ at ([\d.]+)', ln) for ln in run.journal if ln.startswith('# power cut')) if m)
    tl = {int(x[0]): x for x in run.timeline}
    failed = {'t1': {}, 'v1': {}}
    # a walk end (159) is logged AFTER the attempt line of the same tick that already opens the next round: the end counts first
    for t, code, f, _ in sorted(ev, key=lambda x: (x[0], 0 if x[1] == 'VPN-OWN-159' else 1)):
        tun = f.get('tunnel')
        if code == 'VPN-OWN-159' and tun in failed:
            failed[tun] = {}
        elif code == 'VPN-OWN-034' and f.get('to') in failed:
            failed[f['to']] = {}
        elif (code == 'VPN-OWN-012' and tun == 't1' and f.get('server')) or (code == 'VPN-OWN-290' and tun == 'v1'):
            key = f.get('server') if tun == 't1' else f.get('addr', '')
            if code == 'VPN-OWN-012' and f.get('phase') != 'ROLLED-BACK':
                if f.get('async') != 'true':
                    failed['t1'] = {}
                continue
            if code == 'VPN-OWN-290' and f.get('ok') != 'false':
                failed['v1'] = {}
                continue
            t0 = failed[tun].get(key)
            carrier = (tl.get(int(t)) or (0, None))[1]
            if t0 is not None and t - t0 < FAILED_MEMORY and any(t0 < c <= t for c in cuts) and carrier == tun:
                out.append('G5: %s attempted again at %.0f after the power cut, it failed at %.0f in the same round' % (key, t, t0))
            failed[tun][key] = t
    return out[:3]


def chk_g3(run, ev):
    """G3 (owner: a new round only when every server of BOTH protocols was tried): after the carrier's first walk end (159) the carrier's channel
    does not start a SECOND round on the carrier's protocol before the other protocol's servers were tried once (they were all dead and untried)"""
    c = run.spec['carrier']
    o = _other(c)
    t159 = next((t for t, code, f, _ in ev if code == 'VPN-OWN-159' and f.get('tunnel') == c), None)
    if t159 is None:
        return []
    r2 = next((x for x in run.attempts if x[1] == c and x[0] >= t159), None)
    o1 = next((x for x in run.attempts if x[1] == o), None)
    if r2 is None or (o1 is not None and o1[0] <= r2[0]):
        return []
    return ['G3: the carrier %s starts round 2 (%s at %.0f, the walk ended at %.0f) before ANY server of %s was tried (first attempt there: %s)'
            % (c, r2[2], r2[0], t159, o, o1 and '%.0f' % o1[0])]


def chk_adduse(run, ev):
    """G1 / G6: a server the owner added before the walk of the protocol ended is attempted before the other protocol is taken for good"""
    out = []
    c = run.spec['carrier']
    end = None
    for t, code, f, _ in ev:
        if (code == 'VPN-OWN-159' and f.get('tunnel') == c) or (code == 'VPN-OWN-034' and f.get('from') == c and 'bridge' not in f):
            end = t
            break
    for t0, k, sid in run.spec['events']:
        if k == 'add' and end is not None and t0 < end:
            if not any(x[1] == 't1' and x[2] == sid and x[0] <= end + 1 for x in run.attempts):
                out.append('G1: %s added at %d was never attempted before the walk ended at %.0f (attempts %s)'
                           % (sid, t0, end, [x[2] for x in run.attempts if x[1] == 't1' and x[0] <= end + 1]))
    return out


def chk_ret_window(run, ev):
    """G7: the move back to the primary (034 to t1 from v1, no bridge field) only after the primary answered return_after s without a break"""
    out = []
    tl = {int(x[0]): x for x in run.timeline}
    for t, code, f, _ in ev:
        if code == 'VPN-OWN-034' and f.get('to') == 't1' and f.get('from') == 'v1' and 'bridge' not in f:
            prev = tl.get(int(t) - 1)
            if prev is None or not prev[4]:
                continue  # an emergency move (the carrier was dead), not the return
            lo = [tl[k][3] for k in range(int(t - RET_AFTER), int(t)) if k in tl]
            if not lo or not all(lo):
                out.append('G7: returned to the primary at %.0f but it did not answer all of the last %d s' % (t, RET_AFTER))
    return out


def chk_bb_window(run, ev):
    """G7 / B: 034 bridge=back to the walked tunnel only after it answered bridge_confirm s without a break"""
    out = []
    tl = {int(x[0]): x for x in run.timeline}
    for t, code, f, _ in ev:
        if code == 'VPN-OWN-034' and f.get('bridge') == 'back':
            idx = 3 if f.get('to') == 't1' else 4
            lo = [tl[k][idx] for k in range(int(t - BRIDGE_CONFIRM), int(t)) if k in tl]
            if not lo or not all(lo):
                out.append('G7: bridge back to %s at %.0f but it did not answer all of the last %d s' % (f.get('to'), t, BRIDGE_CONFIRM))
    return out


def chk_nowan(run, ev):
    """the WAN outage: no attempt is made while the WAN is down (after the 5-s verdict grace)"""
    out = []
    for t0, k, arg in run.spec['events']:
        if k == 'wan_down':
            for t, tun, sid in run.attempts:
                if t0 + 5 < t < t0 + arg:
                    out.append('G5: attempt %s %s at %.0f inside the WAN outage %d..%d' % (tun, sid, t, t0, t0 + arg))
    return out[:3]


def chk_quiet(run, ev):
    """nothing is dead: no attempt, no dead verdict, no move, no bridge"""
    bad = [x for x in ev if x[1] in ('VPN-OWN-054', 'VPN-OWN-062', 'VPN-OWN-092', 'VPN-OWN-175', 'VPN-OWN-034', 'VPN-OWN-159')]
    return ['quiet: %s' % bad[0][3]] if bad or run.attempts else []


CHECKS = {'allown': chk_allown, 'finalown': chk_finalown, 'recover': chk_recover, 'pace': chk_pace, 'ovall': chk_ovall, 'order': chk_order,
          'once_boots': chk_once_boots, 'g3': chk_g3, 'adduse': chk_adduse, 'ret_window': chk_ret_window, 'bb_window': chk_bb_window, 'nowan': chk_nowan,
          'quiet': chk_quiet}

# the scenarios the product FAILS (finding, filled after the run; see STAGE2-SONNET.ru.md): {run id: why}
KNOWN = {
    # N1 (CONFIRMED, high; Nano ctl1 dsflash F1 + F7, glm X1): decide() calls first_step() with fresh_only=False BEFORE the dead other protocol's
    # untried servers (loop at ov_ctl.py:1511): walk_pick's fallback (ov_ctl.py:588-589, a server already failed) starts round 2 of the carrier's
    # channel right after its 159 - the whole other protocol stays untried (G3). Sequence: both protocols die at 30 s, carrier WireGuard
    # (golden3: N1 is fixed in integ/a12-110 by GR-110 of fix/a12-110-bridgeend - A03 / A04 are normal runs now)
    # N2 (CONFIRMED, medium, found by this harness): the owner removes the server the carrier's tunnel stands on while the tunnel is dead:
    # repair() restarts the tunnel (VPN-OWN-065) = a handshake with the removed server (ov_ctl.py:1175: the restart has no _gone / removal check)
    # (golden3: N2 fixed - repair() never restarts a tunnel on a removed server; C05 / C07 are normal runs now)
}

# -- the runner -------------------------------------------------------------------------------------------------------------------------
VARIANTS = {'cbon': (('t1', 'on'), ('v1', 'on')), 'cb': (('t1', 'on'), ('t1', 'off'), ('v1', 'on'), ('v1', 'off')), 'c': (('t1', 'off'), ('v1', 'off')), 'b': (('t1', 'on'), ('t1', 'off')),
            'v': (('v1', 'on'), ('v1', 'off')), 'w': (('t1', 'off'),), 'x': (('t1', 'off'),)}


def expand(row, carrier, bridge):
    """the table row of this variant -> a harness spec"""
    if row['opt'].get('carrier') and row['opt']['carrier'] != carrier:
        return None
    own_wg = carrier == 't1'
    cur_bridge, cur_order = bridge, row['opt'].get('order') or 'fastest'
    ev = []
    for t, k, a in row['events']:
        if k in ('own_all', 'oth_all'):
            wg = own_wg if k == 'own_all' else not own_wg
            ev.append([t, 'wg_all' if wg else 'ov_all', a])
        elif k in ('own_dead', 'own_alive', 'oth_dead', 'oth_alive'):
            wg = own_wg if k.startswith('own') else not own_wg
            kind = k.split('_')[1]
            ev.append([t, 'wg_' + kind if wg else 'ov_' + kind, 's%d' % a if wg else a])
        elif k == 'bridge' and a == 'flip':
            cur_bridge = 'off' if cur_bridge == 'on' else 'on'
            ev.append([t, 'bridge', cur_bridge])
        elif k == 'order' and a == 'flip':
            cur_order = 'fastest' if cur_order == 'list' else 'list'
            ev.append([t, 'order', cur_order])
        else:
            ev.append([t, k, a])
    o = row['opt']
    sp = {'seed': row['id'], 'n': o.get('n', 4), 'm': o.get('m', 3), 'ticks': o.get('ticks', 420), 'bridge': bridge, 'carrier': carrier,
          'events': ev}
    for k in ('start', 'order', 'cfg', 'dup'):
        if o.get(k) is not None:
            sp[k] = o[k]
    return sp


def runs():
    out = []
    for row in SCN:
        for carrier, bridge in VARIANTS[row['vary']]:
            sp = expand(row, carrier, bridge)
            if sp is not None:
                out.append(('%s-%s-%s' % (row['id'], 'wg' if carrier == 't1' else 'ov', bridge), row, sp))
    return out


RUNS = runs()


def run_one(rid, row, sp, twin=True):
    """-> (problems, run): the findings of the trace checker + invariants + the row's checks (+ the Lua twin's first difference)"""
    r = S.Run(sp, record=bool(twin and S.LUA)).run()
    ev = _ev(r)
    probs = ['%s: %s' % (x['rule'], x['msg']) for x in S.judge(r) if x['rule'] not in row['opt'].get('skip_rules', ())]
    for name in row['checks']:
        probs += ['%s: %s' % (name, m) for m in CHECKS[name](r, ev)]
    if twin and S.LUA:
        d = S.lua_replay(r)
        if d:
            probs.append('TWIN: the Lua twin differs at call %s %s: py=%s lua=%s' % (d['i'], d['fn'], str(d['py'])[:300], str(d['lua'])[:300]))
    return probs, r


SHARDS = 6


def cost(run):
    return run[2]['ticks'] * (1 + run[2]['n'] // 4)


def shard(k):
    """the runs of shard k (0..SHARDS-1): greedy by cost, deterministic - the six test modules run in parallel processes (ov_parallel)"""
    loads = [0] * SHARDS
    out = [[] for _ in range(SHARDS)]
    for r in sorted(RUNS, key=lambda r: (-cost(r), r[0])):
        j = loads.index(min(loads))
        loads[j] += cost(r)
        out[j].append(r)
    return sorted(out[k], key=lambda r: r[0])


def make_class(name, k):
    """-> a unittest class with one test per run of shard k; the runs in KNOWN are expected failures (never silently dropped)"""
    ns = {'maxDiff': None}

    def mk(rid, row, sp):
        def t(self):
            probs, r = run_one(rid, row, sp)
            self.assertEqual(probs, [], '%s %s\nspec: %s\njournal:\n%s' % (rid, row['title'], json.dumps(sp), '\n'.join(r.journal[-60:])))
        t.__doc__ = '%s [%s] %s' % (rid, row['nano'], row['title'])
        return unittest.expectedFailure(t) if rid in KNOWN else t
    for rid, row, sp in shard(k):
        ns['test_%s' % rid.replace('-', '_')] = mk(rid, row, sp)
    return type(name, (unittest.TestCase,), ns)


def known_still_fail():
    """KNOWN runs that PASS now would be reported by unittest as «unexpected success»; this lists the ids for the message of the matrix test"""
    return sorted(KNOWN)
