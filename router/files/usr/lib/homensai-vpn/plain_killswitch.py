# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
'''Plain OpenWrt owned lanes (R31, part A): kill switch (KS file), selector (SEL file), two-phase verify, add/remove plans.

Lua twin: lua/plain_killswitch.lua (shared cases router/tests/plain_killswitch_cases.json). Pure: texts and verdicts only, the
executor (plain_lane_apply) does the I/O. render_ks / render_sel / verify are all built from ONE rule model (ks_rules /
sel_rules), so a render and its verify cannot drift apart. The forward chain is named ks_fwd: 'fwd' is an nft keyword (the docker OpenWrt 23.05 bench refused it with nft -c).
KS holds sets, selector-based drops, DNS enforcement and DoH/DoT
drops and NO mark-setting rule; SEL holds only pre + out_mark and NO add table (nft refuses it without the KS table).
m is the model of plain_lanes.build().

Plain Linux/OpenWrt mode only (owner 09.11.2026): off by default, never on GL.iNet firmware; developed and verified only in
emulation, not tested on a real router. Integration of 12.11.2026 (review parts D and E):
  * persistence: fw4 includes /etc/nftables.d/*.nft INSIDE its own table, where our top-level commands would break the
    whole firewall load. The KS file (and the domain-set restore) are uci firewall includes of type nftables at position
    ruleset-post instead (loaded with the firewall at boot, before the network); the SEL file is loaded only by the
    daemon after verify(mode='ks') passed (boot_next). Every file is checked with `nft -c -f` before it is persisted;
  * plans: the dhcp/dnsmasq lines are written and reloaded only after the full verify (persist_dns, apply_dns), and taken
    away right after the selector is off on removal (dns_off before the KS drop goes); conntrack is flushed after the
    selector is applied (flows opened before, also offloaded ones, are re-evaluated); a journal marker is mapped to its
    step and an unknown marker blocks (keep_ks, mark_blocked) instead of rolling a removal forward;
  * verify: interval sets compare merged ranges (nft prints adjacent prefixes as ranges); a main-table default route
    through a lan_ifs device is STALE part lan_ifs (every drop would exempt the WAN).
'''
import plain_lanes as PL

T='homensai'
DIR='/etc/homensai/plain'
KS_FILE=DIR+'/ks.nft'
SEL_FILE=DIR+'/sel.nft'
DOM_FILE=DIR+'/dom.nft'
DOM_MAX=4096  # addresses kept per domain set in the boot restore
Q=chr(34)
NL=chr(10)
MISSING='PLAIN-KS-MISSING'
STALE='PLAIN-KS-STALE'
ACT='re-apply KS then SEL from the persisted files'
ACT_NOKS='re-apply KS from file, do not unload SEL'
KS_CHAINS=('ks_fwd','in','out_drop','dns_nat')
SEL_CHAINS=('pre','out_mark')
CHAIN_SPEC={'ks_fwd':('filter','forward',-5,'accept','priority filter - 5'),
            'in':('filter','input',-5,'accept','priority filter - 5'),
            'out_drop':('filter','output',-5,'accept','priority filter - 5'),
            'dns_nat':('nat','prerouting',-105,'accept','priority dstnat - 5'),
            'pre':('filter','prerouting',-150,'accept','priority mangle'),
            'out_mark':('route','output',-150,'accept','priority mangle')}
PART={'ks_fwd':'fwd','in':'in','out_drop':'out_drop','dns_nat':'dns_nat','pre':'sel_chain','out_mark':'out_mark'}
DNS53='meta l4proto { tcp, udp } th dport 53'
MARKSET='meta mark set meta mark & '+PL.KEEP_HEX+' | '


def markset(p):
    '''The mark statement of lane p in the form nft prints it back: nft folds (mark & KEEP) | M into (mark & (KEEP|M)) | M
    (docker OpenWrt 23.05 bench), so the render writes the folded mask and the verify compares equal texts.'''
    return 'meta mark set meta mark & %s | %s'%(PL.hex8(2147549183+p['mark']),p['mark_hex'])


