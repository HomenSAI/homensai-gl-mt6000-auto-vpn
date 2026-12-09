"""Execute fixed checks on an extracted, immutable committed source snapshot."""
import argparse
import fnmatch
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile


LAB_UNIT_TESTS=('test_mt3000_lan_fixture.py','test_mt3000_namespace_probe.py',
                'test_startup_work.py','test_transaction_engine.py')
LAB_SCRIPT_TESTS=('test_process_crash.py',)
LAB_NODE_TESTS=('test_router_faults.js','test_transaction_regressions.js')
# A81-05 (a12-82): the own-VPN module suite (Python reference + Lua twin + emulator, parallel gate with a self-check of its module
# lists) and every node test outside the page builder's test_*ui*.js: router/tests/test_*.js and router/ownvpn/tests/test_*.js.
# The real-kernel lab (router/ownvpn/tests/kernel/run_kernel.sh, Docker NET_ADMIN) is NOT here: the Gitea runner is host mode,
# no Docker socket, no capabilities (scripts/gitea-ci/config.yaml, runner.sh); it stays a separate manual/nightly run.
OWNVPN_GATE=['sh','router/ownvpn/run_tests.sh']
OWNVPN_GATE_OK='GATE OK'
NODE_TEST_DIRS=('router/tests','router/ownvpn/tests')


def node_tests(root):
    """Every node test file of the reviewed directories, sorted, as root-relative posix paths (ui and non-ui alike)."""
    return [path.relative_to(root).as_posix() for folder in NODE_TEST_DIRS for path in sorted((root/folder).glob('test_*.js'))]


def ownvpn_gate_ok(output):
    """The gate must END with GATE OK: a subset run says 'SUBSET OK - NOT A GATE', a failed run prints neither."""
    lines=[line.strip() for line in output.splitlines() if line.strip()]
    return bool(lines) and lines[-1]==OWNVPN_GATE_OK


def unittest_counts(result):
    """Count executed cases from unittest's successful, captured summary."""
    summary=result.stderr
    match=re.search(r'Ran (\d+) tests?',summary)
    if not match:raise RuntimeError('CI-TEST-COUNT-MISSING')
    skipped=re.search(r'skipped=(\d+)',summary)
    return int(match.group(1)),int(skipped.group(1)) if skipped else 0


def tlc_crosscheck(path):
    """Result of the OPTIONAL TLC cross-check, which scripts/offline-ci.ps1 runs on the host (TLC needs docker) and mounts here.
    SKIPPED (no image/docker) and NOT-RUN (no result handed in) are recorded as such; a difference was already red on the host."""
    if not path:
        return dict(status='NOT-RUN',reason='no TLC result handed in (run through scripts/offline-ci.ps1)',seconds=0,states={})
    data=json.loads(Path(path).read_text(encoding='utf-8'))
    status=data.get('status')
    if status=='FAIL':raise RuntimeError('CI-TLC-CROSSCHECK-FAILED: '+'; '.join(data.get('problems') or [data.get('reason','')])[:500])
    if status not in ('PASS','SKIPPED'):raise RuntimeError('CI-TLC-CROSSCHECK-STATUS: %r' % (status,))
    return dict(status=status,reason=data.get('reason',''),seconds=data.get('seconds',0),
                states={name:cfg['tlc_states'] for name,cfg in sorted((data.get('configs') or {}).items())})


