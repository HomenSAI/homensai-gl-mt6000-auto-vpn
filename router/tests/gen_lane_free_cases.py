# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Shared cases of lane_free.py / lua/lane_free.lua and of the free route path of lane_dispatch (a12-19): settings, pool,
the level-1 move in decide(), the level-2 decision in decide_all(), the hand-off row, the check address verdict, the
journal line, the Telegram text and after_apply. Run: python3 router/tests/gen_lane_free_cases.py."""
import copy
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import lane_apply as A  # noqa: E402
import lane_dispatch as D  # noqa: E402
import lane_free as F  # noqa: E402

OUT=HERE/'lane_free_cases.json'
NOW=1762700000


def srv(profile,country,alive,latency=None,current=False):
    return {'order':1,'profile':profile,'profile_id':'wireguard:peer_'+profile.split('_')[1],'location':None,'endpoint':'e'+profile,
            'latency_ms':latency,'alive':alive,'current':current,'country':country,'place':'host'}


def view():
    """Lane 7001 (chosen): WireGuard 7001 and OpenVPN 7002 all dead in DE; lane 7003 (not chosen) works in NL / PL."""
    own={'lane_id':7001,'standard':False,'mode':'observe','lamp':'r','purpose':None,'character':'normal','advice':[],
         'protocols':[{'position':1,'protocol':'wireguard','tunnel_id':7001,'interface':'wgclient2','state':'down','killswitch':True,
                       'servers':[srv('10_1','de',False,current=True),srv('10_2','de',False)]},
                      {'position':2,'protocol':'openvpn','tunnel_id':7002,'interface':'ovpnclient2','state':'down','killswitch':True,
                       'servers':[{'order':1,'profile':'20_1','profile_id':'openvpn:20_1','location':None,'endpoint':'o1','latency_ms':None,
                                   'alive':False,'current':True,'country':'de','place':'host'}]}]}
    other={'lane_id':7003,'standard':False,'mode':'observe','lamp':'g','purpose':None,'character':'normal','advice':[],
           'protocols':[{'position':1,'protocol':'wireguard','tunnel_id':7003,'interface':'wgclient3','state':'up','killswitch':True,
                         'servers':[srv('10_5','nl',True,40,current=True),srv('10_6','pl',True,30)]}]}
    return {'lanes':[own,other]}


def settings(level=1,url='https://video.example.com/',character=None):
    out={'lanes':True,'lanes_auto':'7001','lanes_config':[{'lane_id':7001,'free_route':level,'check_url':url,'purpose':'Видео','priority':5}]}
    if character:out['lanes_character']='7001:'+character
    return out


CTX={'pair_state':'OBSERVING','vendor_busy':False,'switch_times':[],'wan_event':None}


def decide_cases():
    v=view();out=[]
    def add(name,vw,st,ctx=None,memory=None):
        d,m=D.decide(vw,st,dict(CTX,**(ctx or {})),NOW,memory,7001)
        out.append({'name':name,'view':vw,'settings':st,'ctx':dict(CTX,**(ctx or {})),'memory':memory,'expect':d,'expect_memory':m})
    add('level 1: own chain dead -> fastest alive server of the pool on the carrying protocol (DE -> PL)',v,settings(1))
    add('level 0: blocked as before',v,settings(0))
    add('no lanes_config: blocked as before',v,{'lanes':True,'lanes_auto':'7001'})
    add('the blocked country of the last check is skipped (PL -> NL next)',v,settings(1),{'lane_check_blocked':'PL'})
    add('guards stay: the pair is switching -> wait pair-busy',v,settings(1),{'pair_state':'APPLYING'})
    add('guards stay: budget used up',v,settings(1),{'lane_times':[NOW-10,NOW-20,NOW-30]})
    add('level 2 requested: decided as level 1 here',v,settings(2))
    add('stable lane with a stored level (confirmed at save) moves too',v,settings(1,character='stable'),memory={'lane_id':7001,'carrying':1,'p1_up_since':None,'down_passes':5})
    w=copy.deepcopy(v);w['lanes'][1]['protocols'][0]['servers']=[srv('10_5','nl',False,current=True),srv('10_6','pl',None)]
    add('nothing alive in the pool: blocked',w,settings(1))
    w=copy.deepcopy(v);w['lanes'][0]['protocols'][0]['servers'][1]['alive']=True
    add('an own server alive: the chain first (no country change)',w,settings(1))
    w=copy.deepcopy(v);w['lanes'][1]['lamp']='r';w['lanes'][1]['protocols'][0]['servers']=[srv('10_5','nl',False,current=True)]
    add('every lane down and nothing answers: wan (never a free route)',w,settings(1))
    # owner 12.11.2026 (3): a Stable lane with the confirmed free route jumps protocol into another country like any lane
    j=copy.deepcopy(v);own=j['lanes'][0];own['advice']=[{'level':'protocol','tunnel_id':7001,'to_tunnel_id':7002}]
    own['protocols'][0]['servers'][0]['location']='Germany, Frankfurt'
    p2=own['protocols'][1];p2['state']='up';p2['servers'][0].update(alive=True,location='Netherlands, Amsterdam',country='nl')
    stable={'lane_id':7001,'carrying':1,'p1_up_since':None,'down_passes':5}
    add('stable, free route confirmed: protocol jump into another country',j,settings(1,character='stable'),memory=stable)
    add('stable without a free route: waits for its country (as before)',j,dict(settings(0,character='stable')),memory=stable)
    add('normal lane: protocol jump as before (purpose not needed)',j,settings(1),memory=stable)
    return out


def all_cases():
    v=view();out=[]
    for name,st in (('level 2: donor decision only (FREE-ROUTE-L2-PENDING)',settings(2)),('level 1: no borrow key',settings(1)),
                    ('stable level 2 stored (confirmed): donor decision',settings(2,character='stable'))):
        d,_=D.decide_all(v,st,CTX,NOW,None)
        out.append({'name':name,'view':v,'settings':st,'ctx':CTX,'expect':d})
    return out


def request_cases():
    d,_=D.decide(view(),settings(1),CTX,NOW,None,7001)
    plain,_=D.decide(view(),settings(1),dict(CTX,pair_state=None),NOW,None,7001)
    return [{'decision':d,'expect':A.request(d,NOW+1)},{'decision':dict(plain,country_change=None,check_url=None,free_route=None),'expect':A.request(dict(plain,country_change=None,check_url=None,free_route=None),NOW+1)}]


def context_cases():
    rec={'lane_id':7001,'phase':'DONE','time':NOW-100,'check':{'state':'blocked','http':451,'bytes':300,'country':'PL'}}
    rows=[]
    for name,r,now in (('blocked check within the hour',rec,NOW),('after the hour',rec,NOW+3600),('another lane',dict(rec,lane_id=7003),NOW),
                       ('ok check',dict(rec,check=dict(rec['check'],state='ok')),NOW),('junk',dict(rec,check='x'),NOW)):
        rows.append({'name':name,'rec':r,'now':now,'expect':A.journal_context(r,7001,now)})
    return rows


TEXTS=[('200 long page','<html>'+'x'*600+'</html>\n200 612'),('200 short notice','Not here\n200 8'),('451','\n451 0'),('403','denied\n403 120'),
       ('block phrase','<p>This video is NOT AVAILABLE IN YOUR COUNTRY.</p>'+'y'*400+'\n200 500'),('ru phrase','Видео недоступно в вашей стране '+'z'*300+'\n200 400'),
       ('redirect','\n302 0'),('timeout','\n000 0'),('server error','oops\n500 4'),('no tail','abc'),('junk tail','x\n2000 5'),('none',None),('crlf','body'*80+'\n200 320\r\n')]


def build():
    pick={'tunnels':[{'protocol':'wireguard','interface':'wgclient3','current':'10_5','candidates':[
        {'profile':'10_6','endpoint':'pl1.example.net','endpoint_ip':'185.12.34.66','endpoint_more':0,'country':'pl','city':None,'place':'host'}]}]}
    d,_=D.decide(view(),settings(1),CTX,NOW,None,7001)
    row=A.request(dict(d,execute=True),NOW)
    verify={'protocol':'wireguard','interface':'wgclient2','group_id':'10','profile_id':'6'}
    worlds=[]
    for name,out,r,phase in (('DONE with a long page: ok',('<html>'+'x'*600+'\n200 612'),row,'DONE'),('DONE, 451: blocked',('\n451 0'),row,'DONE'),
                             ('rolled back: nothing',None,row,'ROLLED-BACK'),('no country change: nothing',None,dict(row,country_change=None),'DONE'),
                             ('no check address: only the line',None,dict(row,check_url=''),'DONE'),('curl fails: unknown',None,row,'DONE')):
        worlds.append({'name':name,'files':{'/run/server-pick.json':json.dumps(pick)},'exec':out,'row':r,'verify':verify,'done':{'lane_id':7001,'phase':phase,'time':NOW}})
    for w in worlds:
        calls=[]
        def ex(argv,seconds,w=w):
            calls.append(argv)
            if w['exec'] is None:raise OSError('no curl')
            return 0,w['exec']
        io={'runtime':'/run','read':lambda p,w=w:w['files'].get(p),'exec':ex}
        rec,line=F.after_apply(io,w['done'],w['row'],w['verify'])
        w['expect']={'rec':rec,'line':line,'argv':calls}
    return {'note':'Shared cases of lane_free and the free route path of lane_dispatch / lane_apply (generated by gen_lane_free_cases.py).',
            'decide':decide_cases(),'all':all_cases(),'request':request_cases(),'context':context_cases(),
            'settings':[{'settings':s,'lane':l,'expect':F.free_settings(s,l)} for s,l in ((settings(1),7001),(settings(2,url='ftp://x'),7001),(settings(1),7003),
                        ({'lanes_config':[{'lane_id':7001,'free_route':3}]},7001),({'lanes_config':[{'lane_id':True,'free_route':1}]},1),({},7001),('junk',7001))],
            'pool':[{'lanes':view()['lanes'],'lane':7001,'expect':F.pool_of(view()['lanes'],7001)},{'lanes':'x','lane':1,'expect':F.pool_of('x',1)}],
            'verdict':[{'name':n,'text':t,'expect':F.check_verdict(t)} for n,t in TEXTS],
            'argv':[{'url':u,'device':dv,'expect':F.check_argv(u,dv)} for u,dv in (('https://video.example.com/','wgclient2'),('http://a.b:8080/x?y=1','ovpnclient1'),
                    ('ftp://x','wgclient2'),('https://a b','wgclient2'),('https://ok.example','bad device'),(None,'wgclient2'),('https://ok.example','x'*16))],
            'texts':[{'lane':7001,'purpose':p,'change':c,'line':l,'check':k,'log':F.log_line(7001,c,l,k),'ru':F.telegram_text(7001,p,c,l,'ru'),
                      'en':F.telegram_text(7001,p,c,l,'en'),'both':F.telegram_text(7001,p,c,l,None)}
                     for p,c,l,k in (('Видео',{'from':'DE','to':'PL'},'WireGuard · Poland · 185.12.34.66 (10_6)',None),
                                     ('',{'from':'DE','to':'PL'},'',{'state':'blocked','http':451,'bytes':0,'country':'PL'}),
                                     ('',{},None,{'state':'ok','http':200,'bytes':900,'country':'PL'}))],
            'after':worlds,
            'purposes':[{'view':vw,'settings':st,'expect':F.name_purposes(copy.deepcopy(vw),st)} for vw,st in (
                (view(),settings(1)),(view(),{'lanes_config':[{'lane_id':7003,'purpose':'Банк'},{'lane_id':7003,'purpose':'второй'},{'lane_id':7001,'purpose':'a'+chr(10)}]}),
                (view(),{'lanes_config':'x'}),('junk',settings(1)))]}


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