# ---- the rule model: (text, lane number or 0, part) ----
def _r_fwd(m):
    out=[]
    if m['strict']:
        out.append(('iifname @lan_ifs meta l4proto { tcp, udp } th dport 853 counter drop',0,'dot'))
        out.append(('iifname @lan_ifs ip daddr @doh4 meta l4proto { tcp, udp } th dport 443 counter drop',0,'doh4'))
        out.append(('iifname @lan_ifs ip6 daddr @doh6 meta l4proto { tcp, udp } th dport 443 counter drop',0,'doh6'))
    for p in m['lanes']:
        for e in PL.sel_exprs(p):
            out.append(('%s oifname != @L%d_devs oifname != @lan_ifs counter drop'%(e,p['n']),p['n'],'drop'))
            out.append(('%s counter return'%e,p['n'],'return'))
    for p in m['lanes']:
        out.append(('meta mark & %s == %s oifname != @L%d_devs oifname != @lan_ifs counter drop'%(PL.LANE_MASK_HEX,p['mark_hex'],p['n']),p['n'],'backstop'))
    return out


def _r_in(m):
    out=[]
    for p in m['lanes']:
        if p['kind'] in PL.CLIENT_KINDS:
            for e in PL.sel_exprs(p):out.append(('%s %s counter drop'%(e,DNS53),p['n'],'in'))
    return out


def _r_out_drop(m):
    out=[]
    for p in m['lanes']:
        n=p['n']
        if p['dns4']:out.append(('ip daddr @L%d_dns4 %s oifname != @L%d_devs counter drop'%(n,DNS53,n),n,'out_drop'))
        if p['dns6']:out.append(('ip6 daddr @L%d_dns6 %s oifname != @L%d_devs counter drop'%(n,DNS53,n),n,'out_drop'))
    return out


def _r_dns_nat(m):
    out=[]
    for p in m['lanes']:
        if p['kind'] in PL.CLIENT_KINDS:
            for e in PL.sel_exprs(p):out.append(('%s %s redirect to :%d'%(e,DNS53,p['port']),p['n'],'dns_nat'))
    if m['domain']:out.append(('iifname @lan_ifs %s redirect to :53'%DNS53,0,'dns_main'))
    return out


def _r_pre(m):
    out=[('iifname @lan_ifs meta mark set meta mark & '+PL.KEEP_HEX,0,'sel_clear')]
    for p in m['lanes']:
        for e in PL.sel_exprs(p):
            out.append(('meta mark & %s == 0x00000000 %s %s%s counter'%(PL.LANE_MASK_HEX,e,markset(p),''),p['n'],'sel_rule'))
    return out


def _r_out_mark(m):
    out=[]
    for p in m['lanes']:
        n=p['n']
        if p['dns4']:out.append(('ip daddr @L%d_dns4 %s %s%s counter'%(n,DNS53,markset(p),''),n,'out_mark'))
        if p['dns6']:out.append(('ip6 daddr @L%d_dns6 %s %s%s counter'%(n,DNS53,markset(p),''),n,'out_mark'))
    return out


RULES={'ks_fwd':_r_fwd,'in':_r_in,'out_drop':_r_out_drop,'dns_nat':_r_dns_nat,'pre':_r_pre,'out_mark':_r_out_mark}


def ks_rules(m):
    out=[]
    for name in KS_CHAINS:out.append((name,RULES[name](m)))
    return out


def sel_rules(m):
    out=[]
    for name in SEL_CHAINS:out.append((name,RULES[name](m)))
    return out


def ks_sets(m):
    out=[{'name':'lan_ifs','type':'ifname','flags':'','elems':m['lan_ifs'],'dyn':False}]
    if m['strict']:
        out.append({'name':'doh4','type':'ipv4_addr','flags':'interval','elems':m['doh4'],'dyn':False})
        out.append({'name':'doh6','type':'ipv6_addr','flags':'interval','elems':m['doh6'],'dyn':False})
    for p in m['lanes']:
        for s in PL.lane_sets(p):out.append(s)
    return out


# ---- text ----
def _set_add(s):
    f=' flags %s;'%s['flags'] if s['flags']!='' else ''
    return 'add set inet %s %s { type %s;%s }'%(T,s['name'],s['type'],f)


def _set_fill(s):
    out=['flush set inet %s %s'%(T,s['name'])]
    if s['elems']:
        q=Q if s['type']=='ifname' else ''
        out.append('add element inet %s %s { %s }'%(T,s['name'],', '.join([q+e+q for e in s['elems']])))
    return out


