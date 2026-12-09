"""a12-71 (owner 23.11.2026: first ALL servers of the protocol, then the other protocol): the shared cases of server_pick.first_next,
server_health.fresh_fail and server_pick.warm_job (server_walk_cases.json). Lua twin: tests/lua/test_server_walk_cases.lua over the same file."""
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import server_health as H  # noqa: E402
import server_pick as S  # noqa: E402

CASES=json.loads((HERE/'server_walk_cases.json').read_text(encoding='utf-8'))
TID=5841


def health_text(ops):
    st=H.load(None)
    for o in ops:
        if o['op']=='fail':st=H.fail(st,TID,'wireguard',o['profile'],'WG-SERVER-SILENT',o['t'])[0]
        else:st=H.ok(st,TID,'wireguard',o['profile'],o['t'])[0]
    return H.encode(st)


def make_io(case,files,ops):
    files['/run/ntp-synced']='1'
    files['/etc/vpn_profiles.d/profile5841']=CASES['profiles']
    if ops:files['/etc/hv/server-health.json']=health_text(ops)
    probes=[];rc={p:1 for p in case.get('fail_peers',[])}
    def run(argv,seconds=None):
        if argv[:4]==['uci','-q','-X','show']:
            return 0,{'route_policy':CASES['uci_route_policy'],'wireguard':CASES['uci_wireguard']}.get(argv[4],'')
        if argv[3:4]==['wg_probe']:probes.append(argv[4]+':'+argv[-1]);return rc.get(argv[4],0),''
        return 1,''
    io={'runtime':'/run','persist':'/etc/hv','read':files.get,'write':lambda p,t:files.__setitem__(p,t) is None,'exec':run,
        'wan':(lambda:'eth1') if case.get('wan',True) else (lambda:None)}
    return io,probes


class FirstNext(unittest.TestCase):
    def test_cases(self):
        for c in CASES['first_next']:
            with self.subTest(c['name']):
                files={'/run/'+S.RESULT:json.dumps(c['published'])}
                if c['state'] is not None:files['/run/'+S.STATE]=json.dumps(c['state'])
                io,_=make_io(c,files,c['ops'])
                got=S.first_next(io,c['interface'],c['now'],c['fresh'],c.get('order','fastest'))
                e=c['expect']
                self.assertEqual((got['known'],got['refusal'],got['candidates'],got['hand']['to'] if got['hand'] else None),
                                 (e['known'],e['refusal'],e['candidates'],e['to']))
                if got['hand']:
                    self.assertEqual((got['hand']['tunnel_id'],got['hand']['interface'],got['hand']['from']),(TID,c['interface'],'10004_2002'))


class Walk(unittest.TestCase):
    """a12-71 (owner 23.11.2026, golden rule): the walk through the servers of a FAILED channel has no hourly limit and no exhaustion stop;
    it ends when the list has no candidate left. The failed server is skipped (reject count=False) and never counted towards the exhaustion."""
    def test_six_and_more_servers_in_a_row_without_limit_or_exhausted(self):
        for c in CASES['walk']:
            with self.subTest(c['name']):
                files={'/run/'+S.RESULT:json.dumps(c['published']),'/run/'+S.STATE:json.dumps(c['state'] or {})}
                io,_=make_io(c,files,[])
                seq=[]
                for _ in range(30):
                    got=S.first_next(io,c['interface'],c['now'],300)
                    self.assertIsNone(got['refusal'],'no SERVER-PICK-LIMIT / SERVER-PICK-EXHAUSTED on the way of a failed server')
                    if got['hand'] is None:break
                    seq.append(got['hand']['to']);S.reject(io,TID,got['hand']['to'],c['now'],count=False)
                else:self.fail('the walk never ended')
                e=c['expect'];st=json.loads(files['/run/'+S.STATE])
                self.assertGreaterEqual(len(seq),6);self.assertEqual(seq,e['sequence'])
                self.assertTrue(got['known'] and got['candidates']==0,'the end: no candidate is left (the other protocol follows)')
                self.assertEqual(st.get('exhausted'),e['exhausted']);self.assertEqual(sorted(st.get('nocount') or {}),e['nocount'])

    def test_the_better_server_change_keeps_its_stop(self):
        for c in CASES['reject_count']:
            with self.subTest(c['name']):
                files={};io={'runtime':'/run','read':files.get,'write':lambda p,t:files.__setitem__(p,t) is None}
                got=[S.reject(io,c['tunnel'],x['profile'],c['now'],count=x['count']) for x in c['steps']]
                self.assertEqual(got,c['expect']['newly']);self.assertEqual(json.loads(files['/run/'+S.STATE]).get('exhausted'),c['expect']['exhausted'])
                self.assertEqual(S.rejected(json.loads(files['/run/'+S.STATE]),c['tunnel'],c['now']),sorted(x['profile'] for x in c['steps']),'every failed server is skipped')


