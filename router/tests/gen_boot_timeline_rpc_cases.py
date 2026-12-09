# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Shared cases of boot_timeline_rpc.py and lua/boot_timeline_rpc.lua (RPC boot_timeline, a12-18): the RAM cache rules
(build, keep within a minute, rebuild before 900 s, frozen after), junk inputs and the server names of the standard
line. Run: python3 router/tests/gen_boot_timeline_rpc_cases.py (writes boot_timeline_rpc_cases.json)."""
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import boot_timeline_rpc as R  # noqa: E402
import server_place  # noqa: E402

OUT=HERE/'boot_timeline_rpc_cases.json'
SAMPLE=json.loads((HERE/'boot_timeline_cases.json').read_text(encoding='utf-8'))['build'][0]
LOG='\n'.join(SAMPLE['lines'])
EPOCH=SAMPLE['epoch']
CACHE='/run/'+R.CACHE
PICK={'tunnels':[{'protocol':'wireguard','interface':'wgclient1','current':'10004_2006','candidates':[
    {'profile':'10004_2006','endpoint':'de1234.nordvpn.com','endpoint_ip':'185.230.12.34','endpoint_more':0,'country':'de','city':None,'place':'host'}]}]}


class World:
    """The fake router of one case (the Lua test replays the same world)."""
    def __init__(self,w):
        self.w=w;self.files=dict(w.get('files') or {});self.writes={};self.logreads=0
    def read(self,path):return self.files.get(path)
    def logread(self):
        self.logreads+=1
        if self.w.get('logread_fails'):raise OSError('logread failed')
        return self.w.get('logread')
    def mtime(self,path):return (self.w.get('mtimes') or {}).get(path)
    def wall(self):return self.w.get('wall')
    def write(self,path,text):self.files[path]=text;self.writes[path]=text;return True
    def places(self):return server_place.places()
    def io(self):return {'read':self.read,'logread':self.logread,'mtime':self.mtime,'wall':self.wall,'write':self.write,'runtime':'/run','places':self.places}


def run(w):
    world=World(w)
    reply=R.answer(w.get('arguments',{}),world.io())
    return {'reply':reply,'writes':world.writes,'logreads':world.logreads}


def cache_text(built,frozen,rows):
    return json.dumps({'built':built,'frozen':frozen,'rows':rows,'schema':R.SCHEMA},ensure_ascii=True,sort_keys=True,separators=(',',':'))


def worlds():
    up=lambda s:str(s)+' 1234.56\n'
    files=lambda uptime,**more:dict({'/proc/uptime':up(uptime),'/run/server-pick.json':json.dumps(PICK)},**more)
    mt={'/tmp/run/vpn-client-booted':int(SAMPLE['files']['vpn_client_booted_mtime']),'/var/run/fw3.state':int(SAMPLE['files']['fw3_state_mtime'])}
    built=run({'files':files(400.68),'logread':LOG,'mtimes':mt,'wall':EPOCH})['reply']['rows']
    raw=[{k:r[k] for k in R.ROW_KEYS} for r in built]
    out=[]
    out.append({'name':'first open during the boot: built from logread and the file times, cached, carrier named by the standard line',
                'files':files(400.68),'logread':LOG,'mtimes':mt,'wall':EPOCH})
    out.append({'name':'no server block yet: the carrier by protocol and GL id','files':{'/proc/uptime':up(400.68)},'logread':LOG,'mtimes':mt,'wall':EPOCH})
    out.append({'name':'within a minute: the cache answers, logread is not run','files':files(430.2,**{CACHE:cache_text(400,False,raw[:3])}),
                'logread':'junk that must not be read','wall':EPOCH+30})
    out.append({'name':'a minute later, before 900 s: rebuilt','files':files(460.0,**{CACHE:cache_text(400,False,raw[:3])}),'logread':LOG,'mtimes':mt,'wall':EPOCH+59.32})
    out.append({'name':'first build after 900 s is frozen','files':files(950.5),'logread':LOG,'mtimes':mt,'wall':EPOCH+549.82})
    out.append({'name':'frozen: never rebuilt, hours later','files':files(9000,**{CACHE:cache_text(950,True,raw[:2])}),'logread':LOG,'wall':EPOCH+9000})
    out.append({'name':'not frozen, built before 900 s, asked after: rebuilt and frozen','files':files(1200,**{CACHE:cache_text(600,False,raw[:2])}),'logread':LOG,'mtimes':mt,'wall':EPOCH+799.32})
    out.append({'name':'damaged cache: rebuilt','files':files(400.68,**{CACHE:'{"schema":1,"built":"x"'}),'logread':LOG,'mtimes':mt,'wall':EPOCH})
    out.append({'name':'foreign rows in the cache: rebuilt','files':files(400.68,**{CACHE:json.dumps({'schema':1,'built':300,'frozen':False,'rows':[{'t':1.5,'who':'GL'}]})}),
                'logread':LOG,'wall':EPOCH})
    out.append({'name':'cache from the future (another boot): rebuilt','files':files(100,**{CACHE:cache_text(950,True,raw[:2])}),'logread':'','wall':EPOCH})
    out.append({'name':'logread fails: the file times only','files':files(400.68),'logread_fails':True,'mtimes':mt,'wall':EPOCH})
    out.append({'name':'no /proc/uptime: built at every call, never frozen','files':{},'logread':LOG,'wall':EPOCH})
    out.append({'name':'junk uptime and wall','files':{'/proc/uptime':'abc def'},'logread':LOG,'wall':'x','mtimes':{'/tmp/run/vpn-client-booted':'y'}})
    out.append({'name':'arguments are not empty: BOOT-TL-FIELDS, nothing read','arguments':{'x':1},'files':files(400.68),'logread':LOG})
    out.append({'name':'profile ids inside texts: only openvpn/wireguard ids are named','files':files(500,**{CACHE:cache_text(480,False,[
        {'t':5,'who':'Auto','code':'BOOT-TL-AUTO-STEP','text_ru':'x wireguard:peer_2006, tcp:1_1, 1wireguard:peer_2006 openvpn:9_9','text_en':'openvpn:9_9 and wireguard:peer_2006.','detail':''}])}),
        'logread':LOG,'wall':EPOCH})
    return out


def build():
    return {'note':'Shared cases of boot_timeline_rpc.py and lua/boot_timeline_rpc.lua (generated by gen_boot_timeline_rpc_cases.py). '
                   'A world: files read by path, the logread text (or a failure), file mtimes, the wall clock; expect: the reply, '
                   'the written cache text (byte for byte) and how often logread ran.',
            'worlds':[dict(w,expect=run(w)) for w in worlds()]}


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