def _chain_lines(name,rules):
    sp=CHAIN_SPEC[name]
    out=['add chain inet %s %s { type %s hook %s %s; policy %s; }'%(T,name,sp[0],sp[1],sp[4],sp[3]),'flush chain inet %s %s'%(T,name)]
    for r in rules:out.append('add rule inet %s %s %s'%(T,name,r[0]))
    return out


def render_ks(m):
    '''KS text for /etc/nftables.d/40-homensai-ks.nft: idempotent, no mark-setting rule. Dynamic domain sets are only added,
    never flushed.'''
    out=['# HomenS.AI plain lanes: kill switch (generated, do not edit)','add table inet '+T]
    sets=ks_sets(m)
    for s in sets:out.append(_set_add(s))
    for s in sets:
        if not s['dyn']:out+=_set_fill(s)
    for name,rules in ks_rules(m):out+=_chain_lines(name,rules)
    return NL.join(out)+NL


def render_sel(m):
    '''SEL text for /etc/nftables.d/50-homensai-sel.nft: pre + out_mark only, NO add table.'''
    out=['# HomenS.AI plain lanes: selector (generated, do not edit); needs the kill-switch table']
    for name,rules in sel_rules(m):out+=_chain_lines(name,rules)
    return NL.join(out)+NL


def render_cleanup(removed):
    '''Runtime-only text appended to the KS apply when lanes were removed: add (so it exists) then delete each possible set.
    Never persisted.'''
    out=[]
    for n in sorted(removed):
        for suf in PL.SET_ORDER:
            nm='L%d_%s'%(n,suf);sp=PL.SET_SPECS[suf]
            f=' flags %s;'%sp[1] if sp[1]!='' else ''
            out.append('add set inet %s %s { type %s;%s }'%(T,nm,sp[0],f))
            out.append('delete set inet %s %s'%(T,nm))
    return NL.join(out)+NL if out else ''


def render_dom(m,snap):
    '''The boot restore of the domain sets (DOM_FILE, a ruleset-post include after KS): the addresses dnsmasq put into
    the dynamic sets of the current lanes, so a client with a cached DNS answer stays in its lane after a power cut. Self-
    contained (adds the table and sets itself), never flushes; only valid addresses of the set family, sorted, DOM_MAX each.'''
    sets=snap.get('sets') if type(snap) is dict and type(snap.get('sets')) is dict else {}
    out=['# HomenS.AI plain lanes: domain set restore (generated, do not edit)','add table inet '+T]
    for s in ks_sets(m):
        if not s['dyn']:continue
        out.append(_set_add(s))
        a=sets.get(s['name'])
        el=a.get('elems') if type(a) is dict and type(a.get('elems')) is list else []
        fam=4 if s['type']=='ipv4_addr' else 6
        keep={}
        for e in el:
            if type(e) is str and PL.ip_family(e)==fam:keep[PL.lower(e)]=True
        vals=sorted(keep)[:DOM_MAX]
        if vals:out.append('add element inet %s %s { %s }'%(T,s['name'],', '.join(vals)))
    return NL.join(out)+NL


def include_steps():
    '''uci firewall includes: the KS file and the domain restore at ruleset-post (fw4 loads them at boot before the network).'''
    out=[]
    for sec,path in (('hs_ks',KS_FILE),('hs_dom',DOM_FILE)):
        name='firewall.'+sec
        out+=[['uci','-q','delete',name],['uci','set',name+'=include'],['uci','set',name+'.type=nftables'],
              ['uci','set',name+'.path='+path],['uci','set',name+'.position=ruleset-post']]
    out.append(['uci','commit','firewall'])
    return out


def include_remove_steps():
    return [['uci','-q','delete','firewall.hs_ks'],['uci','-q','delete','firewall.hs_dom'],['uci','commit','firewall']]


def check_argv(path):
    '''`nft -c -f <file>`: the file is checked (nothing loaded) before it is persisted or included.'''
    return ['nft','-c','-f',path]


def flush_steps():
    '''Conntrack flush of both families after the selector is applied: flows opened before (also offloaded ones) are
    re-evaluated through the drops and the mark. The executor tolerates a non-zero exit (an empty table).'''
    return [['conntrack','-F'],['conntrack','-F','-f','ipv6']]


