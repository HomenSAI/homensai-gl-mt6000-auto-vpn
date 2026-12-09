"""a12-59 WG endpoint pool -> server address auto-correction (wg_endpoint_fix.py): detection, verification, correction,
rollback, per-boot limits, the user setting, the throttle, the seed coexistence. The system (uci, curl, wg, ubus) is a fake."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import wg_endpoint_fix as w  # noqa: E402
import wg_seed  # noqa: E402

PUB='A'*43+'='
PUB2='A'*42+'E='
NAME='de1554.nordvpn.com'
POOL='berlin.de.wg.nordhold.net'
STATION='203.0.113.7'


def api(pub=PUB,name=NAME,station=STATION):
    # the shape of the live answer of 19.11.2026 (fields[...] limited list of one country, wireguard_udp servers)
    return json.dumps([{'hostname':'de1500.nordvpn.com','station':'198.51.100.5','technologies':[
                           {'identifier':'wireguard_udp','metadata':[{'name':'public_key','value':PUB2}]}]},
                       {'hostname':name,'station':station,'technologies':[
        {'identifier':'openvpn_udp','metadata':[]},
        {'identifier':'wireguard_udp','metadata':[{'name':'public_key','value':pub}]}]}])


COUNTRIES=json.dumps([{'id':81,'code':'DE','name':'Germany'},{'id':225,'code':'UA','name':'Ukraine'},{'id':227,'code':'GB','name':'United Kingdom'}])


def peer(**kw):
    o={'.type':'peers','name':NAME,'end_point':POOL+':51820','public_key':PUB}
    o.update(kw);return o


class Fake:
    def __init__(self,peers=None,body=None,dns=None,allowed=True,iface=None,shake=True):
        self.peers_=peers if peers is not None else {'peer_2001':peer()}
        self.body=body;self.dns=dns;self.allow=allowed;self.iface=iface;self.shake=shake
        self.sig=(1,100);self.calls=[];self.committed=0;self.fetched=[];self.fail_commit=False
    def allowed(self):return self.allow
    def config_sig(self):return self.sig
    def peers(self):return json.loads(json.dumps(self.peers_))
    def peer_interface(self,section):return self.iface
    def handshake_fresh(self,interface):return self.shake
    def channels(self):return ['wgclient1',None]
    def fetch(self,url,interface):
        self.fetched.append((url,interface))
        if self.body is None:return None
        return COUNTRIES if url.endswith('/servers/countries') else self.body
    def resolve(self,host):return self.dns
    def uci_set(self,section,option,value):
        self.calls.append((section,option,value));self.peers_[section][option]=value;return True
    def uci_commit(self):
        if self.fail_commit:return False
        self.committed+=1;self.sig=(self.sig[0]+1,self.sig[1]);return True


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,self.tmp,True)
        self.t=[1000.0]
        patches=[mock.patch.object(w,n,os.path.join(self.tmp,f)) for n,f in (('PROOF_PATH','proof.json'),('BACKUP_PATH','backup.json'),('PENDING_PATH','pending.json'),
                 ('STATE_PATH','state.json'),('NOTICES_PATH','notices.json'),('BLOCKED_PATH','blocked.json'))]
        patches+=[mock.patch.object(w,'_now',lambda:self.t[0]),mock.patch.object(w,'_log',lambda text:self.logs.append(text))]
        self.logs=[]
        for patch in patches:patch.start();self.addCleanup(patch.stop)
    def codes(self):
        items=(w._read(w.NOTICES_PATH) or {}).get('items',[])
        return [i['code'] for i in items]


class DetectTests(unittest.TestCase):
    def test_pool_with_server_name_is_a_candidate(self):
        c=w.classify(peer())
        self.assertEqual((c['name'],c['host'],c['port'],c['provider']),(NAME,POOL,51820,'nordvpn'))
    def test_other_cases_are_untouched(self):
        for o in (peer(end_point=NAME+':51820'),                       # already correct
                  peer(end_point='vpn.example.org:51820'),             # another provider's host
                  peer(name='Home server'),                            # not a specific server name
                  peer(name='de1554.example.com'),                     # a server host of another domain
                  peer(end_point='203.0.113.9:51820'),                 # an IP literal
                  peer(end_point='[2001:db8::1]:51820'),
                  peer(public_key='short'),
                  peer(end_point=POOL),                                # no port
                  {'.type':'peers'}):
            self.assertIsNone(w.classify(o),o)
        self.assertIsNone(w.classify(None))
    def test_uci_show_parser(self):
        text="wireguard.peer_2001=peers\nwireguard.peer_2001.name='de1554.nordvpn.com'\nwireguard.peer_2001.end_point='berlin.de.wg.nordhold.net:51820'\n"
        self.assertEqual(w.parse_uci_show(text)['peer_2001']['end_point'],POOL+':51820')
    def test_proof_parsing_and_verdict(self):
        self.assertEqual(w.parse_nordvpn_servers(api())[NAME],{'pub':PUB,'station':STATION})
        self.assertEqual(w.parse_nordvpn_servers(api())['de1500.nordvpn.com']['pub'],PUB2)
        for bad in ('','{}','not json'):
            self.assertIsNone(w.parse_nordvpn_servers(bad))
        self.assertEqual(w.parse_nordvpn_servers('[]'),{})
        self.assertNotIn(NAME,w.parse_nordvpn_servers(json.dumps([{'hostname':NAME,'technologies':[]}])))
        self.assertEqual(w.parse_nordvpn_countries(COUNTRIES),{'DE':81,'UA':225,'GB':227})
        self.assertIsNone(w.parse_nordvpn_countries('{}'))
        self.assertEqual([w.country_code(n) for n in (NAME,'ua70.nordvpn.com','uk765.nordvpn.com','x.example.com')],['DE','UA','GB',None])
        self.assertEqual(w.proof_verdict({'pub':PUB,'station':STATION},PUB,None)[0],'MATCH')
        self.assertEqual(w.proof_verdict({'pub':PUB,'station':STATION},PUB,[])[0],'MATCH')            # no DNS answer: no contradiction
        self.assertEqual(w.proof_verdict({'pub':PUB,'station':STATION},PUB,[STATION])[0],'MATCH')
        self.assertEqual(w.proof_verdict({'pub':PUB,'station':STATION},PUB,['198.51.100.1'])[0],'DNS')
        self.assertEqual(w.proof_verdict({'pub':PUB2,'station':STATION},PUB,None)[0],'MISMATCH')
        self.assertEqual(w.proof_verdict(None,PUB,None)[0],'NOPROOF')


class TickTests(Base):
    def test_one_request_per_country_and_the_right_urls(self):
        f=Fake(body=api(),peers={'peer_1':peer(),'peer_2':peer(name='de1500.nordvpn.com',public_key=PUB2)})
        w.tick(f)
        urls=[u for u,_ in f.fetched]
        self.assertEqual(len(urls),2);self.assertTrue(urls[0].endswith('/v1/servers/countries'))
        self.assertIn('filters[country_id]=81',urls[1]);self.assertIn('filters[servers_technologies][identifier]=wireguard_udp',urls[1]);self.assertIn('limit=0',urls[1])
        self.assertNotIn('filters[hostname]',urls[1])
        self.assertEqual([f.peers_[k]['end_point'] for k in ('peer_1','peer_2')],[NAME+':51820','de1500.nordvpn.com:51820'])
    def test_country_map_is_cached(self):
        f=Fake(body=api());w.tick(f)
        g=Fake(body=api(),peers={'peer_2001':peer(name='de1500.nordvpn.com',public_key=PUB2)});w.tick(g)
        self.assertEqual(len(g.fetched),1);self.assertIn('[country_id]=81',g.fetched[0][0])
    def test_key_match_corrects_with_backup_and_uci(self):
        f=Fake(body=api(),dns=[STATION],peers={'peer_2001':peer(end_point_ip=STATION[:-1]+'9:51820')})
        self.assertEqual(w.tick(f),'DONE')
        self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
        self.assertEqual(f.peers_['peer_2001']['end_point_ip'],STATION+':51820')
        self.assertEqual(f.committed,1)
        backup=w._read(w.BACKUP_PATH)['items'][0]
        self.assertEqual(backup['options']['end_point'],POOL+':51820')
        self.assertNotIn('private',json.dumps(backup).lower())
        self.assertEqual(self.codes(),['WG-ENDPOINT-POOL-KEY-MISMATCH','WG-ENDPOINT-CORRECTED'])
        self.assertFalse(hasattr(f,'restarts'));self.assertEqual(f.fetched[0][1],'wgclient1');self.assertEqual(len(f.fetched),2)                 # the tunnel is preferred
        self.assertTrue(all(s=='peer_2001' for s,_,_ in f.calls))
        self.assertTrue(w._read(w.PROOF_PATH)['entries'][NAME]['pub']==PUB)
    def test_end_point_ip_only_when_present(self):
        f=Fake(body=api());w.tick(f)
        self.assertNotIn('end_point_ip',f.peers_['peer_2001'])
    def test_key_mismatch_changes_nothing(self):
        f=Fake(body=api(pub=PUB2))
        w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820');self.assertEqual(f.calls,[]);self.assertEqual(f.committed,0)
        self.assertEqual(self.codes(),['WG-ENDPOINT-POOL-KEY-MISMATCH','WG-ENDPOINT-UNVERIFIED'])
    def test_api_down_changes_nothing_and_backs_off(self):
        f=Fake(body=None)
        w.tick(f);self.assertEqual(f.calls,[]);self.assertIn('WG-ENDPOINT-UNVERIFIED',self.codes())
        n=len(f.fetched);self.assertGreaterEqual(n,1);self.t[0]+=10
        self.assertEqual(w.tick(f),'SKIP');self.assertEqual(len(f.fetched),n)   # throttled
        self.t[0]+=100;f.body=api()
        self.assertEqual(w.tick(f),'SKIP')                                         # config unchanged + back-off not over
        self.t[0]+=3000
        self.assertEqual(w.tick(f),'DONE');self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
    def test_dns_contradicting_blocks(self):
        f=Fake(body=api(),dns=['198.51.100.1']);w.tick(f)
        self.assertEqual(f.calls,[]);self.assertIn('WG-ENDPOINT-UNVERIFIED',self.codes())
    def test_cache_avoids_the_api(self):
        f=Fake(body=api());w.tick(f)
        g=Fake(body=None,peers={'peer_2001':peer()});
        with mock.patch.object(w,'_wall',lambda:__import__('time').time()+3600):w.tick(g)
        self.assertEqual(g.fetched,[]);self.assertEqual(g.peers_['peer_2001']['end_point'],NAME+':51820')
    def test_expired_cache_asks_again(self):
        f=Fake(body=api());w.tick(f)
        g=Fake(body=api(),peers={'peer_2001':peer()})
        with mock.patch.object(w,'_wall',lambda:__import__('time').time()+w.PROOF_MAX_AGE+10):w.tick(g)
        self.assertEqual(len(g.fetched),1)
    def test_forbidden_detects_and_reports_only(self):
        f=Fake(body=api(),allowed=False);w.tick(f)
        self.assertEqual(f.calls,[]);self.assertEqual(f.fetched,[]);self.assertEqual(self.codes(),['WG-ENDPOINT-POOL-KEY-MISMATCH'])
    def test_active_with_handshake_only_uci(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=True);w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820');self.assertEqual(w._pending_items(),{})
    def test_no_restart_exists_anywhere(self):
        self.assertFalse(hasattr(w.System,'restart'));self.assertFalse(hasattr(w,'MAX_RESTART_PER_BOOT'))
        src=open(w.__file__,encoding='utf-8').read()
        for bad in ("'down'","'up'],5","'restart'",'netifd restart'):self.assertNotIn(bad,src.split('"""',2)[2],bad)
    def test_active_without_handshake_pending_then_rollback_uci_only(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=False);w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
        self.assertEqual(list(w._pending_items()),['peer_2001'])                                                   # on flash
        self.t[0]+=w.HANDSHAKE_WAIT-1;w.tick(f);self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')   # still waiting
        self.t[0]+=5;w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820')                                         # restored in uci
        self.assertIn('WG-ENDPOINT-ROLLBACK',self.codes());self.assertEqual(w._pending_items(),{})
        self.t[0]+=5000;f.sig=(f.sig[0]+1,1);w.tick(f)                                                              # blocked for this boot
        self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820')
    def test_rolled_back_peer_is_blocked_on_flash_for_24h_across_a_reboot(self):
        self.wall=[time.time()];patch=mock.patch.object(w,'_wall',lambda:self.wall[0]);patch.start();self.addCleanup(patch.stop)
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=False);w.tick(f)
        self.t[0]+=w.HANDSHAKE_WAIT+1;self.wall[0]+=w.HANDSHAKE_WAIT+1;w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820');self.assertIn('WG-ENDPOINT-ROLLBACK',self.codes())
        self.assertEqual(list(w._blocked_items()),['peer_2001'])                                                    # on flash
        os.remove(w.STATE_PATH);self.t[0]=30.0;self.wall[0]+=3600                                                   # the reboot: RAM state gone
        f.sig=(f.sig[0]+1,1);before=len(f.calls);w.tick(f)
        self.assertEqual(len(f.calls),before);self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820')    # not corrected again
        self.wall[0]+=w.BLOCK_SECONDS;self.t[0]+=w.BLOCK_SECONDS;f.sig=(f.sig[0]+1,1);w.tick(f)                    # 24 h later: allowed again
        self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820');self.assertEqual(w._blocked_items(),{})
    def test_blocked_list_is_small_and_a_reset_clock_does_not_block_forever(self):
        self.wall=[time.time()];patch=mock.patch.object(w,'_wall',lambda:self.wall[0]);patch.start();self.addCleanup(patch.stop)
        w._blocked_store({'peer_%d'%i:int(self.wall[0])+i for i in range(40)})
        self.assertEqual(len(w._blocked_items()),w.BLOCK_KEEP)
        w._write(w.BLOCKED_PATH,{'v':1,'items':{'peer_1':int(self.wall[0])+3*w.BLOCK_SECONDS,'bad name':int(self.wall[0]),'peer_2':'x'}})
        self.assertEqual(w._blocked_items(),{})
    def test_pending_survives_a_reboot_and_is_judged_after_the_wait(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=False);w.tick(f)
        os.remove(w.STATE_PATH)                                    # the power cut: RAM state gone, flash pending stays
        self.t[0]=30.0
        w.tick(f);self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')            # the wait starts at the first look
        self.t[0]+=w.HANDSHAKE_WAIT+1;w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820');self.assertIn('WG-ENDPOINT-ROLLBACK',self.codes())
    def test_pending_of_a_previous_boot_clears_on_handshake(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=False);w.tick(f)
        os.remove(w.STATE_PATH);self.t[0]=30.0;f.shake=True;w.tick(f)
        self.assertEqual(w._pending_items(),{});self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
    def test_a_handshake_after_the_correction_keeps_it(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=False);w.tick(f)
        f.shake=True;self.t[0]+=10;w.tick(f);self.t[0]+=500;w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820');self.assertNotIn('WG-ENDPOINT-ROLLBACK',self.codes());self.assertEqual(w._pending_items(),{})
    def test_down_interface_only_uci(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':False},shake=False);w.tick(f)
        self.assertEqual(w._pending_items(),{});self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
    def test_busy_skips_everything_then_retries(self):
        f=Fake(body=api())
        self.assertEqual(w.tick(f,busy=lambda:True),'BUSY');self.assertEqual(f.calls,[]);self.assertEqual(f.fetched,[]);self.assertEqual(self.codes(),[])
        self.assertEqual(w.tick(f,busy=lambda:1/0),'BUSY');self.assertEqual(f.calls,[])
        self.assertEqual(w.tick(f,busy=lambda:False),'DONE');self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
    def test_busy_holds_the_rollback_too(self):
        f=Fake(body=api(),iface={'interface':'wgclient1','up':True},shake=False);w.tick(f)
        self.t[0]+=w.HANDSHAKE_WAIT+5
        self.assertEqual(w.tick(f,busy=lambda:True),'BUSY');self.assertEqual(f.peers_['peer_2001']['end_point'],NAME+':51820')
        w.tick(f,busy=lambda:False);self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820')
    def test_busy_is_not_asked_on_the_cheap_path(self):
        f=Fake(peers={'peer_1':peer(end_point=NAME+':51820')});w.tick(f)
        asked=[];self.t[0]+=10;self.assertEqual(w.tick(f,busy=lambda:asked.append(1) or False),'SKIP');self.assertEqual(asked,[])
    def test_fix_limit_per_boot(self):
        peers={'peer_%d'%i:peer() for i in range(1,w.MAX_FIX_PER_BOOT+3)}
        f=Fake(body=api(),peers=peers);w.tick(f)
        self.assertEqual(f.committed,w.MAX_FIX_PER_BOOT)
    def test_commit_failure_restores(self):
        f=Fake(body=api(),peers={'peer_2001':peer(end_point_ip='198.51.100.1:51820')});f.fail_commit=True;w.tick(f)
        self.assertEqual(f.peers_['peer_2001']['end_point'],POOL+':51820');self.assertEqual(f.peers_['peer_2001']['end_point_ip'],'198.51.100.1:51820')
    def test_clean_config_is_cheap(self):
        f=Fake(peers={'peer_1':peer(end_point=NAME+':51820'),'peer_2':peer(end_point='vpn.example.org:51820',name='x')})
        self.assertEqual(w.tick(f),'NONE')
        for _ in range(5):self.t[0]+=10;self.assertEqual(w.tick(f),'SKIP')
        f.sig=(5,5);self.assertEqual(w.tick(f),'NONE')                  # a changed file is looked at at once
    def test_notices_once_per_boot(self):
        f=Fake(body=None);w.tick(f);self.t[0]+=4000;w.tick(f)
        self.assertEqual(self.codes().count('WG-ENDPOINT-UNVERIFIED'),1);self.assertEqual(self.codes().count('WG-ENDPOINT-POOL-KEY-MISMATCH'),1)
    def test_other_provider_peer_never_touched(self):
        f=Fake(body=api(),peers={'peer_9':peer(end_point='vpn.example.org:51820',name='nl77.otherprovider.com')})
        self.assertEqual(w.tick(f),'NONE');self.assertEqual(f.calls,[]);self.assertEqual(f.fetched,[])
    def test_no_config_never_raises(self):
        f=Fake();f.peers=lambda:None;f.sig=None
        self.assertEqual(w.tick(f),'ERROR');self.assertEqual(w.tick(f),'SKIP')
    def test_disabled(self):
        with mock.patch.object(w,'ENABLED',False):self.assertEqual(w.tick(Fake(body=api())),'OFF')


class CoexistTests(unittest.TestCase):
    def test_seed_cache_of_the_pool_host_is_invalid_for_the_name_endpoint(self):
        entry={'interface':'wgclient1','host':POOL,'port':51820,'pub':PUB,'ip':STATION,'uses':0,'verified_at':100}
        self.assertEqual(wg_seed._valid(entry,{'host':POOL,'port':51820,'pub':PUB},'wgclient1',200),STATION)
        self.assertIsNone(wg_seed._valid(entry,{'host':NAME,'port':51820,'pub':PUB},'wgclient1',200))
        self.assertTrue(wg_seed.valid_host(NAME))
    def test_wiring_in_wg_side(self):
        import pair_own
        with mock.patch.object(w,'tick') as tick,mock.patch.object(pair_own.wgs,'WG_SEED_ENABLED',False):
            pair_own.wg_side(object());tick.assert_called_once()


CASES=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'wg_endpoint_fix_cases.json'),encoding='utf-8'))


