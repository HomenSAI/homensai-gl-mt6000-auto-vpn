"""Server display standard (owner 09.11.2026): server_place.py / lua/server_place.lua.

The shared cases (server_place_cases.json, gen_server_place_cases.py) must be current and are replayed against the
Lua twin (tests/lua/test_server_place.lua). The hand-written checks below do not trust the generated expectations:
they restate docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md - the host name wins over the registry, the registry
is asked only with the owner switch on, only over HTTPS, only the registries, at most a few times, never again for a
fresh failure, and the cache file is checked by its sha256."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import server_place as P  # noqa: E402
import gen_server_place_cases as G  # noqa: E402

CASES=json.loads((HERE/'server_place_cases.json').read_text(encoding='utf-8'))
PLACES_TEXT=(LIB/'places.json').read_text(encoding='utf-8')
PL=P.load_places(PLACES_TEXT)
LUA=shutil.which('lua5.1') or shutil.which('lua')


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


class SharedCases(unittest.TestCase):
    def test_file_is_current(self):
        self.assertEqual((HERE/'server_place_cases.json').read_text(encoding='utf-8'),G.text(),'run python router/tests/gen_server_place_cases.py')

    def test_replay(self):
        for c in CASES['from_host']:self.assertEqual(P.from_host(PL,c['host']),c['expect'],c['host'])
        for c in CASES['from_location']:self.assertEqual(P.from_location(PL,c['text']),c['expect'],c['text'])
        for c in CASES['rdap']:self.assertEqual(P.parse_rdap(PL,c['body']),c['expect'],c['name'])
        for c in CASES['text']:
            for lang in ('ru','en'):self.assertEqual(P.text(PL,c['c'],lang,c['protocol'],c['host']),c[lang],c['name'])
        for c in CASES['id_line']:
            for lang in ('ru','en'):self.assertEqual(P.id_line(PL,c['pick'],c['id'],lang,c['host']),c[lang],str(c['id']))
        owner=next(c for c in CASES['text'] if c['name']=='owner example 12.11.2026')
        self.assertEqual(P.text(PL,owner['c'],'ru','openvpn'),'OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034)','owner standard 12.11.2026')
        self.assertEqual(P.text(PL,owner['c'],'en','openvpn',True),'OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034) · de-fra.prod.surfshark.com')
        self.assertEqual(P.id_line(PL,None,'openvpn:40354_2034','ru'),'OpenVPN (40354_2034)','no server block: protocol and GL id')
        for w in CASES['enrich']:self.assertEqual(canonical(G.run_world(w)),canonical(w['expect']),w['name'])

    @unittest.skipUnless(LUA,'lua5.1 not installed')
    def test_lua_twin(self):
        result=subprocess.run([LUA,str(HERE/'lua/test_server_place.lua')],capture_output=True,text=True,timeout=120)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


class Places(unittest.TestCase):
    def test_one_source_iso_names(self):
        data=json.loads(PLACES_TEXT)
        self.assertGreaterEqual(len(data['countries']),249,'every ISO 3166-1 alpha-2 country (+ eu)')
        self.assertEqual(data['countries']['de'],['Germany','Германия']);self.assertEqual(data['countries']['gb'],['United Kingdom','Великобритания'])
        for cid,(cc,en,ru) in data['cities'].items():self.assertIn(cc,data['countries'],cid)

    def test_main_page_country_table_agrees(self):
        """The page's older COUNTRIES table (router/country_panel.inc.js, channel cards) names every country as places.json."""
        import re
        panel=(HERE.parent/'country_panel.inc.js').read_text(encoding='utf-8')
        data=json.loads(PLACES_TEXT)['countries']
        rows=re.findall(r"([a-z]{2}):\['([^']*)','([^']*)'\]",re.search(r'var COUNTRIES=\{(.*?)\};',panel,re.S).group(1))
        self.assertGreater(len(rows),60)
        for cc,en,ru in rows:self.assertEqual(data[cc],[en,ru],cc)

    def test_malformed_places_refused(self):
        self.assertIsNone(P.load_places('{'));self.assertIsNone(P.load_places('{"schema":2,"countries":{},"cities":{}}'))
        self.assertIsNone(P.load_places('{"schema":1,"countries":{"deu":["x","y"]},"cities":{}}'))
        self.assertIsNone(P.load_places('{"schema":1,"countries":{"de":["x","y"]},"cities":{"fra":["fr","a","b"]}}'))