# ---- snapshot of the running table (adapter from nft -j list table inet homensai) ----
def _hexn(v):return PL.hex8(v) if type(v) is int else _val(v)


def _val(v):
    t=type(v)
    if t is str:return v
    if t is int:return str(v)
    if t is not dict:return '?'
    if 'set' in v and type(v['set']) is list:return '{ '+', '.join([_val(x) for x in v['set']])+' }'
    if 'meta' in v:
        k=v['meta'].get('key')
        return k if k=='iifname' or k=='oifname' else 'meta '+str(k)
    if 'payload' in v:return str(v['payload'].get('protocol'))+' '+str(v['payload'].get('field'))
    for op in ('&','|'):
        if op in v and type(v[op]) is list and len(v[op])==2:return _val(v[op][0])+' '+op+' '+_hexn(v[op][1])
    return '?'


def _stmt(e):
    if type(e) is not dict:return '?'
    if 'match' in e:
        mt=e['match'];left=_val(mt.get('left'));r=mt.get('right');op=str(mt.get('op'))
        if left[:9]=='meta mark':return left+' '+op+' '+(PL.hex8(r) if type(r) is int else _val(r))
        return left+(' !=' if op=='!=' else '')+' '+_val(r)
    if 'counter' in e:return 'counter'
    if 'drop' in e:return 'drop'
    if 'return' in e:return 'return'
    if 'redirect' in e:
        pt=e['redirect'].get('port') if type(e['redirect']) is dict else None
        return 'redirect to :%d'%pt if type(pt) is int else 'redirect'
    if 'mangle' in e:return _val(e['mangle'].get('key'))+' set '+_val(e['mangle'].get('value'))
    return '?'


def rule_text(exprs):
    out=[]
    for e in (exprs if type(exprs) is list else []):out.append(_stmt(e))
    return ' '.join(out)


def _elem(e):
    if type(e) is str:
        i=e.find('/')
        if i>=0 and ((e[i+1:]=='32' and PL.is_ipv4(e[:i])) or (e[i+1:]=='128' and PL.is_ipv6(e[:i]))):return e[:i]
        return e
    if type(e) is dict:
        if 'prefix' in e and type(e['prefix']) is dict:return _elem('%s/%s'%(e['prefix'].get('addr'),e['prefix'].get('len')))
        if 'elem' in e and type(e['elem']) is dict:return _elem(e['elem'].get('val'))
        if 'range' in e and type(e['range']) is list and len(e['range'])==2:return _elem(e['range'][0])+'-'+_elem(e['range'][1])
    return str(e)


def snap_from_json(j):
    '''{table, sets: {name: {type, flags, elems}}, chains: {name: {type, hook, prio, policy, rules: [text]}}}'''
    out={'table':False,'sets':{},'chains':{}}
    items=j.get('nftables') if type(j) is dict else None
    if type(items) is not list:return out
    for it in items:
        if type(it) is not dict:continue
        if 'table' in it:
            t=it['table']
            if type(t) is dict and t.get('name')==T and t.get('family')=='inet':out['table']=True
        elif 'set' in it:
            s=it['set']
            if type(s) is dict and s.get('table')==T and s.get('family')=='inet' and type(s.get('name')) is str:
                fl=s.get('flags');fl=fl if type(fl) is list else []
                out['sets'][s['name']]={'type':s.get('type'),'flags':sorted(fl),'elems':[_elem(e) for e in (s.get('elem') or [])]}
        elif 'chain' in it:
            c=it['chain']
            if type(c) is dict and c.get('table')==T and type(c.get('name')) is str:
                out['chains'][c['name']]={'type':c.get('type'),'hook':c.get('hook'),'prio':c.get('prio'),'policy':c.get('policy'),'rules':[]}
        elif 'rule' in it:
            r=it['rule']
            if type(r) is dict and r.get('table')==T:
                ch=out['chains'].get(r.get('chain'))
                if ch is not None:ch['rules'].append(rule_text(r.get('expr')))
    return out


# ---- verify: mode 'ks' (selector not part of it) or 'full' ----
def _fail(code,part,n,action):
    return {'ok':False,'code':code,'part':part,'lane':('L%d'%n) if n>0 else None,'action':action}


