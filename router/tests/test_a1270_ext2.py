"""a12-70 «Внешние причины» G2: ext_gl (D1-D6), ext_router (E1-E4), ext_uplink (C1-C2), ext_provider2 (A6-A10), ext_inputs.
Lua twin: tests/lua/test_a1270_ext2.lua (shared cases: tests/ext2_cases.json)."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

LIB=Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import ext2_lib
import ext_gl
import ext_inputs
import ext_provider2
import ext_router
import ext_uplink

CASES=json.loads((Path(__file__).resolve().parent/'ext2_cases.json').read_text(encoding='utf-8'))
MODULES={'ext_gl':ext_gl,'ext_router':ext_router,'ext_uplink':ext_uplink,'ext_provider2':ext_provider2}
ROOT=Path(__file__).resolve().parents[2]


def run(mod,case):
    state=mod.new_state()
    for e in case['events']:mod.observe(state,copy.deepcopy(e))
    return state,mod.detect(state,case['now'])


def ints_and_strings(v):
    if isinstance(v,bool) or v is None or isinstance(v,str):return True
    if isinstance(v,int):return True
    if isinstance(v,dict):return all(isinstance(k,str) and ints_and_strings(x) for k,x in v.items())
    if isinstance(v,list):return all(ints_and_strings(x) for x in v)
    return False


class Shared(unittest.TestCase):
    def test_cases(self):
        for name,mod in MODULES.items():
            for case in CASES['modules'][name]:
                _state,found=run(mod,case)
                got=[{k:f[k] for k in ('pattern','confidence','since','evidence')} for f in found]
                want=[{k:x[k] for k in ('pattern','confidence','since','evidence')} for x in case['expect']]
                self.assertEqual(got,want,name+': '+case['name'])
                for f,x in zip(found,case['expect']):
                    if 'servers' in x:self.assertEqual(f['servers'],x['servers'],case['name'])
                    if 'subject' in x:self.assertEqual(f['subject'],x['subject'],case['name'])

    def test_finding_shape(self):
        keys={'group','pattern','code','db','numeric','confidence','since','subject','evidence','servers','explain','advice'}
        seen=set()
        for name,mod in MODULES.items():
            for case in CASES['modules'][name]:
                _s,found=run(mod,case)
                for f in found:
                    self.assertEqual(set(f),keys,case['name']);self.assertTrue(ints_and_strings(f),case['name'])
                    self.assertEqual(f['group'],mod.GROUP);self.assertIn(f['pattern'],mod.PATTERNS)
                    db,numeric,_ru,_en=mod.CODES[f['pattern']]
                    self.assertEqual((f['db'],f['numeric']),(db,numeric))
                    self.assertLessEqual(len(f['servers']),8)
                    for part in ('explain','advice'):
                        for lang in ('ru','en'):
                            text=f[part][lang]
                            self.assertNotRegex(text,r'\{[a-z_]+\}',case['name'])
                    self.assertIn('вероятно',f['explain']['ru'].lower(),case['name']);self.assertIn('likely',f['explain']['en'],case['name'])
                    seen.add(f['pattern'])
        every=set().union(*(m.PATTERNS for m in MODULES.values()))
        self.assertEqual(seen,every,'every pattern has a positive case')

    def test_codes_range_and_unique(self):
        nums=[]
        for mod in MODULES.values():
            self.assertEqual(set(mod.CODES),set(mod.PATTERNS));self.assertEqual(set(mod.TEXTS),set(mod.PATTERNS))
            for alias,(db,numeric,ru,en) in mod.CODES.items():
                n=int(db.rsplit('-',1)[1]);nums.append(n)
                self.assertTrue(70<=n<=119,alias);self.assertTrue(db.startswith('VPN-EXT-'))
                self.assertEqual(numeric,ext2_lib.NUMERIC+db[-3:]);self.assertTrue(ru and en)
        self.assertEqual(len(nums),len(set(nums)))

    def test_rings_stay_bounded(self):
        """A long run of passes keeps every list of the state at its cap."""
        for name,mod in MODULES.items():
            state=mod.new_state()
            for i in range(2000):
                t=1000+i*30
                inp={'gl_auth_total':i*3,'fw_reload_total':i,'policy_foreign':i%2==0,'our_write_t':t-500,'config_change_t':t,
                     'rpc_total':i*5,'rpc_timeout_total':i*3,'boot':{'id':'b%d'%i,'t':t,'kind':'crash'},'mem_total_kb':500000,
                     'mem_avail_kb':1000,'ours_rss_kb':100,'thermal_mc':99000,'apcli':{'up':i%2==0,'signal':-90,'channel':1+i%11,
                     'auth_fail_total':i},'api':{'t':t,'ok':False,'why':'garbage'},'servers':[{'host':'h%d'%(i%50),'listed':False}],
                     'tunnel_dns':{'t':t,'ok':False,'tunnel_ok':True},'endpoints_t':t,'endpoints':[{'host':'e%d'%(i%50),'expected':'a','seen':'b'}]}
                mod.observe(state,{'kind':'pass','t':t,'wan_ok':True,'status':{'events':[{'time':t,'code':'OVPN-AUTH-CLIENT-HELD'},
                            {'time':t,'code':'PAIR-EXTERNAL-CONFIG-CHANGE'},{'time':t,'code':'NET-FREEZE-CANARY-REBOOTED'}],'ext_inputs':inp}})
                mod.observe(state,{'kind':'check_result','t':t,'step':{'kind':'wireguard','host':'w'},'verdict':'silent'})
            for k,v in state.items():
                if isinstance(v,list):self.assertLessEqual(len(v),32,name+'.'+k)
            mod.detect(state,1000+2000*30)

    def test_lua_twin_has_the_same_texts_and_constants(self):
        for name,mod in MODULES.items():
            lua=(LIB/'lua'/(name+'.lua')).read_text(encoding='utf-8')
            for alias in mod.PATTERNS:
                for text in mod.TEXTS[alias]+mod.CODES[alias][2:]:self.assertIn(text,lua,name+' '+alias)
            for const,value in vars(mod).items():
                if re.fullmatch(r'[A-Z][A-Z0-9_]+',const) and isinstance(value,int) and not isinstance(value,bool):
                    m=re.search(r'M\.'+const+r'=([0-9*+-]+)[;\n]',lua)
                    self.assertIsNotNone(m,name+'.'+const)
                    self.assertEqual(eval(m.group(1)),value,name+'.'+const)

    def test_inputs_parsers(self):
        I=CASES['inputs']
        for text,want in I['meminfo']:self.assertEqual(list(ext_inputs.parse_meminfo(text)),want)
        for text,want in I['rss']:self.assertEqual(list(ext_inputs.parse_rss(text)),want)
        for text,want in I['df']:self.assertEqual(list(ext_inputs.parse_df(text)),want)
        for texts,want in I['thermal']:self.assertEqual(ext_inputs.parse_thermal(texts),want)
        for text,want in I['iwinfo']:self.assertEqual(ext_inputs.parse_iwinfo(text),want)

    def test_inputs_sample_excludes_our_processes(self):
        files={'/proc/meminfo':'MemTotal: 500000 kB\nMemAvailable: 30000 kB\n',
               '/proc/1/status':'Name:\tlua\nVmRSS:\t20000 kB\n','/proc/1/cmdline':'/usr/bin/lua\x00/usr/lib/homensai-vpn/lua/monitor.lua',
               '/proc/2/status':'Name:\tAdGuardHome\nVmRSS:\t200000 kB\n','/proc/2/cmdline':'/usr/bin/AdGuardHome',
               '/proc/3/status':'Name:\tkthreadd\n','/sys/class/thermal/thermal_zone0/temp':'51000\n'}
        globs={'/proc/[0-9]*/status':['/proc/1/status','/proc/2/status','/proc/3/status'],
               '/sys/class/thermal/thermal_zone*/temp':['/sys/class/thermal/thermal_zone0/temp']}
        def boom(_name):raise OSError('no')
        out=ext_inputs.sample({'read':files.get,'glob':globs.get,'run':boom})
        self.assertEqual(out,{'mem_total_kb':500000,'mem_avail_kb':30000,'ours_rss_kb':20000,'foreign_top':'AdGuardHome',
                              'foreign_top_kb':200000,'thermal_mc':51000})

    def test_only_reports(self):
        """No module imports anything that could switch: only ext2_lib (and re in ext_inputs)."""
        for name in list(MODULES)+['ext_inputs','ext2_lib']:
            src=(LIB/(name+'.py')).read_text(encoding='utf-8')
            imports=set(re.findall(r'^import (\w+)',src,re.M))|set(re.findall(r'^from (\w+)',src,re.M))
            self.assertLessEqual(imports,{'ext2_lib','re'},name)


if __name__=='__main__':
    unittest.main()
