# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 test method #8 (TEST-METHODS-RESEARCH-110, owner 30.11 «найти методы тестирования ... и этими методами
протестировать наше приложение»): TRACE VALIDATION - the real event journals of the stand are replayed against the product's own rules
(trace_conform.py). In the gate (no network, a clean checkout): the sanitised real traces of tests/fixtures/traces + known-bad canaries.
  TR-1  every rule of the checker FIRES on its known-bad trace and stays silent on the good twin (a judge that cannot fail proves nothing)
  TR-2  the real fixture traces give EXACTLY the pinned findings (each classified: product / logging / historical, fixed in a later
        version) - a new finding or a vanished one fails the gate until it is classified
  TR-3  K110-2 (product, logging - found by TR-2 in the -109 / -86 journals): ov_trans counts every VPN-OWN-012 line of an OpenVPN member
        as a tried server, also the lines that are NO attempt (live=wait / live=false: a held host VPN-OWN-127, the unclean pause
        VPN-OWN-126) and never the real host attempts VPN-OWN-290 - while the code text of 290 says «a wait for the login pause and a held
        host are no attempt ... the result of the whole transition is VPN-OWN-203 (tried)». Minimal reproducer on ov_trans (both twins);
        expectedFailure until the product is fixed (an unexpected success then fails the gate: drop the decorator)
  NIGHTLY (HS_TEST_NIGHTLY=1 + HS_TRACE_CORPUS=<dir or file list separated by os.pathsep>): the full private corpus (the stand's
        runs/*.jsonl windows, evidence-*/ journals); fails on a finding that is not in KNOWN_CORPUS (a new violation of a rule)."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_trans  # noqa: E402
import trace_conform as TC  # noqa: E402

LUA = shutil.which('lua5.1')
FIX = HERE / 'fixtures' / 'traces'

# TR-2: the findings of the real fixtures (file, rule, severity, line) and what they are (checked by hand 30.11.2026 against the code text
# and the product sources; the classification goes to the coordinator's report)
PINNED = {
    # -109 (current): K110-2 - tried counts the 012 live=wait line of v2 (VPN-OWN-126, no attempt): 9 lines, 8 real attempts
    ('real-c9-109.trace', 'T-REAL', 'logging', 129): 'K110-2',
    # -109: K110-3 - a lane's walk end is never logged: c2 walked all 9 servers of t2, then moved to v2 with no 159 / 073 line
    ('real-c9-109.trace', 'P-ORDER', 'logging', 149): 'K110-3',
    # -109: K110-4 - tried misses the OpenVPN host attempt (290 n=4 ok=true of v2 = the target) - 290 is never counted by ov_trans
    ('real-c9-109.trace', 'T-REAL', 'logging', 150): 'K110-4',
    # -90 (historical, fixed in -91 core: the account check no longer pauses a lane walk): t2 retried s15/s16 after VPN-OWN-095
    ('real-c9-90.trace', 'G-WG', 'product', 74): 'H-91', ('real-c9-90.trace', 'G-WG', 'product', 107): 'H-91',
    ('real-c9-90.trace', 'G-WG', 'product', 139): 'H-91', ('real-c9-90.trace', 'G-WG', 'product', 168): 'H-91',
    ('real-c9-90.trace', 'G-WG', 'product', 199): 'H-91', ('real-c9-90.trace', 'G-WG', 'product', 246): 'H-91',
    ('real-c9-90.trace', 'G-WG', 'product', 249): 'H-91', ('real-c9-90.trace', 'G-WG', 'product', 267): 'H-91',
    ('real-c9-90.trace', 'G-WG', 'product', 270): 'H-91',
    ('real-c9-90.trace', 'P-ORDER', 'logging', 274): 'K110-3',
    # -90 / -86 (historical, fixed in -95 golden95: an OpenVPN carrier's untried hosts first, the account pause ends the walk with 159)
    ('real-c9-90.trace', 'P-ORDER', 'product', 9): 'H-95',
    ('real-golden-off-86.trace', 'P-ORDER', 'product', 57): 'H-95',
    # -86: K110-2 again - tried=34 counts 11 lines «012 tunnel=v1 live=false code=VPN-OWN-127» (held hosts, no attempt)
    ('real-golden-off-86.trace', 'T-REAL', 'logging', 58): 'K110-2',
}

