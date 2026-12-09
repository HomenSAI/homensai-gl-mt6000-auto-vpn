"""Generate router/tests/server_place_cases.json: the shared cases of server_place.py and lua/server_place.lua (server
display standard, docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md).

The expected values come from the Python module; test_server_place.py checks that the file is current AND restates
the important rules by hand; tests/lua/test_server_place.lua replays every case against the Lua twin. The RDAP bodies
are answers recorded once from the five registries on 09.11.2026 (trimmed to the fields the parser reads plus some
noise); no test touches the network. Run: python router/tests/gen_server_place_cases.py
"""
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import server_place as P  # noqa: E402

OUT=HERE/'server_place_cases.json'
PLACES=P.load_places((LIB/'places.json').read_text(encoding='utf-8'))

HOSTS=['de1234.nordvpn.com','DE1550.NordVPN.com.','uk2054.nordvpn.com','ca-us2.nordvpn.com','xx1.nordvpn.com','de.nordvpn.com',
       'nordvpn.com','de-fra.prod.surfshark.com','us-nyc.prod.surfshark.com','uk-lon.prod.surfshark.com','ro-buc.prod.surfshark.com',
       'de-fra-st001.prod.surfshark.com','de-xyz.prod.surfshark.com','de-ber.prod.surfshark.com','node-de-01.protonvpn.net',
       'node-uk-12.protonvpn.net','ch-de-01.protonvpn.com','is-us-03.protonvpn.com','us-ca-01.protonvpn.com','de-03.protonvpn.com',
       'node-de.protonvpn.net','de-fra-wg-001','de-fra-wg-001.relays.mullvad.net','se-sto-ovpn-002.relays.mullvad.net',
       'gb-lon-br-001.relays.mullvad.net','us-nyc-wg-socks5-301.relays.mullvad.net','de-fra-xx-001.relays.mullvad.net','de-fra-wg',
       'de-frankfurt.privacy.network','uk-london.privacy.network','us-newjersey.privacy.network','us_east.privacy.network',
       'aus-melbourne.privacy.network','germany-frankfurt-1-ca-version-2.expressnetw.com','usa-newyork-ca-version-2.expressnetw.com',
       'uk-london-ca-version-2.expressnetw.com','hongkong-2-ca-version-2.expressnetw.com','unitedstates-sanfrancisco.expressnetw.com',
       'atlantis-1-ca-version-2.expressnetw.com','87-1-de.cg-dialup.net','1-2-zz.cg-dialup.net','de1.gw.ivpn.net','us-ca1.wg.ivpn.net',
       'gb3.wg.ivpn.net','de-016.whiskergalaxy.com','us-central-005.windscribe.com','de.whiskergalaxy.com','de2-ovpn-udp.ptoserver.com',
       'us2-auto-tcp.pointtoserver.com','fra-a01.ipvanish.com','lon-b12.ipvanish.com','zzz-a01.ipvanish.com','nl.hideservers.net',
       'free.hideservers.net','berlin.de.wg.nordhold.net','185.1.1.20','2a01:4f8::1','vpn.example.com','de1234.nordvpn.com.evil.example',
       'a'*254,'de_1.nordvpn.com','',None,12]
LOCATIONS=['Germany','Germany Frankfurt','United States - New York','united states','DE','de','uk','Berlin','Kyiv','Hong Kong',
           'Frankfurt am Main, Germany','Bosnia and Herzegovina','New Zealand Auckland','France London','Варшава','Germany Berlin 2',
           'Czech Republic','South Korea Seoul','Netherlands','XX','','  ',None,'x'*65,'São Paulo, Brazil','Sydney']
ADDRESSES=['185.1.1.20','8.8.8.8','10.0.0.1','172.16.5.4','172.32.0.1','192.168.1.1','100.64.0.1','100.128.0.1','127.0.0.1','169.254.1.1',
           '224.0.0.1','0.1.2.3','255.255.255.255','01.2.3.4','1.2.3','1.2.3.4.5','256.1.1.1','2a01:4f8::1','2A01:4F8::1','fd00::1','fe80::1',
           '::1','::','ff02::1',':::1','1:2','g::1','',None,'host.example']

