# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-18: RPC boot_timeline (boot_timeline_rpc.py) - the shared cases (Python = Lua, tests/lua/test_boot_timeline_rpc.lua),
the cache rules, the agent.py method and the dispatcher route."""
import json
import subprocess
import shutil
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import boot_timeline_rpc as R  # noqa: E402
import gen_boot_timeline_rpc_cases as G  # noqa: E402

CASES=json.loads((HERE/'boot_timeline_rpc_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False)


class SharedCases(unittest.TestCase):
    def test_cases_file_is_current(self):
        self.assertEqual((HERE/'boot_timeline_rpc_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_boot_timeline_rpc_cases.py')

    def test_worlds(self):
        for w in CASES['worlds']:
            with self.subTest(w['name']):
                self.assertEqual(canonical(G.run(w)),canonical(w['expect']))

    @unittest.skipUnless(LUA,'no Lua interpreter')
    def test_lua_twin(self):
        result=subprocess.run([LUA,str(HERE/'lua/test_boot_timeline_rpc.lua')],capture_output=True,text=True,timeout=300)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


class Rules(unittest.TestCase):
    def by(self,start):return next(w for w in CASES['worlds'] if w['name'].startswith(start))

    def test_once_per_boot(self):
        self.assertEqual(self.by('within a minute')['expect']['logreads'],0,'within a minute: no logread')
        self.assertEqual(self.by('a minute later')['expect']['logreads'],1)
        frozen=self.by('frozen: never rebuilt')['expect']
        self.assertEqual((frozen['logreads'],frozen['writes'],frozen['reply']['frozen']),(0,{},True))
        self.assertTrue(self.by('first build after 900 s')['expect']['reply']['frozen'])

    def test_servers_by_the_standard_line(self):
        ru=self.by('first open during the boot')['expect']['reply']['lines']['ru']
        self.assertIn('+070 с  Auto   клиенты в интернете через WireGuard · Германия · 185.230.12.34 (10004_2006)',ru)
        en=self.by('no server block yet')['expect']['reply']['lines']['en']
        self.assertIn('+070 s  Auto   clients online via WireGuard (peer_2006)',en)
        cache=json.loads(self.by('first open during the boot')['expect']['writes']['/run/boot-timeline.json'])
        self.assertTrue(any('wireguard:peer_2006' in r['text_en'] for r in cache['rows']),'the cache keeps the raw id; names at every answer')

    def test_never_raises_and_no_network_commands(self):
        def boom(*a):raise RuntimeError('x')
        reply=R.answer({},{'read':boom,'logread':boom,'mtime':boom,'wall':boom,'write':boom,'runtime':'/run','places':boom})
        self.assertEqual((reply['rows'],reply['frozen']),([],False))
        # the only command either twin runs is logread (no iptables/ip during the boot, no xtables lock)
        py=(LIB/'boot_timeline_rpc.py').read_text(encoding='utf-8');lua=(LIB/'lua/boot_timeline_rpc.lua').read_text(encoding='utf-8')
        self.assertEqual(py.count('subprocess.run('),1);self.assertIn("subprocess.run(['logread']",py)
        self.assertEqual(lua.count('exec('),1);self.assertIn("sys.exec({'logread'}",lua)
        self.assertNotIn('popen',py+lua)

    def test_agent_method_and_dispatcher(self):
        agent=(LIB/'agent.py').read_text(encoding='utf-8')
        self.assertIn("'boot_timeline':{}",agent);self.assertIn("if method=='boot_timeline':",agent)
        dispatcher=(HERE.parent/'files/usr/libexec/rpcd/homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('call:boot_timeline:2)',dispatcher);self.assertIn('lua/boot_timeline_rpc.lua call boot_timeline',dispatcher)
        acl=json.loads((HERE.parent/'files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text())['luci-app-homensai-vpn']
        self.assertIn('boot_timeline',acl['read']['ubus']['homensai-vpn']);self.assertNotIn('boot_timeline',acl['write']['ubus']['homensai-vpn'])


class OnlineNotice(unittest.TestCase):
    """Part D: «internet for the devices N s after power-on» once per boot (telegram_report.boot_online_notice)."""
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

    def io(self,uptime,boot='b0a1'):
        w=G.World({'files':{'/proc/uptime':uptime,'/proc/sys/kernel/random/boot_id':boot+chr(10)},'logread':G.LOG,'wall':G.EPOCH+500,
                   'mtimes':{'/tmp/run/vpn-client-booted':int(G.SAMPLE['files']['vpn_client_booted_mtime'])}})
        return w.io()

    def test_once_per_boot_after_900_s(self):
        self.assertEqual(self.T.boot_online_notice({},{},1,runtime=self.persist,persist=self.persist,io=self.io('400.5 1')),{},'before 900 s: nothing')
        io=self.io('950.5 1')
        self.assertEqual(self.T.boot_online_notice({},{},1,runtime=self.persist,persist=self.persist,io=io),{},'no frozen timeline yet: nothing (no logread in a Telegram round)')
        import boot_timeline_rpc
        self.assertTrue(boot_timeline_rpc.answer({},io)['frozen'])  # the RPC built and froze this boot's timeline
        s=self.T.boot_online_notice({},{},1,runtime=self.persist,persist=self.persist,io=io)
        self.assertEqual(self.sent,['HomenSAI Auto VPN: интернет у устройств через 70 с после включения (Пульт → Журнал → «Загрузка по секундам»)\nКод: '
                                    +self.T._code_line('TELEGRAM-BOOT-ONLINE','ru')])  # a12-55 E1: the code line of every Telegram notice
        self.assertEqual(s['boot_online_id'],'b0a1')
        self.T.boot_online_notice({},s,2,runtime=self.persist,persist=self.persist,io=self.io('990 1'));self.assertEqual(len(self.sent),1,'once per boot')
        self.T.boot_online_notice({},{'boot_carry_id':'b0a2'},3,runtime=self.persist,persist=self.persist,io=self.io('990 1','b0a2'))
        self.assertEqual(len(self.sent),1,'the power-cut carry notice of this boot was told: one message per boot')
        import telegram_state
        self.assertTrue(telegram_state.valid(s))

    def test_texts(self):
        import boot_timeline as bt
        self.assertEqual(bt.devices_online([{'t':5,'code':'BOOT-TL-GL-FW-STATE'},{'t':9,'code':'BOOT-TL-AUTO-CARRY-OFF','detail':'SESSION-GL'}]),9)
        self.assertIsNone(bt.devices_online([{'t':True,'code':'BOOT-TL-AUTO-CARRY-ON'},'x']));self.assertIsNone(bt.devices_online(None))
        self.assertEqual(bt.online_text(70,None),bt.online_text(70,'en')+chr(10)*2+bt.online_text(70,'ru'))


if __name__=='__main__':
    unittest.main()