class HostPatterns(unittest.TestCase):
    def test_providers(self):
        rows={'de1234.nordvpn.com':('de',None),'uk2054.nordvpn.com':('gb',None),'ca-us2.nordvpn.com':('us',None),
              'de-fra.prod.surfshark.com':('de','fra'),'node-de-01.protonvpn.net':('de',None),'ch-de-01.protonvpn.com':('de',None),
              'us-ca-01.protonvpn.com':('us',None),'de-fra-wg-001':('de','fra'),'se-sto-ovpn-002.relays.mullvad.net':('se','sto'),
              'de-frankfurt.privacy.network':('de','fra'),'usa-newyork-ca-version-2.expressnetw.com':('us','nyc'),
              '87-1-de.cg-dialup.net':('de',None),'de1.gw.ivpn.net':('de',None),'de-016.whiskergalaxy.com':('de',None),
              'de2-ovpn-udp.ptoserver.com':('de',None),'fra-a01.ipvanish.com':('de','fra'),'nl.hideservers.net':('nl',None)}
        for host,(cc,city) in rows.items():self.assertEqual(P.from_host(PL,host),{'country':cc,'city':city},host)

    def test_no_guessing(self):
        for host in ('vpn.example.com','de1234.nordvpn.com.evil.example','xx1.nordvpn.com','185.1.1.20','berlin.de.wg.nordhold.net',
                     'de-xyz.prod.surfshark.com'):
            p=P.from_host(PL,host)
            self.assertTrue(p is None or p['city'] is None,host)
        self.assertIsNone(P.from_host(PL,'de1234.nordvpn.com.evil.example'))
        self.assertEqual(P.from_host(PL,'de-xyz.prod.surfshark.com'),{'country':'de','city':None},'unknown city code: no city')

    def test_host_wins_over_location(self):
        self.assertEqual(P.place(PL,'de1234.nordvpn.com','France'),{'country':'de','city':None,'place':'host'})
        self.assertEqual(P.place(PL,'vpn.example.com','France Paris'),{'country':'fr','city':'par','place':'provider'})


