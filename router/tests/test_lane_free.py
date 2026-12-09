# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-19 free route behaviour (lane_free.py / lua/lane_free.lua, the free route path of lane_dispatch / lane_apply,
pair_auto.lane_start, the Telegram country notice). Shared cases lane_free_cases.json, replayed by tests/lua/test_lane_free.lua."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import lane_apply as A  # noqa: E402
import lane_dispatch as D  # noqa: E402
import lane_free as F  # noqa: E402
import gen_lane_free_cases as G  # noqa: E402

CASES=json.loads((HERE/'lane_free_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=True,separators=(',',':'))


class Shared(unittest.TestCase):
    def test_file_current(self):
        self.assertEqual((HERE/'lane_free_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_lane_free_cases.py')

    def test_rules(self):
        by={c['name']:c['expect'] for c in CASES['decide']}
        first=by['level 1: own chain dead -> fastest alive server of the pool on the carrying protocol (DE -> PL)']
        self.assertEqual((first['action'],first['reason'],first['to'],first['country_change'],first['execute']),('server','free-route','10_6',{'from':'DE','to':'PL'},True))
        self.assertEqual(first['tunnel_id'],7001,'inside the own tunnel of the lane, never another tunnel at level 1')
        self.assertEqual(by['level 0: blocked as before']['reason'],'blocked')
        self.assertEqual(by['the blocked country of the last check is skipped (PL -> NL next)']['country_change'],{'from':'DE','to':'NL'})
        self.assertEqual(by['guards stay: the pair is switching -> wait pair-busy']['queued'],'server')
        self.assertEqual(by['every lane down and nothing answers: wan (never a free route)']['reason'],'wan')
        two=[c for c in CASES['all'] if c['name'].startswith('level 2')][0]['expect']['borrow']
        self.assertEqual((two['applied'],two['borrow']['donor']),('FREE-ROUTE-L2-PENDING',7003),'level 2: decision only')
        self.assertNotIn('borrow',[c for c in CASES['all'] if c['name'].startswith('level 1')][0]['expect'])
        req=CASES['request'][0]['expect']
        self.assertEqual((req['country_change'],req['check_url'],req['free_route']),({'from':'DE','to':'PL'},'https://video.example.com/',1))
        self.assertTrue(A.request_valid(dict(req,time=G.NOW),G.NOW+1,{'lanes':True,'lanes_auto':'7001'}),'the supervisor accepts the hand-off')

    def test_owner_decisions_12_11(self):
        by={c['name']:c['expect'] for c in CASES['decide']}
        j=by['stable, free route confirmed: protocol jump into another country']
        self.assertEqual((j['action'],j['reason'],j['to_tunnel_id']),('protocol','protocol',7002),'(3) a confirmed Stable lane jumps protocol')
        self.assertEqual(by['stable without a free route: waits for its country (as before)']['reason'],'country')
        first=by['level 1: own chain dead -> fastest alive server of the pool on the carrying protocol (DE -> PL)']
        self.assertEqual(first['purpose'],'Видео','(1) the wizard name travels with the move')
        w=next(x for x in CASES['after'] if x['name'].startswith('DONE with a long page'))
        self.assertTrue(w['expect']['line'].startswith('LANE-COUNTRY-CHANGED: lane 7001 «Видео»: '));self.assertEqual(w['expect']['rec']['purpose'],'Видео')
        named=CASES['purposes'][0]['expect']['lanes'][0]['purpose'];self.assertEqual(named,'Видео')
        self.assertEqual([l.get('purpose') for l in CASES['purposes'][1]['expect']['lanes']],[None,'Банк'],'first name wins, control characters refused')
        for c in CASES['purposes']:self.assertEqual(F.name_purposes(json.loads(json.dumps(c['view'])),c['settings']),c['expect'])

    def test_replay(self):
        for c in CASES['decide']:
            with self.subTest(c['name']):
                d,m=D.decide(c['view'],c['settings'],c['ctx'],G.NOW,c['memory'],7001)
                self.assertEqual(canonical(d),canonical(c['expect']));self.assertEqual(canonical(m),canonical(c['expect_memory']))
        for c in CASES['context']:self.assertEqual(A.journal_context(c['rec'],7001,c['now']),c['expect'],c['name'])
        for v in CASES['verdict']:self.assertEqual(F.check_verdict(v['text']),v['expect'],v['name'])

    def test_rows_and_wiring(self):
        auto=(LIB/'pair_auto.py').read_text(encoding='utf-8');lua=(LIB/'lua/pair.lua').read_text(encoding='utf-8')
        self.assertIn('lane_free.after_apply(io,done,row',auto);self.assertIn("require('lane_free').after_apply(io_,done,row",lua)
        rows=(HERE.parent/'error_rows_extra.inc.js').read_text(encoding='utf-8')
        for code in ('LANE-CHECK-BLOCKED','LANE-COUNTRY-CHANGED','FREE-ROUTE-L2-PENDING'):self.assertIn('["'+code+'"',rows)
        argv=F.check_argv('https://video.example.com/','wgclient2')
        self.assertEqual(argv[argv.index('--interface')+1],'wgclient2');self.assertIn('--max-redirs',argv)

    @unittest.skipUnless(LUA,'no Lua')
    def test_lua_twin(self):
        r=subprocess.run([LUA,str(HERE/'lua/test_lane_free.lua')],capture_output=True,text=True,timeout=300)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)


class Telegram(unittest.TestCase):
    def setUp(self):
        import contextlib,tempfile
        from unittest import mock
        import agent  # noqa: F401
        import telegram_report
        self.T=telegram_report
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.persist=Path(tmp.name);self.sent=[]
        @contextlib.contextmanager
        def nolock(path):yield
        for p in (mock.patch('auto_control.control_lock',nolock),mock.patch.object(telegram_report,'option',lambda n:'ru' if n=='appearance_language' else ''),
                  mock.patch.object(telegram_report,'send_message',lambda c,t:self.sent.append(t))):
            p.start();self.addCleanup(p.stop)

    def test_one_message_per_change(self):
        status={'lanes':{'apply':{'phase':'DONE','lane_id':7001,'time':G.NOW,'country_change':{'from':'DE','to':'PL'},'server_line':'WireGuard · Poland · 185.12.34.66 (10_6)'}}}
        named=dict(status['lanes']['apply'],purpose='Видео',time=G.NOW+1)
        self.T.lane_country_notice({},{'lanes':{'apply':named}},{},1,runtime=self.persist,persist=self.persist)
        self.assertTrue(self.sent.pop().startswith('HomenSAI Auto VPN: полоса «Видео»: страна выхода сменилась DE → PL'),'(1) the wizard name')
        s=self.T.lane_country_notice({},status,{},1,runtime=self.persist,persist=self.persist)
        self.assertEqual(self.sent,['HomenSAI Auto VPN: полоса 7001: страна выхода сменилась DE → PL (свой сервер недоступен)'+chr(10)+
                                    'Сервер: WireGuard · Poland · 185.12.34.66 (10_6)'+chr(10)+'Код LANE-COUNTRY-CHANGED.'])
        self.T.lane_country_notice({},status,s,2,runtime=self.persist,persist=self.persist);self.assertEqual(len(self.sent),1,'once')
        for junk in ({'lanes':{'apply':dict(status['lanes']['apply'],phase='ROLLED-BACK')}},{'lanes':{'apply':dict(status['lanes']['apply'],country_change=None)}},{},None):
            self.T.lane_country_notice({},junk,{},3,runtime=self.persist,persist=self.persist)
        self.assertEqual(len(self.sent),1)
        import telegram_state
        self.assertTrue(telegram_state.valid(s))


if __name__=='__main__':
    unittest.main()