def _pass():
    return {'ok':True,'code':None,'part':None,'lane':None,'action':None}


def _lane_of(name):
    if name[:1]!='L':return 0
    i=name.find('_')
    v=PL.uint(name[1:i],3) if i>1 else None
    return v if v is not None else 0


def _addr_groups(a,fam):
    if (fam==4 and PL.is_ipv4(a)) or (fam==6 and PL.is_ipv6(a)):return PL._groups(PL.lower(a),fam)
    return None


def _cmp(a,b):
    for x in range(len(a)):
        if a[x]!=b[x]:return -1 if a[x]<b[x] else 1
    return 0


def _succ(a):
    out=list(a);x=len(out)-1
    while x>=0:
        if out[x]<65535:
            out[x]+=1
            return out
        out[x]=0;x-=1
    return None


def _elem_range(e,fam):
    '''(first, last) 16-bit group lists of one set element text (address, prefix or a-b range), or None.'''
    if type(e) is not str:return None
    bits=32 if fam==4 else 128
    i=e.find('-')
    if i>=0:
        a=_addr_groups(e[:i],fam);b=_addr_groups(e[i+1:],fam)
        if a is None or b is None or _cmp(a,b)>0:return None
        return (a,b)
    j=e.find('/')
    addr=e if j<0 else e[:j]
    n=bits if j<0 else PL.uint(e[j+1:],3)
    a=_addr_groups(addr,fam)
    if a is None or n is None or n<0 or n>bits:return None
    lo=[];hi=[]
    for x in range(len(a)):
        kept=min(max(n-16*x,0),16)
        d=2**(16-kept)
        base=a[x]//d*d
        lo.append(base);hi.append(base+d-1)
    return (lo,hi)


def _merged(elems,fam):
    '''Sorted, overlap- and adjacency-merged [first,last] ranges of the elements, or None when one is malformed.'''
    rs=[]
    for e in elems:
        r=_elem_range(e,fam)
        if r is None:return None
        rs.append(r)
    rs.sort(key=lambda r:r[0])
    out=[]
    for r in rs:
        if out:
            last=out[-1]
            nx=_succ(last[1])
            if _cmp(r[0],last[1])<=0 or (nx is not None and _cmp(r[0],nx)==0):
                if _cmp(r[1],last[1])>0:last[1]=r[1]
                continue
        out.append([r[0],r[1]])
    return out


def _rtexts(rs):
    out=[]
    for r in rs:out.append(','.join([str(g) for g in r[0]])+'-'+','.join([str(g) for g in r[1]]))
    return out


def _check_sets(m,sets):
    for s in ks_sets(m):
        a=sets.get(s['name']);n=_lane_of(s['name'])
        if type(a) is not dict:return _fail(MISSING,'set:'+s['name'],n,ACT)
        fl=[] if s['flags']=='' else [s['flags']]
        af=a.get('flags') if type(a.get('flags')) is list else []
        if a.get('type')!=s['type'] or sorted(af)!=fl:return _fail(STALE,'set:'+s['name'],n,ACT)
        if not s['dyn']:
            el=a.get('elems') if type(a.get('elems')) is list else []
            if s['flags']=='interval':
                fam=4 if s['type']=='ipv4_addr' else 6
                have=_merged(el,fam);want=_merged(s['elems'],fam)
                ok=have is not None and want is not None and _rtexts(have)==_rtexts(want)
            elif s['type']=='ifname':
                ok=sorted([e for e in el if type(e) is str])==sorted(list(s['elems']))
            else:
                ok=sorted([PL.elem_key(e) for e in el])==sorted([PL.elem_key(e) for e in s['elems']])
            if not ok:return _fail(STALE,'set:'+s['name'],n,ACT)
    return None


def _check_chain(name,exp,chains):
    c=chains.get(name)
    if type(c) is not dict:return _fail(MISSING,PART[name],0,ACT)
    sp=CHAIN_SPEC[name]
    if c.get('type')!=sp[0] or c.get('hook')!=sp[1] or c.get('prio')!=sp[2] or c.get('policy')!=sp[3]:return _fail(STALE,PART[name],0,ACT)
    act=c.get('rules');act=act if type(act) is list else []
    want={};have={}
    for r in exp:want[r[0]]=True
    for t in act:have[t]=True
    miss=None
    for r in exp:
        if r[0] not in have:
            miss=r;break
    extra=False
    for t in act:
        if t not in want:
            extra=True;break
    if miss is not None:return _fail(STALE if extra else MISSING,miss[2],miss[1],ACT)
    texts=[r[0] for r in exp]
    if act!=texts:return _fail(STALE,'order' if (not extra and sorted(act)==sorted(texts)) else 'extra',0,ACT)
    return None