class SharedCases(unittest.TestCase):
    """The pure cases shared with the Lua twin (tests/lua/test_wg_endpoint_fix.lua reads the same file)."""
    def test_classify(self):
        for case in CASES['classify']:
            got=w.classify(case['section'])
            if case['expect'] is None:self.assertIsNone(got,case)
            else:self.assertEqual({k:got[k] for k in ('name','host','port')},case['expect'],case)
    def test_country_code(self):
        for name,expect in CASES['country']:self.assertEqual(w.country_code(name),expect,name)
    def test_verdict(self):
        for case in CASES['verdict']:self.assertEqual(w.proof_verdict(case['proof'],case['pub'],case['dns'])[0],case['expect'],case)
    def test_uci_show(self):
        self.assertEqual(w.parse_uci_show(CASES['uci_show']['text']),CASES['uci_show']['expect'])
    def test_servers_and_countries(self):
        self.assertEqual(w.parse_nordvpn_servers(CASES['servers']['text']),CASES['servers']['expect'])
        for bad in CASES['servers_bad']:self.assertIsNone(w.parse_nordvpn_servers(bad))
        self.assertEqual(w.parse_nordvpn_countries(CASES['countries']['text']),CASES['countries']['expect'])


class LuaTwinTests(unittest.TestCase):
    """Runs tests/lua/test_wg_endpoint_fix.lua where lua5.1 exists."""
    def test_lua_twin(self):
        import subprocess
        lua=shutil.which('lua5.1') or shutil.which('lua')
        if lua is None:self.skipTest('no lua')
        folder=os.path.join(os.path.dirname(os.path.abspath(__file__)),'lua')
        result=subprocess.run([lua,'test_wg_endpoint_fix.lua'],cwd=folder,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
        self.assertEqual(result.returncode,0,result.stdout.decode('utf8','replace')[-2000:])


if __name__=='__main__':
    unittest.main()