class Registry(unittest.TestCase):
    def world(self,**kw):
        w=dict({'rows':[{'profile':'1_1','endpoints':[{'host':'vpn.example.com','port':1}]}],'resolve':{'vpn.example.com':['185.230.125.1']},
                'request':{'country_lookup':True},'now':1762700000,'files':{},
                'curl':{P.RDAP_START+'185.230.125.1':G.curl_out(json.dumps({'objectClassName':'ip network','country':'CH'}))}},**kw)
        return G.World(w),w

    def run_world(self,**kw):
        world,w=self.world(**kw);rows=json.loads(json.dumps(w['rows']))
        P.enrich(rows,world.io,w['request'],w['now']);return world,rows

    def test_https_only_registries_only_strict_timeouts(self):
        argv=P.rdap_argv(P.RDAP_START+'1.1.1.1')
        self.assertEqual(argv[0],'curl');self.assertIn('=https',argv);self.assertEqual(argv[argv.index('--max-redirs')+1],'0')
        self.assertLessEqual(int(argv[argv.index('-m')+1]),10);self.assertLessEqual(int(argv[argv.index('--connect-timeout')+1]),5)
        self.assertTrue(P.RDAP_START.startswith('https://rdap.db.ripe.net/'))
        self.assertIsNone(P.rdap_next('https://rdap.example.org/ip/1.1.1.1','1.1.1.1'))
        self.assertIsNone(P.rdap_next('http://rdap.arin.net/registry/ip/1.1.1.1','1.1.1.1'))
        self.assertIsNone(P.rdap_next('https://rdap.arin.net/registry/ip/2.2.2.2','1.1.1.1'),'a redirect for another address')
        self.assertEqual(P.rdap_next('https://rdap.arin.net/registry/ip/1.1.1.1','1.1.1.1'),'https://rdap.arin.net/registry/ip/1.1.1.1')

    def test_only_the_address_is_sent(self):
        world,rows=self.run_world()
        self.assertEqual(len(world.exec),1)
        self.assertNotIn('vpn.example.com',' '.join(world.exec[0]),'the host name never leaves the router')
        self.assertTrue(world.exec[0][-1].endswith('/ip/185.230.125.1'))
        self.assertEqual((rows[0]['country'],rows[0]['place']),('ch','rdap'))

    def test_setting_off_no_network(self):
        world,rows=self.run_world(request={'country_lookup':False})
        self.assertEqual(world.exec,[]);self.assertEqual(world.writes,{});self.assertIsNone(rows[0]['country'])
        world,rows=self.run_world(request={})
        self.assertEqual(world.exec,[],'absent = off inside the job: the monitor always sends the owner value')

    def test_host_country_needs_no_registry(self):
        world,rows=self.run_world(rows=[{'profile':'1_1','endpoints':[{'host':'de1234.nordvpn.com','port':1}]}],resolve={'de1234.nordvpn.com':['185.230.125.1']})
        self.assertEqual(world.exec,[]);self.assertEqual((rows[0]['country'],rows[0]['place']),('de','host'))

    def test_failure_cached_no_retry_storm(self):
        world,rows=self.run_world(curl={})
        self.assertEqual(len(world.exec),1)
        entry=P.cache_load(world.files[P.CACHE],1762700000)['ip']['185.230.125.1']
        self.assertEqual(entry,{'c':None,'t':1762700000})
        again=G.World({'rows':[],'resolve':{},'request':{},'now':0,'files':{P.CACHE:world.files[P.CACHE]},'curl':{}})
        rows=[{'profile':'1_1','endpoints':[{'host':'vpn.example.com','port':1}]}]
        again.w['resolve']={'vpn.example.com':['185.230.125.1']}
        P.enrich(rows,again.io,{'country_lookup':True},1762700000+P.FAIL_TTL-1)
        self.assertEqual(again.exec,[],'a fresh failure is not asked again')
        P.enrich(rows,again.io,{'country_lookup':True},1762700000+P.FAIL_TTL+1)
        self.assertEqual(len(again.exec),1,'asked again after FAIL_TTL')

    def test_registry_marked_and_ttl(self):
        e={'c':'de','t':1000}
        self.assertTrue(P.fresh(e,1000+P.TTL-1));self.assertFalse(P.fresh(e,1000+P.TTL));self.assertFalse(P.fresh(e,1000-301),'future')
        self.assertEqual(P.text(PL,{'endpoint':'x.example.com','endpoint_ip':'1.2.3.4','endpoint_more':0,'country':'de','place':'rdap'},'ru'),
                         'Германия (по реестру) · 1.2.3.4')
        self.assertEqual(P.text(PL,{'endpoint':'x.example.com','endpoint_ip':'1.2.3.4','endpoint_more':0,'country':'de','place':'rdap','profile':'1_1'},'ru','wireguard',True),
                         'WireGuard · Германия (по реестру) · 1.2.3.4 (1_1) · x.example.com')

    def test_cache_file_checked_by_sha256_and_bounded(self):
        cache={'ip':{'1.2.3.%d'%i:{'c':'de','t':1000+i} for i in range(200)},'recent':list(range(30))}
        text=P.cache_text(cache);envelope=json.loads(text)
        self.assertEqual(envelope['schema'],1)
        self.assertEqual(envelope['sha256'],hashlib.sha256(json.dumps(envelope['data'],sort_keys=True,separators=(',',':')).encode()).hexdigest())
        self.assertEqual(len(envelope['data']['ip']),P.CACHE_MAX);self.assertIn('1.2.3.199',envelope['data']['ip']);self.assertNotIn('1.2.3.0',envelope['data']['ip'])
        self.assertLessEqual(len(text),16384,'small file on flash')
        self.assertEqual(P.cache_load(text.replace('"de"','"fr"',1),1100),{'ip':{},'recent':[]},'edited file: ignored')

    def test_rdap_parser_reads_the_registry_shapes(self):
        self.assertEqual(P.parse_rdap(PL,json.dumps(G.RDAP['arin'])),'us','ARIN: country only in the registrant label')
        self.assertEqual(P.parse_rdap(PL,json.dumps(G.RDAP['ripe'])),'ch')
        self.assertIsNone(P.parse_rdap(PL,'{"objectClassName":"ip network","country":"ZZ"}'))


