"""server_pick.py: the best server inside a channel (2.1.0). The cases are shared with tests/lua/test_server_pick.lua
(server_pick_cases.json): Python and Lua read, rank, order, plan and publish the same."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import server_pick as S  # noqa: E402

CASES=json.loads((HERE/'server_pick_cases.json').read_text(encoding='utf-8'))


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'))


class World:
    def __init__(self,case):
        self.case=case;self.files=dict(case['files']);self.writes={};self.exec=[];self.logs=[]
        c=case
        def write(path,text):
            if path in c.get('write_fail',[]):return False
            self.files[path]=text;self.writes[path]=text;return True
        def run(argv,seconds):
            if argv[:4]==['ubus','-t','3','call'] and argv[5:]==['status']:  # a12-62: the OpenVPN interface state (not logged)
                return 0,('{"up": false}' if argv[4].rsplit('.',1)[-1] in c.get('down',[]) else '{"up": true}')
            if argv[:2]==['wg','show'] and argv[3:]==['latest-handshakes'] and argv[2] not in c.get('wg',{}):
                return 0,'PUBDEFAULT=\t%d\n'%(c['now']-30)  # a12-62: a WireGuard current server has a fresh handshake unless the case says otherwise (not logged)
            self.exec.append(list(argv))
            if argv[:4]==['uci','-q','-X','show']:
                text=c['uci'].get(argv[4]);return (0,text) if text is not None else (1,'')
            if argv[0]=='ping':
                text=c['ping'].get(argv[-1]);return (0 if text and 'round-trip' in text else 1,text or '')
            if argv[:2]==['wg','show'] and argv[2] in c.get('wg',{}):return 0,c['wg'][argv[2]]
            return c.get('rc',{}).get(' '.join(argv),0),''
        def tcp(host,port,timeout,device):
            self.exec.append(['tcp',host,str(port),device or ''])
            return c['tcp'].get('%s:%d'%(host,port))
        self.io={'runtime':'/run','read':self.files.get,'write':write,'exec':run,'tcp':tcp,'alive':lambda pid:pid in c.get('alive',[]),
                 'wan':lambda:c.get('wan'),'active_mark':lambda:c.get('active_mark'),'log':self.logs.append}
        if 'active_marks' in c:self.io['active_marks']=lambda:c['active_marks']  # a12-60: the marks of every jump, in the kernel's order
        if 'clock' in c:self.io['clock']=lambda:c['clock']  # a12-70: the monotonic clock of the tx/rx signal (txrx_state)


class SharedCases(unittest.TestCase):
    def test_parsers(self):
        for c in CASES['uci_values']:self.assertEqual(S.uci_values(c['raw']),c['expect'],c['raw'])
        for c in CASES['parse_profiles']:self.assertEqual(S.parse_profiles(c['text']),c['expect'])
        for c in CASES['tunnels']:self.assertEqual(S.tunnels(S.parse_uci(c['uci'])),c['expect'])
        for c in CASES['candidates']:self.assertEqual(S.candidates(c['tunnel'],c['profiles'],S.parse_uci(c['uci'])),c['expect'])
        for c in CASES['parse_ping']:self.assertEqual(S.parse_ping(c['text']),c['expect'])
        for c in CASES['handshake_fresh']:self.assertIs(S.handshake_fresh(c['text'],c['now']),c['expect'],c['name'])
        for c in CASES['handshake_after']:self.assertIs(S.handshake_after(c['text'],c['since']),c['expect'],c['name'])  # a12-65 P3

    def test_reject_memory(self):
        """a12-65 (A-DESIGN §3/P3): a server that did not come up is skipped REJECT_HOLD s; three different ones of a tunnel
        within EXHAUST_WINDOW s stop its changes for EXHAUST_WINDOW s; record() keeps the memory (shared with the Lua twin)."""
        files={};io={'runtime':'/run','read':files.get,'write':lambda p,t:files.__setitem__(p,t) is None}
        for i,c in enumerate(CASES['reject']):
            state=json.loads(files.get('/run/'+S.STATE) or '{}')
            got=S.reject(io,*c['args']) if c['op']=='reject' else S.rejected(state,*c['args']) if c['op']=='rejected' else S.exhausted(state,*c['args'])
            self.assertEqual(got,c['expect'],(i,c))
        self.assertTrue(S.record(io,5841,5000))
        state=json.loads(files['/run/'+S.STATE])
        self.assertIn('rejected',state);self.assertEqual(state['changes'],{'5841':[5000]})
        for c in CASES['endpoints']:self.assertEqual(S.endpoints(c['protocol'],c['section']),c['expect'],c['section'])
        for c in CASES['pick_uplink']:self.assertEqual(S.pick_uplink(c['rows']),c['expect'])

    def test_rank_decide_order(self):
        for c in CASES['rank_decide']:
            ranked=S.rank(c['rows'])
            self.assertEqual([r['profile'] for r in ranked],c['expect_rank'])
            self.assertEqual((S.decide(ranked) or {}).get('profile'),c['expect_target'])
        for c in CASES['plan_order']:self.assertEqual(S.plan_profiles_order(c['text'],c['current'],c['ranked']),c['expect'])

    def test_switch_plan_and_gate(self):
        for c in CASES['switch_plan']:
            self.assertEqual(S.switch_plan(c['tunnel'],c['target'],c['enabled'],c['auto_on'],c['carrying'],c['busy'],c['left'],c.get('fail') is True),c['expect'])
        ran=[]
        io={'exec':lambda argv,seconds:(ran.append(argv),(0,''))[1]}
        plan=S.switch_plan({'section':'cfg1','protocol':'wireguard','interface':'wgclient1'},{'group_id':'1','profile_id':'2'},True,True,False,False,4)
        self.assertEqual(S.execute(plan,io,False),S.OFF);self.assertEqual(S.execute(plan,io,'1'),S.OFF);self.assertEqual(ran,[])
        self.assertEqual(S.execute(plan,io,True),S.PICKED);self.assertEqual(len(ran),10,'WireGuard: update_provider_config as in tunnel-switch.sh')
        self.assertEqual(ran[7],['sh','-c',S.PROVIDER_SCRIPT,'update_provider_config','1','2','wgclient1'])
        io['exec']=lambda argv,seconds:(1 if '-q' in argv else 0,'')
        self.assertEqual(S.execute(plan,io,True),S.PICKED,'an absent option to delete is not a failure')
        def boom(argv,seconds):raise OSError('boom')
        io['exec']=boom;self.assertEqual(S.execute(plan,io,True),S.FAILED)

    def test_switchable(self):
        for c in CASES['switchable']:self.assertEqual(S.switchable(c['protocol'],c['section'],S.parse_uci(c['uci'])),c['expect'],c['name'])

    def test_timed_out_change_notes(self):
        """a12-69: the log note of a timed out OpenVPN change - up or not, and the last answer of the pair's check (Lua: the same)."""
        self.assertEqual(S.ovpn_change_note(True),'; the tunnel connected, but DNS/HTTPS did not pass through it within 60 s')
        self.assertEqual(S.ovpn_change_note(False),'; the tunnel did not connect within 60 s')
        self.assertEqual(S.ovpn_change_note(None),'')
        self.assertEqual(S.health_note({'code':'CHECK-001','dns_ok':False,'https':1}),'; last check CHECK-001, DNS failed, HTTPS 1')
        self.assertEqual(S.health_note({'code':None,'dns_ok':True,'https':3}),'; last check no code, DNS ok, HTTPS 3')
        for bad in (None,[],'x',{'code':'A\nB','https':True},{'code':'ä','https':12}):
            self.assertIn(S.health_note(bad),('','; last check no code, DNS failed, HTTPS 0'),bad)
        # reject_hosts (the Lua test has the same rows): a sibling profile on a rejected host is rejected, the current row never
        rows=[{'profile':'1_1','current':True,'endpoints':[{'host':'h1'}]},{'profile':'1_2','rejected':True,'endpoints':[{'host':'h2'}]},
              {'profile':'1_3','endpoints':[{'host':'h2'},{'host':'h9'}]},{'profile':'1_4','endpoints':[{'host':'h3'}]},
              {'profile':'1_5','rejected':True,'current':False,'endpoint_ip':'h1'}]
        self.assertEqual(S.reject_hosts(rows),1);self.assertIs(rows[2]['rejected'],True)
        self.assertNotIn('rejected',rows[3]);self.assertNotIn('rejected',rows[0])

    def test_run_plan_tells_what_a_failed_change_touched(self):
        plan=S.switch_plan({'section':'cfg1','protocol':'wireguard','interface':'wgclient1'},{'group_id':'1','profile_id':'2'},True,True,False,False,4)
        def failing(predicate,raises=False):
            def run(argv,seconds):
                if predicate(argv):
                    if raises:raise OSError('sys: unsafe command argument')
                    return 1,''
                return 0,''
            return {'exec':run}
        def outcome(io):r=S.run_plan(plan,io,True);return r['code'],r['changed'],r['committed'],r['touched']
        self.assertEqual(outcome(failing(lambda a:a[:2]==['uci','set'])),(S.FAILED,False,False,False),'the first uci set: nothing written')
        self.assertEqual(outcome(failing(lambda a:a==['uci','commit','route_policy'])),(S.FAILED,True,False,False),'staged uci sets')
        self.assertEqual(outcome(failing(lambda a:a[0]=='sh',True)),(S.FAILED,True,True,False),'MT3000 23:36: provider step raised')
        self.assertEqual(outcome(failing(lambda a:a[0]=='sh')),(S.FAILED,True,True,False))
        self.assertEqual(outcome(failing(lambda a:a[0]=='ifdown')),(S.FAILED,True,True,True))
        self.assertEqual(outcome(failing(lambda a:False)),(S.PICKED,True,True,True))
        self.assertEqual(S.run_plan(plan,failing(lambda a:False),False)['code'],S.OFF)
        self.assertEqual(S.rollback_note(True,{'touched':True},{}),'rolled back')
        self.assertEqual(S.rollback_note(False,{'touched':False},{'committed':True,'rebound':True}),'rolled back (the tunnel was not restarted)')
        self.assertEqual(S.rollback_note(False,{'touched':True},{'committed':True,'rebound':True}),'rollback failed','the tunnel ran the new server')
        self.assertEqual(S.rollback_note(False,{'touched':False},{'committed':False,'rebound':True}),'rollback failed')
        self.assertEqual(S.rollback_note(False,{'touched':False},{'committed':True,'rebound':False}),'rollback failed')

    def test_provider_script_through_a_real_shell(self):
        """The step as GL's tunnel-switch.sh sends it (the JSON in double quotes, numbers bare), with no single quote:
        the Lua sys.exec refuses an argument holding one (MT3000 02.11.2026 23:36)."""
        import subprocess
        self.assertNotIn("'",S.PROVIDER_SCRIPT)
        # uci and ubus as shell functions in front of the script (the CI sandbox mounts its temp directories noexec)
        fake=('uci(){ case "$3" in wireguard.group_10004.group_name) echo NordVPN;; wireguard.group_7.group_name) echo Hideme;; '
              'wireguard.group_8.group_name) echo Mullvad;; esac; }\nubus(){ printf "%s|%s|%s\\n" "$2" "$3" "$4"; }\n')
        if True:
            def run(group,peer,iface):
                done=subprocess.run(['sh','-c',fake+S.PROVIDER_SCRIPT,'update_provider_config',group,peer,iface],stdout=subprocess.PIPE,timeout=10)
                return done.returncode,done.stdout.decode()
            rc,out=run('10004','2000','wgclient1')
            self.assertEqual(rc,0);head,_,payload=out.strip().rpartition('|');self.assertEqual(head,'gl-session|call')
            self.assertEqual(json.loads(payload),{'module':'wg_client','func':'update_provider_config','params':{'group_id':10004,'peer_id':2000,'update_all':False}})
            rc,out=run('7','12','wgclient2')
            self.assertEqual(json.loads(out.strip().rpartition('|')[2])['params'],{'group_id':7,'peer_id':12,'instance':'wgclient2','update_all':False})
            self.assertEqual(run('8','1','wgclient1'),(0,''),'another provider: nothing, still exit 0')
            # W5 (MT3000 19.11.2026): two WireGuard rules in one NordVPN group: GL's call (no instance) rewrote the pair's tunnel
            fake2='uci(){ case "$2 $3" in "-q show") ;; esac; case "$3" in route_policy) for x in $RP; do printf "route_policy.%s.group_id=\\047%s\\047\\n" "${x%%:*}" "${x##*:}"; done;; route_policy.ov*.via_type) echo openvpn;; route_policy.*.via_type) echo wireguard;; wireguard.group_10004.group_name) echo NordVPN;; wireguard.group_7.group_name) echo Hideme;; esac; };ubus(){ printf "%s|%s|%s\\n" "$2" "$3" "$4"; };'
            def run2(group,peer,iface,rp):
                done=subprocess.run(['sh','-c','RP="%s";'%rp+fake2+S.PROVIDER_SCRIPT,'update_provider_config',group,peer,iface],stdout=subprocess.PIPE,timeout=10)
                return done.returncode,done.stdout.decode()
            self.assertEqual(run2('10004','2009','wgclient2','cfg0392bd:10004 cfg1:10004'),(0,''),'two WireGuard rules in the group: the call is skipped')
            self.assertEqual(run2('10004','2009','wgclient2','cfg0392bd:10004 cfg1:10004 cfg2:7'),(0,''))
            rc,out=run2('10004','2009','wgclient2','cfg0392bd:10004 cfg2:7 ovcfg3:10004');self.assertEqual(rc,0)
            self.assertEqual(json.loads(out.strip().rpartition('|')[2])['params']['peer_id'],2009,'one WireGuard rule in the group: the call is made')
            rc,out=run2('7','12','wgclient2','cfg0392bd:7 cfg1:7 cfg9:7')
            self.assertEqual(json.loads(out.strip().rpartition('|')[2])['params']['instance'],'wgclient2','an instance provider keeps its call')

    def test_monitor_side(self):
        for c in CASES['due']:self.assertEqual(S.due(c['last'],c['previous'],c['failed'],c['clock']),c['expect'])
        for c in CASES['carrying_retry']+CASES['carrying_again']:self.assertEqual(S.carrying_retry(c['picked'],c['previous'],c['retried'],c['last'],c['clock']),c['expect'])
        for c in CASES['failed_interfaces']+CASES['failed_interfaces_model']:self.assertEqual(S.failed_interfaces(c['profiles']),c['expect'])
        for c in CASES['project']:self.assertEqual(canonical(S.project(c['value'])),canonical(c['expect']))
        for c in CASES['events']:self.assertEqual(S.events(c['result'],c['seen']),c['expect'])

    def test_jobs(self):
        for c in CASES['job']:
            with self.subTest(c['name']):
                w=World(c);result=S.job(w.io,c['request'],c['now'])
                self.assertEqual(canonical(result),canonical(c['expect']['result']))
                self.assertEqual(w.writes,c['expect']['writes']);self.assertEqual(w.exec,c['expect']['exec']);self.assertEqual(w.logs,c['expect']['logs'])
                self.assertEqual(canonical(S.project(json.loads(w.files['/run/server-pick.json']))),canonical(S.project(result)))

    def test_probe_window_rotates_and_keeps_the_current(self):
        """R3-07: a list longer than MAX_MEASURED is measured through a window that moves every round; the current
        server is inside every window (shared cases, plus by hand)."""
        for c in CASES['probe_window']:
            rows=[{'profile':'1_%d'%i,'current':i==c['current']} for i in range(1,c['n']+1)]
            self.assertEqual([i+1 for i,x in enumerate(S.probe_window(rows,c['round'])) if x],c['expect'],c['name'])
        rows=[{'profile':'1_%d'%i,'current':i==20} for i in range(1,33)]
        seen=set()
        for r in range(3):
            w=S.probe_window(rows,r)
            self.assertEqual(sum(w),S.MAX_MEASURED,r);self.assertTrue(w[19],'the current (20th) is measured in round %d'%r)
            seen.update(i for i,x in enumerate(w) if x)
        self.assertEqual(len(seen),32,'32 candidates are all measured within three rounds')
        self.assertEqual(S.probe_window(rows,0)[:12],[True]*11+[False],'round 0 starts with the old prefix')
        self.assertEqual(S.probe_window(rows,31),S.probe_window(rows,0),'the window is periodic (31 others, steps of 11)')
        for value,expect in ((None,0),({},0),({'round':5},6),({'round':S.ROUND_MAX-1},S.ROUND_MAX),({'round':S.ROUND_MAX},0),({'round':True},0),({'round':-1},0),({'round':1.5},0)):
            self.assertEqual(S.next_round(value),expect,value)

    def test_three_rounds_find_the_thirteenth_candidate(self):
        """R3-07: candidates 1-12 dead, the 13th alive and 20 % faster than the current (14th). The old prefix never
        reached it; now round 1 does, in the simple and the Bayesian mode, and the current server is probed every round."""
        world=CASES['rounds']['world']
        for c in CASES['rounds']['cases']:
            with self.subTest(c['name']):
                w=World(world);req=dict(world['request'],model=c['model']);got=[]
                for k in range(3):
                    before=len(w.exec);res=S.job(w.io,req,world['now']+k*S.MEASURE_EVERY);row=res['tunnels'][0]
                    probed=[]
                    for x in w.exec[before:]:
                        if x[0]=='tcp' and x[1] not in probed:probed.append(x[1])
                    got.append({'round':res['round'],'probed':probed,'best':row['best'],'code':row['code']})
                self.assertEqual(got,c['expect'])
                self.assertEqual([g['best'] for g in got],['1_14','1_13','1_13'])
                self.assertEqual([g['round'] for g in got],[0,1,2])
                for g in got:self.assertIn('10.0.0.14',g['probed']);self.assertLessEqual(len(g['probed']),S.MAX_MEASURED)
                self.assertNotIn('10.0.0.13',got[0]['probed']);self.assertIn('10.0.0.13',got[1]['probed'])
                if c['model']=='simple':self.assertEqual(got[1]['code'],S.REQUESTED)

    def test_off_never_measures_writes_or_switches(self):
        for c in CASES['job']:
            if c['request'].get('enabled') is not True:
                # a12-65: a failed lane tunnel (request measure) is measured with the switch off - only its servers, nothing written
                lane=c['request'].get('measure') or []
                if not lane:self.assertEqual([a for a in c['expect']['exec'] if a[:4]!=['uci','-q','-X','show']],[])
                # a12-70: the tx/rx samples of a measured lane tunnel are kept in RAM (tunnel-txrx.json), not a router write
                self.assertEqual([p for p in c['expect']['writes'] if p!='/run/tunnel-txrx.json' or not lane],['/run/server-pick.json'])

    def test_stage2_hand_off_gate_and_rebind(self):
        for c in CASES['request_valid']:self.assertEqual(S.request_valid(c['row'],c['now']),c['expect'],c['name'])
        for c in CASES['claim']:
            ran=[]
            io={'exec':lambda argv,seconds,c=c:(ran.append(argv),(c['rc'],c['uci']))[1]}
            self.assertEqual(S.claim(io,c['row'],100100),c['expect'],c['name']);self.assertEqual(ran,c['exec'],c['name'])
        for c in CASES['gate']:self.assertEqual(S.gate(c['ctx']),c['expect'],c['name'])
        # a12-65 (A-DESIGN P1/P2): the idle source at rest with a ROLLED-BACK journal, the precise reason of a refusal
        for c in CASES['defer_reason']:
            self.assertEqual((S.gate(c['ctx']),S.role_of(c['ctx']),S.defer_reason(c['ctx']) if c['gate']==S.DEFERRED else None),
                             (c['gate'],c['role'],c['reason']),c['name'])
        for c in CASES['rebind']:
            with self.subTest(c['name']):
                if 'error' in c['expect']:
                    with self.assertRaises(ValueError) as caught:S.rebind(c['state'],c['journal'],c['order'],c['hash'],c['target_id'],c.get('role','target'))
                    self.assertEqual(str(caught.exception),c['expect']['error'])
                else:
                    state,journal=S.rebind(c['state'],c['journal'],c['order'],c['hash'],c['target_id'],c.get('role','target'))
                    self.assertEqual(canonical(state),canonical(c['expect']['state']));self.assertEqual(canonical(journal),canonical(c['expect']['journal']))
        self.assertEqual(S.profile_id('openvpn','40354','2016'),'openvpn:40354_2016');self.assertEqual(S.profile_id('wireguard','10004','2000'),'wireguard:peer_2000')
        self.assertIsNone(S.profile_id('openvpn','x','1'))

    def test_stage2_job_never_executes_a_switch(self):
        for c in CASES['job']:
            for argv in c['expect']['exec']:self.assertNotIn(argv[0],('ifdown','ifup'),c['name']);self.assertNotEqual(argv[:2],['uci','set'],c['name'])
            self.assertNotIn('/run/'+S.STATE,c['expect']['writes'],c['name'])

    def test_stage2_record_and_event_once(self):
        files={};logs=[]
        io={'runtime':'/run','read':files.get,'write':lambda path,text:files.__setitem__(path,text) is None,'log':logs.append}
        self.assertTrue(S.record(io,4192,1000));self.assertTrue(S.record(io,4192,1100,{'time':1100,'from':'1_1','to':'1_2'},count=False))
        state=json.loads(files['/run/'+S.STATE])
        self.assertEqual(state['changes'],{'4192':[1000]});self.assertEqual(state['last']['4192']['to'],'1_2')
        tunnel={'tunnel_id':4192,'protocol':'openvpn'}
        self.assertTrue(S.event(io,S.LIMIT,tunnel,1200,request=999));self.assertFalse(S.event(io,S.LIMIT,tunnel,1210,request=999),'the same refusal once')
        self.assertTrue(S.event(io,S.FAILED,tunnel,1220,{'from':'1_1','to':'1_2','from_ms':48,'to_ms':None},999,'rolled back'))
        self.assertEqual(S.events(json.loads(files['/run/'+S.EVENT]),1210),[{'time':1220,'code':S.FAILED,'tunnel_id':4192}])
        self.assertEqual(logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn): 1_1 -> 1_2, 48 -> ? ms; rolled back')
        self.assertEqual(len(logs),2)

    def test_lua_and_python_constants_match(self):
        lua=(LIB/'lua/server_pick.lua').read_text(encoding='utf-8')
        for code,text in S.TEXT.items():self.assertIn("]='%s'"%text,lua,code)
        for name in ('MEASURE_EVERY','CHANGES','WINDOW','TCP_ATTEMPTS','PING_SECONDS','EXEC_SECONDS','MAX_TUNNELS','MAX_CANDIDATES','MAX_MEASURED','MAX_ENDPOINTS',
                     'REQUEST_AGE','CONNECT_WAIT','SETTLE_WAIT','HANDSHAKE_FRESH','HANDSHAKE_SECONDS'):
            self.assertIn('M.%s=%s'%(name,getattr(S,name)),lua,name)
        self.assertIn("M.PING={%s}"%','.join("'%s'"%a for a in S.PING),lua)

    def test_probe_script_twins_and_step(self):
        """a12-66 (SRV-NOHS): the probe handshake script is the same bytes in both twins, has no single quote (the Lua
        runtime's sys.exec refuses one), removes its interface on every exit and gets only checked names as arguments."""
        lua=(LIB/'lua/server_pick.lua').read_text(encoding='utf-8')
        self.assertIn('M.PROBE_SCRIPT=[['+S.PROBE_SCRIPT+']]',lua)
        for name in ('PROBE_WAIT','PROBE_SECONDS'):self.assertIn('M.%s=%s'%(name,getattr(S,name)),lua,name)
        self.assertNotIn("'",S.PROBE_SCRIPT)
        self.assertIn('trap "ip link del $d 2>/dev/null;nft delete table inet $t 2>/dev/null" EXIT',S.PROBE_SCRIPT)  # a12-70: + the counter table
        self.assertLess(S.PROBE_SCRIPT.index('rm -f $f'),S.PROBE_SCRIPT.index('ip link set $d up'),'the key file is gone before the link is up')
        wg={'protocol':'wireguard','interface':'wgclient2'}
        self.assertEqual(S.probe_step(wg,{'group_id':'10004','profile_id':'2067'}),['sh','-c',S.PROBE_SCRIPT,'wg_probe','peer_2067','wgclient2','12','15'])  # a12-70: the window; Codex 22.11: the hvp<N> lock wait
        self.assertEqual(S.probe_step(wg,{'group_id':'10004','profile_id':'2067'},0)[-1],'0')
        self.assertIsNone(S.probe_step({'protocol':'openvpn','interface':'ovpnclient3'},{'profile_id':'2040'}))
        self.assertIsNone(S.probe_step(wg,{'profile_id':'20;67'}))
        self.assertIsNone(S.probe_step({'protocol':'wireguard','interface':'wgclient2;reboot'},{'profile_id':'2067'}))
        self.assertIn('M.OVPN_PROBE_SCRIPT=[=['+S.OVPN_PROBE_SCRIPT+']=]',lua)
        for name in ('OVPN_PROBE_WAIT','OVPN_PROBE_SECONDS','OVPN_PROBE_EVERY'):self.assertIn('M.%s=%s'%(name,getattr(S,name)),lua,name)
        self.assertNotIn("'",S.OVPN_PROBE_SCRIPT)
        for part in ('-lt 60 ] && exit 8','echo $n > $r/$h;exit 0','umask 077;','/tmp/ovpnclient/*_state','[ "$n" = "$i" ] && continue'):
            self.assertIn(part,S.OVPN_PROBE_SCRIPT,part)
        # a12-69 (MT3000 22.11.2026, -68): no session to the candidate before the change - the real tunnel is the only one
        for gone in ('openvpn ','--config','AUTH_FAILED','Initialization Sequence Completed','kill '):self.assertNotIn(gone,S.OVPN_PROBE_SCRIPT,gone)
        self.assertIn('/tmp/run/ovpn_resolved_ip/*',S.PROBE_SCRIPT,'a WireGuard candidate on the host of an OpenVPN channel is refused too')
        ov={'protocol':'openvpn','interface':'ovpnclient3'}
        self.assertEqual(S.probe_step(ov,{'group_id':'40354','profile_id':'2040'}),['sh','-c',S.OVPN_PROBE_SCRIPT,'ovpn_probe','40354_2040','ovpnclient3'])
        self.assertIsNone(S.probe_step(ov,{'group_id':'4035;4','profile_id':'2040'}))
        seen=[]
        S.probe({'exec':lambda argv,seconds:seen.append(seconds) or (10,'')},ov,{'group_id':'40354','profile_id':'2040'})
        self.assertEqual(seen,[S.OVPN_PROBE_SECONDS])
        for rc,v in ((10,'auth-failed'),(11,'tls-error'),(8,'wait'),(1,'silent'),(12,'silent'),(13,'loaded'),(14,None),(6,'neighbour'),(0,'ok'),(5,None),(True,None)):
            self.assertEqual(S.probe({'exec':lambda argv,seconds,rc=rc:(rc,'')},ov,{'group_id':'40354','profile_id':'2040'}),v,rc)
        self.assertEqual([S.probe_code(v,'openvpn') for v in ('auth-failed','tls-error','no-answer','neighbour')],
                         ['OVPN-SERVER-AUTH-FAILED','OVPN-SERVER-TLS-FAILED','OVPN-SERVER-NO-CONNECT','OVPN-SERVER-HOST-SHARED'])
        self.assertEqual([S.probe_code(v,'wireguard') for v in ('silent','loaded','neighbour')],['WG-SERVER-SILENT','WG-SERVER-LOADED','WG-SERVER-HOST-SHARED'])  # a12-70
        verdicts={}
        for rc in (0,1,3,4,5,6,7,None):
            def run(argv,seconds,rc=rc):
                if rc is None:raise OSError('timeout')
                return rc,''
            verdicts[rc]=S.probe({'exec':run},wg,{'profile_id':'2067'})
        self.assertEqual(verdicts,{0:'ok',1:'silent',3:None,4:None,5:None,6:'neighbour',7:None,None:None})  # a12-70: 1 = no handshake, no counter


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('sh'),'the connect-test script is run by a POSIX shell (Linux)')
class OvpnProbeScriptRuns(unittest.TestCase):
    """a12-67 -> a12-69: the REAL OVPN_PROBE_SCRIPT is run by sh with stub uci/openvpn/wg (all /tmp/ paths moved under a temp root):
    the exit codes, the 60 s per-host limit, the busy-account wait (the changed tunnel itself not counted), the neighbour host -
    and never an openvpn instance (a12-69: the a12-67 connect test broke NordVPN's fresh-session limit for the real change)."""
    HOST='203.0.113.9'

    def setUp(self):
        self.R=Path(tempfile.mkdtemp(prefix='ovpnprobe'));R=self.R
        self.bin=R/'bin';self.bin.mkdir();(R/'tmp/ovpnclient').mkdir(parents=True);(R/'tmp/run/ovpn_resolved_ip').mkdir(parents=True)
        (R/'tmp/run/wg_resolved_ip').mkdir(parents=True);(R/'net').mkdir()
        (R/'prof.ovpn').write_text('client\nremote %s 1194 udp\nremote 203.0.113.77 1194 udp\ndev tun0\nscript-security 2\nup /bin/evil\n'
            'management 127.0.0.1 7505\nauth-user-pass %s/creds\n<ca>\nX\n</ca>\n'%(self.HOST,R),encoding='utf-8')
        (R/'net/ovpnclient3.config').write_text('40354_2037\n');(R/'net/ovpnclient4.config').write_text('40354_2041\n')
        (R/'net/ovpnclient5.config').write_text('99999_1\n')
        self.stub('uci','''case "$*" in
"-q get ovpnclient.40354_2040.path") echo %s/prof.ovpn;;
"-q get network."*".config") n=${3#network.};n=${n%%.config};cat %s/net/$n.config 2>/dev/null;;
*) exit 1;;
esac'''%(R,R))
        self.stub('wg','[ -f %s/wg.out ] && cat %s/wg.out;exit 0'%(R,R))
        self.stub('openvpn','''for a in "$@";do [ "$prev" = --config ] && c=$a;prev=$a;done
echo $$ > %s/ovpn.pid;cp "$c" %s/seen.conf;stat -c %%a "$c" > %s/seen.mode
case "$MODE" in ok) echo "Initialization Sequence Completed";;auth) echo "AUTH_FAILED";;authexit) echo "AUTH_FAILED";exit 1;;tls) echo "TLS Error: TLS key negotiation failed";exit 1;;esac
exec sleep 30'''%(R,R,R))
        self.text=S.OVPN_PROBE_SCRIPT.replace('/tmp/',str(R)+'/tmp/')
        self.assertIn(str(R)+'/tmp/ovpnclient/*_state',self.text)
        self.probes=R/'tmp/homensai-vpn-probe'

    def tearDown(self):shutil.rmtree(self.R,ignore_errors=True)

    def stub(self,name,body):
        f=self.bin/name;f.write_text('#!/bin/sh\n'+body+'\n');f.chmod(0o755)

    def run_probe(self,mode,limit=None,iface='ovpnclient3'):
        text=self.text.replace('-ge 20 ]','-ge %d ]'%limit) if limit else self.text
        env=dict(os.environ,PATH=str(self.bin)+':'+os.environ['PATH'],MODE=mode)
        return subprocess.run(['sh','-c',text,'ovpn_probe','40354_2040',iface],env=env,capture_output=True,timeout=60,text=True).returncode

    def alive(self):
        try:pid=int((self.R/'ovpn.pid').read_text())
        except (OSError,ValueError):return False
        try:os.kill(pid,0)
        except OSError:return False
        return True

    def left(self):return sorted(p.name for p in self.probes.iterdir()) if self.probes.exists() else []

    def test_go_opens_no_session_and_stamps_the_host(self):
        for mode in ('ok','auth','tls','silent'):
            stamp=self.probes/self.HOST
            if stamp.exists():stamp.unlink()
            self.assertEqual(self.run_probe(mode),0,mode);self.assertFalse((self.R/'ovpn.pid').exists(),'no openvpn was started')
            self.assertEqual(self.left(),[self.HOST],'only the per-host stamp: the change that follows is the session')
        (self.R/'prof.ovpn').write_text('client\ndev tun0\n',encoding='utf-8');(self.probes/self.HOST).unlink()
        self.assertEqual(self.run_probe('ok'),3,'no remote: could not check');self.assertEqual(self.left(),[])

    def test_one_test_per_host_per_minute(self):
        self.assertEqual(self.run_probe('ok'),0)
        self.assertEqual(self.run_probe('ok'),8,'a repeat within 60 s waits without a verdict')
        (self.probes/self.HOST).write_text(str(int(time.time())-61)+'\n')
        self.assertEqual(self.run_probe('ok'),0,'a minute later it is tested again')

    def test_host_of_another_channel_is_refused_before_any_session(self):
        (self.R/'tmp/run/ovpn_resolved_ip/ovpnclient4').write_text(self.HOST+'\n')
        self.assertEqual(self.run_probe('ok'),6);self.assertFalse((self.R/'ovpn.pid').exists(),'no openvpn was started')
        self.assertEqual(self.left(),[],'no stamp: nothing was tested')
        (self.R/'tmp/run/ovpn_resolved_ip/ovpnclient4').unlink()
        (self.R/'tmp/run/ovpn_resolved_ip/ovpnclient3').write_text(self.HOST+'\n')  # the channel's own live host
        self.assertEqual(self.run_probe('ok'),0,'the channel itself on that host is no neighbour')
        (self.probes/self.HOST).unlink()
        (self.R/'wg.out').write_text('wgclient1\tPUBKEY\t%s:51820\n'%self.HOST)
        self.assertEqual(self.run_probe('ok'),6,'a WireGuard tunnel on the host')

    def test_busy_account_waits(self):
        st=self.R/'tmp/ovpnclient'
        (st/'ovpnclient4_state').write_text('connecting\n')
        self.assertEqual(self.run_probe('ok'),8,'the same account is reconnecting another tunnel (< 30 s)')
        self.assertFalse((self.R/'ovpn.pid').exists());self.assertEqual(self.left(),[],'no stamp')
        old=time.time()-100;os.utime(st/'ovpnclient4_state',(old,old))
        self.assertEqual(self.run_probe('ok'),0,'a state older than 30 s is a stuck loop, not a fresh session')
        (self.probes/self.HOST).unlink()
        (st/'ovpnclient4_state').write_text('connected\n')
        self.assertEqual(self.run_probe('ok'),0,'connected is not busy')
        (self.probes/self.HOST).unlink()
        (st/'ovpnclient4_state').unlink();(st/'ovpnclient5_state').write_text('connecting\n')
        self.assertEqual(self.run_probe('ok'),0,'another account does not matter')
        (self.probes/self.HOST).unlink()
        (st/'ovpnclient3_state').write_text('connecting\n')
        self.assertEqual(self.run_probe('ok'),0,"a12-69: the changed tunnel's own reconnect loop is what the change ends - not busy")
        self.assertFalse((self.R/'ovpn.pid').exists(),'no openvpn was started')


