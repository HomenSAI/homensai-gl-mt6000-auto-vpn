# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-130 judge v2 (owner 07.12: ONE function in its own file, one call; design reviewed with Codex): ov_judge.judge is pure, the daemon
turns its verdict into the probe the controller sees; the controller gets two narrow marks only (nocap, wait_sites).
  J-1  judge(): the rules in order, both twins equal; web_parse / web_script both twins equal
  J-2  the night of 06->07.12: data arrives (11 KB+ / 10 s), handshake fresh, pings silent -> alive/traffic -> no cap, no bridge
  J-3  a real failure: no ping, no data, all six sites failed on the network -> dead at the usual tick
  J-4  unknown while the sites are checked (wait_sites) -> the verdict waits at most WAIT_MAX s, then the old rule
  J-5  a quorum of sites answered -> alive/active = an answer like a ping (the answer window builds)
  J-6  the daemon: the background check (judge_start / judge_collect), the rx window per peer, the carriers first, one result used once"""
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
LIBPY = HERE.parents[1] / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'
LIBLUA = HERE.parents[1] / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'lua'
sys.path.insert(0, str(LIBPY))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_dns  # noqa: E402
import ov_judge  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1') or shutil.which('lua')
EVS = [{'ping': True}, {'ping': False, 'sites': {'ok': 3, 'net': 3, 'asked': 6}},
       {'ping': False, 'rx10': 11000, 'hs_age': 30}, {'ping': False, 'rx10': 500, 'hs_age': 30},
       {'ping': False, 'rx10': 50000, 'hs_age': 200}, {'ping': False, 'rx10': 0, 'sites': {'ok': 0, 'net': 6, 'asked': 6}},
       {'ping': False, 'sites': {'ok': 0, 'net': 3, 'asked': 6}}, {'ping': False}, {'ping': False, 'txnorx': True},
       {'ping': True, 'wan': False}, {'ping': False, 'rx10': 11000, 'hs_age': 30, 'sites': {'ok': 0, 'net': 6, 'asked': 6}},
       {'ping': False, 'rx10': 11000},  # trio 07.12: an unknown handshake age does not veto the data
       {'ping': False, 'sites': {'ok': 0, 'net': 6, 'asked': 6}},
       {'ping': False, 'rx10': 0, 'sites': {'ok': 0, 'net': 5, 'asked': 5}},
       {'rx10': 0, 'sites': {'ok': 1, 'net': 5, 'asked': 6}},
       {'rx10': 0, 'sites': {'ok': 2, 'net': 4, 'asked': 6}},
       {'rx10': 0, 'sites': {'ok': 4, 'net': 2, 'asked': 6}}]
WANT = [['alive', 'active', False, 'ping'], ['alive', 'active', False, 'sites'], ['alive', 'traffic', False, 'traffic'],
        ['unknown', None, True, 'silent'], ['alive', 'traffic', False, 'traffic'], ['dead', None, False, 'sites'],
        ['unknown', None, True, 'silent'], ['unknown', None, True, 'silent'], ['unknown', None, True, 'tx'],
        ['unknown', None, False, 'wan'], ['alive', 'traffic', False, 'traffic'], ['alive', 'traffic', False, 'traffic'],
        ['unknown', None, True, 'silent'], ['unknown', None, True, 'silent'],
        ['unknown', 'partial', False, 'sites-partial'], ['unknown', 'partial', False, 'sites-partial'],
        ['alive', 'active', False, 'sites']]
TEXTS = ['W nmcheck.gnome.org 200\nW firefox-portal-detection.com 204\nW fedoraproject.org 200\n'
         'W cp.cloudflare.com 000\nW captive.apple.com dns\nW www.msftconnecttest.com err',
         '\n'.join('W ' + site[0] + ' 000' for site in ov_judge.SITES),
         'W cp.cloudflare.com 204\n',
         '\n'.join('W ' + site[0] + ' ' + site[2] for site in ov_judge.SITES) + '\nW cp.cloudflare.com 000',
         'W nmcheck.gnome.org 000\nW firefox-portal-detection.com 000\nW fedoraproject.org 503\n'
         'W cp.cloudflare.com dns\nW captive.apple.com body\nW www.msftconnecttest.com err',
         'W nmcheck.gnome.org 200\nW firefox-portal-detection.com 204\nW fedoraproject.org 000\n'
         'W cp.cloudflare.com 000\nW captive.apple.com 000\nW www.msftconnecttest.com 000']
PARSED = [{'ok': 3, 'net': 1, 'asked': 6, 'dns': 1}, {'ok': 0, 'net': 6, 'asked': 6}, None, None,
          {'ok': 0, 'net': 2, 'asked': 6, 'dns': 1}, {'ok': 2, 'net': 4, 'asked': 6}]  # a13-137 F2: + dns (only when > 0)


def cfg():
    import ov_main
    return dict({k: ov_main.SETTINGS[k] for k in ov_main.CTL_KEYS}, bridge='on')


def ticks(n, t1, v1=True):
    return [{'t1': dict(t1), 'v1': {'ok': v1}} for _ in range(n)]


def run_py(model, c, tk):
    st, rows = {}, []
    for i, probes in enumerate(tk):
        act, st = ov_ctl.decide(model, st, json.loads(json.dumps(probes)), i, c, None, {'ovpn_next': {'v1': True}})
        st['ev'] = []
        rows.append([i, act['do'], act.get('code'), [d['code'] for d in act.get('dead_now') or []]])
        st = ov_ctl.prune(st, i, c)
    return rows


def run_lua(model, c, tk):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_judge130.lua'), str(LIBLUA)],
                       input=json.dumps({'model': model, 'cfg': c, 'ticks': tk, 'evs': EVS, 'texts': TEXTS}),
                       capture_output=True, text=True, encoding='utf-8', timeout=120)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def ls(v):
    return [] if v == {} else v


class Judge(unittest.TestCase):
    maxDiff = None

    def lua_run(self, code, payload):
        prefix = 'package.path=' + json.dumps(str(LIBLUA.resolve()).replace('\\', '/') + '/?.lua;') + '..package.path;'
        return subprocess.check_output([LUA, '-e', prefix + code], input=json.dumps(payload),
                                       encoding='utf-8', timeout=20)

    def test_dns_uses_the_carrying_reserve_outside_primary_members(self):
        model = {'channels': [{'role': 'pair', 'active': 't5', 'members': ['t1', 'v1']},
                              {'role': 'lane', 'active': 't6', 'members': ['t6']}],
                 'tunnels': [{'id': 't5', 'dev': 'ovw5', 'active': 's5'},
                             {'id': 't6', 'dev': 'ovw6', 'active': None}],
                 'servers': [{'id': 's5', 'identity': 'i5'}],
                 'identities': [{'id': 'i5', 'dns': ['9.9.9.9']}]}
        expected = 'server=9.9.9.9@ovw5\n'
        self.assertEqual(ov_dns.servers_text(model, ['1.1.1.1']), expected)
        if LUA is not None:
            self.assertEqual(self.lua_run(
                "local m=require('cjson').decode(io.read('*a'));io.write(require('ov_dns').servers_text(m,{'1.1.1.1'}))",
                model), expected)

    def test_dns_cache_is_bounded_and_tied_to_device_and_peer(self):
        host = ov_judge.SITES[0][0]
        text = f'D {host} 9.9.9.9 30\nD unknown.test 1.1.1.1 30\n'
        cache = {'key': 'peer1', 'hosts': ov_judge.dns_learn(text, 100)}
        self.assertEqual(ov_judge.dns_cached(cache, 'peer1', 249), {host: '9.9.9.9'})
        self.assertFalse(ov_judge.dns_cached(cache, 'peer1', 250))
        self.assertFalse(ov_judge.dns_cached(cache, 'peer2', 150))
        self.assertFalse(ov_judge.dns_cached(cache, 'peer1', 99))
        ov_judge.dns_forget('N ' + host, cache, 'peer2')
        self.assertTrue(ov_judge.dns_cached(cache, 'peer1', 150))
        ov_judge.dns_forget('N ' + host, cache, 'peer1')
        self.assertFalse(ov_judge.dns_cached(cache, 'peer1', 150))
        if LUA is not None:
            out = self.lua_run(
                "local C=require('cjson');local J=require('ov_judge');"
                "local e={key='peer1',hosts=J.dns_learn(C.decode(io.read('*a')),100)};"
                "io.write(C.encode({J.dns_cached(e,'peer1',249),J.dns_cached(e,'peer1',250),"
                "J.dns_cached(e,'peer2',150),J.dns_cached(e,'peer1',99)}))", text)
            self.assertEqual(json.loads(out), [{host: '9.9.9.9'}, {}, {}, {}])

    @unittest.skipUnless(os.name == 'posix', 'probe shell fixture needs POSIX')
    def test_cached_address_uses_fresh_https_and_cannot_confirm_death(self):
        cached = {site[0]: '9.9.9.9' for site in ov_judge.SITES}
        script = ov_judge.web_script('ovw5', 5358, cached=cached)
        if LUA is not None:
            self.assertEqual(self.lua_run("local c=require('cjson').decode(io.read('*a'));"
                                         "io.write(require('ov_judge').web_script('ovw5',5358,nil,c))", cached), script)
        with tempfile.TemporaryDirectory() as tmp:
            dig, curl = Path(tmp)/'dig', Path(tmp)/'curl'
            dig.write_text("#!/bin/sh\nprintf '%s\\n' \";; status: $DNS_STATUS, id: 1\"\n", encoding='utf-8')
            replies = '\n'.join(f"*{host}{path}*) printf '%s\\n%s' {shlex.quote(body)} {code};;"
                                for host, path, code, body in ov_judge.SITES)
            curl.write_text("#!/bin/sh\n"
                            "case \"$*\" in *' --interface if!ovw5 '*'https://'*) ;; *) exit 98;; esac\n"
                            "case \"$*\" in *' --insecure '*|*' -k '*) exit 98;; esac\n"
                            "[ \"$CURL_RC\" -eq 0 ] || exit \"$CURL_RC\"\n"
                            "case \"$*\" in\n" + replies + "\n*) exit 99;;\nesac\n", encoding='utf-8')
            for f in (dig, curl):
                f.chmod(0o700)

            def result(status, rc):
                env = dict(os.environ, PATH=tmp + os.pathsep + os.environ['PATH'],
                           DNS_STATUS=status, CURL_RC=str(rc))
                out = subprocess.check_output(['sh', '-s'], input=script, env=env, encoding='utf-8', timeout=10)
                return ov_judge.web_parse(out), ov_judge.dns_learn(out, 100)

            sites, learned = result('REFUSED', 0)
            self.assertEqual(sites, {'asked': 6, 'ok': 6, 'net': 0, 'cache_hits': 6})
            self.assertEqual(ov_judge.judge({'sites': sites, 'rx10': 0})['verdict'], 'alive')
            self.assertFalse(learned)
            for status, rc in (('SERVFAIL', 7), ('SERVFAIL', 60), ('NXDOMAIN', 0), ('NOERROR', 0)):
                sites, learned = result(status, rc)
                self.assertEqual(sites, {'asked': 6, 'ok': 0, 'net': 0, 'dns': 6})  # a13-137 F2: counted as «no address»
                self.assertEqual(ov_judge.judge({'sites': sites, 'rx10': 0})['verdict'], 'unknown')
                self.assertFalse(__import__('ov_online').none_opened(sites))  # ... so never a failure of the readiness map either
                self.assertFalse(learned)

    def test_j1_rules_and_parse(self):
        self.assertEqual([[j['verdict'], j['kind'], j['need_sites'], j['why']] for j in map(ov_judge.judge, EVS)], WANT)
        self.assertEqual([ov_judge.web_parse(t) for t in TEXTS], PARSED)
        s = ov_judge.web_script('ovw1', 5358)
        self.assertEqual(s.count("--interface 'if!ovw1'"), 6)
        self.assertIn("nmcheck.gnome.org/check_network_status.txt", s)
        self.assertNotIn("gstatic.com", s)
        self.assertNotIn('nslookup', s)
        self.assertIsNone(ov_judge.web_script('bad dev', 5358))
        if LUA is not None:
            lo = run_lua(model_owner(10), cfg(), [])
            self.assertEqual([[x[0], None if x[1] is None else x[1], x[2], x[3]] for x in lo['judged']], WANT)
            self.assertEqual([None if p is None else p for p in lo['parsed']], PARSED)
            self.assertEqual(lo['script'], s)

    def scenario(self, t1, n=40):
        model, c = model_owner(10), cfg()
        rows = run_py(model, c, ticks(n, t1))
        if LUA is not None:
            lo = run_lua(model, c, ticks(n, t1))
            self.assertEqual([[r[0], r[1], r[2], ls(r[3])] for r in lo['rows']], rows)
        return rows

    def test_j2_traffic_has_no_cap(self):
        rows = self.scenario({'ok': True, 'passive': True, 'nocap': True}, n=80)
        self.assertFalse(any(r[3] for r in rows), 'data keeps the tunnel alive: no verdict in 80 s')
        self.assertFalse(any(r[1] == 'switch' for r in rows))
        rows = self.scenario({'ok': True, 'passive': True}, n=40)
        self.assertTrue(any(r[3] for r in rows), 'without the judge the old 20 s cap stands')

    def test_j3_real_failure_switches_as_before(self):
        rows = self.scenario({'ok': False}, n=10)
        first = next(r for r in rows if r[3])
        self.assertEqual(first[0], cfg()['fails_needed'] - 1)

    def test_j4_wait_for_the_sites_is_bounded(self):
        rows = self.scenario({'ok': False, 'wait_sites': True}, n=60)
        first = next(r for r in rows if r[3])
        self.assertGreaterEqual(first[0], ov_judge.WAIT_MAX - 1)
        self.assertLessEqual(first[0], ov_judge.WAIT_MAX + cfg()['fails_needed'])
        rows = self.scenario({'ok': False, 'txnorx': True, 'wait_sites': True}, n=60)  # tx without rx only asks sooner
        first = next(r for r in rows if r[3])
        self.assertGreaterEqual(first[0], ov_judge.WAIT_MAX - 1)

    def test_j5_site_answer_is_an_answer(self):
        rows = self.scenario({'ok': True, 'judged': 'sites'}, n=30)
        self.assertFalse(any(r[3] for r in rows))

    def test_j6_daemon(self):
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        ran, said = [], []
        app.say = lambda code, fields=None: said.append(code)
        app.ctx.run = lambda argv, stdin=None, **k: ran.append((argv, stdin)) or (0, '', '')
        items = [('t1', 'ovw1', 1, ['1.1.1.1']), ('t2', 'ovw2', 1, ['1.1.1.1'])]
        info = {'tunnels': {'t1': {'hs_age': 30}, 't2': {'hs_age': 30}}}
        kp = lambda rx1, rx2: {'t1': {'pub': 'P1', 'rx': rx1}, 't2': {'pub': 'P2', 'rx': rx2}}
        pr = {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}
        app.judge_tick(pr, items, info, kp(1000, 1000), 0, False, {'t1', 't2'})
        out = app.judge_tick(pr, items, info, kp(30000, 1000), 6, False, {'t1', 't2'})
        self.assertEqual((out['t1'].get('nocap'), out['t1'].get('passive'), out['t1']['ok']), (True, True, True))  # traffic
        self.assertTrue(out['t2'].get('wait_sites'))  # no data, no check yet: waits
        self.assertEqual(ran[0][0], ['sh', '-s'])
        self.assertIn("if!ovw1", ran[0][1])  # tick 0: both needed a check, one at a time (by name)
        app._jjob.clear()
        out = app.judge_tick(pr, items, info, kp(30000, 1000), 7, False, {'t1', 't2'})
        self.assertIn("if!ovw2", ran[-1][1])  # the NEEDED check of t2 before a diagnostic one of t1 (alive by its traffic)
        path = app._jjob['t2']['path']
        with open(path, 'w') as f:
            f.write(TEXTS[0])
        out = app.judge_tick(pr, items, info, kp(60000, 1000), 8, False, {'t1', 't2'})
        self.assertEqual((out['t2']['ok'], out['t2'].get('judged')), (True, 'sites'))
        self.assertEqual(said, [C('OWN-WEB-CONFIRM-ALIVE')])
        out = app.judge_tick(pr, items, info, kp(90000, 1000), 9, False, {'t1', 't2'})  # trio R4: fresh WEB_FRESH s from its start
        self.assertEqual(out['t2'].get('judged'), 'sites')
        self.assertEqual(said, [C('OWN-WEB-CONFIRM-ALIVE')])  # one record per check
        app._jjob.clear()
        out = app.judge_tick(pr, items, info, kp(90000, 1000), 27.5, False, {'t1', 't2'})  # aged out: unknown, a new check is due
        self.assertNotEqual(out['t2'].get('judged'), 'sites')
        out = app.judge_tick(pr, items, info, kp(90000, 1000), 10, True, {'t1', 't2'})  # no WAN: no verdict, no wait
        self.assertFalse(out['t2'].get('wait_sites'))

    J7 = [  # trio 07.12: one scenario for the Python daemon and the router's Lua daemon (both must give the same)
        {'now': 0, 'rx': [1000, 1000], 'carriers': ['t1', 't2', 'o1'],
         'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}, 'o1': {'ok': True, 'passive': True}}},
        {'now': 6, 'rx': [30000, 1000], 'carriers': ['t1', 't2'], 'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}},
        {'now': 8, 'rx': [30000, 1000], 'carriers': ['t1', 't2'], 'write': {'tid': 't1', 'text': TEXTS[1]},
         'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}},
        {'now': 9, 'rx': [30000, 1000], 'carriers': ['t1', 't2'], 'write': {'tid': 't2', 'text': TEXTS[1]},
         'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': True, 'passive': True, 'gen': 0}}},
        {'now': 10, 'rx': [30000, 1000], 'carriers': ['t1', 't2'], 'wan_down': True,
         'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}},
        {'now': 11, 'rx': [30000, 1000], 'carriers': ['t1', 't2'], 'probes': {'t1': {'ok': True, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}},
        {'now': 12, 'rx': [90000, 1000], 'carriers': ['t2'], 'write': {'tid': 't2', 'text': TEXTS[0]},
         'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}},
        {'now': 13, 'rx': [90000, 1000], 'carriers': ['t2'],
         'probes': {'t1': {'ok': False, 'gen': 0}, 't2': {'ok': False, 'gen': 0}}},
    ]

    def j7_py(self, steps):
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        said, started = [], []

        def capture(line):
            if st.get('fail_log'):
                raise OSError('injected log sink failure')
            said.append(line)

        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=capture)
        app.ctx.run = lambda argv, stdin=None, **k: started.append(stdin) or (0, '', '')
        items = [('t1', 'ovw1', 1, ['1.1.1.1']), ('t2', 'ovw2', 1, ['1.1.1.1']), ('t3', 'ovw3', 1, ['1.1.1.1'])]
        rows = []
        for st in steps:
            del said[:], started[:]
            w = st.get('write')
            if w and w['tid'] in app.__dict__.get('_jjob', {}):
                with open(app._jjob[w['tid']]['path'], 'w') as f:
                    f.write(w['text'])
            kp = {'t1': {'pub': 'P1', 'rx': st['rx'][0]}, 't2': {'pub': 'P2', 'rx': st['rx'][1]}}
            res = app.judge_tick(json.loads(json.dumps(st['probes'])), items, {'tunnels': {'t1': {'hs_age': 30}, 't2': {'hs_age': 30}}},
                                 kp, st['now'], bool(st.get('wan_down')), set(st['carriers']), set(st.get('pair_reserves', [])))
            rows.append({'probes': {t: [p.get('ok') is True, p.get('passive') is True, p.get('nocap') is True, p.get('wait_sites') is True,
                                        p.get('judged')] for t, p in res.items()},
                         'said': list(said) or None, 'started': [s.split('if!')[1][:4] for s in started] or None,
                         'jobs': sorted(app._jjob) or None})
        return rows

    def j7_both(self, steps):
        rows = self.j7_py(steps)
        if LUA is not None:
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
            r = subprocess.run([LUA, str(HERE / 'ov_driver_judge130app.lua'), str(LIBLUA)],
                               input=json.dumps({'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'steps': steps}),
                               capture_output=True, text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), rows)
        return rows

    def test_j7_daemon_twins(self):
        rows = self.j7_both(self.J7)
        D, A = C('OWN-WEB-CONFIRM-DEAD'), C('OWN-WEB-CONFIRM-ALIVE')
        self.assertEqual(rows[0]['probes']['o1'], [True, True, True, False, 'traffic'])  # OpenVPN bytecount = traffic, no cap
        self.assertEqual(rows[0]['started'], ['ovw1'])
        self.assertEqual(rows[1]['probes']['t1'], [True, True, True, False, 'traffic'])
        self.assertTrue(rows[1]['probes']['t2'][3])
        self.assertEqual(rows[2]['probes']['t1'][4], 'traffic')  # 4 x 000 but data arrives: alive (rule 4 before 5), no 707
        self.assertIsNone(rows[2]['said'])
        self.assertEqual(rows[2]['started'], ['ovw2'])
        self.assertEqual(rows[3]['probes']['t2'], [False, False, False, False, 'dead'])  # dead overrides a passive «ok» (Codex F01)
        self.assertEqual(rows[3]['said'], [D + ' tunnel=t2 answered=0 asked=6 net=6 rx_ten=0'])
        self.assertEqual(rows[4]['probes']['t2'], [False, False, False, False, None])  # no WAN: nothing judged, no wait (Lua F03)
        self.assertEqual(rows[5]['probes']['t1'], [True, False, False, False, None])  # the ping answered: untouched
        # not a carrier: data never makes it alive; a13-137 C9: the RX window started anew at the WAN outage (step 10), 1 s of data
        # is no window yet - unknown, the verdict waits for its sites (bounded)
        self.assertEqual(rows[6]['probes']['t1'], [False, False, False, True, None])
        self.assertEqual(rows[6]['said'], [A + ' tunnel=t2 answered=3 asked=6 net=1 rx_ten=-'])  # a13-137 C9: no window since the WAN
        self.assertIsNone(rows[7]['said'])

    def test_j9_log_failure_keeps_the_verdict_and_retries_the_record(self):
        steps = [dict(st, fail_log=st['now'] == 12) for st in self.J7]
        rows = self.j7_both(steps)
        for row in rows[6:]:
            self.assertEqual(row['probes']['t2'], [True, False, False, False, 'sites'])
        self.assertIsNone(rows[6]['said'])
        self.assertTrue(rows[7]['said'][0].startswith(C('OWN-WEB-CONFIRM-ALIVE') + ' '))

    def test_partial_sites_keep_carrier_but_do_not_promote_reserve(self):
        steps = self.J7[:6] + [dict(self.J7[6], write={'tid': 't2', 'text': TEXTS[5]}), self.J7[7]]
        rows = self.j7_both(steps)
        self.assertEqual(rows[6]['probes']['t2'], [True, True, True, False, 'sites-partial'])
        self.assertIsNone(rows[6]['said'])
        steps[6] = dict(steps[6], carriers=['t1'])
        rows = self.j7_both(steps)
        self.assertEqual(rows[6]['probes']['t2'], [False, False, False, True, None])

    def test_pair_reserve_and_active_are_checked_independently(self):
        state = {'rx': [1000, 1000], 'carriers': ['t1'], 'pair_reserves': ['t2'],
                 'probes': {tid: {'ok': False} for tid in ('t1', 't2', 't3')}}
        rows = self.j7_both([dict(state, now=0), dict(state, now=1),
                             dict(state, now=2, write={'tid': 't2', 'text': TEXTS[0]}),
                             dict(state, now=5, write={'tid': 't1', 'text': TEXTS[1]}),
                             dict(state, now=6, wan_down=True)])
        self.assertEqual(rows[0]['started'], ['ovw1', 'ovw2'])
        self.assertEqual(rows[0]['jobs'], ['t1', 't2'])
        self.assertIsNone(rows[1]['started'])
        self.assertEqual(rows[2]['jobs'], ['t1'])
        self.assertEqual(rows[2]['probes']['t1'], [False, False, False, True, None])
        self.assertEqual(rows[2]['probes']['t2'], [True, False, False, False, 'sites'])
        self.assertTrue(rows[2]['said'][0].startswith(C('OWN-WEB-CONFIRM-ALIVE') + ' tunnel=t2 '))
        self.assertEqual(rows[3]['probes']['t1'], [False, False, False, False, 'dead'])
        self.assertEqual(rows[3]['probes']['t2'], [True, False, False, False, 'sites'])
        self.assertTrue(rows[3]['said'][0].startswith(C('OWN-WEB-CONFIRM-DEAD') + ' tunnel=t1 '))
        self.assertIsNone(rows[4]['jobs'])
        self.assertIsNone(rows[4]['started'])
        self.assertEqual(rows[4]['probes']['t2'], [False, False, False, False, None])

    def test_pair_reserve_can_start_while_main_slot_is_busy_and_vice_versa(self):
        state = {'rx': [1000, 1000], 'carriers': ['t1'], 'pair_reserves': ['t2'],
                 'probes': {'t1': {'ok': False}, 't2': {'ok': False}}}
        for answering, first, second in [('t2', 'ovw1', 'ovw2'), ('t1', 'ovw2', 'ovw1')]:
            with self.subTest(answering=answering):
                initial = dict(state['probes'], **{answering: {'ok': True}})
                rows = self.j7_both([dict(state, now=0, probes=initial), dict(state, now=1),
                                     dict(state, now=2, wan_down=True)])
                self.assertEqual(rows[0]['started'], [first])
                self.assertEqual(rows[1]['started'], [second])
                self.assertEqual(rows[1]['jobs'], ['t1', 't2'])
                self.assertIsNone(rows[2]['jobs'])

    def test_j8_fair_queue_and_bounded_wait(self):
        """trio R4 (Codex): a reserve never starves behind a carrier that stays unknown; the daemon bounds wait_sites itself"""
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        started = []
        app.say = lambda code, fields=None: None
        app.ctx.run = lambda argv, stdin=None, **k: started.append(stdin.split('if!')[1][:4]) or (0, '', '')
        items = [('t1', 'ovw1', 1, ['1.1.1.1']), ('t2', 'ovw2', 1, ['1.1.1.1'])]
        kp = {'t1': {'pub': 'P1', 'rx': 1000}, 't2': {'pub': 'P2', 'rx': 1000}}
        waits = []
        for t in range(0, 40, 5):
            app.__dict__.setdefault('_jjob', {}).clear()  # every check ended without a usable answer
            out = app.judge_tick({'t1': {'ok': False, 'gen': t}, 't2': {'ok': False, 'gen': t}}, items, {'tunnels': {}}, kp, t, False, {'t1'})
            waits.append(bool(out['t2'].get('wait_sites')))
        self.assertEqual(started[:4], ['ovw1', 'ovw2', 'ovw1', 'ovw2'])  # alternate: the reserve gets its turn
        self.assertEqual(waits, [True] * 6 + [False] * 2)  # at most WAIT_MAX (30 s) from its first wait, the global gen ignored


if __name__ == '__main__':
    unittest.main()