# NIGHTLY: the findings of the private corpus as of 30.11.2026 (basename, rule, line) - classified in the report of a12-110
KNOWN_CORPUS = {
    ('events.log.uptime9349-0717.txt', 'T-REAL', 499), ('events.log.uptime9349-0717.txt', 'P-ORDER', 572),
    ('events.log.uptime9349-0717.txt', 'T-REAL', 573), ('eventslog-golden-off-86.txt', 'P-ORDER', 238),
    ('eventslog-golden-off-86.txt', 'T-REAL', 239), ('eventslog-c9-90.txt', 'P-ORDER', 57), ('eventslog-c9-90.txt', 'P-ORDER', 431),
    ('lua-20261124T190024.events.log', 'G-WG', 37), ('lua-20261124T190024.events.log', 'G-WG', 57),
    ('lua-20261124T190024.events.log', 'G-WG', 77),
}
KNOWN_CORPUS_FILES = {'eventslog-c9-90.txt', 'lua-20261124T190024.events.log'}  # historical (-90, lab -72d): every G-WG there is known


def lines(*xs):
    return [x for x in xs]


# TR-1: (rule, bad trace, good twin). Each bad trace breaks exactly one rule of the product; the good twin is the lawful variant.
CANARIES = [
    ('G-WG',
     lines('10.0 VPN-OWN-062 tunnel=t1', '11.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK',
           '17.0 VPN-OWN-012 tunnel=t1 server=s3 phase=ROLLED-BACK', '23.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK'),
     lines('10.0 VPN-OWN-062 tunnel=t1', '11.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK',
           '17.0 VPN-OWN-012 tunnel=t1 server=s3 phase=ROLLED-BACK', '23.0 VPN-OWN-159 tried=3 tunnel=t1',
           '23.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK')),
    ('G-WG',  # the server it died on, again inside the walk
     lines('5.0 VPN-OWN-012 tunnel=t1 server=s1 phase=COMMITTED', '10.0 VPN-OWN-062 tunnel=t1',
           '11.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK', '17.0 VPN-OWN-012 tunnel=t1 server=s1 phase=ROLLED-BACK'),
     lines('5.0 VPN-OWN-012 tunnel=t1 server=s1 phase=COMMITTED', '10.0 VPN-OWN-062 tunnel=t1',
           '11.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK', '17.0 VPN-OWN-012 tunnel=t1 server=s3 phase=COMMITTED')),
    ('G-OV',
     lines('10.0 VPN-OWN-290 addr=192.0.2.1:1194/udp n=1 ok=false server=h1 tunnel=v1',
           '30.0 VPN-OWN-290 addr=192.0.2.2:1194/udp n=2 ok=false server=h2 tunnel=v1',
           '50.0 VPN-OWN-290 addr=192.0.2.1:1194/udp n=3 ok=false server=h3 tunnel=v1'),
     lines('10.0 VPN-OWN-290 addr=192.0.2.1:1194/udp n=1 ok=false server=h1 tunnel=v1',
           '30.0 VPN-OWN-290 addr=192.0.2.2:1194/udp n=2 ok=false server=h2 tunnel=v1', '31.0 VPN-OWN-159 tried=2 tunnel=v1',
           '50.0 VPN-OWN-290 addr=192.0.2.1:1194/udp n=3 ok=false server=h3 tunnel=v1')),
    ('LOG-N',
     lines('10.0 VPN-OWN-290 addr=192.0.2.1:1194/udp n=1 ok=false server=h1 tunnel=v1',
           '30.0 VPN-OWN-290 addr=192.0.2.2:1194/udp n=3 ok=false server=h2 tunnel=v1'),
     lines('10.0 VPN-OWN-290 addr=192.0.2.1:1194/udp n=1 ok=false server=h1 tunnel=v1',
           '30.0 VPN-OWN-290 addr=192.0.2.2:1194/udp n=2 ok=false server=h2 tunnel=v1')),
    ('P-ORDER',
     lines('5.0 VPN-OWN-034 channel=c1 to=t1 from=v1 phase=COMMITTED', '10.0 VPN-OWN-062 tunnel=t1',
           '11.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK', '18.0 VPN-OWN-034 channel=c1 to=v1 from=t1 phase=COMMITTED'),
     lines('5.0 VPN-OWN-034 channel=c1 to=t1 from=v1 phase=COMMITTED', '10.0 VPN-OWN-062 tunnel=t1',
           '11.0 VPN-OWN-012 tunnel=t1 server=s2 phase=ROLLED-BACK', '17.0 VPN-OWN-159 tried=2 tunnel=t1',
           '18.0 VPN-OWN-034 channel=c1 to=v1 from=t1 phase=COMMITTED')),
    ('B-OFF',
     lines('1.0 product-settings {"bridge":"off"}', '10.0 VPN-OWN-062 tunnel=t1',
           '10.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start'),
     lines('1.0 product-settings {"bridge":"on"}', '10.0 VPN-OWN-062 tunnel=t1',
           '10.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start')),
    ('B-PAIR',
     lines('10.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start',
           '50.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start'),
     lines('10.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start',
           '40.0 VPN-OWN-034 channel=c1 to=t1 from=v1 phase=COMMITTED bridge=back',
           '50.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start')),
    ('S-DEAD',
     lines('10.0 VPN-OWN-054 tunnel=v1', '10.2 VPN-OWN-034 channel=c1 to=v1 from=t1 phase=COMMITTED'),
     lines('10.0 VPN-OWN-054 tunnel=v2', '10.2 VPN-OWN-034 channel=c1 to=v1 from=t1 phase=COMMITTED')),
    ('T-KIND',
     lines('10.0 VPN-OWN-203 kind=bridge-start channel=c1 from=t1 from_server=s1 to=v1 to_server=h1 proto=wg/ovpn seconds=1.0 tried=0 '
           'bridge=1 wan=0 leave=0 again=0'),
     lines('10.0 VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start',
           '10.0 VPN-OWN-203 kind=bridge-start channel=c1 from=t1 from_server=s1 to=v1 to_server=h1 proto=wg/ovpn seconds=1.0 tried=0 '
           'bridge=1 wan=0 leave=0 again=0')),
    ('T-SEC',
     lines('10.0 VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s1 to=t1 to_server=s2 proto=wg/wg seconds=99.0 tried=0 '
           'bridge=0 wan=0 leave=0 again=0'),
     lines('10.0 VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s1 to=t1 to_server=s2 proto=wg/wg seconds=9.0 tried=0 '
           'bridge=0 wan=0 leave=0 again=0')),
    ('T-TRIED',
     lines('50.0 VPN-OWN-149 tunnel=t1 server=s5 seconds=1', '100.0 VPN-OWN-062 tunnel=t1', '101.0 VPN-OWN-012 tunnel=t1 server=s2 phase=COMMITTED',
           '102.0 VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s1 to=t1 to_server=s2 proto=wg/wg seconds=2.0 tried=3 '
           'bridge=0 wan=0 leave=0 again=0'),
     lines('50.0 VPN-OWN-149 tunnel=t1 server=s5 seconds=1', '100.0 VPN-OWN-062 tunnel=t1', '101.0 VPN-OWN-012 tunnel=t1 server=s2 phase=COMMITTED',
           '102.0 VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s1 to=t1 to_server=s2 proto=wg/wg seconds=2.0 tried=1 '
           'bridge=0 wan=0 leave=0 again=0')),
    ('T-REAL',
     lines('50.0 VPN-OWN-149 tunnel=t1 server=s5 seconds=1', '100.0 VPN-OWN-054 tunnel=v1', '101.0 VPN-OWN-012 tunnel=v1 live=false ovpn=true code=VPN-OWN-127', '101.2 VPN-OWN-012 tunnel=v1 live=false ovpn=true code=VPN-OWN-127',
           '101.5 VPN-OWN-290 addr=192.0.2.2:1194/udp n=1 ok=true server=h2 tunnel=v1',
           '102.0 VPN-OWN-203 kind=server-change channel=c1 from=v1 from_server=h1 to=v1 to_server=h2 proto=ovpn/ovpn seconds=2.0 tried=2 '
           'bridge=0 wan=0 leave=0 again=0'),
     lines('50.0 VPN-OWN-149 tunnel=t1 server=s5 seconds=1', '100.0 VPN-OWN-054 tunnel=v1', '101.0 VPN-OWN-012 tunnel=v1 live=pending ovpn=true async=true',
           '101.5 VPN-OWN-290 addr=192.0.2.2:1194/udp n=1 ok=true server=h2 tunnel=v1',
           '102.0 VPN-OWN-203 kind=server-change channel=c1 from=v1 from_server=h1 to=v1 to_server=h2 proto=ovpn/ovpn seconds=2.0 tried=1 '
           'bridge=0 wan=0 leave=0 again=0')),
    ('U-ORDER',
     lines('10.0 VPN-OWN-492 after=5 was=VPN-OWN-397 dev=/dev/sda1'),
     lines('5.0 VPN-OWN-397 dev=/dev/sda1 where=write', '10.0 VPN-OWN-396 dev=/dev/sda1 fs=exfat free=1',
           '10.0 VPN-OWN-492 after=5 was=VPN-OWN-397 dev=/dev/sda1')),
    ('H-ORDER',
     lines('10.0 VPN-OWN-195 channel=c2 country=de minutes=5 to=nl'),
     lines('5.0 VPN-OWN-194 channel=c2 country=de', '10.0 VPN-OWN-195 channel=c2 country=de minutes=5 to=nl',
           '20.0 VPN-OWN-196 channel=c2 country=de')),
]