class RouterIo(unittest.TestCase):
    def test_tcp_connect_time_and_refusal(self):
        server=socket.socket();server.bind(('127.0.0.1',0));server.listen(1)
        port=server.getsockname()[1]
        accepted=threading.Thread(target=lambda:server.accept()[0].close(),daemon=True);accepted.start()
        io=S.router_io('/nonexistent')
        try:
            ms=io['tcp']('127.0.0.1',port,1.5,None)
            self.assertIsNotNone(ms);self.assertLess(ms,1500)
        finally:accepted.join(2);server.close()  # the accept thread must let go of the socket first (CI 02.11.2026)
        self.assertIsNone(io['tcp']('127.0.0.1',port,0.5,None))



class CarryingMarkTests(unittest.TestCase):
    """a12-60 (MT3000 19.11.2026): with lanes the first jump of ROUTE_POLICY is a lane's, not the all-traffic channel's."""
    MANGLE='\n'.join(['*mangle',
        ':PREROUTING ACCEPT [0:0]',
        ':ROUTE_POLICY - [0:0]',
        ':TUNNEL7000_ROUTE_POLICY - [0:0]',
        ':TUNNEL5841_ROUTE_POLICY - [0:0]',
        '-A ROUTE_POLICY -m set --match-set lane dst -j TUNNEL7000_ROUTE_POLICY',
        '-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY',
        '-A TUNNEL7000_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x3000/0xf000',
        '-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x1000/0xf000',
        'COMMIT',
        ''])

    def test_jump_marks_follow_the_kernel_order(self):
        from kernel_policy import parse_mangle,fields
        self.assertEqual(S.jump_marks(parse_mangle(self.MANGLE),fields),[0x3000,0x1000])
        self.assertIsNone(S.jump_marks({},fields))

    def test_active_of_takes_the_first_jump_of_an_everything_rule(self):
        uci=S.parse_uci(CASES['job'][2]['uci']['route_policy'])   # wgclient1 mark 0x1000 and ovpnclient2 mark 0xb000: both everything-rules
        io={'active_marks':lambda:[0x3000,0x1000,0xb000],'active_mark':lambda:0x3000}
        self.assertEqual(S.active_of(io,uci,{}),0x1000,'the lane jump is skipped')
        io['active_marks']=lambda:[0x3000]
        self.assertIsNone(S.active_of(io,uci,{}),'no everything-rule jump: unknown')
        io['active_marks']=lambda:None;self.assertIsNone(S.active_of(io,uci,{}))
        self.assertEqual(S.active_of({'active_mark':lambda:0x3000},uci,{}),0x3000,'an old io: the single mark as before')


if __name__=='__main__':
    unittest.main()