class FailedServer(unittest.TestCase):
    def test_cases(self):
        for c in CASES['failed_server']:
            with self.subTest(c['name']):
                files={'/run/'+S.RESULT:json.dumps(c['published'])}
                self.assertIs(S.failed_server({'runtime':'/run','read':files.get},c['interface'],c['now']),c['expect'])
        self.assertIs(S.failed_server({'runtime':'/run','read':lambda p:None},'wgclient1',100),False)
        self.assertEqual(S.FAILED_ROUND_SLACK,120)


class WarmNote(unittest.TestCase):
    """a12-71 (Nano review M3): the background check writes server-health.json under the supervisor's lock; no lock -> no write."""
    def test_lock(self):
        tunnel={'tunnel_id':TID,'protocol':'wireguard','interface':'wgclient1'}
        for obtained in (True,False):
            files={};io,_=make_io({},files,[]);entered=[]
            class Lock:
                def __enter__(self_):
                    if not obtained:raise ValueError('CONTROL-LOCK-TIMEOUT')
                    entered.append(1)
                def __exit__(self_,*a):return False
            io['lock']=Lock
            S.warm_note(io,tunnel,'10004_2000','ok',100)
            self.assertEqual(sum(entered),1 if obtained else 0)
            self.assertEqual(('%d:10004_2000'%TID) in H.read(io)['servers'],obtained,'the evidence is written only under the lock')


class FreshFail(unittest.TestCase):
    def test_cases(self):
        for c in CASES['fresh_fail']:
            with self.subTest(c['name']):
                files={}
                io,_=make_io(c,files,c['ops'])
                self.assertIs(H.fresh_fail(io,TID,'10004_2000',c['at'],c['fresh']),c['expect'])


class WarmJob(unittest.TestCase):
    def test_cases(self):
        for c in CASES['warm_job']:
            with self.subTest(c['name']):
                files={}
                pub={'time':c['published_time'],'tunnels':[{'tunnel_id':TID,'protocol':'wireguard','interface':'wgclient1','current':'10004_2002','candidates':[
                    {'profile':'10004_2002','alive':True,'latency_ms':10},{'profile':'10004_2000','alive':True,'latency_ms':20},
                    {'profile':'10004_2003','alive':True,'latency_ms':30},{'profile':'10004_2004','alive':True,'latency_ms':40}]}],
                     'accounts':[{'account':'wireguard:10004','used':c['accounts']['used'],'limit':c['accounts']['limit']}]}
                files['/run/'+S.RESULT]=json.dumps(pub)
                io,probes=make_io(c,files,c['ops'])
                out=S.job(io,c['request'],c['now'])
                e=c['expect']
                self.assertEqual(out['skip'],e['skip']);self.assertEqual(probes,e['probes'])
                servers=H.read(io)['servers']
                for profile,t in e['recorded'].items():self.assertEqual(servers['%d:%s'%(TID,profile)]['last_ok'],t)
                for profile in e['absent']:self.assertNotIn('%d:%s'%(TID,profile),servers)
                for profile in e['fresh_fail']:self.assertTrue(H.fresh_fail(io,TID,profile,c['now'],300))


if __name__=='__main__':unittest.main()
