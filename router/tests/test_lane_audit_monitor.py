# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-18 part A: the monitor side of lane_audit (log once, page journal rows, Telegram texts, wizard invitation).
Shared cases lane_audit_monitor_cases.json, replayed by tests/lua/test_lane_audit_monitor.lua."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'));sys.path.insert(0,str(HERE))
import lane_audit as A  # noqa: E402
import gen_lane_audit_monitor_cases as G  # noqa: E402

CASES=json.loads((HERE/'lane_audit_monitor_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


class Monitor(unittest.TestCase):
    def test_cases_file_is_current(self):
        self.assertEqual((HERE/'lane_audit_monitor_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_lane_audit_monitor_cases.py')

    def test_log_once(self):
        fs=CASES['findings'];new,keys=A.news(fs,None)
        self.assertEqual(len(new),len(keys),'duplicates written once');self.assertEqual(A.news(fs,keys),([],keys),'nothing new: nothing written')
        fs=list({A.key(f):f for f in fs}.values())
        gone,k2=A.news(fs[1:],keys);self.assertEqual(gone,[]);back,_=A.news(fs,k2);self.assertEqual([A.key(f) for f in back],[A.key(fs[0])],'gone and back: written again')

    def test_texts(self):
        row=next(r for r in CASES['rows'] if r['finding']['code']==A.ONE)
        self.assertRegex(row['log'],r'^LANE-COUNTRY-ONE-PROTOCOL: lane [0-9]+.* red, country [A-Z?]+, protocol (WireGuard|OpenVPN): .+ Fix: In the GL panel')
        self.assertTrue(row['ru'].startswith('HomenSAI Auto VPN: полоса ')and'Как устранить: В панели GL добавьте серверы' in row['ru'])
        self.assertEqual(row['both'],row['en']+'\n\n'+row['ru'])
        self.assertEqual([e['state'] for r in CASES['rows'] for e in r['events'] if r['finding']['severity']=='red'][:1],['LANE-AUDIT-ERROR'])
        self.assertIn('LANE-AUDIT-UNAVAILABLE',[e['state'] for r in CASES['rows'] for e in r['events'] if r['finding']['severity']=='yellow'])

    def test_places_and_invite(self):
        v=next(x for x in CASES['views'] if x['name'].startswith('lanes_cases view with'))
        self.assertTrue(v['places'] and all(len(c)==2 and c.isupper() for c in v['places'].values()),'only valid ISO2 of a known source, upper case')
        self.assertIsNone(next(x for x in CASES['views'] if x['name']=='one lane')['invite'])
        self.assertEqual(next(x for x in CASES['views'] if x['name'].startswith('two lanes'))['invite'],{'lanes':2,'signature':'3,9'})

    @unittest.skipUnless(LUA,'no Lua interpreter')
    def test_lua_twin(self):
        r=subprocess.run([LUA,str(HERE/'lua/test_lane_audit_monitor.lua')],capture_output=True,text=True,timeout=120)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)


class TelegramNotice(unittest.TestCase):
    """One message per new finding, at-least-once ledger, forgotten when resolved (telegram_report.lane_audit_notice)."""
    def setUp(self):
        import contextlib,tempfile
        from unittest import mock
        import agent  # noqa: F401
        import telegram_report
        self.T=telegram_report
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.runtime=Path(tmp.name);self.persist=Path(tmp.name)/'persist';self.persist.mkdir()
        self.sent=[];self.fail=[]
        def send(config,text):
            if self.fail:raise self.fail.pop(0)
            self.sent.append(text)
        @contextlib.contextmanager
        def nolock(path):yield
        for p in (mock.patch('auto_control.control_lock',nolock),mock.patch.object(telegram_report,'option',lambda n:'ru' if n=='appearance_language' else ''),
                  mock.patch.object(telegram_report,'send_message',send)):
            p.start();self.addCleanup(p.stop)

    def notice(self,audit,state,now=1000.0):
        return self.T.lane_audit_notice({},{'lanes':{'audit':audit}},state,now,runtime=self.runtime,persist=self.persist)

    def test_one_message_per_new_finding(self):
        fs=list({A.key(f):f for f in CASES['findings']}.values())[:3]
        s=self.notice(fs,{});self.assertEqual(len(self.sent),1);self.assertTrue(self.sent[0].startswith('HomenSAI Auto VPN: полоса '))
        s=self.notice(fs,s);s=self.notice(fs,s);self.assertEqual(len(self.sent),3,'one per round')
        s=self.notice(fs,s);self.assertEqual(len(self.sent),3,'all told: nothing more')
        import telegram_state
        s=self.notice(fs[1:],s);self.assertNotIn(A.key(fs[0]),s['lane_audit_told'],'resolved: forgotten')
        telegram_state.save(s,self.persist)  # deliver() stores the round's state
        s=self.notice(fs,s);self.assertEqual(len(self.sent),4,'back again: told again')
        self.assertTrue(telegram_state.valid(s))
        telegram_state.save(s,self.persist);n=len(self.sent)
        self.notice(fs,{});self.assertEqual(len(self.sent),n,'a second runner with a stale state: the ledger knows')
        self.assertEqual(self.notice('junk',{'x':1}),{'x':1})

    def test_failed_send_is_retried(self):
        from telegram_report import DeliveryError
        fs=CASES['findings'][:1];self.fail=[DeliveryError('TELEGRAM-VPN-WAIT',False)]
        s=self.notice(fs,{});self.assertEqual((self.sent,s['last_code']),([],'TELEGRAM-VPN-WAIT'));self.assertNotIn('lane_audit_told',s)
        s=self.notice(fs,dict(s,attempt=0));self.assertEqual(len(self.sent),1)


if __name__=='__main__':
    unittest.main()