class ProfileLine(unittest.TestCase):
    def test_server_pick_log_line_uses_the_standard_line(self):
        import server_pick as S
        owner={'profile':'40354_2034','endpoint':'de-fra.prod.surfshark.com','endpoint_ip':'185.12.34.56','endpoint_more':0,'country':'de','city':'fra','place':'host'}
        other={'profile':'40354_2020','endpoint':'nl1.example.net','endpoint_ip':'185.12.34.57','endpoint_more':0,'country':'nl','city':None,'place':'provider'}
        change={'from':'40354_2034','to':'40354_2020','from_location':'Frankfurt','to_location':'Amsterdam','from_ms':31,'to_ms':24}
        tunnel={'tunnel_id':4192,'protocol':'openvpn'}
        line=S.log_line(S.REQUESTED,tunnel,change,[owner,other])
        self.assertEqual(line,S.REQUESTED+': '+S.TEXT[S.REQUESTED]+' (tunnel 4192 openvpn): OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034) -> '
                         'OpenVPN · Netherlands · 185.12.34.57 (40354_2020), 31 -> 24 ms')
        self.assertTrue(S.log_line(S.REQUESTED,tunnel,change).endswith(': Frankfurt -> Amsterdam, 31 -> 24 ms'),'no block: as before')
        files={'/run/server-pick.json':json.dumps({'tunnels':[{'tunnel_id':4192,'candidates':[owner,other]}]})};logs=[]
        io={'runtime':'/run','read':files.get,'write':lambda p,v:files.__setitem__(p,v) or True,'log':logs.append}
        S.event(io,S.REQUESTED,tunnel,1000,change)
        self.assertEqual(logs,[line],'event() names the servers of the published block')

    def test_shared_cases_and_telegram_report(self):
        for c in CASES['profile_line']:
            self.assertEqual(P.profile_line(PL,c['status'],c['profile'],'ru'),c['ru']);self.assertEqual(P.profile_line(PL,c['status'],c['profile'],'en'),c['en'])
        self.assertEqual(CASES['profile_line'][0]['en'],'WireGuard · Germany · 185.230.12.34 (10004_2002) · de1234.nordvpn.com','the current candidate, not the first')
        import telegram_report
        status={'profiles':[{'name':'WG','protocol':'wireguard','interface':'wgclient1','role':'source','rtt_ms':40}],
                'server_pick':{'tunnels':[{'interface':'wgclient1','current':'10004_2002','candidates':[G.SAMPLE]}]}}
        text=telegram_report.format_report(status,60,now=1762700000,items=('servers',))
        self.assertIn('Primary channel · WG · wireguard · OK · HTTPS 40 ms · WireGuard · Germany · 185.230.12.34 (10004_2002) · de1234.nordvpn.com',text)
        del status['server_pick']
        last=telegram_report.format_report(status,60,now=1762700000,items=('servers',)).split(chr(10))
        self.assertIn('Primary channel · WG · wireguard · OK · HTTPS 40 ms',last,'no server block: the line as before')


class Live(unittest.TestCase):
    def test_kernel_peer_is_in_use(self):
        picked={'tunnels':[{'interface':'wgclient1','current':'1_2','candidates':[{'profile':'1_1','endpoint_ip':'5.6.7.8','endpoint_more':0},
                                                                                {'profile':'1_2','endpoint_ip':'5.6.7.9','endpoint_more':1}]}]}
        P.live(picked,[{'server_endpoint':{'source':'live-kernel-peer','interface':'wgclient1','host':'5.6.7.10'}}])
        c=picked['tunnels'][0]['candidates']
        self.assertEqual((c[1]['endpoint_ip'],c[1]['endpoint_live']),('5.6.7.10',True));self.assertEqual((c[0]['endpoint_ip'],c[0]['endpoint_live']),('5.6.7.8',False))


if __name__=='__main__':unittest.main()