RDAP={
 'ripe':{'objectClassName':'ip network','handle':'185.230.125.0 - 185.230.125.255','name':'M247-LTD-Zurich','country':'CH','ipVersion':'v4',
         'entities':[{'handle':'GBXS12-RIPE','roles':['administrative','technical'],'objectClassName':'entity',
                      'vcardArray':['vcard',[['version',{},'text','4.0'],['fn',{},'text','GLOBALAXS ZURICH NOC'],
                                    ['adr',{'label':'Sägereistrasse 35\nCH-8152 Glattbrugg,Switzerland'},'text',['','','','','','','']]]]}],
         'notices':[{'title':'Terms and Conditions','description':['This is the RIPE Database query service.']}]},
 'arin':{'objectClassName':'ip network','handle':'NET-8-8-8-0-2','name':'GOGL','startAddress':'8.8.8.0','endAddress':'8.8.8.255',
         'entities':[{'handle':'GOGL','roles':['registrant'],'objectClassName':'entity',
                      'vcardArray':['vcard',[['version',{},'text','4.0'],['fn',{},'text','Google LLC'],
                                    ['adr',{'label':'1600 Amphitheatre Parkway\nMountain View\nCA\n94043\nUnited States'},'text',['','','','','','','']],
                                    ['kind',{},'text','org']]]}],'port43':'whois.arin.net'},
 'apnic':{'objectClassName':'ip network','handle':'1.1.1.0 - 1.1.1.255','name':'APNIC-LABS','country':'AU','ipVersion':'v4'},
 'afrinic':{'objectClassName':'ip network','handle':'196.216.2.0 - 196.216.3.255','name':'AFRINIC-Ops','country':'ZA','lang':'en'},
 'registro.br':{'objectClassName':'ip network','handle':'200.160.0.0/20','country':'BR','name':'Nucleo de Inf. e Coord. do Ponto BR - NIC.BR'},
}
SYNTHETIC=[
 ('country in lower case',{'objectClassName':'ip network','country':'de'}),
 ('country not ISO: EU kept (RIR code for EU-wide networks)',{'objectClassName':'ip network','country':'EU'}),
 ('country unknown code',{'objectClassName':'ip network','country':'ZZ'}),
 ('not an ip network',{'objectClassName':'autnum','country':'DE'}),
 ('error answer',{'errorCode':404,'title':'Not Found'}),
 ('jCard cc parameter',{'objectClassName':'ip network','entities':[{'roles':['registrant'],'vcardArray':['vcard',[['adr',{'cc':'NL'},'text',['','','','','','','']]]]}]}),
 ('jCard country component',{'objectClassName':'ip network','entities':[{'roles':['registrant'],'vcardArray':['vcard',[['adr',{},'text',['','','Street 1','Paris','','75000','France']]]]}]}),
 ('registrant before other roles',{'objectClassName':'ip network','entities':[
     {'roles':['technical'],'vcardArray':['vcard',[['adr',{'label':'x\nGermany'},'text',['','','','','','','']]]]},
     {'roles':['registrant'],'vcardArray':['vcard',[['adr',{'label':'y\nSweden'},'text',['','','','','','','']]]]}]}),
 ('other role when no registrant address',{'objectClassName':'ip network','entities':[
     {'roles':['registrant'],'vcardArray':['vcard',[['fn',{},'text','X']]]},
     {'roles':['abuse'],'vcardArray':['vcard',[['adr',{'label':'Somewhere\nPoland'},'text',['','','','','','','']]]]}]}),
 ('label ends with a state code only',{'objectClassName':'ip network','entities':[{'roles':['registrant'],'vcardArray':['vcard',[['adr',{'label':'Street\nCA'},'text',['','','','','','','']]]]}]}),
 ('broken vcard',{'objectClassName':'ip network','entities':[{'roles':['registrant'],'vcardArray':'vcard'},{'roles':'x'},7,None]}),
]
RAW_BODIES=[('not JSON','<html>busy</html>'),('empty',''),('JSON list','[1,2]'),('truncated','{"objectClassName":"ip network","country":"D')]


