"""Lane statistics for the page "Многополосный режим" (lane_stats.py / lua/lane_stats.lua).

The cases are shared with tests/lua/test_lane_stats.lua (lane_stats_cases.json): Python and Lua give the same answer,
byte for byte. The hand-written checks restate the rules instead of trusting the generated expectations: nearest-rank
percentiles, one measurement counted once, a country change needs both countries, nothing invented without history."""
import copy
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tokenize
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import lane_stats as LS  # noqa: E402

CASES=json.loads((HERE/'lane_stats_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


class SharedCases(unittest.TestCase):
    def test_cases(self):
        for c in CASES['stats']:
            with self.subTest(c['name']):
                self.assertEqual(canonical(LS.stats(c['view'],c['history'],c['now'])),canonical(c['expect']))

    def test_enough_distinct_cases(self):
        names=[c['name'] for c in CASES['stats']]
        self.assertGreaterEqual(len(names),12);self.assertEqual(len(names),len(set(names)))

    @unittest.skipUnless(LUA,'lua5.1 not installed')
    def test_lua_twin(self):
        result=subprocess.run([LUA,str(HERE/'lua/test_lane_stats.lua')],capture_output=True,text=True,timeout=120)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


VIEW={'lanes':[{'lane_id':1,'protocols':[
    {'position':1,'protocol':'wireguard','tunnel_id':1,'interface':'wgclient1','state':'up',
     'servers':[{'profile_id':'wireguard:peer_1','country':'DE','current':True}]},
    {'position':2,'protocol':'openvpn','tunnel_id':2,'interface':'ovpnclient1','state':'up',
     'servers':[{'profile_id':'openvpn:1_1','current':True}]}]}]}


def sample(k,rtt,generation=None):
    return {'sequence':k,'time':1000+k,'state':'ARMED','codes':[],
            'latency':{'profile':'wireguard:peer_1','metric':'https-rtt-ms','time':1000+k,'rtt_ms':rtt,'interface':'wgclient1',
                       'generation':generation or '%032x'%k}}


class HandChecked(unittest.TestCase):
    def latency(self,events):
        return LS.stats(VIEW,{'detail_days':1,'events':events},2000)['lanes']['1']['latency']

    def test_nearest_rank_percentiles(self):
        # 20 samples 10..200 ms: p50 = the 10th (100), p95 = the 19th (190); never an interpolated value
        self.assertEqual(self.latency([sample(k,10*k) for k in range(20,0,-1)]),{'count':20,'p50_ms':100,'p95_ms':190})
        self.assertEqual(self.latency([sample(1,9.9),sample(2,7.2)]),{'count':2,'p50_ms':7,'p95_ms':9})
        self.assertEqual(self.latency([]),{'count':0,'p50_ms':None,'p95_ms':None})

    def test_one_measurement_counted_once(self):
        twice=[sample(1,30),dict(sample(1,30),sequence=2,time=1002)]
        self.assertEqual(self.latency(twice)['count'],1)

    def test_country_needs_both_ends(self):
        switch={'sequence':5,'time':1500,'state':'COMMITTED','codes':[],'from_profile_id':'wireguard:peer_1',
                'destination_profile_id':'openvpn:1_1','counted_metrics':['committed']}
        card=LS.stats(VIEW,{'detail_days':1,'events':[switch]},2000)['lanes']['1']
        self.assertEqual(card['switches']['last'][0]['reason'],'protocol')   # openvpn:1_1 has no country
        self.assertEqual(card['reserve_s'],500)                               # 1500 -> 2000 on step 2

    def test_nothing_invented_without_history(self):
        for c in CASES['stats']:
            for card in (c['expect'].get('lanes') or {}).values():
                if card['events']==0:
                    self.assertEqual((card['switches']['count'],card['minutes_without_vpn'],card['reserve_s'],card['failures'],card['last_event']),
                                     (0,0,0,{},None),c['name'])
                    self.assertEqual(card['latency'],{'count':0,'p50_ms':None,'p95_ms':None},c['name'])

    def test_rule_selectors_never_published(self):
        for c in CASES['stats']:self.assertNotIn('signature',canonical(c['expect']),c['name'])

    def test_inputs_untouched(self):
        for c in CASES['stats']:
            view,history=copy.deepcopy(c['view']),copy.deepcopy(c['history'])
            LS.stats(view,history,c['now'])
            self.assertEqual((view,history),(c['view'],c['history']),c['name'])

    def test_junk_never_raises(self):
        junk=[None,0,-1,1.5,float('nan'),float('inf'),'x',True,[],{},[None],{'lanes':5,'events':5},
              {'lanes':[{'lane_id':1,'protocols':[{'position':1,'servers':[None,{'profile_id':5},{'profile_id':'a','current':True}]}]}]},
              {'detail_days':1,'events':[{'time':float('inf')},{'time':5,'latency':[]},{'time':5,'codes':[[]],'counted_metrics':[{}]}]},
              {'lanes':[{'lane_id':1,'protocols':[{'position':1,'state':[],'servers':[{'profile_id':'a','country':{}}]}]}],
               'events':[{'time':1,'source':'a','counted_metrics':['committed','rollbacks'],'state':'BLOCKED'}]}]
        for view in junk:
            for history in junk:
                for now in (None,'x',0,1000,float('nan'),10**30):
                    self.assertIsInstance(LS.stats(view,history,now),dict)


class NoIO(unittest.TestCase):
    def test_lane_stats_code_has_no_io(self):
        py=(LIB/'lane_stats.py').read_text(encoding='utf-8');lua=(LIB/'lua/lane_stats.lua').read_text(encoding='utf-8')
        names={tok.string for tok in tokenize.generate_tokens(io.StringIO(py).readline) if tok.type==tokenize.NAME}
        for word in ('open','subprocess','os','uci','write','exec','socket','system','popen','time'):
            self.assertNotIn(word,names,word)
        self.assertEqual(re.findall(r'(?m)^import (\w+)',py),['math'])
        code_lua='\n'.join(line.split('--')[0] for line in lua.split('\n'))
        for word in ('io.','os.','uci','write','exec','popen'):
            self.assertNotIn(word,code_lua,word)
        self.assertEqual(re.findall(r"require\('([a-z_]+)'\)",lua),['canon'])


if __name__=='__main__':
    unittest.main()
