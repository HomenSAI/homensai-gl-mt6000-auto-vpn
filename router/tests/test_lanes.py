"""Lanes, mode 1 step 1 "only watch" (lanes.py / lua/lanes.lua and the discovery fields of server_pick).

The cases are shared with tests/lua/test_lanes.lua (lanes_cases.json): Python and Lua build the same proposal and
the same ladder statistics. The hand-written checks below do not trust the generated expectations: they restate the
rules of docs/architecture/LANES-GL-2026-11-09.ru.md. Step 1 writes nothing: no route, uci or file write anywhere."""
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

NL=chr(10)
HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import lanes as L  # noqa: E402
import server_pick as S  # noqa: E402

CASES=json.loads((HERE/'lanes_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def view(name):
    c=next(c for c in CASES['view'] if c['name'].startswith(name))
    return L.view(c['picked'],c['settings'],c['status'],c['now']),c


class SharedCases(unittest.TestCase):
    def test_rule_of_djb2_provider(self):
        for c in CASES['rule_of']:self.assertEqual(S.rule_of(c['section'],c.get('lists')),c['expect'],c['name'])
        for c in CASES['djb2']:self.assertEqual(S.djb2(c['text']),c['expect'],c['text'][:20])
        for c in CASES['provider']:self.assertEqual(S.provider(c['uci'],c['protocol'],c['group']),c['expect'],c['name'])

    def test_view(self):
        for c in CASES['view']:
            with self.subTest(c['name']):
                self.assertEqual(canonical(L.view(c['picked'],c['settings'],c['status'],c['now'])),canonical(c['expect']))

    def test_check_targets(self):
        for c in CASES['check_targets']:
            with self.subTest(c['name']):self.assertEqual(L.check_targets(c['picked'],c['settings'],c['rows']),c['expect'])

    @unittest.skipUnless(LUA,'lua5.1 not installed')
    def test_lua_twin(self):
        result=subprocess.run([LUA,str(HERE/'lua/test_lanes.lua')],capture_output=True,text=True,timeout=120)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


class HandChecked(unittest.TestCase):
    def test_w2_lane_protocol_gets_its_own_state(self):
        """a12-57 (W2, MT3000 18.11.2026): a lane on wgclient2/ovpnclient2 has no pair row; its own check row decides."""
        c=next(c for c in CASES['view'] if c['name'].startswith('W2'))
        out=L.view(c['picked'],c['settings'],c['status'],c['now'])
        states={p['interface']:p['state'] for lane in out['lanes'] for p in lane['protocols']}
        self.assertEqual((states['wgclient2'],states['ovpnclient3']),('down','up'))
        self.assertEqual(states['wgclient1'],'up')  # the pair row wins over a lane_checks row of the same interface
        # without the check rows the same lane stays unknown (the bug)
        bare=dict(c['status']);bare.pop('lane_checks')
        out=L.view(c['picked'],c['settings'],bare,c['now'])
        states={p['interface']:p['state'] for lane in out['lanes'] for p in lane['protocols']}
        self.assertEqual((states['wgclient2'],states['ovpnclient3']),('unknown','unknown'))

    def test_w2_lanes_off_changes_nothing(self):
        """Without option lanes nothing is checked, and a lane_checks key (never published then) would not change a pair-only status."""
        c=next(c for c in CASES['view'] if c['name'].startswith('standard pair only'))
        self.assertEqual(L.check_targets(c['picked'],{},c['status'].get('profiles')),[])
        self.assertEqual(L.check_targets(c['picked'],{'lanes':'on'},c['status'].get('profiles')),[])
        self.assertEqual(L.view(c['picked'],c['settings'],dict(c['status'],lane_checks=[]),c['now']),
                         L.view(c['picked'],c['settings'],c['status'],c['now']))

    @unittest.skipUnless(importlib.util.find_spec('fcntl'),'agent.py needs a POSIX host (fcntl)')
    def test_w2_agent_checks_only_with_lanes_on(self):
        import agent
        picked={'tunnels':[{'tunnel_id':1,'protocol':'wireguard','interface':'wgclient2','rule':{'enabled':True}}]}
        seen=[]
        def fake(profile,seconds=None):
            seen.append(profile['interface']);return {'id':profile['id'],'time':7,'code':'VPN-003','device':'x'}
        originals=(agent.probe,agent.read_json)
        agent.probe=fake;agent.read_json=lambda *a,**k:picked
        try:
            import server_pick
            original=server_pick.project;server_pick.project=lambda value:value
            try:
                state={'rows':{},'job':None}
                self.assertEqual(agent.lane_check_rows([],{},state),[])
                self.assertEqual(agent.lane_check_rows([],{'lanes':False},state),[])
                self.assertEqual((seen,state['job']),([],None))  # lanes off: not one check, nothing kept or published
                self.assertEqual(agent.lane_check_rows([],{'lanes':True},state),[])  # the pass never waits: the round runs in its thread
                state['job'].join(5)
                self.assertEqual(seen,['wgclient2'])
                self.assertEqual(agent.lane_check_rows([],{'lanes':True},state),[{'interface':'wgclient2','time':7,'code':'VPN-003'}])
                state['job'].join(5)
                self.assertEqual(agent.lane_check_rows([{'interface':'wgclient2'}],{'lanes':True},state),[])  # a pair row covers it
                self.assertEqual(agent.lane_check_rows([],{},state),[]);self.assertEqual(state['rows'],{})  # option off: forgotten
            finally:server_pick.project=original
        finally:agent.probe,agent.read_json=originals

    def test_w2_check_row_is_minimal(self):
        row=L.check_row('wgclient2',{'time':5,'code':None,'rtt_ms':3.5,'exit_ip':'1.2.3.4','device':'wgclient2','mark':'0x1000'})
        self.assertEqual(row,{'interface':'wgclient2','time':5,'code':None,'rtt_ms':3.5})

    def test_djb2_by_hand(self):
        self.assertEqual(S.djb2(''),'%08x'%5381)
        self.assertEqual(S.djb2('a'),'%08x'%(5381*33+97))

    def test_rule_kinds_and_signature(self):
        base={'enabled':'1','killswitch':'1'}
        self.assertEqual(S.rule_of(base)['kind'],'all')
        self.assertEqual(S.rule_of(dict(base,to=['b.example','a.example']))['signature'],S.rule_of(dict(base,to=['a.example','b.example']))['signature'])
        self.assertNotEqual(S.rule_of(dict(base,to=['a.example']))['signature'],S.rule_of(dict(base,to_manual=['a.example']))['signature'])
        self.assertEqual(S.rule_of(dict(base,from_type='mac',**{'from':'aa:bb:cc:dd:ee:ff'}))['kind'],'devices')
        self.assertEqual(S.rule_of(dict(base,from_type='vlan',**{'from':'10'}))['kind'],'vlan')
        self.assertEqual(S.rule_of(dict(base,from_type='ip',to_type='domain',**{'from':'1.2.3.4','to':'x.example'}))['kind'],'mixed')
        self.assertEqual(S.rule_of(dict(base,from_type=' ',to=[]))['signature'],S.rule_of(base)['signature'])  # blanks = all traffic

    def test_gl_per_tunnel_lists_one_lane(self):
        """L2: two GL tunnels with their own dst_net<id> lists of the same content have one signature (one lane); unreadable
        lists fall back to the names (two lanes); the addresses are never in the result."""
        def rule(n):return {'enabled':'1','killswitch':'1','to_type':'ipset','to_manual':'1','to':'dst_net%d'%n,
                            'to_list_external':'/etc/domain_mac_list/dst_net%d'%n}
        text='10.1.1.1\n10.1.1.2\n'
        read=lambda path:text if path.endswith(('7749','9231')) else None
        uci=S.parse_uci("route_policy.a=rule\nroute_policy.a.to_list_external='/etc/domain_mac_list/dst_net7749'\nroute_policy.a.to='dst_net7749'\n")
        self.assertEqual(list(S.read_lists(uci,read)),['/etc/domain_mac_list/dst_net7749'])
        both={'/etc/domain_mac_list/dst_net7749':text,'/etc/domain_mac_list/dst_net9231':'10.1.1.2\n10.1.1.1\n\n'}
        self.assertEqual(S.rule_of(rule(7749),both)['signature'],S.rule_of(rule(9231),both)['signature'])
        self.assertNotEqual(S.rule_of(rule(7749),{})['signature'],S.rule_of(rule(9231),{})['signature'])
        self.assertNotIn('10.1.1',canonical(S.rule_of(rule(7749),both)))
        self.assertEqual(S.read_lists(uci,lambda p:1/0),{})

    def test_gl_list_state_and_slot_are_published(self):
        """L2: a rule on GL's per-tunnel list publishes list ok|unreadable and its place in GL's order; others do not."""
        text=NL.join(['route_policy.x=rule','route_policy.y=rule','route_policy.y.to=a','route_policy.z=rule'])+NL
        self.assertEqual(S.route_order(text),['x','y','z'])
        mixed=NL.join(['route_policy.gl_process_vpn=rule_process','route_policy.x=rule','route_policy.gl_process_y=rule_process','route_policy.y=rule'])+NL
        self.assertEqual(S.route_order(mixed),['x','y'])  # a12-54 D3: non-rule sections take no slot
        rule=S.rule_of({'to':'dst_net5','to_type':'ipset','to_list_external':'/etc/domain_mac_list/dst_net5'},{})
        self.assertEqual(rule['list'],'unreadable');self.assertEqual(S.with_slot(rule,'z',S.route_order(text))['slot'],3)
        self.assertEqual(S.project_rule(rule),dict(rule))
        self.assertNotIn('list',S.rule_of({'to':['a.example']}));self.assertNotIn('slot',S.with_slot(S.rule_of({}),'z',['z']))
        self.assertNotIn('list',S.project_rule(dict(rule,list='x')));self.assertNotIn('slot',S.project_rule(dict(rule,slot=0)))

    def test_selectors_are_never_published(self):
        """Device addresses and domains of a rule stay on the router: only counts and the signature are published."""
        for c in CASES['rule_of']+CASES['view']:
            text=canonical(c['expect'])
            for secret in ('bank.example','aa:bb:cc:dd:ee:01','192.168.8.10','video.example','\\u0431\\u0430\\u043d\\u043a'):
                self.assertNotIn(secret,text,c['name'])

    def test_standard_mode_is_todays_pair(self):
        out,c=view('standard pair only')
        self.assertEqual(len(out['lanes']),1)
        lane=out['lanes'][0]
        self.assertTrue(lane['standard']);self.assertEqual(lane['mode'],'pair');self.assertEqual(lane['lane_id'],5841)
        self.assertEqual([(p['position'],p['protocol'],p['role']) for p in lane['protocols']],[(1,'wireguard','source'),(2,'openvpn','target')])
        self.assertFalse(out['switching']);self.assertFalse(out['enabled']);self.assertEqual(out['observed'],0)
        # servers by server_pick.rank: live by latency, then dead, then not measured; the current one is marked
        wg=lane['protocols'][0]['servers']
        self.assertEqual([s['profile'] for s in wg],['10004_2000','10004_2002'])
        self.assertEqual([s['current'] for s in wg],[False,True])
        self.assertEqual([s['profile'] for s in lane['protocols'][1]['servers']],['40354_2016','40354_2011','40354_2020'])
        # ladder statistics from the existing history: 84600 s up of 85200 observed -> 993 per mille
        self.assertEqual(lane['stats']['availability_pm'],993)
        self.assertEqual(lane['stats']['minutes_on_reserve'],16)       # 999.5 s on the target
        self.assertEqual(lane['stats']['minutes_without_vpn'],3)       # 120.5 s down + 80 s blocked
        self.assertEqual(lane['stats']['switches'],{'server':3,'protocol':3,'days':7})
        self.assertEqual(lane['stats']['errors'],{'server':3,'protocol':3,'lane':1})
        self.assertEqual(lane['last_event'],{'time':199200,'code':'PROFILE-IDENTITY-CHANGED'})

    def test_multi_lanes_grouped_by_rule(self):
        out,c=view('multi lanes')
        ids=[(lane['lane_id'],lane['mode'],(lane['rule'] or {}).get('kind')) for lane in out['lanes']]
        self.assertEqual(ids,[(5841,'pair','all'),(6001,'observe','targets'),(7001,'observe','devices')])
        bank=out['lanes'][1]
        self.assertEqual([(p['protocol'],p['tunnel_id']) for p in bank['protocols']],[('wireguard',6001),('openvpn',6002)])
        self.assertTrue(bank['swappable']);self.assertEqual(bank['lamp'],'y')  # WireGuard down, OpenVPN up
        self.assertEqual(out['lanes'][2]['lamp'],'n');self.assertEqual(out['lanes'][2]['protocols'][0]['state'],'idle')  # rule off
        self.assertEqual(out['observed'],2);self.assertFalse(out['switching'])

    def test_pair_order_kept_and_expert_setting_never_switches(self):
        out,_=view('pair reversed')
        self.assertEqual([p['protocol'] for p in out['lanes'][0]['protocols']],['openvpn','wireguard'])
        self.assertEqual(out['lanes'][0]['lane_id'],4192)
        out,_=view('no pair chosen')
        self.assertTrue(out['enabled']);self.assertFalse(out['switching'])
        self.assertEqual([(lane['lane_id'],lane['standard']) for lane in out['lanes']],[(5841,True),(6001,False)])
        self.assertTrue(all(lane['mode'] in ('pair','observe') for lane in out['lanes']))

    def test_older_block_and_missing_data(self):
        out,_=view('block of an older version')
        self.assertEqual(sorted(lane['lane_id'] for lane in out['lanes']),[5841,8001])
        self.assertIsNone(next(lane for lane in out['lanes'] if lane['lane_id']==8001)['rule'])
        self.assertIsNone(view('no server block')[0]);self.assertIsNone(view('malformed block')[0])
        self.assertEqual(view('stale check rows')[0]['lanes'][0]['lamp'],'n')
        self.assertEqual(view('both channels down')[0]['lanes'][0]['lamp'],'r')


class Advice(unittest.TestCase):
    """Step 2 "only advise": restated rules; advice is shown, never acted on (switching stays False)."""
    def reasons(self,name):
        out,_=view(name);return out,[(a['level'],a['reason'],a['to']) for lane in out['lanes'] for a in lane['advice']]

    def test_server_advice_is_the_server_pick_rule(self):
        out,got=self.reasons('standard pair only')
        # 24 ms * 5 = 120 <= 31 ms * 4 = 124: >= 20 % faster; the unmeasured current OpenVPN server -> the answering one
        self.assertEqual(got,[('server','faster','10004_2000'),('server','current-unmeasured','40354_2016')])
        self.assertEqual(out['advice'],2);self.assertFalse(out['switching'])
        self.assertEqual(self.reasons('advice: equal servers')[1],[])          # 25 vs 30 ms: less than 20 %
        self.assertEqual(self.reasons('advice: current server dead')[1],[('server','current-dead','10004_2000'),('server','no-current','40354_2016')])

    def test_protocol_and_lane_advice(self):
        out,got=self.reasons('advice: protocol 1 blocked')
        proto=[a for a in out['lanes'][0]['advice'] if a['level']=='protocol'][0]
        self.assertEqual((proto['reason'],proto['dead'],proto['protocol'],proto['to_protocol']),('protocol-blocked',2,'wireguard','openvpn'))
        self.assertIn(('protocol','protocol-failing',None),self.reasons('advice: protocol 1 failing')[1])
        self.assertEqual(self.reasons('advice: everything down')[1],[('lane','all-down',None)])
        # both tunnels failing while servers still answer the ping: no "internet" advice
        self.assertNotIn('all-down',[r for _,r,_ in self.reasons('both channels down')[1]])

    def test_every_item_has_the_same_keys(self):
        for c in CASES['view']:
            for lane in (c['expect'] or {}).get('lanes',[]):
                for item in lane['advice']:self.assertEqual(sorted(item),sorted(L.ADVICE_KEYS),c['name'])


class NoWrites(unittest.TestCase):
    """Step 1 only watches: the lanes code has no I/O at all, and the discovery reads only `uci show`."""
    def test_lanes_code_has_no_io(self):
        py=(LIB/'lanes.py').read_text(encoding='utf-8');lua=(LIB/'lua/lanes.lua').read_text(encoding='utf-8')
        import io as _io,tokenize
        names={tok.string for tok in tokenize.generate_tokens(_io.StringIO(py).readline) if tok.type==tokenize.NAME}
        for word in ('open','subprocess','os','uci','write','exec','socket','system','popen'):
            self.assertNotIn(word,names,word)
        self.assertEqual(re.findall(r'(?m)^import (\w+)',py),['math','server_pick'])
        code_lua='\n'.join(line.split('--')[0] for line in lua.split('\n'))
        for word in ('io.','os.','uci','write','exec','popen','require(\'sys\')'):
            self.assertNotIn(word,code_lua,word)
        self.assertEqual(re.findall(r"require\('([a-z_]+)'\)",lua),['canon','server_pick'])

    def test_discovery_reads_only(self):
        """Every job case: the uci commands are `uci -q -X show` reads; nothing sets or commits uci, no ifdown/ifup;
        a switched-off job writes only its own RAM block (server_pick_cases.json job cases)."""
        cases=json.loads((HERE/'server_pick_cases.json').read_text(encoding='utf-8'))
        for c in cases['job']:
            for argv in c['expect']['exec']:
                if argv[0]=='uci':self.assertEqual(argv[:4],['uci','-q','-X','show'],c['name'])
            # a12-70: + the RAM byte-counter sample of the data-plane signal (server_pick.TXRX_FILE) when a failed tunnel was measured
            if c['request'].get('enabled') is not True:self.assertEqual([k for k in c['expect']['writes'] if k!='/run/tunnel-txrx.json'],['/run/server-pick.json'],c['name'])
            for tunnel in c['expect']['result']['tunnels']:
                self.assertIn('rule',tunnel);self.assertIn('provider',tunnel)

    def test_monitors_publish_status_lanes(self):
        agent=(LIB/'agent.py').read_text(encoding='utf-8');monitor=(LIB/'lua/monitor.lua').read_text(encoding='utf-8')
        self.assertIn("status['lanes']=lanes.view(",agent);self.assertIn("status.lanes=",monitor)


if __name__=='__main__':
    unittest.main()