def _has_rule(rules,p):
    for r in (rules if type(rules) is list else []):
        if type(r) is not dict:continue
        mk=PL.rule_fwmark(r)
        if mk is not None and PL.num(r.get('priority'))==p['prio'] and PL.num(r.get('table'))==p['table'] and mk[0]==p['mark'] and mk[1]==PL.LANE_MASK:
            return True
    return False


def _has_bh(routes,p):
    for r in (routes if type(routes) is list else []):
        if type(r) is dict and r.get('type')=='blackhole' and PL.num(r.get('table'))==p['table'] and PL.num(r.get('metric'))==PL.BH_METRIC \
           and r.get('dst') in ('default','0.0.0.0/0','::/0'):return True
    return False


def _cat(a,b):
    return (a if type(a) is list else [])+(b if type(b) is list else [])


def _check_routes(m,rules4,rules6,routes4,routes6):
    for p in m['lanes']:
        n=p['n']
        if not _has_rule(rules4,p):return _fail(MISSING,'rule4',n,ACT)
        if not _has_rule(rules6,p):return _fail(MISSING,'rule6',n,ACT)
        if not _has_bh(routes4,p):return _fail(MISSING,'bh4',n,ACT)
        if not _has_bh(routes6,p):return _fail(MISSING,'bh6',n,ACT)
    if PL.check_conflicts(m['lanes'],m['chans'],_cat(rules4,rules6),_cat(routes4,routes6),{}) is not None:return _fail(STALE,'foreign',0,ACT)
    for r in _cat(routes4,routes6):
        if type(r) is dict and r.get('dst')=='default' and r.get('table') in (None,'main','254',254) and r.get('dev') in m['lan_ifs']:
            return _fail(STALE,'lan_ifs',0,ACT)
    return None


def verify(snap,rules4,rules6,routes4,routes6,m,mode):
    '''-> {ok, code, part, lane, action}. snap: snap_from_json(); rules/routes: ip -j rule / ip -j route show table all, per family.
    mode 'ks': table, sets and elements, KS chains (every drop+return per expression and family, backstop, in, out_drop, dns_nat,
    DoH/DoT), v4+v6 rules and blackholes, no foreign rule. Any other mode ('full') adds the selector: pre (hook, priority, rule 0,
    one mark rule per lane/expression in order) and out_mark. MISSING: an expected object is absent; STALE: present but different.'''
    snap=snap if type(snap) is dict else {}
    chains=snap.get('chains') if type(snap.get('chains')) is dict else {}
    sets=snap.get('sets') if type(snap.get('sets')) is dict else {}
    if snap.get('table') is not True:return _fail(MISSING,'table',0,ACT)
    if 'ks_fwd' not in chains and 'pre' in chains:return _fail(MISSING,'selector-without-ks',0,ACT_NOKS)
    bad=_check_sets(m,sets)
    if bad is not None:return bad
    for name,rules in ks_rules(m):
        bad=_check_chain(name,rules,chains)
        if bad is not None:return bad
    bad=_check_routes(m,rules4,rules6,routes4,routes6)
    if bad is not None:return bad
    if mode!='ks':
        for name,rules in sel_rules(m):
            bad=_check_chain(name,rules,chains)
            if bad is not None:return bad
    return _pass()


# ---- plans: the order is the safety property ----
ADD_PLAN=({'step':'persist','journal':'persisted'},{'step':'apply_ks','journal':'ks-applied'},
          {'step':'verify_ks','journal':'ks-verified'},{'step':'persist_sel','journal':'sel-file'},
          {'step':'apply_sel','journal':'sel-applied'},{'step':'verify_full','journal':'full'},
          {'step':'flush_ct','journal':'ct-flushed'},{'step':'persist_dns','journal':'dns-file'},
          {'step':'apply_dns','journal':'dns-applied'},{'step':'done','journal':'done'})
