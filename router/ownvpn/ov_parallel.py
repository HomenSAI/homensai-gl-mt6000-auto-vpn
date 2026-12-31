# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Parallel full gate of the own VPN module. Called by run_tests.sh when OV_JOBS != 1. Same module list, same pass rule as the serial run.

Safety rules (a module can never be lost): the expected test ids come from a unittest discovery of the SAME module list in this
process; every worker must exit 0, write its JSON verdict, and report exactly the expected ids of its module with no fail/error;
a module that fails to import, crashes, is killed or reports a different id set fails the gate. Exit 0 only if all hold.
Env: OV_JOBS (default CPUs-1, min 1; 1 = run_tests.sh runs the old serial command), OV_IDS_OUT (write the sorted discovered ids there),
OV_TIMES (write per-module seconds there; ov_times.json next to this file is used to start the slow modules first)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, 'tests')
# the old serial order; the slow ones are started first (ov_times.json) so that the longest module does not start last
MODULES = ('test_ov_core test_ov_f1 test_ov_f2 test_ov_f3 test_ov_a test_ov_g test_ov_g2 test_ov_g3 test_ov_b1 test_ov_b4 test_ov_b5 test_ov_codex '
           'test_ov_l test_ov_fable test_ov_opus test_ov_s test_ov_w test_ov_x test_ov_x2 test_ov_p test_ov_b72 test_ov_c72 test_ov_d72 '
           'test_ov_e72 test_ov_e72w test_ov_f6 test_ov_m72 test_ov_stops test_ov_n73 test_ov_rank test_ov_warmrank test_ov_pace test_ov_lane_addr test_ov_ovacct test_ov_indep test_ov_srv test_ov_ctl80 test_ov_f80 test_ov_fable80 test_ov_gatelists test_ov_trans test_ov_a82 test_ov_a82m test_ov_hold test_ov_bridge82 '
           'test_ov_logins test_ov_devfollow115 test_ov_follow127 test_ov_judge130 test_ov_fix162 test_ov_fix164 test_ov_wg_counter136 test_ov_core137 test_ov_fix155 test_ov_fix156 test_ov_fix157 test_ov_fix158 test_ov_neuro test_ov_neurod test_ov_neurostick test_ov_council161 test_ov_lane155 test_ov_state137 test_ov_online137 test_ov_online137_inv test_ov_online142 test_ov_ovnone142 test_ov_carried143 test_ov_take145 test_ov_loss145 test_ov_codex148 test_ov_fix150 test_ov_fix151 test_ov_fix152 test_ov_fix153 test_ov_fix154 test_ov_onecore152 test_ov_fix149 test_ov_lnote143 test_ov_switch137 test_ov_routing137 test_ov_fix137 test_ov_ownerwalk131 test_ov_core83 test_ov_glfull84 test_ov_small84 test_ov_dnsct85 test_ov_ids85 test_ov_enable86 test_ov_lanes86 test_ov_lane87 test_ov_acct88 test_ov_fable89 test_ov_wait91 test_ov_lane92 test_ov_c9_91 test_ov_ui94 test_ov_ui95 test_ov_golden95 test_ov_ovgolden95b test_ov_persist96 test_ov_ui96 test_ov_merge96 test_ov_core97 test_ov_sec97 test_ov_tg97 test_ov_return97 test_ov_s01 test_ov_core98 test_ov_return98 test_ov_fix100 test_ov_hold101 test_ov_enable102 test_ov_cold102 test_ov_fix103 test_ov_flash103 test_ov_fix104 test_ov_fix105 test_ov_fix106 test_ov_fix107 test_ov_ret107 test_ov_guest107 test_ov_probe107 test_ov_usb107 test_ov_usb109 test_ov_fsck110 test_ov_stick110 test_ov_fw108 test_ov_tg108 test_ov_trace110 test_ov_stateful110 test_ov_twin110 test_ov_mut110 test_ov_bridgeend110 test_ov_a110 test_ov_news110 test_ov_golden110 test_ov_golden110b test_ov_golden110c test_ov_golden110d test_ov_golden110e test_ov_golden110f test_ov_gfind110 test_ov_glog111 test_ov_wear111 test_ov_outage112 test_ov_fable110 test_ov_seeds112 test_ov_estim111 test_ov_acct111 test_ov_ovimp111 test_ov_glui111 test_ov_stick111 test_ov_shadow111 test_ov_fix111 test_ov_prov111 test_ov_stateful111 test_ov_stateful111b test_ov_stateful111c test_ov_golden111 test_ov_twin111 test_ov_provd111 test_ov_fable111 test_ov_provtick111 test_ov_reserveui111 test_ov_ovprobe111 test_ov_probewalk111 test_ov_probe111 test_ov_probe111b test_ov_probe111c test_ov_probe111d test_ov_probeguard111 test_ov_sec111 test_ov_nanohigh111 test_ov_lanespare111 test_ov_sessgap111 test_ov_onesess111 test_ov_mt6000fit111 test_ov_fable6_111 test_ov_nordkeys111 test_ov_netlog111 test_ov_nordpool111 test_ov_walkfix111 test_ov_indicators111 test_ov_serverlist_e2e111 test_ov_dnswd111 test_ov_svc111 test_ov_rsvready111 test_ov_loss112 test_ov_tline test_ov_traffic117 test_ov_journal119 test_ov_transreset119 test_ov_reserverank119 test_ov_reservewait119 test_ov_variants119 test_ov_prefer120 test_ov_variants122 test_ov_variants122_engine test_ov_review123 test_ov_servernow123 test_ov_cold123').split()  # a12-112 outage: outage112 = the OpenVPN fail hold 180 s + the outage guard (I-OUTAGE); fable110 = the Fable stage-4 reproducers (F1-F4 fixed, F5-F7 expectedFailure -> -111); seeds112 = the larger seed set of the stateful harness (gate 11-100 + 6 long runs; nightly 1-3000 + 5000-5600)  # a12-110 golden: golden110..f = the 204 golden scenario runs (pair + lane, ov_golden110.py / ov_lane110.py, both twins); gfind110 = the stage-2 golden-hunt reproducers  # a12-110 news: news110 = the news line and the update check (ov_news, both twins; only through our VPN, VPN-OWN-495..497)  # a12-110: bridgeend110 = K110-1 (an OpenVPN member's bridge end says 159 bridge=end), K110-3 (a lane's walk end before its 034), GR-110 (WireGuard's 2nd round never before the other protocol's untried hosts); trace110 = trace validation of the real stand journals (trace_conform.py, fixtures/traces); stateful110 = the seeded stateful random test + the Lua twin replay + metamorphic relations (ov_stateful110.py; HS_TEST_NIGHTLY=1 = the long mode); twin110 = those random runs replayed on the Lua twin  # a12-110: trace110 = trace validation of the real stand journals (trace_conform.py, fixtures/traces); stateful110 = the seeded stateful random test + the Lua twin replay + metamorphic relations (ov_stateful110.py; HS_TEST_NIGHTLY=1 = the long mode); twin110 = those random runs replayed on the Lua twin  # -110 mut: mut110 = the tests that kill the surviving mutants of ov_ctl / ov_trans (method #5); a12-108 fw: fw108 = the firmware upgrade (the pre-upgrade return, the boot compatibility check VPN-OWN-465..469, 480)  # a12-107 usb: usb107 = the logs on a USB stick (ov_usb, both twins); a12-107 guest: guest107 = every network of the router on its own path in the own-VPN mode (VPN-OWN-410..412); # a12-107: fix107 = stand -105 E4: the overlay read-only after a power cut - GL's lower-layer files never renamed, the read-only flash degraded mode (VPN-OWN-388/389); a12-106: fix106 = stand -105 power cuts in transitions: the boot of an enable cut before GL was touched, no route wait under the hold, the watch raises sooner; a12-104: fix104 = stand -102 bridge on: the daemon crash loop at the WG handshake kick (a quote in an argv of sh -c), the argv refusal VPN-OWN-383; a12-103 flash: flash103 = the durable write helper, the transition journal on flash (ov_tlog), the boot of an interrupted transition; a12-103: fix103 = the boot never waits for a lane handshake, the cold-window edge (Nano cold102); a12-102: cold102 = stand -101 c3: the cold WAN window, the restart of a gone device; a12-101: hold101 = stand -99 G-02: the raise of GL's VPN during the hold never restarts a GL client that makes progress; a12-100: fix100 = stand -99 findings (the settle of the check «GL before = after», the WG handshake kick, the [тест] mark); a12-98: core98 = META-CRITIC-96 (b) core: adopt-stale restart, glcool re-read, A-04/A-06, AR-09/19/20/06/07, O-1, o6 leave; a12-97: return97 = return to GL -> enable again (A1/A2/C1/C2, fresh tunnels); tg97 = Telegram in the own-VPN mode (egress, notices, summary) + the watchdog rearm / crash loop; sec97 = security review of -96 SEC-01 lane DNS spoofing + SEC-02 OpenVPN push; core97 = critic CRITIC-96-A A-01..A-08 + Nano X5; a12-96: merge96 = OG2-06/07 + the lane episode of n95og2b; ui96 = off_boot / off-result / hold_finish; persist96 = the walk memory on flash; a12-95: ovgolden95b = one walk episode source; a12-91: wait91 = the executor's «no candidate, only the account's gap» is a wait; a12-88: acct88 = the account check of its own account + the executor's episode (stand -86 golden off); a12-87: lane87 = the golden rule of a lane (stand -86 c9); a12-82: test_ov_logins test_ov_prov111 test_ov_stateful111 test_ov_stateful111b test_ov_stateful111c test_ov_golden111 test_ov_twin111 test_ov_provd111 test_ov_prov111 test_ov_stateful111 test_ov_stateful111b test_ov_stateful111c test_ov_golden111 test_ov_twin111 test_ov_provd111 = the OpenVPN login rules of the account; a12-83: core83 = the review -82 fixes; a12-84: glfull84 = GL's VPN off completely; small84 = stand -83 findings 2-5


