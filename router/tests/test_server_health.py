# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Dead servers (a12-66, owner 21.11.2026 ~22:05 / ~22:08 «и коды ошибок»): server_health.py against the shared cases (the Lua twin is
checked by tests/lua/test_server_health.lua on the same file), the codes against the error database, the pair hooks, the monitor
fields and the Telegram notice. A dead-server evidence without a code fails here."""
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import server_health as H  # noqa: E402


def _gen():
    spec=importlib.util.spec_from_file_location('gen_server_health_cases',HERE/'gen_server_health_cases.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod


class FakeIo(dict):
    def __init__(self,runtime='/tmp/rt',execute=None):
        files={};logs=[]
        super().__init__(runtime=runtime,read=lambda p:files.get(p),write=lambda p,t:files.__setitem__(p,t) or True,log=logs.append,
                         exec=execute or (lambda argv,seconds:(0,'')))
        self.files=files;self.logs=logs


class SharedCases(unittest.TestCase):
    def setUp(self):
        self.cases=json.loads((HERE/'server_health_cases.json').read_text(encoding='utf-8'))

    def test_cases_current(self):
        """The shared file is what server_health.py gives now (regenerate with gen_server_health_cases.py)."""
        fresh=_gen().build();before=(HERE/'server_health_cases.json').read_text(encoding='utf-8')
        self.assertEqual(json.loads(fresh),json.loads(before),'server_health_cases.json is stale: run router/tests/gen_server_health_cases.py')

    def test_views_every_item_coded(self):
        for c in self.cases['view']:
            v=H.view(H.load(json.dumps(c['state'])),c['picked'],c['now'],c['k'],c['allow'])
            self.assertEqual(v,c['view'],c['name'])
            for t in v['tunnels']:
                for item in t['dead']:
                    self.assertTrue(item['evidence'],'a dead server without evidence: '+item['profile'])
                    for x in [item,item['advice']]+item['evidence']:
                        self.assertIn(x['code'],H.CODES)
                        vpn,number,ru,en=H.CODES[x['code']]
                        self.assertEqual((x['vpn'],x['number'],x['title_ru'],x['title_en']),(vpn,number,ru,en),x['code'])
                        self.assertRegex(x['vpn'],r'^VPN-SRV-0[0-9]{2}$');self.assertEqual(x['number'],'005-010-'+x['vpn'][-3:])
                    for e in item['evidence']:self.assertTrue(e['say_ru'] and e['say_en'])

    def test_stand_situation(self):
        """21.11.2026: de684/de688 (2067/2068) dead with probe evidence; de1556 (worked) offered first; ua72 hidden unless allowed."""
        v=self.cases['view'][0]['view']
        wg=[t for t in v['tunnels'] if t['tunnel_id']==4192][0]
        self.assertEqual([d['profile'] for d in wg['dead']],['10004_2067','10004_2068'])
        first=wg['dead'][0]
        self.assertIn('хотя ping отвечает (22 мс)',[e for e in first['evidence'] if e['code']==H.SILENT][0]['say_ru'])
        alts=first['advice']['alternatives']
        self.assertEqual([a['profile'] for a in alts],['10004_2066','10004_2074']);self.assertEqual(alts[0]['why'],'worked')
        self.assertEqual(first['advice']['hidden_other_countries'],1)
        allowed=self.cases['view'][1]['view']['tunnels'][0]['dead'][0]['advice']
        self.assertIn('10004_2059',[a['profile'] for a in allowed['alternatives']])
        ov=[t for t in v['tunnels'] if t['tunnel_id']==4193][0]
        self.assertEqual(ov['dead'][0]['advice']['code'],H.NO_ALTERNATIVE)  # ro65: the only other server failed too (k=3: 2037 one failure)
        self.assertEqual(self.cases['view'][3]['view']['dead_count'],0)

    def test_other_cases(self):
        for c in self.cases['k_of']:self.assertEqual(H.k_of(c['in']),c['out'],c)
        for c in self.cases['times']:self.assertEqual((H.times_text(c['ev'],'ru'),H.times_text(c['ev'],'en')),(c['ru'],c['en']))
        for c in self.cases['load']:self.assertEqual(H.load(c['text']),c['state'])
        for c in self.cases['telegram']:self.assertEqual(H.telegram_text(c['tunnel'],c['item'],c['lang']),c['text'])
        for c in self.cases['ovpn']:self.assertEqual(H.ovpn_code(c['text'],c['interface']),c['code'])
        for c in self.cases['probe']:
            effect=H.probe_effect(c['protocol'],c['verdict'])
            self.assertEqual(None if effect is None else list(effect),c['effect'],c)
        self.assertEqual(len(self.cases['probe']),40)  # a12-70: + silent, loaded
        for c in self.cases['scan']:self.assertEqual(list(H.ovpn_scan(c['text'],c['interface'])),[c['code'],c['reason']],c)  # a12-70
        for c in self.cases['reason']:self.assertEqual(H.reason_text(c['line'],c['code']),c['text'],c)
        for c in self.cases['change']:self.assertEqual(H.change_evidence(c['protocol'],c['reason'],c['shook']),c['code'],c)  # a12-69
        self.assertEqual(len(self.cases['change']),60)
        for reason in (H.AUTH_FAILED,H.TLS_FAILED):  # a12-70 NANO-A: an old log line never beats a tunnel that came up
            self.assertIsNone(H.change_evidence('openvpn',reason,True));self.assertEqual(H.change_evidence('openvpn',reason,False),reason)


class Codes(unittest.TestCase):
    """Every code of the module is in the error database with the same numbers and titles, in the UI rows, in the router code map
    and in the Telegram titles of errdb.txt; every evidence kind has a code."""
    def test_evidence_has_codes(self):
        self.assertTrue(set(H.EVIDENCE)<=set(H.CODES))
        for code in H.EVIDENCE:
            for lang in ('ru','en'):self.assertTrue(H.say(code,{'count':2,'first':0,'last':3600,'detail':''},lang))
        with self.assertRaises(KeyError):H.coded('NOT-A-CODE')

    def test_database_and_tables(self):
        db=json.loads((ROOT/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
        by={a:r for r in db['codes'] for a in r.get('aliases') or []}
        rows=(ROOT/'router/error_rows_extra.inc.js').read_text(encoding='utf-8')
        mapped=json.loads((ROOT/'router/tests/errdb_router_codes.json').read_text(encoding='utf-8'))
        table=(ROOT/'router/files/www/luci-static/resources/homensai-vpn/errdb.txt').read_text(encoding='utf-8')
        codes=(ROOT/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        for code,(vpn,number,ru,en) in H.CODES.items():
            r=by.get(code);self.assertIsNotNone(r,code)
            self.assertEqual((r['code'],r['number'],r['title']['ru'],r['title']['en']),(vpn,number,ru,en),code)
            self.assertIn('["%s", '%code,rows,code);self.assertIn(code,mapped,code)
            self.assertIn('t %s %s|%s'%(code,ru,en),table,code)
            # a12-70: a superseded code (052, LEGACY) stays in the database, struck through in ERROR_CODES.md
            self.assertIn(('## ~~%s~~' if code==H.NO_ANSWER else '## %s')%code,codes,code)
        nums=sorted(int(v[0][-3:]) for v in H.CODES.values())
        # a12-70 codes audit: the verdict is SERVER-FAILED-REPEATEDLY (070); SERVER-DEAD (057) is superseded and no code here any more
        self.assertEqual(nums,[50,52,53,54,55,56,58,59,60,63,64,70],'a12-70: + 063 SILENT, 064 LOADED, 070 FAILED-REPEATEDLY (057 superseded)')


class Hooks(unittest.TestCase):
    def test_note_probe_and_change(self):
        io=FakeIo(execute=lambda argv,seconds:(0,'daemon.err openvpn(ovpnclient3)[9]: TLS Error: TLS handshake failed'))
        io.files['/tmp/rt/server-pick.json']=json.dumps({'tunnels':[{'tunnel_id':4192,'candidates':[{'profile':'10004_2067','alive':True,'latency_ms':22}]}]})
        H.note_probe(io,{'tunnel_id':4192,'protocol':'wireguard'},'10004_2067','silent',1000)
        H.note_probe(io,{'tunnel_id':4192,'protocol':'wireguard'},'10004_2067','neighbour',1001)  # codes audit: no evidence
        self.assertEqual(len(H.read(io)['servers']['4192:10004_2067']['streak']),1,'a host held by our other channel is no failure')
        H.note_probe(io,{'tunnel_id':4192,'protocol':'wireguard'},'10004_2067','silent',1001)
        H.note_change_failed(io,{'tunnel_id':4192,'protocol':'wireguard','line':'10004_2067','wait':21},1002)
        e=H.read(io)['servers']['4192:10004_2067']
        self.assertEqual(len(e['streak']),3);self.assertEqual(e['evidence'][H.SILENT]['detail'],'ping 22 ms')
        self.assertNotIn(H.HOST_SHARED,e['evidence'])
        self.assertTrue(any('VPN-SRV-070 (005-010-070) SERVER-FAILED-REPEATEDLY' in l for l in io.logs),io.logs)
        self.assertFalse(any('SERVER-DEAD ' in l or 'VPN-SRV-057' in l for l in io.logs),'the superseded code is never given')
        H.note_change_failed(io,{'tunnel_id':4193,'protocol':'openvpn','interface':'ovpnclient3','line':'40354_2039'},1003)
        self.assertEqual(H.read(io)['servers']['4193:40354_2039']['evidence'][H.TLS_FAILED]['detail'],'TLS Error: TLS handshake failed')  # a12-70: the log text
        H.note_change_failed(io,{'tunnel_id':4192,'protocol':'wireguard','line':'10004_2066'},1004,shook=True)
        self.assertNotIn('4192:10004_2066',H.read(io)['servers'])
        self.assertTrue(H.still_due(io,4192,'10004_2067',1005));self.assertTrue(H.mark_notified(io,4192,'10004_2067',1005))
        self.assertFalse(H.still_due(io,4192,'10004_2067',1006));self.assertTrue(H.still_due(io,4192,'10004_2067',1005+86400))
        H.note_probe(io,{'tunnel_id':4192,'protocol':'wireguard'},'10004_2067','ok',1010)
        self.assertEqual(H.read(io)['servers']['4192:10004_2067']['streak'],[])
        self.assertTrue(any('SERVER-ALIVE-AGAIN' in l for l in io.logs))

    def test_note_probe_openvpn_connect_test(self):
        """a12-67: the verdicts of the OpenVPN connect test before a change are the evidence of the probed server (merge of the
        dead-server statistics with the pre-switch check); a neighbour is no evidence, 'wait' and no verdict write nothing."""
        io=FakeIo()
        tunnel={'tunnel_id':4193,'protocol':'openvpn'}
        for verdict,now in (('auth-failed',2000),('tls-error',2001),('no-answer',2002),('neighbour',2003),('wait',2004),(None,2005),('junk',2006)):
            H.note_probe(io,tunnel,'40354_2039',verdict,now)
        e=H.read(io)['servers']['4193:40354_2039']
        self.assertEqual(len(e['streak']),3)
        self.assertEqual({k:v['detail'] for k,v in e['evidence'].items()},{H.AUTH_FAILED:'20 s',H.TLS_FAILED:'20 s',H.NO_CONNECT:'20 s'})
        self.assertTrue(any('VPN-SRV-070 (005-010-070) SERVER-FAILED-REPEATEDLY' in l for l in io.logs),io.logs)
        H.note_probe(io,tunnel,'40354_2039','ok',2010)
        self.assertEqual(len(H.read(io)['servers']['4193:40354_2039']['streak']),3,'a12-69: the OpenVPN check opens no session - its ok is no evidence')
        H.note_probe(io,{'tunnel_id':4193},'40354_2040','silent',2011)  # no protocol: nothing is guessed
        self.assertNotIn('4193:40354_2040',H.read(io)['servers'])

    def test_openvpn_silent_probe_is_the_no_connect_evidence(self):
        """a12-71 (regression of a12-70): rc 1 of the OpenVPN connect test is 'silent' since a12-70 (server_pick._PROBE_RC), and
        probe_effect waited for the old name 'no-answer' only: the probe left no OVPN-SERVER-NO-CONNECT evidence. Both names do now;
        a WireGuard silent stays WG-SERVER-SILENT, an OpenVPN 'loaded' (never returned) none."""
        self.assertEqual(H.probe_effect('openvpn','silent'),('fail',H.NO_CONNECT,'20 s'))
        self.assertEqual(H.probe_effect('openvpn','no-answer'),('fail',H.NO_CONNECT,'20 s'))
        self.assertEqual(H.probe_effect('wireguard','silent'),('fail',H.SILENT,''))
        self.assertIsNone(H.probe_effect('openvpn','loaded'))
        io=FakeIo()
        H.note_probe(io,{'tunnel_id':4193,'protocol':'openvpn'},'40354_2050','silent',3000)
        self.assertEqual({k:v['detail'] for k,v in H.read(io)['servers']['4193:40354_2050']['evidence'].items()},{H.NO_CONNECT:'20 s'})

    def test_openvpn_change_that_came_up_is_no_connect_failure(self):
        """a12-69 (MT3000 22.11.2026, -68): 40354_2041/2042 came up within 15 s, nothing passed in 60 s and each was recorded
        «did not connect in time». A connected tunnel (shook) gives no evidence unless the log says AUTH_FAILED / TLS."""
        quiet=FakeIo(execute=lambda argv,seconds:(0,'daemon.notice openvpn(ovpnclient3)[9]: Initialization Sequence Completed'))
        H.note_change_failed(quiet,{'tunnel_id':4192,'protocol':'openvpn','interface':'ovpnclient3','line':'40354_2041','wait':60},3000,shook=True)
        self.assertNotIn('4192:40354_2041',H.read(quiet)['servers'])
        H.note_change_failed(quiet,{'tunnel_id':4192,'protocol':'openvpn','interface':'ovpnclient3','line':'40354_2041','wait':60},3001,shook=False)
        self.assertEqual(list(H.read(quiet)['servers']['4192:40354_2041']['evidence']),[H.NO_CONNECT])
        auth=FakeIo(execute=lambda argv,seconds:(0,'daemon.err openvpn(ovpnclient3)[9]: AUTH_FAILED'))
        H.note_change_failed(auth,{'tunnel_id':4192,'protocol':'openvpn','interface':'ovpnclient3','line':'40354_2039'},3002,shook=True)
        self.assertNotIn('4192:40354_2039',H.read(auth)['servers'],'a12-70 NANO-A: up = auth passed; the AUTH_FAILED line is older')
        H.note_change_failed(auth,{'tunnel_id':4192,'protocol':'openvpn','interface':'ovpnclient3','line':'40354_2039'},3003,shook=False)
        self.assertEqual(list(H.read(auth)['servers']['4192:40354_2039']['evidence']),[H.AUTH_FAILED],'AUTH_FAILED counts when not up')

    def test_remember_k_drives_the_log(self):
        io=FakeIo()
        self.assertTrue(H.remember_k(io,5));self.assertFalse(H.remember_k(io,5),'written only when it changes')
        for i in range(4):H.record_fail(io,1,'wireguard','10004_1',H.SILENT,100+i)
        self.assertFalse(any('SERVER-FAILED-REPEATEDLY' in l for l in io.logs),'K=5: four failures are not the verdict')
        H.record_fail(io,1,'wireguard','10004_1',H.SILENT,200)
        self.assertTrue(any('SERVER-FAILED-REPEATEDLY' in l for l in io.logs))
        self.assertEqual(H.allow_other_of([{'lane_id':1,'free_route':True},{'lane_id':2,'free_route':1}]),{'2':True})

    def test_path_and_broken_io(self):
        self.assertEqual(H.path_of({'runtime':'/var/run/homensai-vpn'}),'/etc/homensai-vpn/server-health.json')
        self.assertEqual(H.path_of({'runtime':'/tmp/x'}),'/tmp/x/server-health.json')
        def boom(*a):raise OSError('x')
        broken={'runtime':'/tmp/x','read':boom,'write':boom}
        self.assertIsNone(H.record_fail(broken,1,'wireguard','10004_1',H.SILENT,5))
        H.note_probe(broken,{'tunnel_id':1},'10004_1','silent',5);H.monitor_ok(broken,{'tunnels':[]},[],5)

    def test_monitor_ok(self):
        io=FakeIo()
        picked={'time':2000,'tunnels':[{'tunnel_id':4192,'protocol':'wireguard','interface':'wgclient2','current':'10004_2074'},
                                       {'tunnel_id':4193,'protocol':'openvpn','interface':'ovpnclient3','current':'40354_2039'}]}
        H.record_fail(io,4193,'openvpn','40354_2039',H.NO_CONNECT,2001)
        H.monitor_ok(io,picked,[{'interface':'wgclient2','code':None},{'interface':'ovpnclient3','code':None},{'interface':'x','code':'DNS-001'}],2002)
        s=H.read(io)['servers']
        self.assertEqual(s['4192:10004_2074']['last_ok'],2002);self.assertEqual(len(s['4193:40354_2039']['streak']),1)
        writes=dict(io.files);H.monitor_ok(io,picked,[{'interface':'wgclient2','code':None}],2003)
        self.assertEqual(io.files,writes,'the stamp is rate limited (no flash write within OK_REFRESH)')
        # Nano d1 X1: a verified change recorded after the published block -> the old 'current' is not stamped
        io.files['/tmp/rt/server-pick-state.json']=json.dumps({'last':{'4192':{'time':2500,'from':'10004_2074','to':'10004_2066'}}})
        H.monitor_ok(io,dict(picked,tunnels=[dict(picked['tunnels'][0],current='10004_2080')]),[{'interface':'wgclient2','code':None}],2600)
        self.assertNotIn('4192:10004_2080',H.read(io)['servers'])
        io.files['/tmp/rt/server-pick-state.json']='{broken'
        H.monitor_ok(io,dict(picked,time=3000,tunnels=[dict(picked['tunnels'][0],current='10004_2081')]),[{'interface':'wgclient2','code':None}],3001)
        self.assertNotIn('4192:10004_2081',H.read(io)['servers'],'unreadable change memory: no stamp')

    def test_pair_health_note(self):
        """pair_auto.server_health_note: verified -> success; WireGuard rollback without a handshake -> NO_HANDSHAKE with the elapsed time."""
        import pair_auto
        import server_pick
        io=FakeIo()
        pending={'tunnel_id':4192,'protocol':'wireguard','interface':'wgclient2','started':1000,'change':{'to':'10004_2067'}}
        orig=server_pick.handshake_since
        try:
            server_pick.handshake_since=lambda io_,iface,since:False
            pair_auto.server_health_note(io,pending,1021,False,True)
            e=H.read(io)['servers']['4192:10004_2067']
            self.assertEqual(e['evidence'][H.NO_HANDSHAKE]['detail'],'21 s')
            server_pick.handshake_since=lambda io_,iface,since:True
            pair_auto.server_health_note(io,dict(pending,change={'to':'10004_2066'}),1070,False,False)
            self.assertNotIn('4192:10004_2066',H.read(io)['servers'])
            pair_auto.server_health_note(io,pending,1080,True)
            self.assertEqual(H.read(io)['servers']['4192:10004_2067']['streak'],[])
        finally:server_pick.handshake_since=orig


class Setting(unittest.TestCase):
    def test_setup_response_dead_server_after(self):
        import setup_config
        self.assertEqual(setup_config.response_payload({'metric':'icmp-1.1.1.1','dead_server_after':5})['main']['dead_server_after'],'5')
        for bad in (0,11,True,'3',2.0,None):
            with self.assertRaises(ValueError):setup_config.response_payload({'metric':'icmp-1.1.1.1','dead_server_after':bad})
        inv=(LIB/'inventory.lua').read_text(encoding='utf-8')
        self.assertIn('main.dead_server_after=(dead_after and dead_after>=1 and dead_after<=10) and dead_after or 3',inv)
        self.assertIn("'dead_server_after':0",(LIB/'agent.py').read_text(encoding='utf-8'))
        self.assertIn('dead_server_after=true',(LIB/'setup_save.lua').read_text(encoding='utf-8'))


class Twins(unittest.TestCase):
    def test_probe_wait_equals_server_pick(self):
        import server_pick
        self.assertEqual(H.OVPN_PROBE_WAIT,server_pick.OVPN_PROBE_WAIT)
        self.assertIn('M.OVPN_PROBE_WAIT=%d'%server_pick.OVPN_PROBE_WAIT,(LIB/'lua/server_health.lua').read_text(encoding='utf-8'))
        self.assertIn('M.OVPN_PROBE_WAIT=%d'%server_pick.OVPN_PROBE_WAIT,(LIB/'lua/server_pick.lua').read_text(encoding='utf-8'))

    def test_lua_twin_constants(self):
        lua=(LIB/'lua/server_health.lua').read_text(encoding='utf-8')
        for name in ('K_DEFAULT','K_MIN','K_MAX','WINDOW','KEEP','EVIDENCE_KEEP','MAX_SERVERS','NOTICE_EVERY','OK_REFRESH','WORKED_FRESH','ALT_MAX','DETAIL_MAX','LOG_LINES','OVPN_WAIT','OVPN_PROBE_WAIT'):
            m=re.search(r'M\.%s=([0-9*]+)'%name,lua);self.assertIsNotNone(m,name)
            self.assertEqual(eval(m.group(1)),getattr(H,name),name)  # noqa: S307 - digits and * only
        for code,(n,ru,en) in H._CODES.items():self.assertRegex(lua,r"\{M\.\w+,'%s','%s','%s'\}"%(n,re.escape(ru),re.escape(en)),code)

    def test_telegram_wired(self):
        lua=(LIB/'lua/telegram.lua').read_text(encoding='utf-8');py=(LIB/'telegram_report.py').read_text(encoding='utf-8')
        self.assertIn('state=M.dead_server_notice(d,config,state,now)',lua);self.assertIn('state=dead_server_notice(config,status,state,now)',py)
        mon=(LIB/'lua/monitor.lua').read_text(encoding='utf-8');agent=(LIB/'agent.py').read_text(encoding='utf-8')
        self.assertIn('status.server_health=H.view(',mon);self.assertIn("status['server_health']=server_health.view(",agent)
        self.assertIn('snapshot.server_health=health',mon);self.assertIn('server_health=last_server_health',agent)


class HostSharedMigration(unittest.TestCase):
    """a12-70 codes audit (Nano 0a233079 X1): an old file whose streak is only WG-SERVER-HOST-SHARED (no failure of the server
    any more) starts the streak again on load; the evidence stays; a mixed streak is kept (real failures are in it)."""
    TEXT='{"k":3,"servers":{"4192:10004_2068":{"evidence":{"WG-SERVER-HOST-SHARED":{"count":3,"detail":"","first":100,"last":300}},"last_fail":300,"last_ok":null,"notified":null,"profile":"10004_2068","protocol":"wireguard","streak":[100,200,300],"total":3,"tunnel_id":4192},"4192:10004_2067":{"evidence":{"WG-SERVER-HOST-SHARED":{"count":1,"detail":"","first":100,"last":100},"WG-SERVER-SILENT":{"count":2,"detail":"","first":200,"last":300}},"last_fail":300,"last_ok":null,"notified":null,"profile":"10004_2067","protocol":"wireguard","streak":[100,200,300],"total":3,"tunnel_id":4192}},"v":1}'

    def test_load(self):
        s=H.load(self.TEXT)['servers']
        only,mixed=s['4192:10004_2068'],s['4192:10004_2067']
        self.assertEqual(only['streak'],[]);self.assertEqual(only['evidence'][H.HOST_SHARED]['count'],3);self.assertEqual(only['total'],3)
        self.assertEqual(mixed['streak'],[100,200,300])
        self.assertEqual([d['profile'] for t in H.view(H.load(self.TEXT),{},400,3)['tunnels'] for d in t['dead']],['10004_2067'])


if __name__=='__main__':
    unittest.main()