class TraceValidation(unittest.TestCase):
    maxDiff = None

    def test_tr1_every_rule_fires_on_its_canary(self):
        covered = set()
        for rule, bad, good in CANARIES:
            got_bad = [x['rule'] for x in TC.check_lines('canary-' + rule, bad)[0]]
            got_good = [(x['rule'], x['msg']) for x in TC.check_lines('good-' + rule, good)[0]]
            self.assertIn(rule, got_bad, 'the judge %s does not fail on its known-bad trace: %s' % (rule, bad))
            self.assertEqual(got_good, [], 'the judge %s fails on the lawful twin' % rule)
            covered.add(rule)
        rules = {'G-WG', 'G-OV', 'LOG-N', 'P-ORDER', 'B-OFF', 'B-PAIR', 'S-DEAD', 'T-KIND', 'T-SEC', 'T-TRIED', 'T-REAL', 'U-ORDER',
                 'H-ORDER'}
        self.assertEqual(covered, rules)

    def test_tr2_real_fixture_traces_give_the_pinned_findings(self):
        found, files, events = TC.check_path(str(FIX))
        self.assertGreaterEqual(files, 6)
        self.assertGreater(events, 700)
        got = {(os.path.basename(x['file']), x['rule'], x['sev'], x['line']) for x in found}
        new = sorted(got - set(PINNED))
        gone = sorted(set(PINNED) - got)
        self.assertEqual((new, gone), ([], []), 'new findings must be classified (PINNED), vanished ones removed:\n%s' % json.dumps(
            [x for x in found if (os.path.basename(x['file']), x['rule'], x['sev'], x['line']) in set(new)], indent=1, ensure_ascii=False))

    def test_tr2_fixture_traces_are_sanitised(self):
        """only event lines (and the bridge setting) are in the fixtures: no keys, logins, tokens, LAN addresses or the router name"""
        bad = ('password', 'private_key', 'PrivateKey', 'token', 'login=', 'user=', 'auth=', 'dir=', 'host=', 'addresses=', 'GL-MT')
        for p in sorted(FIX.iterdir()):
            for n, ln in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
                if ln.startswith('#'):
                    continue
                self.assertTrue(TC.LINE.match(ln) or TC.SETTINGS.match(ln), '%s:%d not an event line' % (p.name, n))
                for b in bad:
                    self.assertNotIn(b, ln, '%s:%d' % (p.name, n))

    def test_tr2_checker_is_quiet_on_the_lawful_real_traces(self):
        """the -79 rounds after the walk end, the -109 mode off / on with a bridge at boot, the -107 bridge: no finding"""
        for name in ('real-rounds-79.trace', 'real-toggle82-109.trace', 'real-bridge-107.trace'):
            found = TC.check_path(str(FIX / name))[0]
            self.assertEqual(found, [], name)

    @unittest.skipUnless(os.environ.get('HS_TEST_NIGHTLY') == '1' and os.environ.get('HS_TRACE_CORPUS'),
                         'nightly: HS_TEST_NIGHTLY=1 HS_TRACE_CORPUS=<the private stand journals>')
    def test_nightly_private_corpus(self):
        found, files, events = [], 0, 0
        for p in os.environ['HS_TRACE_CORPUS'].split(os.pathsep):
            if p:
                f, a, b = TC.check_path(p)
                found += f
                files += a
                events += b
        new = [x for x in found if (os.path.basename(x['file'].split('#')[0]), x['rule'], x['line']) not in KNOWN_CORPUS
               and not (os.path.basename(x['file']) in KNOWN_CORPUS_FILES and x['rule'] == 'G-WG')]
        print('NIGHTLY TRACES: %d files, %d events, %d findings, %d new' % (files, events, len(found), len(new)))
        self.assertEqual(new, [])