REMOVE_PLAN=({'step':'remove_intent','journal':'remove-intent'},{'step':'persist_sel','journal':'sel-file'},
             {'step':'apply_sel','journal':'sel-off'},{'step':'verify_sel_off','journal':'sel-verified'},
             {'step':'dns_off','journal':'dns-off'},{'step':'rt_off','journal':'rt-off'},{'step':'removed','journal':'removed'},
             {'step':'persist_ks','journal':'ks-file'},{'step':'apply_ks','journal':'ks-off'},{'step':'cleaned','journal':'cleaned'})
NEEDS={'apply_ks':'persist','verify_ks':'apply_ks','persist_sel':'verify_ks','apply_sel':'persist_sel','verify_full':'apply_sel',
       'flush_ct':'verify_full','persist_dns':'verify_full','apply_dns':'persist_dns','done':'apply_dns'}
# (step, selector marks, lane rule+blackhole, KS drop, exempt): the egress of a selected source after each step
ADD_STATES=(('apply_ks',0,1,1,False),('verify_ks',0,1,1,False),('persist_sel',0,1,1,False),('apply_sel',1,1,1,False),
            ('verify_full',1,1,1,False),('flush_ct',1,1,1,False),('persist_dns',1,1,1,False),('apply_dns',1,1,1,False))
REMOVE_STATES=(('remove_intent',1,1,1,False),('persist_sel',1,1,1,False),('apply_sel',0,1,1,False),('verify_sel_off',0,1,1,False),
               ('dns_off',0,1,1,False),('rt_off',0,0,1,False),('removed',0,0,1,False),('persist_ks',0,0,1,False),
               ('apply_ks',0,0,0,True),('cleaned',0,0,0,True))
BLOCKED=('keep_ks','mark_blocked')


def lane_add_plan():return [dict(s) for s in ADD_PLAN]


def lane_remove_plan():return [dict(s) for s in REMOVE_PLAN]


def _step_of(last,plan):
    '''The step name of a plan for a step name OR a journal marker of that plan, else None (part D fix 1).'''
    if type(last) is not str:return None
    for s in plan:
        if s['step']==last or s['journal']==last:return s['step']
    return None


def order_ok(done):
    '''True when no step ran before its prerequisite; entries may be step names or ADD_PLAN journal markers. apply_sel
    needs a PASSED verify_ks (verify_ks is listed only when it passed).'''
    seen={}
    for s in done:
        st=_step_of(s,ADD_PLAN)
        if st is None:st=s
        need=NEEDS.get(st) if type(st) is str else None
        if need is not None and need not in seen:return False
        if type(st) is str:seen[st]=True
    return True


def leak_free(states,tunnel_up):
    '''The first step whose egress is direct outside the exempt window (after the journal removed), or None.'''
    for s in states:
        if PL.egress(s[1]==1,s[2]==1,s[3]==1,tunnel_up)=='direct' and not s[4]:return s[0]
    return None


def remove_resume(last):
    '''Steps still to run after a crash in removal (last = step name or journal marker): rolled forward, never back (the
    journal holds the owner's confirmation). No journal -> []. An unknown marker (torn write, another plan's marker) is NOT
    an owner confirmation: the KS stays and the lane is blocked until the owner confirms again (part E, fail-closed).'''
    names=[s['step'] for s in REMOVE_PLAN]
    if last is None or last=='':return []
    st=_step_of(last,REMOVE_PLAN)
    if st is None:return list(BLOCKED)
    return names[names.index(st)+1:]


def add_resume(last):
    '''A half-done create is never completed silently: KS stays, the lane's dhcp/dnsmasq lines are taken back (they are
    written only after the full verify, part E) and the lane is blocked; Auto is not started. No journal or done -> [].'''
    if last is None or last=='':return []
    if _step_of(last,ADD_PLAN)=='done':return []
    return ['keep_ks','revert_dns','mark_blocked']


def boot_next(ks_result):
    '''After the boot load of the KS file (fw4 include): the selector is loaded only when verify(mode=ks) passed, then the
    full verify and a conntrack flush (flows opened before the selector are re-evaluated).'''
    if type(ks_result) is dict and ks_result.get('ok') is True:return ['load_sel','verify_full','flush_ct']
    return ['keep_blocked','alarm','auto_paused']