def serial_modules():
    """The module list of the serial command in run_tests.sh (OV_JOBS=1 branch); None if it cannot be found."""
    import re
    try:
        with open(os.path.join(HERE, 'run_tests.sh'), encoding='utf-8') as f:
            txt = f.read()
    except OSError:
        return None
    m = re.search(r'unittest -v ((?:test_ov_\w+ ?)+)', txt)
    return m.group(1).split() if m else None


def list_mismatch():
    """Self-check: the parallel MODULES and the serial list of run_tests.sh must be the same set (no module may drop out of either)."""
    ser = serial_modules()
    if ser is None:
        return ['run_tests.sh: serial module list not found']
    a, b = set(MODULES), set(ser)
    out = ['in run_tests.sh serial list only: ' + m for m in sorted(b - a)] + ['in ov_parallel.py MODULES only: ' + m for m in sorted(a - b)]
    if len(ser) != len(b) or len(MODULES) != len(a):
        out.append('duplicate module in a list')
    return out


def affected(files):
    """Developer helper (NOT the gate): changed files -> test modules, or None = unsure -> the full run."""
    import re
    mods = set()
    prod = []
    prod_t = []
    for f in files:
        f = f.replace(chr(92), '/')
        b = os.path.basename(f)
        if '/ownvpn/tests/' in '/' + f or f.startswith('tests/'):
            m = re.match(r'(?:test_ov_(\w+)\.py|gen_ov_cases_?(\w*)\.py|ov_cases_?(\w*)\.json|ov_driver_?(\w*)\.lua)$', b)
            if not m:
                return None  # a shared helper (ov_emu.py, lua/, fixtures, ovpn_lab ...)
            key = next(g for g in m.groups() if g is not None)
            cand = [x for x in MODULES if x == 'test_ov_' + (key or 'core')]
            if not cand and key[:-1:] and re.search(r'[b2w]$', key):
                cand = [x for x in MODULES if x == 'test_ov_' + key[:-1]]
            if not cand:
                return None
            mods.add(cand[0])
            if not b.startswith('test_ov_'):
                prod_t.append(os.path.splitext(b)[0])  # also every test module that names this data/driver file
        elif '/homensai-ov/' in f and f.endswith(('.lua', '.py')):
            prod.append(os.path.splitext(b)[0])
        elif f.endswith(('.md', '.txt')):
            continue  # documentation does not change test outcomes
        else:
            return None
    texts = {}
    for m in MODULES:
        t = ''
        for n in os.listdir(TESTS):
            k = m[len('test_ov_'):]
            mine = (n == m + '.py' or n == 'gen_ov_cases_' + k + '.py' or n == 'ov_driver_' + k + '.lua' or
                    (n.startswith('ov_driver_' + k) and n.endswith('.lua') and n[len('ov_driver_' + k):-4] in ('b', '2', 'w', '')) or
                    (k == 'core' and n in ('ov_driver.lua', 'gen_ov_cases.py')))
            if mine:
                with open(os.path.join(TESTS, n), encoding='utf-8', errors='replace') as fh:
                    t += fh.read()
        texts[m] = t
    for stem in prod_t:
        with_t = [m for m in MODULES if stem in open(os.path.join(TESTS, m + '.py'), encoding='utf-8', errors='replace').read()]
        mods.update(with_t)
    for stem in prod:
        hit = [m for m in MODULES if stem in texts[m]]
        if not hit or len(hit) > 12:
            return None
        mods.update(hit)
    return [m for m in MODULES if m in mods] or None