def _feed_k110_2():
    """the minimal reproducer of K110-2 (Python): the pair c1 rides v1 (OpenVPN); v1 dies; the executor says two held hosts
    (012 live=false code=VPN-OWN-127: no attempt), tries ONE host (290) that answers; the switch to t1 ... -> 203 tried"""
    s = ov_trans.new()
    view = {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 'v1', 'members': ['t1', 'v1'], 'ok': True}},
            'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}, 'v1': {'server': 'h1', 'proto': 'ovpn'}}}
    ov_trans.observe(s, 0, view)
    recs = []
    recs += ov_trans.feed(s, 10, 10, 'VPN-OWN-054', [['tunnel', 'v1']])
    recs += ov_trans.feed(s, 11, 11, 'VPN-OWN-012', [['tunnel', 'v1'], ['live', False], ['ovpn', True], ['code', 'VPN-OWN-127']])
    recs += ov_trans.feed(s, 12, 12, 'VPN-OWN-012', [['tunnel', 'v1'], ['live', False], ['ovpn', True], ['code', 'VPN-OWN-127']])
    recs += ov_trans.feed(s, 13, 13, 'VPN-OWN-290', [['tunnel', 'v1'], ['server', 'h3'], ['n', 1], ['ok', True]])
    view['tunnels']['v1']['server'] = 'h3'
    recs += ov_trans.observe(s, 24, view)
    return recs