def lab_exclusions(root):
    """Only reviewed offline entries run; never import hardware acceptance scripts."""
    allowed=set(LAB_UNIT_TESTS+LAB_SCRIPT_TESTS+LAB_NODE_TESTS)
    candidates=sorted(path for path in (root/'lab').iterdir() if path.suffix in ('.py','.js'))
    unreviewed=[path.name for path in candidates if path.name.startswith('test_') and path.name not in allowed]
    if unreviewed:raise RuntimeError('CI-LAB-TEST-UNREVIEWED: '+', '.join(unreviewed))
    return [path.relative_to(root).as_posix() for path in candidates if path.name not in allowed]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--source',required=True);parser.add_argument('--runtime-only',action='store_true')
    parser.add_argument('--tlc-result',type=Path,default=None,help='JSON of the optional TLC cross-check (see tools/formal/tla/README.md)')
    parser.add_argument('--trace-check',action='store_true',help='also run the optional trace conformance of the code '
                        'against the formal model (tools/formal/trace_check.py, fast profile, about 1-3 min)')
    args=parser.parse_args()
    if not re.fullmatch('[a-f0-9]{40}',args.source):parser.error('SOURCE-SHA')
    root=Path(__file__).resolve().parents[1]
    def check(argv):
        result=subprocess.run(argv,cwd=root,capture_output=True,text=True,timeout=3600)
        if result.returncode:
            print(result.stdout);print(result.stderr,file=sys.stderr)
            raise RuntimeError('CI-CHECK-FAILED: exit=%s command=%s' % (result.returncode, ' '.join(argv)))
        return result
    check([sys.executable,'scripts/secret_scan.py','--manifest',str(args.manifest),'--root','.'])
    check([sys.executable,'qa/privacy_audit.py','--manifest',str(args.manifest)])
    application=check([sys.executable,'-m','unittest','discover','-s','router/tests','-q'])
    qa=check([sys.executable,'-m','unittest','discover','-s','qa','-q'])
    tools=check([sys.executable,'-m','unittest','discover','-s','tools/tests','-q'])
    tools_count,tools_skipped=unittest_counts(tools)
    # Exhaustive formal model of the Auto supervisor, reduced CI profiles (about 2-3 min, well under 1 GB). Known, not yet fixed
    # counterexamples are expected failures listed in tools/formal/expected.json; a new violation or a stale xfail fails here.
    formal=check([sys.executable,'tools/formal/ci_check.py'])
    formal_summary=re.search(r'FORMAL-CI summary: profiles=(\d+) states=(\d+) seconds=([\d.]+) peak_child_rss_mb=(\S+) new=0 xpass=0 xfail=(\d+)',formal.stdout)
    if not formal_summary:raise RuntimeError('CI-FORMAL-SUMMARY-MISSING')
    # Optional TLC cross-check (own limit of 1500 s, run by the host script): recorded in the receipt as PASS, SKIPPED or NOT-RUN.
    tlc=tlc_crosscheck(args.tlc_result)
    print('CI-TLC-CROSSCHECK %s %s' % (tlc['status'],tlc['reason']))
    # Optional (--trace-check): the real Python and Lua supervisors on fake routers, every recorded abstract step checked
    # against model.py (code-to-model fidelity). Known gaps/bugs are listed in tools/formal/trace_expected.json.
    trace_summary=None
    if args.trace_check:
        trace=check([sys.executable,'tools/formal/trace_check.py']+([] if args.runtime_only else ['--require-lua']))
        trace_summary=re.search(r'TRACE-CHECK summary: runtimes=(\S+) steps=(\d+) seconds=([\d.]+) new=0',trace.stdout)
        if not trace_summary:raise RuntimeError('CI-TRACE-SUMMARY-MISSING')
    lab_skipped_scripts=lab_exclusions(root)
    for name in lab_skipped_scripts:
        print('CI-LAB-SKIP '+name+': not an offline test entry point; VM/router/network acceptance excluded')
    lab_count=lab_skipped=0
    for name in LAB_UNIT_TESTS:
        result=check([sys.executable,'-m','unittest','discover','-s','lab','-p',name,'-q'])
        count,skipped=unittest_counts(result);lab_count+=count;lab_skipped+=skipped
    crash=json.loads(check([sys.executable,'lab/test_process_crash.py']).stdout)
    if crash.get('failed')!=0 or crash.get('cases')!=20 or crash.get('passed')!=20:
        raise RuntimeError('CI-LAB-CRASH-COUNT')
    lab_count+=crash['passed']
    # This separate run proves actual Lua/CJSON execution, rather than counting skipped tests.
    lua=check([sys.executable,'-m','unittest','discover','-s','router/tests','-p','test_lua_contracts.py','-q'])
    lua_count,lua_skipped=unittest_counts(lua);lua_count-=lua_skipped
    if not args.runtime_only and (not shutil.which('lua5.1') or lua_count<=0):
        raise RuntimeError('CI-LUA-NOT-EXECUTED')
    # Own-VPN module gate, in both runs (Python 3.9 image and python311 image). Without lua5.1 its Lua twin tests would be skipped,
    # so the full run (not --runtime-only) requires Lua, exactly as the line above.
    ownvpn=check(OWNVPN_GATE)
    if not ownvpn_gate_ok(ownvpn.stdout):raise RuntimeError('CI-OWNVPN-GATE-NOT-OK')
    lab_node_suites=0
    ui_count=0
    js_count=0
    if not args.runtime_only:
        for name in LAB_NODE_TESTS:
            check(['node',str(root/'lab'/name)]);lab_node_suites+=1
        # The shipped page is generated from router/*.inc.js; a fresh build must equal the committed files. Line endings
        # are ignored: a Windows build writes CRLF and the package normalizes every text file to LF anyway.
        outputs=[root/'router/files/usr/lib/lua/luci/controller/homensai_vpn.lua',root/'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json',
                 root/'qa/legacy-page/dashboard.js',root/'qa/legacy-page/ui.css']
        ui=root/'router/files/www/luci-static/resources/view/homensai-vpn'
        def snapshot():
            lazy=root/'router/files/www/luci-static/resources/homensai-vpn'
            files={str(path.relative_to(root)):path.read_bytes().replace(b'\r\n',b'\n') for folder in (ui,lazy) if folder.exists() for path in folder.iterdir() if path.is_file()}
            files.update({str(path.relative_to(root)):path.read_bytes().replace(b'\r\n',b'\n') for path in outputs if path.is_file()})
            return files
        before=snapshot();check([sys.executable,'router/build_sidebar_ui.py']);after=snapshot()
        stale=sorted(name for name in set(before)|set(after) if before.get(name)!=after.get(name))
        if stale:raise RuntimeError('CI-UI-BUILD-STALE: '+', '.join(stale))
        for path in sorted((root/'router/tests').glob('test_*ui*.js')):
            check(['node',str(path)])
            ui_count+=1
        for name in node_tests(root):
            if name.startswith('router/tests/') and fnmatch.fnmatch(Path(name).name,'test_*ui*.js'):continue  # already run above, counted in ui_suites
            check(['node',str(root/name)]);js_count+=1
    sys.path.insert(0,str(root/'router'))
    from build_ipk import build, stream_digests
    sys.path.insert(0,str(root/'qa'))
    from privacy_audit import inspect
    with tempfile.TemporaryDirectory() as directory:
        first=build(directory);data=first.read_bytes();second=build(directory).read_bytes()
        if data!=second:raise RuntimeError('CI-PACKAGE-NOT-REPRODUCIBLE')
        failures=[];inspect(first.name,data,failures)
        if failures:raise RuntimeError('CI-PACKAGE-PRIVACY')
        receipt=dict(result='PASS',source=args.source,python=platform.python_version(),
                     lua_available=bool(shutil.which('lua5.1')),lua_tests=lua_count,runtime_only=args.runtime_only,
                     tools_tests=tools_count,tools_skipped_tests=tools_skipped,
                     formal_profiles=int(formal_summary.group(1)),formal_states=int(formal_summary.group(2)),formal_xfail=int(formal_summary.group(5)),
                     tlc_crosscheck=tlc['status'],tlc_crosscheck_reason=tlc['reason'],tlc_crosscheck_seconds=tlc['seconds'],tlc_crosscheck_states=tlc['states'],
                     lab_tests=lab_count,lab_skipped_tests=lab_skipped,lab_node_suites=lab_node_suites,
                     lab_skipped_scripts=lab_skipped_scripts,
                     application_tests=int(re.search(r'Ran (\d+) tests',application.stderr).group(1)),
                     skipped_tests=int(re.search(r'skipped=(\d+)',application.stderr).group(1)) if 'skipped=' in application.stderr else 0,
                     qa_tests=int(re.search(r'Ran (\d+) tests',qa.stderr).group(1)),ui_suites=ui_count,js_suites=js_count,ownvpn_gate=OWNVPN_GATE_OK,
                     qa_skipped_tests=int(re.search(r'skipped=(\d+)',qa.stderr).group(1)) if 'skipped=' in qa.stderr else 0,
                     artifact=first.name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),**stream_digests(),
                     scope='isolated source archive; no physical/virtual router acceptance')
        if trace_summary:receipt.update(trace_runtimes=trace_summary.group(1),trace_steps=int(trace_summary.group(2)))
    print('CI-RECEIPT '+json.dumps(receipt,sort_keys=True))


if __name__=='__main__':main()