def dump(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'),sort_keys=True)


def rdap_cases():
    out=[]
    for name,body in RDAP.items():out.append({'name':'recorded '+name,'body':dump(body),'expect':P.parse_rdap(PLACES,dump(body))})
    for name,body in SYNTHETIC:out.append({'name':name,'body':dump(body),'expect':P.parse_rdap(PLACES,dump(body))})
    for name,body in RAW_BODIES:out.append({'name':name,'body':body,'expect':P.parse_rdap(PLACES,body)})
    return out


def reply_cases():
    texts=['{"a":1}\n200 ','\n301 https://rdap.arin.net/registry/ip/8.8.8.8','body\nline\n404 ','no newline','\n20 x','\nabc ','\n200','{}\n503 ']
    out=[{'text':t,'expect':P.rdap_reply(t)} for t in texts]
    nexts=[('https://rdap.arin.net/registry/ip/8.8.8.8','8.8.8.8'),('https://rdap.apnic.net/ip/1.1.1.1','1.1.1.1'),
           ('https://rdap.registro.br/ip/200.160.2.3','200.160.2.3'),('http://rdap.arin.net/registry/ip/8.8.8.8','8.8.8.8'),
           ('https://rdap.example.com/ip/8.8.8.8','8.8.8.8'),('https://rdap.arin.net/registry/ip/9.9.9.9','8.8.8.8'),
           ('https://RDAP.ARIN.NET/registry/ip/8.8.8.8','8.8.8.8'),('https://rdap.arin.net.evil.example/ip/8.8.8.8','8.8.8.8'),
           ('https://rdap.arin.net/registry/ip/8.8.8.8?x=1','8.8.8.8'),('https://rdap.arin.net','8.8.8.8'),(None,'8.8.8.8'),
           ('https://rdap.db.ripe.net/ip/2a01:4f8::1','2a01:4f8::1')]
    return out,[{'location':l,'ip':ip,'expect':P.rdap_next(l,ip)} for l,ip in nexts]


def envelope(data,schema=1,sha=None):
    raw=P._canonical(data)
    import hashlib
    return P._canonical({'data':data,'schema':schema,'sha256':sha or hashlib.sha256(raw.encode('ascii')).hexdigest()})


def cache_cases():
    now=1762700000
    good={'ip':{'185.1.1.20':{'c':'de','t':now-100},'8.8.8.8':{'c':None,'t':now-3600},'1.1.1.1':{'c':'au','t':now-P.TTL-1},
                '9.9.9.9':{'c':None,'t':now-P.FAIL_TTL-1},'5.5.5.5':{'c':'nl','t':now+10000},'bad ip':{'c':'de','t':now},
                '6.6.6.6':{'c':'DEU','t':now},'7.7.7.7':{'c':'fr','t':1.5}},'recent':[now-4000,now-10,now-5,now+5,'x']}
    cases=[('valid file: expired, future, malformed entries dropped',envelope(good)),
           ('checksum mismatch: empty cache',envelope(good,sha='0'*64)),
           ('foreign schema: empty cache',envelope(good,schema=2)),
           ('not JSON',"{\"data\":"),('missing',None),('data not an object',P._canonical({'data':[],'schema':1,'sha256':''})),
           ('recent list keeps the last hour, at most LOOKUPS_PER_HOUR',envelope({'ip':{},'recent':list(range(now-30,now+1,2))}))]
    out=[]
    for name,text in cases:
        loaded=P.cache_load(text,now)
        out.append({'name':name,'text':text,'now':now,'expect':loaded,'expect_text':P.cache_text(loaded)})
    many={'ip':{'10.%d.%d.%d'%(i//65536,(i//256)%256,i%256):{'c':'de' if i%3 else None,'t':now-(i%7)} for i in range(200)},'recent':[]}
    out.append({'name':'bounded: newest CACHE_MAX entries, ties by address','cache':many,'expect_text':P.cache_text(many)})
    return out


def pick_cases():
    rows=[(['1.1.1.1','2.2.2.2','3.3.3.3'],None),(['1.1.1.1','2.2.2.2','3.3.3.3'],'2.2.2.2'),(['1.1.1.1'],'9.9.9.9'),([],'9.9.9.9'),
          ([],None),(['x','1.1.1.1'],None),(None,None)]
    return [{'addresses':a,'used':u,'expect':P.pick_address(a,u)} for a,u in rows]


SAMPLE={'profile':'10004_2002','endpoint':'de1234.nordvpn.com','endpoint_ip':'185.230.12.34','endpoint_more':0,'country':'de','city':None,'place':'host'}
TEXTS=[('NordVPN, host-derived country',SAMPLE),
       ('Surfshark with city and two more addresses',dict(SAMPLE,endpoint='de-fra.prod.surfshark.com',city='fra',endpoint_more=2)),
       ('registry country marked',dict(SAMPLE,endpoint='vpn.example.com',place='rdap')),
       ('GL location country',dict(SAMPLE,endpoint='berlin.de.wg.nordhold.net',place='provider',city='ber')),
       ('literal IP endpoint: no host in brackets',dict(SAMPLE,endpoint='185.230.12.34')),
       ('older block: literal endpoint stands for the address',{'profile':'40354_2016','location':'Berlin','endpoint':'185.1.1.16'}),
       ('no IP yet',dict(SAMPLE,endpoint_ip=None,endpoint_more=None)),
       ('no country, IP known',dict(SAMPLE,country=None,place=None)),
       ('no country: GL location text shown as written',dict(SAMPLE,country=None,place=None,location='Frankfurt am Main <DE>')),
       ('nothing but the GL location',{'profile':'40354_2034','location':'Kyiv','endpoint':None}),
       ('nothing at all',{'profile':'40354_2034'}),('empty',{}),
       ('country without a source is not shown',dict(SAMPLE,place=None)),
       ('malformed fields ignored',dict(SAMPLE,endpoint_ip='999.1.1.1',endpoint_more=True,country='DEU',city='frankfurt',place='guess')),
       ('IPv6 address',dict(SAMPLE,endpoint_ip='2a01:4f8::1',endpoint='de-fra-wg-001',city='fra')),
       ('owner example 12.11.2026',{'profile':'40354_2034','endpoint':'de-fra.prod.surfshark.com','endpoint_ip':'185.12.34.56','endpoint_more':0,
                                    'country':'de','city':'fra','place':'host'}),
       ('only the GL id, no endpoint',{'profile':'peer_2002','location':None}),
       ('literal upper-case IPv6 endpoint',{'profile':'1_1','endpoint':'2A01:4F8::1'})]
# owner standard 12.11.2026: "<Protocol> · <Country>, <City> · <real IP> (<GL id>)", the host name only where space allows
PROTOCOL_CYCLE=(None,'openvpn','wireguard','tcp')


def text_cases():
    out=[]
    for i,(n,c) in enumerate(TEXTS):
        protocol=PROTOCOL_CYCLE[i%len(PROTOCOL_CYCLE)];host=i%2==1
        out.append({'name':n,'c':c,'protocol':protocol,'host':host,'ru':P.text(PLACES,c,'ru',protocol,host),'en':P.text(PLACES,c,'en',protocol,host),
                    'fields':P.project_fields(c)})
    return out


def id_line_cases():
    pick={'tunnels':[{'protocol':'openvpn','interface':'ovpnclient1','current':'40354_2034','candidates':[
                         dict(TEXTS[-3][1],profile='40354_2020',country='nl',city=None),TEXTS[-3][1]]},
                     {'protocol':'wireguard','interface':'wgclient1','current':'10004_2002','candidates':[SAMPLE,dict(SAMPLE,profile='10004_2000',country='ch')]}]}
    ids=['openvpn:40354_2034','openvpn:40354_2020','wireguard:peer_2002','wireguard:peer_2000','wireguard:10004_2002','openvpn:9_9',
         'wireguard:peer_77','tcp:1_1','openvpn:','nothing',None,7]
    out=[]
    for i,x in enumerate(ids):
        for p in (pick,None):
            host=i%2==0
            out.append({'pick':p,'id':x,'host':host,'ru':P.id_line(PLACES,p,x,'ru',host),'en':P.id_line(PLACES,p,x,'en',host)})
    return out


def curl_out(body,status=200,location=''):return body+'\n'+str(status)+' '+location


def enrich_worlds():
    now=1762700000.7
    ripe=dump(RDAP['ripe']);arin=dump(RDAP['arin'])
    def row(profile,host,location=None,address=None):
        return {'profile':profile,'endpoints':[{'host':host,'port':51820}] if host else [],'location':location,'address':address}
    worlds=[]
    worlds.append({'name':'host names give the country, DNS the IP; lookup off: no network',
        'rows':[row('10004_2002','de1234.nordvpn.com'),row('10004_2000','de-fra.prod.surfshark.com'),row('10004_2003','vpn.example.com','Somewhere'),
                row('10004_2004',None),row('40354_2020','185.1.1.20','Kyiv')],
        'resolve':{'de1234.nordvpn.com':['185.230.12.34','185.230.12.35'],'de-fra.prod.surfshark.com':['5.6.7.8'],'vpn.example.com':['93.184.216.34']},
        'request':{'country_lookup':False},'now':now,'files':{},'curl':{}})
    worlds.append({'name':'unknown host: one RDAP lookup at RIPE, cached on flash, marked by registry',
        'rows':[row('1_1','vpn.example.com'),row('1_2','vpn.example.com')],'resolve':{'vpn.example.com':['185.230.125.1']},
        'request':{'country_lookup':True},'now':now,'files':{},'curl':{P.RDAP_START+'185.230.125.1':curl_out(ripe)}})
    worlds.append({'name':'redirect to ARIN followed once, country from the registrant label',
        'rows':[row('1_1','dns.example.com')],'resolve':{'dns.example.com':['8.8.8.8']},'request':{'country_lookup':True},'now':now,'files':{},
        'curl':{P.RDAP_START+'8.8.8.8':curl_out('',301,'https://rdap.arin.net/registry/ip/8.8.8.8'),
                'https://rdap.arin.net/registry/ip/8.8.8.8':curl_out(arin)}})
    worlds.append({'name':'redirect to a foreign host is not followed: failure cached for FAIL_TTL',
        'rows':[row('1_1','x.example.com')],'resolve':{'x.example.com':['8.8.4.4']},'request':{'country_lookup':True},'now':now,'files':{},
        'curl':{P.RDAP_START+'8.8.4.4':curl_out('',302,'https://rdap.example.org/ip/8.8.4.4')}})
    worlds.append({'name':'transport failure: no more questions this round (no retry storm)',
        'rows':[row('1_%d'%i,'h%d.example.com'%i) for i in range(5)],'resolve':{'h%d.example.com'%i:['9.9.9.%d'%(i+1)] for i in range(5)},
        'request':{'country_lookup':True},'now':now,'files':{},'curl':{},'curl_rc':28})
    worlds.append({'name':'at most LOOKUPS_PER_ROUND questions per round',
        'rows':[row('1_%d'%i,'h%d.example.com'%i) for i in range(5)],'resolve':{'h%d.example.com'%i:['9.9.9.%d'%(i+1)] for i in range(5)},
        'request':{'country_lookup':True},'now':now,'files':{},'curl':{P.RDAP_START+'9.9.9.%d'%(i+1):curl_out(dump({'objectClassName':'ip network','country':'CH'})) for i in range(5)}})
    cached=P.cache_text({'ip':{'9.9.9.1':{'c':'se','t':int(now)-60},'9.9.9.2':{'c':None,'t':int(now)-60}},'recent':[int(now)-60]})
    worlds.append({'name':'cached answers used, failures not asked again; nothing written',
        'rows':[row('1_1','h1.example.com'),row('1_2','h2.example.com')],'resolve':{'h1.example.com':['9.9.9.1'],'h2.example.com':['9.9.9.2']},
        'request':{'country_lookup':True},'now':now,'files':{P.CACHE:cached},'curl':{}})
    worlds.append({'name':'hour budget spent: no question',
        'rows':[row('1_1','h1.example.com')],'resolve':{'h1.example.com':['9.9.9.1']},'request':{'country_lookup':True},'now':now,
        'files':{P.CACHE:P.cache_text({'ip':{},'recent':[int(now)-i for i in range(P.LOOKUPS_PER_HOUR)]})},'curl':{}})
    worlds.append({'name':'private address: never asked; measured address preferred among A records',
        'rows':[row('1_1','lan.example.com'),row('1_2','de-fra-wg-001',None,'5.6.7.9')],
        'resolve':{'lan.example.com':['192.168.1.10'],'de-fra-wg-001':['5.6.7.8','5.6.7.9']},'request':{'country_lookup':True},'now':now,'files':{},'curl':{}})
    worlds.append({'name':'resolver error and an empty answer: IP unknown, host place still shown',
        'rows':[row('1_1','de1.gw.ivpn.net'),row('1_2','nl.hideservers.net')],'resolve':{'nl.hideservers.net':[]},'resolve_error':['de1.gw.ivpn.net'],
        'request':{'country_lookup':True},'now':now,'files':{},'curl':{}})
    worlds.append({'name':'damaged cache file: treated as empty and rewritten',
        'rows':[row('1_1','vpn.example.com')],'resolve':{'vpn.example.com':['185.230.125.1']},'request':{'country_lookup':True},'now':now,
        'files':{P.CACHE:'{"data":{"ip":{}},"schema":1,"sha256":"00"}'},'curl':{P.RDAP_START+'185.230.125.1':curl_out(ripe)}})
    worlds.append({'name':'RDAP answer without a usable country: failure entry',
        'rows':[row('1_1','vpn.example.com')],'resolve':{'vpn.example.com':['185.230.125.9']},'request':{'country_lookup':True},'now':now,'files':{},
        'curl':{P.RDAP_START+'185.230.125.9':curl_out('<html>busy</html>',200)}})
    worlds.append({'name':'resolver deadline: later hosts are not resolved',
        'rows':[row('1_%d'%i,'h%d.example.com'%i) for i in range(3)],'resolve':{'h%d.example.com'%i:['9.9.9.%d'%(i+1)] for i in range(3)},
        'request':{'country_lookup':False},'now':now,'files':{},'curl':{},'clock_step':11})
    return worlds


class World:
    def __init__(self,w):
        self.w=w;self.files=dict(w['files']);self.files[P.PLACES]=(LIB/'places.json').read_text(encoding='utf-8')
        self.exec=[];self.writes={};self.resolved=[];self.t=0
        self.io={'read':self.files.get,'write':self.write,'exec':self.run,'resolve':self.resolve,'clock':self.clock}
    def clock(self):
        self.t+=self.w.get('clock_step',0);return self.t
    def write(self,path,text):self.files[path]=text;self.writes[path]=text;return True
    def resolve(self,host):
        self.resolved.append(host)
        if host in self.w.get('resolve_error',[]):raise OSError('resolver')
        return self.w['resolve'].get(host)
    def run(self,argv,seconds):
        self.exec.append(argv)
        if self.w.get('curl_rc'):return self.w['curl_rc'],''
        out=self.w['curl'].get(argv[-1])
        return (0,out) if out is not None else (0,'\n404 ')


def run_world(w):
    world=World(w);rows=json.loads(json.dumps(w['rows']))
    wrote=P.enrich(rows,world.io,w['request'],w['now'])
    return {'rows':[{k:r[k] for k in P.FIELDS} for r in rows],'exec':world.exec,'writes':world.writes,'resolved':world.resolved,'wrote':wrote}


def live_cases():
    picked={'time':1,'enabled':False,'tunnels':[
        {'interface':'wgclient1','current':'1_2','candidates':[
            {'profile':'1_1','endpoint_ip':'5.6.7.8','endpoint_more':0},{'profile':'1_2','endpoint_ip':'5.6.7.9','endpoint_more':1}]},
        {'interface':'ovpnclient1','current':'2_1','candidates':[{'profile':'2_1','endpoint_ip':None,'endpoint_more':None}]},
        {'interface':'wgclient2','current':'3_1','candidates':[{'profile':'3_1','endpoint_ip':'1.1.1.1','endpoint_more':0}]}]}
    profiles=[{'interface':'wgclient1','server_endpoint':{'source':'live-kernel-peer','interface':'wgclient1','host':'5.6.7.10','port':51820}},
              {'interface':'ovpnclient1','server_endpoint':{'source':'live-kernel-peer','interface':'ovpnclient1','host':'9.8.7.6','port':1194}},
              {'interface':'wgclient2','server_endpoint':{'source':'guess','interface':'wgclient2','host':'2.2.2.2'}},{'x':1},7]
    return [{'name':'the live kernel peer is the address in use of the current server','picked':picked,'profiles':profiles,
             'expect':P.live(json.loads(json.dumps(picked)),profiles)},
            {'name':'no profiles: only endpoint_live false','picked':{'tunnels':[{'interface':'wgclient1','current':'1_1','candidates':[{'profile':'1_1'}]}]},
             'profiles':None,'expect':P.live({'tunnels':[{'interface':'wgclient1','current':'1_1','candidates':[{'profile':'1_1'}]}]},None)}]


def profile_line_cases():
    pick={'tunnels':[{'interface':'wgclient1','protocol':'wireguard','current':'10004_2002','candidates':[dict(SAMPLE,profile='10004_2000',country='nl'),SAMPLE]},
                     {'interface':'ovpnclient1','current':None,'candidates':[SAMPLE]},{'interface':'wgclient2','current':'10004_2002','candidates':[SAMPLE]}]}
    rows=[({'server_pick':pick},{'interface':'wgclient1'}),({'server_pick':pick},{'interface':'ovpnclient1'}),({'server_pick':pick},{'interface':'wgclient9'}),
          ({'server_pick':None},{'interface':'wgclient1'}),({},{'interface':'wgclient1'}),({'server_pick':pick},{}),
          ({'server_pick':pick},{'interface':'wgclient2','protocol':'openvpn'}),({'server_pick':pick},{'interface':'wgclient2'})]
    return [{'status':st,'profile':pr,'ru':P.profile_line(PLACES,st,pr,'ru'),'en':P.profile_line(PLACES,st,pr,'en')} for st,pr in rows]


def build():
    replies,nexts=reply_cases()
    return {'note':'Shared cases of server_place.py and lua/server_place.lua (generated by gen_server_place_cases.py; RDAP bodies recorded '
                   '09.11.2026 from RIPE NCC, ARIN, APNIC, AFRINIC and registro.br, trimmed; no live network in any test).',
            'constants':{'ttl':P.TTL,'fail_ttl':P.FAIL_TTL,'cache_max':P.CACHE_MAX,'lookups_per_round':P.LOOKUPS_PER_ROUND,
                         'lookups_per_hour':P.LOOKUPS_PER_HOUR,'rdap_start':P.RDAP_START,'rdap_argv':P.rdap_argv('https://x/ip/1.1.1.1')},
            'from_host':[{'host':h,'expect':P.from_host(PLACES,h)} for h in HOSTS],
            'from_location':[{'text':t,'expect':P.from_location(PLACES,t)} for t in LOCATIONS],
            'place':[{'host':h,'location':l,'expect':P.place(PLACES,h,l)} for h,l in [('de1234.nordvpn.com','France'),('vpn.example.com','France Paris'),('vpn.example.com',None)]],
            'address':[{'text':a,'v4':P.ipv4(a),'v6':P.ipv6(a),'public':P.public(a) if P.address(a) else None} for a in ADDRESSES],
            'rdap':rdap_cases(),'rdap_reply':replies,'rdap_next':nexts,'cache':cache_cases(),'pick_address':pick_cases(),
            'text':text_cases(),'id_line':id_line_cases(),'profile_line':profile_line_cases(),'enrich':[dict(w,expect=run_world(w)) for w in enrich_worlds()],'live':live_cases()}


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