class K110(unittest.TestCase):
    def test_tr3_k110_2_tried_counts_real_attempts_not_wait_lines(self):
        """K110-2: one real attempt (290) and two held hosts (no attempt) -> tried must be 1 (-109 said 2: the two wait lines);
        FIXED in -110 by fix/a12-110-stats-fsck (integration of -110: no longer an expected failure)"""
        recs = _feed_k110_2()
        self.assertEqual([(r['kind'], r['tried']) for r in recs], [('server-change', 1)])

    def test_tr3_k110_2_current_behaviour_pinned(self):
        """-110 (fix/a12-110-stats-fsck; -109 counted the two wait lines = 2): tried = the one real attempt (290), the held hosts
        are no attempts; the record also says it was an OpenVPN attempt"""
        recs = _feed_k110_2()
        self.assertEqual([(r['kind'], r['tried']) for r in recs], [('server-change', 1)])
        self.assertEqual((recs[0].get('tried_wg'), recs[0].get('tried_ovpn')), (0, 1))

    @unittest.skipUnless(LUA, 'lua5.1 missing (the gate image has it)')
    def test_tr3_k110_2_lua_twin_alike(self):
        code = r'''
package.path=arg[1]..'/?.lua;'..package.path
local T=require('ov_trans')
local s=T.new()
local view={wan='up',channels={c1={carrier='v1',members={'t1','v1'},ok=true}},tunnels={t1={server='s1',proto='wg'},v1={server='h1',proto='ovpn'}}}
T.observe(s,0,view)
T.feed(s,10,10,'VPN-OWN-054',{{'tunnel','v1'}})
T.feed(s,11,11,'VPN-OWN-012',{{'tunnel','v1'},{'live',false},{'ovpn',true},{'code','VPN-OWN-127'}})
T.feed(s,12,12,'VPN-OWN-012',{{'tunnel','v1'},{'live',false},{'ovpn',true},{'code','VPN-OWN-127'}})
T.feed(s,13,13,'VPN-OWN-290',{{'tunnel','v1'},{'server','h3'},{'n',1},{'ok',true}})
view.tunnels.v1.server='h3'
local r=T.observe(s,24,view)
print(#r, r[1] and r[1].kind, r[1] and r[1].tried)
'''
        r = subprocess.run([LUA, '-', str(LIBLUA)], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ['1', 'server-change', '1'])  # -110: K110-2 fixed in both twins (-109: 2)


if __name__ == '__main__':
    unittest.main()