def ids_of(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from ids_of(t)
        else:
            yield t.id()


def discover():
    sys.path.insert(0, TESTS)
    os.chdir(TESTS)
    exp, bad = {}, []
    for m in MODULES:
        ids = list(ids_of(unittest.defaultTestLoader.loadTestsFromName(m)))
        if not ids or any(i.startswith('unittest.loader._FailedTest') for i in ids):
            bad.append(m)
        exp[m] = ids
    return exp, bad


def run_one(m, tmproot):
    d = os.path.join(tmproot, m)
    os.makedirs(d)
    out = os.path.join(d, 'verdict.json')
    env = dict(os.environ, TMPDIR=d, PYTHONDONTWRITEBYTECODE='1')
    t0 = time.monotonic()
    p = subprocess.run([sys.executable, os.path.join(TESTS, 'ov_pworker.py'), m, out], cwd=TESTS, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, errors='replace')
    return m, p.returncode, p.stdout, out, time.monotonic() - t0


def main():
    global MODULES
    subset = False
    mm = list_mismatch()
    if mm:
        print('GATE FAIL: module lists of run_tests.sh and ov_parallel.py differ:')
        for x in mm:
            print('  ' + x)
        return 1
    if len(sys.argv) > 1 and sys.argv[1] == '--affected':
        sel = affected(sys.argv[2:])
        print('NOT A GATE: run_affected.sh is a developer shortcut; the gate is run_tests.sh (full list)')
        if sel is None:
            print('affected: unsure or nothing mapped -> the FULL run')
        else:
            print('affected modules (%d of %d): %s' % (len(sel), len(MODULES), ' '.join(sel)))
            MODULES, subset = sel, True
    jobs = int(os.environ.get('OV_JOBS') or max(1, (os.cpu_count() or 2) - 1))
    exp, bad = discover()
    total_exp = sum(len(v) for v in exp.values())
    try:
        with open(os.path.join(HERE, 'ov_times.json')) as f:
            w = json.load(f)
    except (OSError, ValueError):
        w = {}
    order = sorted(MODULES, key=lambda m: -w.get(m, 0))
    problems = ['%s: import/discovery failure or no tests' % m for m in bad]
    ran = skipped = 0
    times = {}
    with tempfile.TemporaryDirectory(prefix='ovp-') as root, ThreadPoolExecutor(max_workers=jobs) as ex:
        for m, rc, log, out, dt in ex.map(lambda x: run_one(x, root), order):
            times[m] = dt
            why, sk = None, 0
            try:
                with open(out) as f:
                    v = json.load(f)
            except (OSError, ValueError):
                v, why = None, 'no verdict (worker crashed or was killed, rc=%s)' % rc
            if v is not None:
                if rc != 0 or not v['ok']:
                    why = 'failed (rc=%s)' % rc
                elif sorted(v['ids']) != sorted(exp[m]) or v['ran'] != len(exp[m]):
                    why = 'test ids differ from discovery (%d run, %d expected)' % (v['ran'], len(exp[m]))
                ran += v['ran']
                sk = sum(1 for s in v['ids'].values() if s == 'skip')
                skipped += sk
            print('%-14s %-5s %4d tests, %d skipped, %5.1fs' % (m, 'FAIL' if why else 'ok', len(exp[m]), sk, dt), flush=True)
            if why:
                problems.append('%s: %s' % (m, why))
                print('----- full output of %s -----\n%s----- end %s -----' % (m, log, m), flush=True)
    if os.environ.get('OV_IDS_OUT'):
        with open(os.environ['OV_IDS_OUT'], 'w') as f:
            f.write('\n'.join(sorted(i for ids in exp.values() for i in ids)) + '\n')
    if os.environ.get('OV_TIMES'):
        with open(os.environ['OV_TIMES'], 'w') as f:
            json.dump({k: round(v, 1) for k, v in times.items()}, f, indent=1)
    if ran != total_exp:
        problems.append('total %d tests ran, discovery expects %d' % (ran, total_exp))
    print('TOTAL: ran %d / discovered %d, skipped %d (skipped = not passed), jobs %d' % (ran, total_exp, skipped, jobs))
    if problems:
        print('%s FAILED' % ('SUBSET' if subset else 'GATE') + ':\n  ' + '\n  '.join(problems))
        return 1
    print('SUBSET OK - NOT A GATE (run run_tests.sh before a commit)' if subset else 'GATE OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
