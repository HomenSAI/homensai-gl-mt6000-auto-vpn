# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""An emulated plain OpenWrt router for the R31 executor (plain_lane_apply.py): nft ruleset (an interpreter of exactly the
command forms our renders emit, atomic per file like `nft -f`), uci (set/delete/add_list/del_list/commit), ip rules and
routes, fw4 includes at boot, netifd routes/rules from uci (at boot, on `ubus call network reload` - netifd keeps its own
in-memory copy until then - and when a tunnel comes up again after a flap), conntrack with offloaded flows (fw4 flow
offload: an offloaded flow bypasses every hook until `conntrack -F`), the RPC lock, power cuts at any operation and the
boot that follows.
This is the "emulation" of the owner's label: nothing here touches a real router.
"""
import copy
import re

import plain_killswitch as KS
import plain_lanes as PL

NOW=1762700000
PRIO={'filter - 5':-5,'dstnat - 5':-105,'mangle':-150}


class PowerCut(Exception):
    pass


class NftError(Exception):
    pass


def _mark(text):
    """`ip -j rule` prints the mark and the mask as two keys, minimal hex (docker OpenWrt 23.05 bench)."""
    v,_,mk=text.partition('/')
    return {'fwmark':hex(int(v,16)),'fwmask':hex(int(mk,16))} if mk else {'fwmark':hex(int(v,16))}


def _empty():
    return {'table':False,'sets':{},'chains':{}}


def nft_apply(state,text):
    """Apply one file to a copy of the ruleset; NftError (nothing applied) on any refused line."""
    st=copy.deepcopy(state)
    for raw in text.split('\n'):
        line=raw.strip()
        if not line or line.startswith('#'):continue
        m=re.fullmatch(r'add table inet homensai',line)
        if m:st['table']=True;continue
        if not st['table']:raise NftError('no table: '+line)
        m=re.fullmatch(r'add set inet homensai (\w+) \{ type (\w+);(?: flags (\w+);)? \}',line)
        if m:
            name,typ,flags=m.groups()
            old=st['sets'].get(name)
            if old is not None and (old['type']!=typ or old['flags']!=([flags] if flags else [])):raise NftError('set redefined: '+name)
            if old is None:st['sets'][name]={'type':typ,'flags':[flags] if flags else [],'elems':[]}
            continue
        m=re.fullmatch(r'(flush|delete) set inet homensai (\w+)',line)
        if m:
            if m.group(2) not in st['sets']:raise NftError('no set: '+line)
            if m.group(1)=='flush':st['sets'][m.group(2)]['elems']=[]
            else:
                for c in st['chains'].values():
                    if any('@'+m.group(2)+' ' in r+' ' for r in c['rules']):raise NftError('set in use: '+line)
                del st['sets'][m.group(2)]
            continue
        m=re.fullmatch(r'add element inet homensai (\w+) \{ (.+) \}',line)
        if m:
            s=st['sets'].get(m.group(1))
            if s is None:raise NftError('no set: '+line)
            for e in m.group(2).split(', '):
                e=e.strip('"')
                if e not in s['elems']:s['elems'].append(e)
            continue
        m=re.fullmatch(r'add chain inet homensai (\w+) \{ type (\w+) hook (\w+) priority ([a-z0-9 -]+); policy (\w+); \}',line)
        if m:
            name,typ,hook,prio,policy=m.groups()
            if name not in st['chains']:st['chains'][name]={'type':typ,'hook':hook,'prio':PRIO[prio],'policy':policy,'rules':[]}
            continue
        m=re.fullmatch(r'flush chain inet homensai (\w+)',line)
        if m:
            if m.group(1) not in st['chains']:raise NftError('no chain: '+line)
            st['chains'][m.group(1)]['rules']=[];continue
        m=re.fullmatch(r'add rule inet homensai (\w+) (.+)',line)
        if m:
            c=st['chains'].get(m.group(1))
            if c is None:raise NftError('no chain: '+line)
            for ref in re.findall(r'@(\w+)',m.group(2)):
                if ref not in st['sets']:raise NftError('no set @'+ref)
            c['rules'].append(m.group(2));continue
        raise NftError('unknown: '+line)
    return st


class Router(object):
    """The io of plain_lane_apply plus the boot. crash_at: the operation number (exec or write) that never happens."""

    def __init__(self,up=('hw1','hw2','hso1','tun_nl1')):
        self.files={};self.uci={};self.order=[];self.stage=None;self.nft=_empty();self.rules=[];self.routes=[]
        self.up=set(up);self.ops=0;self.writes=[];self.router_texts={};self.crash_at=None;self.log=[];self.watch=None;self.fw4_failed=False;self.dnsmasq_reloads=0
        self.netifd=[]  # what netifd loaded from uci network (at boot or the last reload): it re-adds only these
        self.conntrack=True  # conntrack-tools installed
        self.offloaded=set()  # lane numbers whose clients have an offloaded flow to the WAN (alive until conntrack -F)
        self.locked=False;self.lock_log=[]
        self.routes.append({'family':4,'dst':'default','dev':'eth0','metric':10})

    # ---- the io ----
    def _op(self):
        self.ops+=1
        if self.crash_at is not None and self.ops>=self.crash_at:raise PowerCut(self.ops)

    def now(self):return NOW

    def read(self,path):return self.files.get(path)

    def write(self,path,text):
        self._op()
        self.files[path]=text
        self.writes.append((path,text))
        self._after()
        return True

    def masks(self):return {}

    pbr_info=None  # a12-70 item 10: what OpenWrt pbr has here (plain_lanes.pbr_conflict); None = no package

    def pbr(self):return self.pbr_info

    def lock(self):
        self.lock_log.append('lock')
        if self.locked:return False
        self.locked=True;return True

    def unlock(self):
        self.lock_log.append('unlock');self.locked=False

    def texts(self):return self.router_texts

    def exec(self,argv):
        self._op()
        self.log.append(list(argv))
        rc=self._exec(argv)
        self._after()
        return rc

    def _after(self):
        if self.watch is not None:self.watch(self)

    def _exec(self,a):
        if a[:3]==['nft','-c','-f']:
            try:
                nft_apply(self.nft,self.files.get(a[3],''))
                return 0
            except NftError:
                return 1
        if a[:2]==['nft','-f']:
            try:
                self.nft=nft_apply(self.nft,self.files.get(a[2],''));return 0
            except NftError:
                return 1
        if a[0]=='uci':return self._uci([x for x in a[1:] if x!='-q'])
        if a[0]=='ip':return 255 if '-q' in a else self._ip(a[1:])  # iproute2 has no -q (23.05 bench)
        if a[0]=='conntrack':
            if not self.conntrack:return 127
            if a[1]=='-F':self.offloaded=set()
            return 0
        if a==['ubus','call','network','reload']:self._netifd_reload();return 0
        if a==['/etc/init.d/dnsmasq','reload']:self.dnsmasq_reloads+=1;return 0
        if a==['/etc/init.d/firewall','reload']:return self._fw4()
        if a[:2]==['ubus','call'] and a[3]=='up':self.up.add(a[2].split('.')[-1]);return 0
        if a[:2]==['/etc/init.d/openvpn','start']:return 0
        return 127

    def _uci(self,a):
        """uci stages every change (RAM, /tmp/.uci) until `uci commit <config>` writes that config atomically."""
        if a[0]=='commit':
            if self.stage is not None:
                cfg=a[1]+'.';uci,order=self.stage
                committed={k:v for k,v in self.uci.items() if not k.startswith(cfg)}
                committed.update({k:copy.deepcopy(v) for k,v in uci.items() if k.startswith(cfg)})
                self.order=[k for k in order if k in committed]+[k for k in self.order if k in committed and k not in order]
                self.uci=committed  # the stage stays: other configs keep their uncommitted changes, as in uci
            return 0
        if self.stage is None:self.stage=(copy.deepcopy(self.uci),list(self.order))
        live,saved_order=self.uci,self.order
        self.uci,self.order=self.stage
        try:
            return self._uci_staged(a)
        finally:
            self.stage=(self.uci,self.order);self.uci,self.order=live,saved_order

    def _uci_staged(self,a):
        if a[0]=='set':
            key,val=a[1].split('=',1)
            parts=key.split('.')
            if len(parts)==2:
                self.uci[key]={'.type':val}
                if key not in self.order:self.order.append(key)
            else:
                sec='.'.join(parts[:2])
                if sec not in self.uci:return 1
                self.uci[sec][parts[2]]=val
            return 0
        if a[0]=='delete':
            if a[1] in self.uci:
                del self.uci[a[1]];self.order.remove(a[1]);return 0
            sec,_,opt=a[1].rpartition('.')
            if sec in self.uci and opt in self.uci[sec] and opt!='.type':
                del self.uci[sec][opt];return 0
            return 1
        if a[0] in ('add_list','del_list'):
            key,val=a[1].split('=',1);parts=key.split('.')
            sec='.'.join(parts[:2])
            if a[0]=='add_list':
                self.uci.setdefault(sec,{'.type':'dnsmasq'})
                if sec not in self.order:self.order.append(sec)
                self.uci[sec].setdefault(parts[2],[]).append(val);return 0
            lst=self.uci.get(sec,{}).get(parts[2],[])
            if val in lst:lst.remove(val);return 0
            return 1
        return 1

    def _ip(self,a):
        fam=6 if a[0]=='-6' else 4
        a=a[1:]
        if a[:2]==['rule','add']:
            kv=dict(zip(a[2::2],a[3::2]))
            self.rules.append(dict({'family':fam,'priority':int(kv['priority']),'table':kv['lookup']},**_mark(kv['fwmark'])));return 0
        if a[:2]==['rule','del']:
            kv=dict(zip(a[2::2],a[3::2]))
            for r in self.rules:
                if r['family']==fam and r['priority']==int(kv['priority']) and r['table']==kv['lookup']:self.rules.remove(r);return 0
            return 2
        if a[:3]==['route','replace','blackhole']:
            kv=dict(zip(a[4::2],a[5::2]))
            self._route({'family':fam,'dst':'default','type':'blackhole','table':kv['table'],'metric':int(kv['metric'])});return 0
        if a[:3]==['route','replace','default']:
            kv=dict(zip(a[3::2],a[4::2]))
            self._route({'family':fam,'dst':'default','dev':kv['dev'],'table':kv['table'],'metric':int(kv['metric'])});return 0
        if a[:3]==['route','flush','table']:
            self.routes=[r for r in self.routes if not (r['family']==fam and r.get('table')==a[3])];return 0
        if a[:3]==['route','del','default']:
            kv=dict(zip(a[3::2],a[4::2]))
            before=len(self.routes)
            self.routes=[r for r in self.routes if not (r['family']==fam and r.get('table')==kv['table'] and r.get('metric')==int(kv['metric']) and r.get('type')!='blackhole')]
            return 0 if len(self.routes)<before else 2
        return 1

    def _route(self,r):
        self.routes=[x for x in self.routes if not (x['family']==r['family'] and x.get('table')==r.get('table') and x.get('metric')==r['metric'])]
        self.routes.append(r)

    def snapshot(self):
        snap=copy.deepcopy(self.nft) if self.nft['table'] else {'table':False,'sets':{},'chains':{}}
        def strip(rows,fam):return [{k:v for k,v in r.items() if k!='family'} for r in rows if r['family']==fam]
        return snap,strip(self.rules,4),strip(self.rules,6),strip(self.routes,4),strip(self.routes,6)

    def _fw4(self):
        """fw4 (re)load: its own table is rebuilt (not modelled) and the ruleset-post includes are applied in uci order on
        top of the running ruleset (fw4 never flushes our table: docker OpenWrt 23.05 bench). A refused include fails."""
        rc=0
        for key in self.order:
            s=self.uci[key]
            if key.startswith('firewall.') and s.get('.type')=='include' and s.get('type')=='nftables' and s.get('position')=='ruleset-post':
                text=self.files.get(s.get('path'))
                try:
                    if text is None:raise NftError('include file missing')
                    self.nft=nft_apply(self.nft,text)
                except NftError:
                    self.fw4_failed=True;rc=1
        return rc

    # ---- netifd: its in-memory copy of uci network ----
    def _netifd_config(self):
        """(kind, entry, interface) of every rule/route section in the COMMITTED uci network; interface None = always up
        (a blackhole on loopback, a rule)."""
        out=[]
        for key in self.order:
            s=self.uci[key]
            if not key.startswith('network.'):continue
            fam=6 if s.get('.type') in ('rule6','route6') else 4
            if s.get('.type') in ('rule','rule6'):
                out.append(('rule',dict({'family':fam,'priority':int(s['priority']),'table':s['lookup']},**_mark(s['mark'])),None))
            elif s.get('.type') in ('route','route6') and s.get('type')=='blackhole':
                out.append(('route',{'family':fam,'dst':'default','type':'blackhole','table':s['table'],'metric':int(s['metric'])},None))
            elif s.get('.type') in ('route','route6'):
                out.append(('route',{'family':fam,'dst':'default','dev':s['interface'],'table':s['table'],'metric':int(s['metric'])},s['interface']))
        return out

    def _netifd_add(self,e):
        kind,x,iface=e
        if iface is not None and iface not in self.up:return
        if kind=='rule':self.rules.append(dict(x))  # netifd adds an identical rule twice (no EEXIST: docker OpenWrt 23.05/24.10 bench)
        else:self._route(dict(x))

    def _netifd_del(self,e):
        kind,x,_=e
        if kind=='rule':
            if x in self.rules:self.rules.remove(x)
        elif x in self.routes:self.routes.remove(x)  # netifd deletes exactly its route (with its device)

    def _netifd_reload(self):
        """`ubus call network reload`: netifd diffs the committed config against its copy; unchanged entries untouched."""
        new=self._netifd_config()
        for e in self.netifd:
            if e not in new:self._netifd_del(e)
        for e in new:
            if e not in self.netifd:self._netifd_add(e)
        self.netifd=new

    def flap(self,iface):
        """A tunnel goes down and up (LuCI save, watchdog, endpoint change): the kernel drops every route via its device,
        netifd re-adds only the routes of that interface it has in memory."""
        self.routes=[r for r in self.routes if r.get('dev')!=iface]
        for e in self.netifd:
            if e[2]==iface:self._netifd_add(e)

    # ---- power cut and boot ----
    def reboot(self):
        """Power cut done: runtime state is gone; fw4 loads its ruleset-post includes, netifd applies uci rules/routes."""
        self.crash_at=None;self.stage=None;self.nft=_empty();self.rules=[];self.routes=[{'family':4,'dst':'default','dev':'eth0','metric':10}]
        self.fw4_failed=False;self.offloaded=set();self.locked=False
        self._fw4()
        self.netifd=self._netifd_config()
        for e in self.netifd:self._netifd_add(e)

    # ---- what a client of lane n gets ----
    def egress(self,n):
        mark=PL.hex8(PL.lane_mark(n));table=str(PL.lane_table(n));prio=PL.lane_prio(n)
        pre=self.nft['chains'].get('pre',{}).get('rules',[]) if self.nft['table'] else []
        fwd=self.nft['chains'].get('ks_fwd',{}).get('rules',[]) if self.nft['table'] else []
        sel=any(r.endswith('| '+mark+' counter') for r in pre)
        rt=any(r['family']==4 and r['priority']==prio and r['table']==table for r in self.rules) and \
            any(r['family']==4 and r.get('table')==table and r.get('type')=='blackhole' for r in self.routes)
        ks=any(('@L%d_devs oifname != @lan_ifs counter drop'%n) in r and not r.startswith('meta mark') for r in fwd)
        tunnel=any(r['family']==4 and r.get('table')==table and r.get('dev') for r in self.routes)
        if n in self.offloaded:return 'direct'  # an offloaded WAN flow bypasses the selector and the kill switch
        return PL.egress(sel,rt,ks,tunnel)


class LuaTwin(object):
    """The Lua executor twin (lua/plain_lane_apply.lua) on THIS emulated router: tests/lua/plain_apply_driver.lua runs one
    call and sends every io call here as a JSON line; a PowerCut of the router aborts the Lua call at the same operation.
    Same call signatures as plain_lane_apply.py (io first)."""

    def __init__(self,lua,driver):
        self.lua=lua;self.driver=driver

    def _call(self,fn,r,args):
        import json,subprocess
        p=subprocess.Popen([self.lua,self.driver],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           universal_newlines=True,encoding='utf-8')
        def send(obj):
            p.stdin.write(json.dumps(obj)+'\n');p.stdin.flush()
        try:
            send({'fn':fn,'args':args})
            while True:
                line=p.stdout.readline()
                if not line:raise RuntimeError('lua driver died: '+p.stderr.read())
                msg=json.loads(line)
                if 'result' in msg:return msg['result']
                if msg.get('cut'):raise PowerCut('lua')
                if 'error' in msg:raise RuntimeError('lua: '+msg['error'])
                op=msg['op']
                try:
                    if op=='exec':send({'rc':r.exec(msg['argv'])})
                    elif op=='read':send({'text':r.read(msg['path'])})
                    elif op=='write':send({'ok':r.write(msg['path'],msg['text'])})
                    elif op=='snapshot':
                        s,r4,r6,o4,o6=r.snapshot();send({'snap':s,'r4':r4,'r6':r6,'o4':o4,'o6':o6})
                    elif op=='now':send({'now':r.now()})
                    elif op=='masks':send({'masks':r.masks()})
                    elif op=='pbr':send({'pbr':r.pbr()})
                    elif op=='texts':send({'texts':r.texts()})
                    elif op=='lock':send({'ok':r.lock()})
                    elif op=='unlock':
                        r.unlock();send({'ok':True})
                except PowerCut:
                    send({'cut':True})
                    raise
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass
            p.wait(timeout=10);p.stdout.close();p.stderr.close()

    def add(self,r,lane,servers,ctx):return self._call('add',r,[lane,servers,ctx])
    def remove(self,r,lane_id,servers,ctx,confirm):return self._call('remove',r,[lane_id,servers,ctx,confirm])
    def resume(self,r,servers,ctx):return self._call('resume',r,[servers,ctx])
    def boot(self,r,servers,ctx):return self._call('boot',r,[servers,ctx])
    def tick(self,r,health,servers,ctx,stopped):return self._call('tick',r,[health,servers,ctx,stopped])
    def monitor_pass(self,r,rows,marker):return self._call('monitor_pass',r,[rows,marker])
