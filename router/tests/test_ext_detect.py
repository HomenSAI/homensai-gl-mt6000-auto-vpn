# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины» (a12-70/-71, owner 22.11.2026): ext_provider.py (A1-A5) on the shared scenario cases
router/tests/ext_provider_cases.json (the Lua twin lua/ext_provider.lua will read the same file; regenerate with
`python router/tests/test_ext_detect.py --write`), the negatives the owner named, the codes against vendor/errors, the slider
schedule, the one-shot check bounds and the bounded memory of the resident watch over 5000 ticks."""
import json
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import ext_detect as D  # noqa: E402
import ext_provider as P  # noqa: E402

NOW=1_800_000_000
PICKED={'tunnels':[{'tunnel_id':1,'protocol':'wireguard','provider':'NordVPN'},{'tunnel_id':2,'protocol':'openvpn','provider':'NordVPN'}],
        'accounts':[{'account':'nordvpn','openvpn':1,'wireguard':1,'sessions':2,'other':3,'used':5,'limit':10}]}


def _picked(used):
    return dict(PICKED,accounts=[dict(PICKED['accounts'][0],used=used)])


def _srv(tid,proto,profile,ok=None,fail=None,ev=None):
    return {'tunnel_id':tid,'protocol':proto,'profile':profile,'last_ok':ok,'last_fail':fail,'evidence':ev or {}}


def _ev(count,first,last):
    return {'count':count,'first':first,'last':last}


SCENARIOS=[
    # A1: stand «X2 при 1 туннеле» - 4-5 of 10, control 13:10:54 refused, de1556 refused 7 s later, de1556 accepted 2 min later
    ('A1 login-rate: two hosts 7 s apart below the limit, one accepted again',
     [{'t':NOW-120,'host':'ua71'},{'t':NOW-113,'host':'de1556'}],_picked(5),
     {'servers':{'2:40354_1556':_srv(2,'openvpn','40354_1556',ok=NOW-10,fail=NOW-113,ev={'OVPN-SERVER-AUTH-FAILED':_ev(1,NOW-113,NOW-113)})}},True),
    ('negative: a single refusal is not A1',[{'t':NOW-60,'host':'ua71'}],_picked(5),None,True),
    ('negative: two hosts but 300 s apart (no cluster) is not A1',[{'t':NOW-400,'host':'ua71'},{'t':NOW-100,'host':'es342'}],_picked(5),None,True),
    ('A2 not A1: refusals on two hosts at the limit',[{'t':NOW-100,'host':'ua71'},{'t':NOW-95,'host':'ro65'}],_picked(10),None,True),
    ('A2: refusals one below the limit (near)',[{'t':NOW-100,'host':'ua71'},{'t':NOW-50,'host':'ua71'}],_picked(9),None,True),
    # A3: stand X1 - de684 / de688 silent 2 runs each, control de1554 handshake
    ('A3 silent to our key: de684/de688 silent twice, de1554 answers',[],PICKED,
     {'servers':{'1:1_684':_srv(1,'wireguard','1_684',fail=NOW-60,ev={'WG-SERVER-SILENT':_ev(2,NOW-300,NOW-60)}),
                 '1:1_688':_srv(1,'wireguard','1_688',fail=NOW-50,ev={'WG-SERVER-SILENT':_ev(2,NOW-290,NOW-50)}),
                 '1:1_1554':_srv(1,'wireguard','1_1554',ok=NOW-30)}},True),
    ('negative: silent servers but no server of the provider answers is not A3',[],PICKED,
     {'servers':{'1:1_684':_srv(1,'wireguard','1_684',fail=NOW-60,ev={'WG-SERVER-SILENT':_ev(2,NOW-300,NOW-60)})}},True),
    ('negative: one silent probe is not A3',[],PICKED,
     {'servers':{'1:1_684':_srv(1,'wireguard','1_684',fail=NOW-60,ev={'WG-SERVER-SILENT':_ev(1,NOW-60,NOW-60)}),'1:1_1554':_srv(1,'wireguard','1_1554',ok=NOW-30)}},True),
    ('A4 overloaded: cookie only twice',[],PICKED,
     {'servers':{'1:1_700':_srv(1,'wireguard','1_700',fail=NOW-40,ev={'WG-SERVER-LOADED':_ev(3,NOW-500,NOW-40)})}},True),
    ('A5 outage: 4 of 4 servers failed within 10 min, WAN up',[],PICKED,
     {'servers':{'2:40354_%d'%i:_srv(2,'openvpn','40354_%d'%i,fail=NOW-100-i,ev={'OVPN-SERVER-NO-CONNECT':_ev(1,NOW-100-i,NOW-100-i)}) for i in range(4)}},True),
    ('negative: a WAN outage is not A5',[],PICKED,
     {'servers':{'2:40354_%d'%i:_srv(2,'openvpn','40354_%d'%i,fail=NOW-100-i,ev={'OVPN-SERVER-NO-CONNECT':_ev(1,NOW-100-i,NOW-100-i)}) for i in range(4)}},False),
    ('negative: 3 failed but one worked in the window is not A5',[],PICKED,
     {'servers':dict({'2:40354_%d'%i:_srv(2,'openvpn','40354_%d'%i,fail=NOW-100-i) for i in range(3)},**{'2:40354_9':_srv(2,'openvpn','40354_9',ok=NOW-20)})},True),
]


def run_scenario(auth,picked,health,wan_ok):
    st=P.new_state()
    P.observe(st,{'kind':'pass','t':NOW,'auth_recent':auth,'picked':picked,'health':health,'wan_ok':wan_ok,'settings':{}})
    return P.detect(st,NOW)


PLAN_PICK={'tunnels':[{'tunnel_id':1,'protocol':'wireguard','provider':'NordVPN','candidates':[{'profile':'1_%d'%i,'endpoint':'10.0.0.%d'%(i%4)} for i in range(6)]},
                      {'tunnel_id':2,'protocol':'openvpn','provider':'NordVPN','candidates':[{'profile':'40354_%d'%i,'endpoint':'10.1.0.%d'%i} for i in range(6)]+[{'profile':'bad profile'}]}],
           'accounts':[{'account':'nordvpn','openvpn':1,'used':5,'limit':10}]}
UCI_CASES=[
    ('via present',{'route_policy':{'r1':{'tunnel_id':'1','via_type':'wireguard','via':'wgclient2'}},'network':{}},1,'wireguard'),
    ('no via: network config of the current server',{'route_policy':{'r2':{'tunnel_id':'2','via_type':'openvpn','group_id':'40354','client_id':'7'}},
      'network':{'ovpnclient1':{'config':'40354_3'},'ovpnclient2':{'config':'40354_7'},'wgclient1':{'config':'peer_1'}}},2,'openvpn'),
    ('no via, no match: the only section of that kind',{'route_policy':{'r1':{'tunnel_id':'1','via_type':'wireguard','peer_id':'9'}},
      'network':{'wgclient1':{'config':'peer_1'},'ovpnclient1':{}}},1,'wireguard'),
    ('two sections, no match: none',{'route_policy':{},'network':{'wgclient1':{},'wgclient2':{}}},1,'wireguard'),
    ('bad protocol',{'route_policy':{},'network':{'wgclient1':{}}},1,'pptp'),
]


def framework():
    findings=[f for _,a,p,h,w in SCENARIOS for f in run_scenario(a,p,h,w)]
    health={'servers':{'2:40354_4':_srv(2,'openvpn','40354_4',fail=NOW-60,ev={'OVPN-SERVER-AUTH-FAILED':_ev(1,NOW-60,NOW-60)})}}
    plans=[{'health':h,'picked':PLAN_PICK,'budget':b,'now':NOW,'plan':D.check_plan(h,PLAN_PICK,NOW,b)}
           for h,b in ((None,{'used':5,'limit':10}),(health,None),(None,{'used':10,'limit':10}))]
    texts=[{'finding':f,'lang':l,'text':D.telegram_text(f,l),'log':D.log_line(f)} for f in findings for l in ('ru','en',None)]
    sched=[]
    for mode in D.STEP_ORDER:
        for last in (None,NOW-3600,NOW-90000):
            for hour in (4,13):
                st=D.new_state();st['last_check']=last
                sched.append({'mode':mode,'last':last,'hour':hour,'now':NOW,'due':D.due(st,mode,NOW,hour,4),'next':D.next_check(st,mode,NOW,hour,4)})
    # Codex 22.11 L1: a clock inside the hour and a last check minutes ago (04:50 / 04:50 -> tomorrow 04:00, never 03:00), the day
    # boundary (23:30) and a week
    for mode in ('day','week','inf'):
        for now,last,hour in ((NOW+3000,NOW+3000,4),(NOW+3000,NOW+3000-86400,4),(NOW+1800,NOW-80000,23),(NOW+1800,None,23),(NOW+600,NOW-6*86400,3)):
            st=D.new_state();st['last_check']=last
            sched.append({'mode':mode,'last':last,'hour':hour,'now':now,'due':D.due(st,mode,now,hour,4),'next':D.next_check(st,mode,now,hour,4)})
    results=[{'n':1,'verdict':'silent','t':NOW+1},{'n':2,'verdict':'ok','t':NOW+6},{'n':4,'verdict':'auth_failed','t':NOW+20},
             {'n':5,'verdict':'auth_failed','t':NOW+50},{'n':9,'verdict':'ok','t':NOW}]
    plan=dict(plans[0]['plan'],budget={'used':5,'limit':10})
    return {'check_plan':plans,'telegram':texts,'schedule':sched,
            'quiet':[{'hourly':h,'hour':D.quiet_hour(h)} for h in (None,[9]*24,[5]*3+[0]+[5]*20,[0]*24,[1]*23)],
            'device_of':[{'name':n,'uci':u,'tunnel_id':i,'protocol':k,'device':D.device_of(u,i,k)} for n,u,i,k in UCI_CASES],
            'report':{'plan':plan,'results':results,'now':NOW+60,'report':D.check_report(plan,results,NOW+60)}}


def build():
    cases=[{'name':n,'auth_recent':a,'picked':p,'health':h,'wan_ok':w,'now':NOW,'findings':run_scenario(a,p,h,w)} for n,a,p,h,w in SCENARIOS]
    return json.dumps({'detect':cases,'framework':framework()},ensure_ascii=False,sort_keys=True,indent=1)+'\n'


class Scenarios(unittest.TestCase):
    def test_cases_current(self):
        self.assertEqual(json.loads(build()),json.loads((HERE/'ext_provider_cases.json').read_text(encoding='utf-8')),
                         'ext_provider_cases.json is stale: python router/tests/test_ext_detect.py --write')

    def test_expected_patterns(self):
        want={0:['PROVIDER-LOGIN-RATE-LIMIT'],1:[],2:[],3:['PROVIDER-ACCOUNT-SESSION-LIMIT'],4:['PROVIDER-ACCOUNT-SESSION-LIMIT'],
              5:['PROVIDER-SERVER-SILENT-TO-KEY'],6:[],7:[],8:['PROVIDER-SERVER-OVERLOADED'],9:['PROVIDER-WIDE-OUTAGE'],10:[],11:[]}
        for i,(name,a,p,h,w) in enumerate(SCENARIOS):
            self.assertEqual([f['pattern'] for f in run_scenario(a,p,h,w)],want[i],name)
        a1=run_scenario(*SCENARIOS[0][1:])[0]
        self.assertEqual((a1['evidence']['accepted_again'],a1['evidence']['gap_s'],a1['subject'],a1['db'],a1['numeric']),(1,7,'nordvpn','VPN-EXT-001','005-016-001'))

    def test_never_certain(self):
        for f in run_scenario(*SCENARIOS[0][1:])+run_scenario(*SCENARIOS[5][1:])+run_scenario(*SCENARIOS[9][1:]):
            self.assertIn('ероятно',f['explain']['ru']);self.assertIn('ikely',f['explain']['en'])
            text=D.telegram_text(f,'ru')
            self.assertTrue(text.startswith(f['db']+' ('+f['numeric']+') '+f['pattern']+' — '),text[:80])


class Codes(unittest.TestCase):
    def test_codes_in_database(self):
        db=json.loads((ROOT/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
        by={c['aliases'][0]:c for c in db['codes'] if c.get('aliases')}
        self.assertEqual(db['namespaces']['VPN']['area_numbers']['EXT'],'016')
        for table in (P.CODES,D.CODES):
            for alias,(code,numeric,ru,en) in table.items():
                self.assertEqual((by[alias]['code'],by[alias]['number'],by[alias]['title']['ru'],by[alias]['title']['en']),(code,numeric,ru,en),alias)


class Slider(unittest.TestCase):
    def test_steps_and_schedule(self):
        self.assertEqual(D.STEP_ORDER,('manual','week','day','6h','1h','inf'))
        self.assertEqual(D.mode_of('bogus'),'manual');self.assertEqual(D.mode_of(None),'manual')
        st=D.new_state()
        self.assertFalse(D.due(st,'manual',NOW,4,4))
        self.assertTrue(D.due(st,'day',NOW,4,4));self.assertFalse(D.due(st,'day',NOW,13,4))
        st['last_check']=NOW-3600;self.assertTrue(D.due(st,'1h',NOW,13,4));self.assertFalse(D.due(st,'6h',NOW,13,4))
        self.assertEqual(D.quiet_hour(None),4);self.assertEqual(D.quiet_hour([9]*24),4)
        self.assertEqual(D.quiet_hour([5]*3+[0]+[5]*20),3)

    def test_next_check_is_the_first_due_moment(self):
        """Codex 22.11 L1: next_check = the first moment >= now at which due() holds (minute scan over 8 days), the day boundary
        included; the review's case 04:50 / 04:50 (quiet 04) gives tomorrow 04:00, never 03:00."""
        def hour_at(now,hour,t):return (hour+(t-(now-now%3600))//3600)%24
        st=D.new_state();st['last_check']=NOW+3000
        self.assertEqual(D.next_check(st,'day',NOW+3000,4,4),NOW+86400)
        for mode in ('day','week','inf','6h','1h'):
            for off in (0,1,1799,3000,3599):
                for hour in (0,3,4,5,23):
                    for back in (None,0,600,3000,23*3600-60,23*3600,86400,6*86400+1800,7*86400):
                        now=NOW+off;st=D.new_state();st['last_check']=None if back is None else now-back
                        nxt=D.next_check(st,mode,now,hour,4);ctx=(mode,off,hour,back,nxt)
                        self.assertGreaterEqual(nxt,now,ctx)
                        self.assertTrue(D.due(st,mode,nxt,hour_at(now,hour,nxt),4),ctx)
                        t=now
                        while t<nxt:
                            self.assertFalse(D.due(st,mode,t,hour_at(now,hour,t),4),(ctx,t));t+=60

    def test_hourly_reverts_after_48h(self):
        st=D.new_state();D.note_mode(st,'1h',NOW)
        self.assertEqual(D.effective_mode(st,'1h',NOW+3600),('1h',NOW+48*3600,False))
        self.assertEqual(D.effective_mode(st,'1h',NOW+48*3600),('day',None,True))
        logs=[];io={'runtime':'/r','read':lambda p:None,'write':lambda p,t:True,'log':logs.append}
        st=D.new_state();D.note_mode(st,'1h',NOW-49*3600)
        v=D.agent_pass(st,io,{},{'provider_check':'1h'},NOW)
        self.assertEqual(v['mode'],'day');self.assertTrue(any('EXT-CHECK-HOURLY-REVERTED' in l for l in logs))


class OneShot(unittest.TestCase):
    PICK={'tunnels':[{'tunnel_id':1,'protocol':'wireguard','provider':'NordVPN','candidates':[{'profile':'1_%d'%i,'endpoint':'10.0.0.%d'%i} for i in range(6)]},
                     {'tunnel_id':2,'protocol':'openvpn','provider':'NordVPN','candidates':[{'profile':'40354_%d'%i,'endpoint':'10.1.0.%d'%i} for i in range(6)]}],
          'accounts':[{'account':'nordvpn','openvpn':1,'used':5,'limit':10}]}

    def test_plan_bounds(self):
        plan=D.check_plan(None,self.PICK,NOW,{'used':5,'limit':10})
        self.assertLessEqual(len(plan['steps']),D.CHECK_MAX)
        ov=[s['at'] for s in plan['steps'] if s['kind']=='openvpn']
        self.assertTrue(all(b-a>=D.CHECK_GAP for a,b in zip(ov,ov[1:])),ov)
        self.assertLessEqual(plan['steps'][-1]['at'],300)
        self.assertEqual(D.check_plan(None,self.PICK,NOW,{'used':10,'limit':10})['skipped'],'ACCOUNT-SESSION-BUDGET-FULL')
        self.assertEqual(D.skip_reason(dict(self.PICK,account_limit={'since':1}),True,None),'ACCOUNT-SESSION-LIMIT-SUSPECTED')
        self.assertEqual(D.skip_reason(self.PICK,False,None),'NO-WAN')

    def test_button_runs_one_check_and_reports(self):
        files={'/r/ext-check.request':'1'};logs=[];clock=[NOW];active=[0];peak=[0]
        io={'runtime':'/r','read':files.get,'write':lambda p,t:files.__setitem__(p,t),'remove':files.pop,'log':logs.append,
            'now':lambda:clock[0],'sleep':lambda s:clock.__setitem__(0,clock[0]+s)}
        def probe(step):
            active[0]+=1;peak[0]=max(peak[0],active[0]);clock[0]+=2;active[0]-=1
            return {'1_0':'silent','1_1':'ok','1_2':'ok'}.get(step['profile'],'auth_failed')
        st=D.new_state()
        v=D.agent_pass(st,io,{'server_pick':self.PICK,'uplink_observation':{'state':'LINK-UP'}},{},NOW,probe=probe,start_thread=lambda fn:fn())
        self.assertNotIn('/r/ext-check.request',files);self.assertEqual(peak[0],1)
        rep=st['checks'][-1]
        self.assertEqual(rep['code'],'EXT-CHECK-FINISHED');self.assertEqual(rep['attempts'],6)
        self.assertEqual([a['pattern'] for a in rep['active']],['PROVIDER-LOGIN-RATE-LIMIT','PROVIDER-SERVER-SILENT-TO-KEY'])
        self.assertTrue(any('EXT-CHECK-STARTED' in l for l in logs) and any('EXT-CHECK-FINISHED' in l for l in logs))
        self.assertFalse(st['running']);self.assertEqual(st['groups'],{},'manual: nothing resident')
        self.assertEqual(v['mode'],'manual')


class OpenItems(unittest.TestCase):
    def test_revert_writes_uci_and_persists(self):
        logs=[];calls=[];persist=[]
        io={'runtime':'/r','read':lambda p:None,'write':lambda p,t:True,'log':logs.append,'uci_revert':lambda:calls.append(1) or True,
            'persist_write':persist.append}
        st=D.new_state();D.load_persist(st,json.dumps({'mode':'1h','mode_since':NOW-49*3600}))
        v=D.agent_pass(st,io,{},{'provider_check':'1h'},NOW)
        self.assertEqual((v['mode'],calls,persist),('day',[1],[]))
        D.agent_pass(st,io,{},{'provider_check':'1h'},NOW+10)
        self.assertEqual(calls,[1],'retried only after REVERT_RETRY');self.assertEqual(sum('HOURLY-REVERTED' in l for l in logs),1)
        D.agent_pass(st,io,{},{'provider_check':'day'},NOW+20)
        self.assertEqual(json.loads(persist[-1]),{'mode':'day','mode_since':NOW+20})
        st2=D.load_persist(D.new_state(),json.dumps({'mode':'1h','mode_since':NOW-3600}))
        self.assertEqual(D.effective_mode(st2,'1h',NOW),('1h',NOW+47*3600,False),'the deadline survives a reboot')

    def test_wan_fell_during_check_is_not_outage(self):
        plan=D.check_plan(None,OneShot.PICK,NOW,{'used':0,'limit':10})
        res=[{'n':s['n'],'verdict':'no_connect' if s['kind']=='openvpn' else 'silent','t':NOW+s['at']} for s in plan['steps']]
        self.assertIn('PROVIDER-WIDE-OUTAGE',[a['pattern'] for a in D.check_report(plan,res,NOW+200)['active']])
        self.assertNotIn('PROVIDER-WIDE-OUTAGE',[a['pattern'] for a in D.check_report(plan,res,NOW+200,False)['active']])

    def test_wan_lost_during_check_run(self):
        """Nano a17bf2d4 #3: WAN re-checked after every step and at the end; lost -> the check stops, no A5, the report and the
        log carry EXT-CHECK-WAN-LOST (code + numeric + decoding)."""
        plan=D.check_plan(None,OneShot.PICK,NOW,{'used':0,'limit':10})
        self.assertGreaterEqual(len(plan['steps']),3)
        def run(wan_after):
            clock=[NOW];calls=[0];logs=[]
            def probe(s):
                calls[0]+=1;clock[0]+=1;return 'no_connect' if s['kind']=='openvpn' else 'silent'
            def wan():return calls[0]<wan_after
            io={'now':lambda:clock[0],'sleep':lambda x:clock.__setitem__(0,clock[0]+x),'log':logs.append,'wan_ok':wan}
            st={'running':False,'checks':[],'last_check':None}
            return D.check_run(st,io,plan,probe),calls[0],logs
        rep,calls,logs=run(2)  # the WAN is gone right after the 2nd step
        self.assertEqual((calls,rep['attempts']),(2,2),'no login after the WAN fell')
        self.assertNotIn('PROVIDER-WIDE-OUTAGE',[a['pattern'] for a in rep['active']])
        self.assertEqual(rep['wan_lost'],{'code':'EXT-CHECK-WAN-LOST','db':'VPN-EXT-012','numeric':'005-016-012',
                                          'ru':'WAN пропал во время проверки','en':'The WAN was lost during the check'})
        self.assertTrue(any('VPN-EXT-012 (005-016-012) EXT-CHECK-WAN-LOST — The WAN was lost during the check' in l for l in logs),logs)
        rep,calls,_=run(10**6)  # WAN up all the time: every step, no wan_lost
        self.assertEqual(calls,len(plan['steps']));self.assertNotIn('wan_lost',rep)
        self.assertEqual(D.skip_reason(None,False,None),'NO-WAN');self.assertEqual(D.CODES['NO-WAN'][:2],('VPN-EXT-011','005-016-011'))
        self.assertEqual(D.CODES['EXT-CHECK-REQUEST-FAILED'][:2],('VPN-EXT-010','005-016-010'))

    def test_probe_derives_device(self):
        seen=[]
        class SP:
            @staticmethod
            def probe(io,tunnel,target,lock_wait=None):
                seen.append((tunnel['interface'],target,lock_wait));return 'auth-failed'
        uci=UCI_CASES[1][1]
        probe=D.probe_with(SP,{},{2:{'interface':None,'protocol':'openvpn'}},lambda:uci)
        self.assertEqual(probe({'tunnel_id':2,'kind':'openvpn','profile':'40354_7'}),'auth_failed')
        self.assertEqual(seen,[('ovpnclient2',{'group_id':'40354','profile_id':'7'},0)])
        self.assertIsNone(D.probe_with(SP,{},{1:{'interface':None}},lambda:{})({'tunnel_id':1,'kind':'wireguard','profile':'1_2'}))


class BoundedMemory(unittest.TestCase):
    def test_5000_ticks(self):
        """owner 14:12 (monitor.lua heap leak being fixed): the resident part keeps fixed-size rings."""
        io={'runtime':'/r','read':lambda p:None,'write':lambda p,t:True,'log':lambda l:None}
        st=D.new_state();sizes=[]
        for i in range(5000):
            now=NOW+i*5
            auth=[{'t':now-k,'host':'h%d'%((i+k)%97)} for k in range(0,40,4)]
            health={'servers':{'1:1_%d'%j:_srv(1,'wireguard','1_%d'%j,fail=now-j,ev={'WG-SERVER-SILENT':_ev(2+i,now-900,now-j)}) for j in range(i%40)}}
            files={'/r/server-pick-state.json':json.dumps({'auth_recent':auth})}
            io['read']=files.get
            D.agent_pass(st,io,{'server_pick':PICKED,'uplink_observation':{'state':'LINK-UP'},'_health_state':health},{'provider_check':'inf'},now)
            if i%500==499:sizes.append(len(json.dumps(st['groups'],default=str))+len(D.encode(st)))
        g=st['groups']['provider']
        self.assertLessEqual(len(g['auth']),P.AUTH_MAX);self.assertLessEqual(len(st['history']),D.HISTORY_MAX)
        self.assertLess(max(sizes),3*min(sizes)+20000,sizes)



MEMINFO='MemTotal:  500000 kB\nMemFree: 1000 kB\nMemAvailable:  120000 kB\n'
IWINFO='apcli0    ESSID: "up"\n          Access Point: AA:BB:CC:DD:EE:FF\n          Mode: Client  Channel: 6 (2.437 GHz)\n          Signal: -71 dBm  Link Quality: 39/70\n'
DF='Filesystem 1K-blocks Used Available Use% Mounted on\noverlayfs:/overlay 60000 40000 20000 67% /overlay\n'


def inputs_io(calls,now=NOW,mem=MEMINFO):
    files={'/proc/meminfo':mem,'/proc/1/status':'Name:\tprocd\nVmRSS:\t 2000 kB\n','/proc/1/cmdline':'/sbin/procd',
           '/proc/2/status':'Name:\tlua\nVmRSS:\t 9000 kB\n','/proc/2/cmdline':'/usr/bin/lua /usr/lib/homensai-vpn/lua/monitor.lua',
           '/sys/class/thermal/thermal_zone0/temp':'61000\n','/proc/sys/kernel/random/boot_id':'0f1e2d3c-aaaa-bbbb-cccc-0123456789ab\n',
           '/proc/uptime':'1234.56 99.0\n','/r/boot-kind.json':'{"kind":"crash"}'}
    def run(name):
        calls.append(name);return {'iwinfo_apcli':IWINFO,'df_overlay':DF}.get(name)
    return {'read':files.get,'run':run,'runtime':'/r','now':lambda:now,
            'glob':lambda pat:sorted(k for k in files if (pat.startswith('/proc') and k.endswith('/status') and k!='/proc/meminfo') or (pat.startswith('/sys') and k.endswith('/temp')))}


def _io(inputs):
    return {'runtime':'/r','read':lambda p:None,'write':lambda p,t:True,'log':lambda l:None,'inputs_io':inputs}


class ExtInputsHook(unittest.TestCase):
    """a12-71: status.ext_inputs on the watch «∞»: sampled at most once per ext_inputs.EVERY s, constant size, + boot."""
    def test_sample_throttled_and_boot(self):
        import ext_inputs as E
        calls=[];st=D.new_state();io=_io(inputs_io(calls))
        status={'server_pick':PICKED,'uplink_observation':{'state':'LINK-UP'}}
        D.agent_pass(st,io,status,{'provider_check':'inf'},NOW)
        inp=status['ext_inputs']
        self.assertEqual(inp['mem_avail_kb'],120000);self.assertEqual(inp['ours_rss_kb'],9000);self.assertEqual(inp['foreign_top'],'procd')
        self.assertEqual(inp['overlay_free_kb'],20000);self.assertEqual(inp['thermal_mc'],61000);self.assertEqual(inp['apcli']['signal'],-71)
        self.assertEqual(inp['boot'],{'id':'0f1e2d3c-aaaa-bbbb-cccc-0123456789ab','t':NOW-1234,'kind':'crash'})
        self.assertEqual(calls,['df_overlay','iwinfo_apcli'])
        for s in range(1,E.EVERY,7):
            status={'server_pick':PICKED};D.agent_pass(st,io,status,{'provider_check':'inf'},NOW+s);self.assertIs(status['ext_inputs'],inp)
        self.assertEqual(len(calls),2)
        status={'server_pick':PICKED};D.agent_pass(st,io,status,{'provider_check':'inf'},NOW+E.EVERY);self.assertEqual(len(calls),4)
        # watch off: nothing sampled, the cache dropped
        status={'server_pick':PICKED};D.agent_pass(st,io,status,{'provider_check':'day'},NOW+2*E.EVERY)
        self.assertNotIn('ext_inputs',status);self.assertIsNone(st['inputs']);self.assertEqual(len(calls),4)

    def test_inputs_reach_the_g2_modules(self):
        # low memory passes while OUR processes stay small -> E2 ROUTER-MEMORY-FOREIGN through the hook only
        calls=[];st=D.new_state();io=_io(inputs_io(calls,mem='MemTotal: 500000 kB\nMemAvailable: 10000 kB\n'))
        found=[]
        for k in range(5):
            v=D.agent_pass(st,io,{'server_pick':PICKED,'uplink_observation':{'state':'LINK-UP'}},{'provider_check':'inf'},NOW+k*60)
            found=[f['pattern'] for f in v['active']]
        self.assertIn('ROUTER-MEMORY-FOREIGN',found)

    def test_parse_boot(self):
        import ext_inputs as E
        self.assertIsNone(E.parse_boot('x','1 2',None,5))
        self.assertEqual(E.parse_boot('0123abcd-0000\n','abc',' {"kind":"lightning"}',5),{'id':'0123abcd-0000'})


class RequestLimit(unittest.TestCase):
    """Nano 401d17f7 X3: rpc ext_check_start at most once per REQUEST_GAP s; a pending request is not rewritten."""
    def test_reply(self):
        self.assertEqual(D.request_reply(None,False,NOW),({'ok':True},True))
        self.assertEqual(D.request_reply(str(NOW-5),True,NOW),({'ok':True,'pending':True},False))
        r,w=D.request_reply('%d\n'%(NOW-100),False,NOW)
        self.assertFalse(w);self.assertFalse(r['ok'])
        self.assertEqual((r['code'],r['error_code'],r['numeric'],r['retry_after']),('EXT-CHECK-TOO-SOON','VPN-EXT-009','005-016-009',D.REQUEST_GAP-100))
        self.assertTrue(r['message']['ru'].startswith('VPN-EXT-009 005-016-009 (EXT-CHECK-TOO-SOON): '));self.assertIn('500 s',r['message']['en'])
        self.assertEqual(D.request_reply(str(NOW-D.REQUEST_GAP),False,NOW),({'ok':True},True))
        self.assertEqual(D.request_reply(str(NOW+50),False,NOW),({'ok':True},True))  # a clock step back never blocks
        self.assertEqual(D.request_reply('garbage',False,NOW),({'ok':True},True))

    def test_rpcd_case_matches(self):
        sh=(HERE.parent/'files/usr/libexec/rpcd/homensai-vpn').read_text(encoding='utf-8')
        r,_=D.request_reply(str(NOW-100),False,NOW)
        for part in ('"code":"EXT-CHECK-TOO-SOON"','"error_code":"VPN-EXT-009"','"numeric":"005-016-009"','-lt %d ]'%D.REQUEST_GAP,D.REQUEST_STAMP,
                     r['message']['ru'].replace('500','%d'),r['message']['en'].replace('500','%d'),'{"ok":true,"pending":true}'):
            self.assertIn(part,sh)


class BoundedMemoryInputs(unittest.TestCase):
    def test_5000_passes_with_ext_inputs(self):
        """5000 passes on «∞» with the ext_inputs hook (13 s steps: re-sampled about every 5th pass): the cache is one dict of
        constant size and every G2 ring stays capped (<= 32)."""
        calls=[];st=D.new_state();io=_io(inputs_io(calls))
        sizes=[]
        for i in range(5000):
            now=NOW+i*13;io['inputs_io']['now']=lambda now=now:now
            D.agent_pass(st,io,{'server_pick':PICKED,'uplink_observation':{'state':'LINK-UP'},'code':'VENDOR-WORKER-BUSY' if i%7==0 else None},{'provider_check':'inf'},now)
            if i%500==499:sizes.append(len(json.dumps(st['groups'],default=str))+len(json.dumps(st['inputs'])))
        self.assertGreater(len(calls),1500)
        for g in st['groups'].values():
            for v in g.values():
                if isinstance(v,list):self.assertLessEqual(len(v),32)
        self.assertLess(max(sizes),2*min(sizes)+4000,sizes)

class ExtNoticeLock(unittest.TestCase):
    """Nano a17bf2d4 #2: telegram_report.ext_notice reads the RAM stamps (ext-notified.json) only under control_lock, so two
    runners never both send the same pattern (the second one sees the stamp the first one wrote)."""
    def _run(self,on_enter=None):
        import contextlib
        import tempfile
        from unittest import mock
        import agent
        import auto_control
        import telegram_report as R
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        run=Path(tmp.name);state={'inside':False,'outside_reads':0,'sent':[]}
        @contextlib.contextmanager
        def lock(_d=None):
            state['inside']=True
            if on_enter:on_enter(run)
            try:yield
            finally:state['inside']=False
        real=Path.read_text
        def read_text(path,*a,**k):
            if path.name==R.EXT_MARK and not state['inside']:state['outside_reads']+=1
            return real(path,*a,**k)
        finding=json.loads((HERE/'ext_provider_cases.json').read_text(encoding='utf-8'))['detect'][0]['findings'][0]
        status={'external_causes':{'mode':'inf','active':[finding]}}
        with mock.patch.object(agent,'RUNTIME',run),mock.patch.object(auto_control,'control_lock',lock),             mock.patch.object(Path,'read_text',read_text),mock.patch.object(R,'option',return_value='ru'),             mock.patch.object(R,'send_message',side_effect=lambda c,t:state['sent'].append(t)):
            out=R.ext_notice({},status,{},NOW)
        return out,state,finding
    def test_no_stamp_read_outside_the_lock(self):
        out,state,_=self._run()
        self.assertEqual(state['outside_reads'],0);self.assertEqual(len(state['sent']),1);self.assertEqual(out['last_code'],'TELEGRAM-DELIVERED')
    def test_second_runner_stamp_written_before_lock_blocks_duplicate(self):
        def other_runner(run):  # the other runner sent and stamped the pattern while we waited for the lock
            pattern=json.loads((HERE/'ext_provider_cases.json').read_text(encoding='utf-8'))['detect'][0]['findings'][0]['pattern']
            (run/'ext-notified.json').write_text(json.dumps({pattern:NOW}),encoding='utf-8')
        out,state,_=self._run(other_runner)
        self.assertEqual(state['sent'],[]);self.assertEqual(out,{})


# ---- Codex review 22.11 (CODEX-REVIEW-20261122.md): M1 / M2 ---------------------------------------------------------------
M1_PLAN={'started':NOW,'budget':None,'steps':[
    {'n':1,'kind':'wireguard','tunnel_id':1,'profile':'1_0','host':'10.0.0.1','at':0},
    {'n':2,'kind':'wireguard','tunnel_id':1,'profile':'1_1','host':'10.0.0.2','at':5},
    {'n':3,'kind':'openvpn','tunnel_id':2,'profile':'40354_7','host':'10.1.0.7','at':10}]}


class CodexM1RealPrecheck(unittest.TestCase):
    """M1: the diagnosis wired to the REAL server_pick pre-check adapter (probe -> probe_full -> probe_step -> io.exec) with a
    harmless exec stub: the OpenVPN pre-check exit 0 (no session, no login) is 'precheck_ok', never 'ok' («login accepted»), and
    the detectors that need a real login ignore it (control: the same results with 'ok' would accuse the ISP)."""
    def test_precheck_ok_is_not_a_login(self):
        import server_pick as S
        calls=[]
        def exec_(argv,seconds):
            calls.append((argv[3],argv[2],argv[-1],seconds))
            if argv[3]=='ovpn_probe':return 0,''
            return 12,'hvp w=12 cookie=0 reply=0 all=0 s=6'
        clock=[NOW];io={'exec':exec_,'now':lambda:clock[0],'sleep':lambda x:clock.__setitem__(0,clock[0]+x)}
        probe=D.probe_with(S,io,{1:{'interface':'wgclient1','protocol':'wireguard'},2:{'interface':'ovpnclient2','protocol':'openvpn'}})
        st={'running':False,'checks':[],'last_check':None}
        rep=D.check_run(st,io,M1_PLAN,probe)
        self.assertEqual([r['verdict'] for r in rep['results']],['silent','silent','precheck_ok'])
        self.assertEqual(calls[2],('ovpn_probe',S.OVPN_PROBE_SCRIPT,'ovpnclient2',S.OVPN_PROBE_SECONDS),'the real pre-check argv')
        self.assertEqual(calls[0][1:],(S.PROBE_SCRIPT,'0',S.PROBE_SECONDS),'the check never waits for hvp<N> (lock_wait 0)')
        self.assertNotIn('ISP-BLOCKS-VPN-PROTOCOLS',[a['pattern'] for a in rep['active']])
        control=[{'n':r['n'],'verdict':'ok' if r['verdict']=='precheck_ok' else r['verdict'],'t':NOW+r['n']} for r in rep['results']]
        self.assertIn('ISP-BLOCKS-VPN-PROTOCOLS',[a['pattern'] for a in D.check_report(M1_PLAN,control,NOW+20)['active']],
                      'the control: a fake «login accepted» would blame the ISP')


class CodexM2SpawnContract(unittest.TestCase):
    PICK=OneShot.PICK

    def _io(self,files,logs,clock):
        return {'runtime':'/r','read':files.get,'write':lambda p,t:files.__setitem__(p,t),'remove':lambda p:files.pop(p,None),
                'log':logs.append,'now':lambda:clock[0],'sleep':lambda s:clock.__setitem__(0,clock[0]+s)}

    def test_start_failed_keeps_request_retries_after_a_minute(self):
        files={'/r/ext-check.request':'1'};logs=[];clock=[NOW];starts=[]
        def broken(fn):
            starts.append(1);raise RuntimeError('cannot start')
        status={'server_pick':self.PICK,'uplink_observation':{'state':'LINK-UP'}}
        st=D.new_state()
        D.agent_pass(st,self._io(files,logs,clock),status,{},NOW,probe=lambda s:'silent',start_thread=broken)
        self.assertEqual(files.get('/r/ext-check.request'),'1','the accepted request is restored');self.assertFalse(st['running'])
        self.assertEqual(st['checks'][-1]['failed']['code'],'EXT-CHECK-START-FAILED');self.assertEqual(st['checks'][-1]['failed']['db'],'VPN-EXT-013')
        D.agent_pass(st,self._io(files,logs,clock),status,{},NOW+10,probe=lambda s:'silent',start_thread=broken)
        self.assertEqual(len(starts),1,'no retry every pass');self.assertEqual(sum('VPN-EXT-013' in l for l in logs),1)
        D.agent_pass(st,self._io(files,logs,clock),status,{},NOW+D.START_RETRY,probe=lambda s:'silent',start_thread=lambda fn:fn())
        self.assertNotIn('/r/ext-check.request',files);self.assertEqual(st['checks'][-1]['code'],'EXT-CHECK-FINISHED')
        self.assertNotIn('start_retry_at',st)

    def test_child_failed_publishes_code_and_lifts_the_rpc_limit(self):
        files={'/r/ext-check.request':'1','/r/ext-check.last':str(NOW)};logs=[];clock=[NOW]
        io=self._io(files,logs,clock)
        def sleep(_s):raise OSError('killed')
        io['sleep']=sleep
        st=D.new_state()
        D.agent_pass(st,io,{'server_pick':self.PICK,'uplink_observation':{'state':'LINK-UP'}},{},NOW,probe=lambda s:'silent',start_thread=lambda fn:fn())
        rep=st['checks'][-1]
        self.assertEqual((rep['code'],rep['failed']['db'],rep['failed']['numeric'],rep['failed']['kind']),('EXT-CHECK-CHILD-FAILED','VPN-EXT-014','005-016-014','OSError'))
        self.assertFalse(st['running']);self.assertEqual(st['last_check'],NOW,'no automatic repeat of possible logins')
        self.assertNotIn('/r/ext-check.last',files,'the 10-min stamp removed')
        self.assertEqual(D.request_reply(files.get('/r/ext-check.last'),False,NOW+5),({'ok':True},True),'the button may retry at once')
        self.assertTrue(any('VPN-EXT-014' in l for l in logs))


if __name__=='__main__':
    if sys.argv[1:]==['--write']:
        (HERE/'ext_provider_cases.json').write_text(build(),encoding='utf-8',newline='\n');print('written')
    else:unittest.main()
