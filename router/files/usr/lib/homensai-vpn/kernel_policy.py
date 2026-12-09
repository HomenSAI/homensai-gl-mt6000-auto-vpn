"""Read-only attestation of the pinned MT3000 FW3 catch-all packet-mark path.

The proof is for new IPv4 LAN flows with no saved VPN connmark. It is neither
an external-client probe nor proof that an existing connection changed exit.
Unknown chains/options fail closed; bound tunnel health is separate.
"""
import re
import shlex
import copy

MASK=0xf000


class Unverified(ValueError):
    """KERNEL-POLICY-UNVERIFIED that names its failing check (site). str() and args stay the bare code, so every caller and
    every catalogue text is unchanged; attest_policy() carries the site into its failure (a12-6, MT3000 plug P3: the boot
    handover was refused 'KERNEL KERNEL-POLICY-UNVERIFIED' for 10 min and no log could say which check). Lua: attest.lua bad(site)."""
    def __init__(self,site=None):
        super().__init__('KERNEL-POLICY-UNVERIFIED');self.site=site


def static_bindings(selection,network):
    """Pinned setup_instance/RTP slot contract, including a client that has never been UP."""
    if not isinstance(network,list):raise Unverified('static-network')
    rows={row.get('.name'):row for row in network if isinstance(row,dict)}
    if len(rows)!=len(network):raise Unverified('static-network')
    result=copy.deepcopy(selection)
    for role in ('source','target'):
        profile=result[role];interface=profile.get('interface')
        match=re.fullmatch(r'(wgclient|ovpnclient)([1-5])',interface or '')
        if not match:raise Unverified('static-%s-interface'%role)
        proto,index=match.group(1),int(match.group(2));protocol='wireguard' if proto=='wgclient' else 'openvpn'
        identifier=profile.get('id','');prefix=protocol+':'
        config=identifier[len(prefix):] if identifier.startswith(prefix) else ''
        if (not re.fullmatch(r'peer_[0-9]+' if protocol=='wireguard' else r'[0-9]+_[0-9]+',config)
                or profile.get('protocol')!=protocol or profile.get('vendor_tunnel_id')!=protocol+':'+interface):
            raise Unverified('static-%s-identity'%role)
        expected_mark=((1 if proto=='wgclient' else 10)+index-1)<<12
        table=str((1000 if proto=='wgclient' else 1010)+index)
        row=rows.get(interface,{});rule=rows.get('rt_'+interface,{})
        if (row.get('.type')!='interface' or row.get('proto')!=proto or row.get('config')!=config or row.get('ip4table')!=table
                or rule.get('.type')!='rule' or numeric(str(rule.get('mark',''))) != str(expected_mark)+'/'+str(MASK)
                or str(rule.get('lookup'))!=table or str(rule.get('priority'))!='6000'):
            raise Unverified('static-%s-uci'%role)
        binding=profile.get('kernel_binding',{})
        if binding.get('code')=='VPN-001':
            # The persistent declaration and live iprules/mark graph still have to agree below.
            profile['kernel_binding']={'code':None,'mark':expected_mark,'table':table,'declared_down':True}
        elif binding.get('code') is not None or binding.get('mark')!=expected_mark or binding.get('table')!=table:
            raise Unverified('static-%s-binding:%s'%(role,binding.get('code')))
    return result


def number(value):
    if isinstance(value,int) and not isinstance(value,bool):return value
    if not isinstance(value,str) or not re.fullmatch(r'(?:0x[0-9a-fA-F]+|[0-9]+)',value):raise ValueError('KERNEL-POLICY-UNVERIFIED')
    return int(value,16 if value.startswith('0x') else 10)


def numeric(value):
    if '/' in value:
        a,b=value.split('/',1);return str(number(a))+'/'+str(number(b))
    return str(number(value))


def fields(tokens):
    result={};modules=[];index=0;negated=False
    unary={'--restore-mark','--save-mark','--clamp-mss-to-pmtu'}
    binary={'-i','-o','-p','-j','--dst-type','--dport','--mark','--set-xmark','--nfmask','--ctmask','--ctstate','--ttl-set','--ttl-inc','--ttl-dec','--tcp-flags','--set-mss','--match-set'}
    while index<len(tokens):
        token=tokens[index];index+=1
        if token=='!':
            if negated:raise ValueError('KERNEL-POLICY-UNVERIFIED')
            negated=True;continue
        if token=='-m':
            if negated or index>=len(tokens):raise ValueError('KERNEL-POLICY-UNVERIFIED')
            module=tokens[index];index+=1
            if module=='comment':
                if tokens[index:index+1]!=['--comment'] or index+1>=len(tokens):raise ValueError('KERNEL-POLICY-UNVERIFIED')
                index+=2;continue
            modules.append(module);continue
        key=('! ' if negated else '')+token;negated=False
        if key in result:raise ValueError('KERNEL-POLICY-UNVERIFIED')
        if token in unary:result[key]=True
        elif token in binary:
            count=2 if token in ('--tcp-flags','--match-set') else 1
            if index+count>len(tokens):raise ValueError('KERNEL-POLICY-UNVERIFIED')
            value=' '.join(tokens[index:index+count]);index+=count
            if token in ('--mark','--set-xmark','--nfmask','--ctmask'):value=numeric(value)
            result[key]=value
        else:raise ValueError('KERNEL-POLICY-UNVERIFIED')
    if negated or len(modules)!=len(set(modules)):raise ValueError('KERNEL-POLICY-UNVERIFIED')
    if modules:result['-m']=tuple(sorted(modules))
    return result


_TOKENS={}  # shlex.split per rule line: the same ~200 lines are parsed 4x per attestation (0.55 s on the MT3000)


def _tokens(line):
    tokens=_TOKENS.get(line)
    if tokens is None:
        tokens=tuple(shlex.split(line))
        if len(_TOKENS)>=4096:_TOKENS.clear()
        _TOKENS[line]=tokens
    return tokens


def parse_mangle(text):
    if not isinstance(text,str) or len(text)>2*1024*1024:raise ValueError('KERNEL-POLICY-UNVERIFIED')
    chains={};opened=False;committed=False
    for line in text.splitlines():
        if not line or line.startswith('#'):continue
        if line=='*mangle':
            if opened:raise ValueError('KERNEL-POLICY-UNVERIFIED')
            opened=True;continue
        if line=='COMMIT':committed=True;continue
        if not opened or committed:raise ValueError('KERNEL-POLICY-UNVERIFIED')
        if line.startswith(':'):
            match=re.fullmatch(r':([A-Za-z0-9_-]{1,64}) (?:ACCEPT|DROP|-) \[[0-9]+:[0-9]+\]',line)
            if not match or match.group(1) in chains:raise ValueError('KERNEL-POLICY-UNVERIFIED')
            if match.group(1)=='PREROUTING' and line.split()[1]!='ACCEPT':raise ValueError('KERNEL-POLICY-UNVERIFIED')
            chains[match.group(1)]=[];continue
        tokens=_tokens(line)
        if len(tokens)<4 or tokens[0]!='-A' or tokens[1] not in chains:raise ValueError('KERNEL-POLICY-UNVERIFIED')
        chains[tokens[1]].append(list(tokens[2:]))
    if not opened or not committed:raise ValueError('KERNEL-POLICY-UNVERIFIED')
    return chains


def unrouted(text):
    """True when no LAN packet can get a route mark: what rtp2.sh leaves after its
    flush but before it recreated any TUNNEL route chain. Nothing to preserve."""
    return _unrouted(parse_mangle(text))


def _unrouted(chains):
    """unrouted() on parsed chains (a12-49: also the gate of gl_skeleton)."""
    if any(name.startswith('TUNNEL') for name in chains):return False
    pending=['PREROUTING'];seen=set()
    while pending:
        chain=pending.pop()
        if chain in seen:continue
        seen.add(chain)
        for tokens in chains.get(chain,[]):
            for flag in ('-j','-g'):
                if flag in tokens:
                    index=tokens.index(flag)
                    if index+1>=len(tokens):return False
                    target=tokens[index+1]
                    if target=='MARK' or target.startswith('TUNNEL'):return False
                    if target in chains:pending.append(target)
    return True


def rule_bindings(selection,marks,ip_rules,carry=None):
    """carry (boot-B/P2): the table of the own carry of this boot's rollback (pair_own.rollback_carry_table): exactly the row
    'prio 5000 iif br-lan lookup <carry>' (own_carry.py) is skipped before the mark rules; every other prior rule as before."""
    ours={'priority':5000,'src':'all','iif':'br-lan','table':carry} if isinstance(carry,str) and carry else None
    if not isinstance(ip_rules,list) or len(ip_rules)>400:raise Unverified('rules-shape')
    if any(not isinstance(row,dict) or type(row.get('priority')) is not int for row in ip_rules):raise Unverified('rules-shape')
    if [row['priority'] for row in ip_rules]!=sorted(row['priority'] for row in ip_rules):raise Unverified('rules-shape')
    for key in ('source','target'):
        profile=selection[key];binding=profile.get('kernel_binding',{})
        value=marks[selection[key+'_rule']]
        if binding.get('code') is not None or binding.get('mark')!=value or not isinstance(binding.get('table'),str):raise Unverified('rules-%s-binding'%key)
        matching=[]
        for index,row in enumerate(ip_rules):
            if row.get('fwmark') is None:continue
            raw=str(row['fwmark']);raw_mark,separator,raw_mask=raw.partition('/')
            if number(raw_mark)!=value:continue
            mask=number(raw_mask if separator else row.get('fwmask',0xffffffff))
            if (mask!=MASK or str(row.get('table'))!=binding['table'] or set(row)-{'priority','src','dst','fwmark','fwmask','table','protocol'}
                    or row['priority']>=9910
                    or row.get('src','all') not in ('all','0.0.0.0/0') or row.get('dst','all') not in ('all','0.0.0.0/0')):
                raise Unverified('rules-%s-row:%d'%(key,row['priority']))
            matching.append(index)
        if len(matching)!=1:raise Unverified('rules-%s-count:%d'%(key,len(matching)))
        for prior in ip_rules[:matching[0]]:
            if prior.get('fwmark') is not None:
                raw=str(prior['fwmark']);raw_mark,separator,raw_mask=raw.partition('/')
                mask=number(raw_mask if separator else prior.get('fwmask',0xffffffff))
                applies=value&mask==number(raw_mark)&mask
                if 'not' in prior:applies=not applies
                if not applies:continue
            if 'not' not in prior and isinstance(prior.get('iif'),str) and prior['iif']!='br-lan':continue
            if prior=={'priority':0,'src':'all','table':'local'}:continue
            if prior=={'priority':800,'src':'all','table':'9910','suppress_prefixlen':0}:continue
            if ours is not None and prior==ours:continue  # boot-B/P2: our own temporary carry of the boot rollback
            raise Unverified('rules-%s-prior:%d'%(key,prior['priority']))


# a12-49 (9561, MT3000 plug P2.3 alpha12-46 17.11.2026; exp2 17.11 on alpha12-45): after a GL firewall reload/restart whose route-policy
# include (rtp2.sh) did not rebuild the route chains - it exited early or stayed blocked behind fw3 - the mangle table keeps GL's
# SKELETON: PREROUTING -> VPN_PREROUTING_HOOK (the stock ingress connmark chains, '-i br-lan -j ROUTE_POLICY') and ROUTE_POLICY with
# only its connmark restore and the local DNS RETURN, no TUNNELn_ROUTE_POLICY chain and no LAN mark (unrouted() is True: the boot
# rebuild and the vendor-rebuild rule already treat it as "nothing to overwrite"). missing_only refuses it (the HOOK/ROUTE_POLICY
# chain names exist), so a RUNNING session stayed BLOCKED KERNEL-POLICY-UNVERIFIED with no repair (900 s on the stand, across a
# version rollback and Stop/Start, until a reboot). missing_only and every transaction/rollback gate stay UNCHANGED (the 28.10.2026
# incident proofs of test_vendor_rebuild_recovery rely on them); skeleton_only only feeds the session's paced stock rebuild
# (pair_auto.skeleton_rebuild). gl_skeleton accepts exactly that shape; anything else (a TUNNEL
# chain, a MARK, an unknown hook entry or ROUTE_POLICY rule, a LAN ingress connmark, a partial skeleton: no hook jump, no LAN
# mount, ROUTE_POLICY not exactly restore+DNS) stays refused. Lua: attest.gl_skeleton.
_SKELETON_ROUTE=[{'-m':('connmark',),'! --mark':'0/'+str(MASK),'-j':'CONNMARK','--restore-mark':True,'--nfmask':str(MASK),'--ctmask':str(MASK)},
                 {'-m':('addrtype','udp'),'--dst-type':'LOCAL','-p':'udp','--dport':'53','-j':'RETURN'}]


def gl_skeleton(chains):
    """True when the parsed mangle chains are GL's stock route-policy skeleton with no route chain and no LAN mark (read-only)."""
    if not _unrouted(chains):return False
    route=[fields(tokens) for tokens in chains.get('ROUTE_POLICY',[])]
    if route!=_SKELETON_ROUTE:return False
    def portal(chain,seen=()):
        if chain in seen or chain not in chains:return False
        for tokens in chains[chain]:
            target=fields(tokens).get('-j')
            if target in ('TTL','TCPMSS','RETURN'):continue
            if target=='PORTAL_TTL' and portal(target,seen+(chain,)):continue
            return False
        return True
    prerouting=[fields(tokens) for tokens in chains.get('PREROUTING',[])]
    if prerouting.count({'-j':'VPN_PREROUTING_HOOK'})!=1:return False
    for entry in prerouting:
        if entry=={'-j':'VPN_PREROUTING_HOOK'} or entry.get('-j') in ('TCPMSS','TTL'):continue
        if entry.get('-j')=='PORTAL_TTL' and portal('PORTAL_TTL'):continue
        return False
    hook=[fields(tokens) for tokens in chains.get('VPN_PREROUTING_HOOK',[])]
    if hook.count({'-i':'br-lan','-j':'ROUTE_POLICY'})!=1:return False
    for entry in hook:
        target=entry.get('-j')
        if entry=={'-i':'br-lan','-j':'ROUTE_POLICY'}:continue
        if entry=={'-j':target} and target in ('vpn_in_new_mark','wan_in_new_mark'):
            if target not in chains:return False
            for tokens in chains[target]:
                ingress=fields(tokens);interface=ingress.get('-i')
                if (not interface or interface=='br-lan' or not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',interface)
                        or ingress.get('-j')!='CONNMARK' or '--restore-mark' in ingress):return False
            continue
        if target=='CONNMARK' and entry.get('--save-mark') is True and '--restore-mark' not in entry and entry.get('-i') in (None,'br-lan'):continue
        return False
    return True


def skeleton_only(policy,selection,mangle,ip_rules,carry=None):
    """a12-49: GL's skeleton (gl_skeleton) with the pair's ip rules intact (rule_bindings) on the 'first' direction. Read-only;
    raises like missing_only on an unreadable graph or a foreign rule. Lua: attest.skeleton_only."""
    from native_switch import section_id
    from process_policy import mark
    from pair_policy import proof,role
    identity=proof(selection);role(identity,selection['order'])
    if identity['direction']!='first' or not gl_skeleton(parse_mangle(mangle)):return False
    sections={section_id(row,selection.get('process_bindings')):row for row in policy['sections']}
    marks={key:mark(sections[key].get('mark')) for key in identity['generic_rules']}
    rule_bindings(selection,marks,ip_rules,carry)
    return True


def missing_only(policy,selection,mangle,ip_rules,carry=None):
    """Only wholly absent stock chains with an otherwise understood LAN hook may be repaired."""
    from native_switch import section_id
    from process_policy import mark
    from pair_policy import proof,role
    identity=proof(selection);role(identity,selection['order'])
    chains=parse_mangle(mangle)
    if any(name in ('VPN_PREROUTING_HOOK','ROUTE_POLICY','LOCAL_POLICY','POST_ROUTE_POLICY') or name.startswith('TUNNEL') for name in chains):return False
    sections={section_id(row,selection.get('process_bindings')):row for row in policy['sections']}
    marks={key:mark(sections[key].get('mark')) for key in identity['generic_rules']}
    rule_bindings(selection,marks,ip_rules,carry)
    def safe(chain,seen=()):
        if chain in seen or chain not in chains:return False
        for tokens in chains[chain]:
            entry=fields(tokens);target=entry.get('-j')
            if target in ('TTL','TCPMSS') or target=='RETURN' and chain!='PREROUTING':continue
            if target=='PORTAL_TTL' and safe(target,seen+(chain,)):continue
            return False
        return True
    return identity['direction']=='first' and safe('PREROUTING')


def lane_expected(sections,generic,expected,marks,chains,ip_rules,pair_tables):
    """a12-54 (L4, MT3000 17-18.11.2026): GL's route-policy lane rules - the owner's enabled kill-switch SPECIAL rules (a constrained
    destination ipset) that stand above the pair (native_switch.choose: SPECIAL-RULES-MUST-PRECEDE-GENERIC) - get a TUNNEL<id> chain
    jumped to in GL order between the DNS RETURN and the first generic jump. Each lane chain must be exactly GL's two set-match rules
    (MARK its own mark when still 0, then DROP) on its own dst_net<id> ipset; a lane without a set match (catch-all), a foreign mark,
    a lane that is not above the first generic rule or that repeats a chain/mark stays Unverified. a12-55 (L5, Nano D2): every lane
    mark also needs exactly ONE ip rule 'fwmark <mark>/0xf000 lookup <table>' (priority < 9910, src/dst all, no other keys) in a table
    that is no pair table, else its traffic would fall to the main table: Unverified('lane-rules:<id>'). Returns the expected jump rows.
    Lua twin: attest.lane_expected."""
    from process_policy import mark
    order=list(sections)
    first=min(order.index(key) for key in generic)
    used=set(marks.values());chains_seen={e['-j'] for e in expected};result=[]
    for index,key in enumerate(order):
        row=sections[key]
        if row.get('.type')!='rule' or row.get('enabled')!='1' or key in generic:continue
        if row.get('killswitch')!='1':raise Unverified('lane-killswitch')
        if not any(row.get(k) not in (None,'',[]) for k in ('from_type','from','to_type','to','to_manual','to_list_external')):
            raise Unverified('lane-catchall')
        tunnel=row.get('tunnel_id')
        if index>first:raise Unverified('lane-order')
        if (not isinstance(tunnel,str) or not re.fullmatch(r'[0-9]{1,12}',tunnel) or row.get('to_type')!='ipset'
                or row.get('to')!='dst_net'+tunnel or any(row.get(k) not in (None,'',[]) for k in ('from_type','from'))
                or row.get('to_list_external') not in (None,'',[],'/etc/domain_mac_list/dst_net'+tunnel)):  # GL's own per-tunnel list (live MT3000 18.11)
            raise Unverified('lane-shape')
        chain='TUNNEL'+tunnel+'_ROUTE_POLICY'
        try:value=mark(row.get('mark'))
        except ValueError:raise Unverified('lane-mark') from None
        if chain in chains_seen or value in used or value&~MASK:raise Unverified('lane-duplicate')
        chains_seen.add(chain);used.add(value)
        zero='0/'+str(MASK);match=('mark','set')
        wanted=[{'-m':match,'--mark':zero,'-j':'MARK','--set-xmark':str(value)+'/'+str(MASK),'--match-set':'dst_net'+tunnel+' dst'},
                {'-m':match,'--mark':zero,'-j':'DROP','--match-set':'dst_net'+tunnel+' dst'}]
        if [fields(tokens) for tokens in chains.get(chain,[])]!=wanted:raise Unverified('chain:'+chain)
        found=[r for r in ip_rules if isinstance(r,dict) and r.get('fwmark') is not None and number(str(r['fwmark']).partition('/')[0])==value]
        if len(found)!=1:raise Unverified('lane-rules:'+key)
        r=found[0];raw=str(r['fwmark']);_,separator,raw_mask=raw.partition('/')
        if (number(raw_mask if separator else r.get('fwmask',0xffffffff))!=MASK or not isinstance(r.get('table'),(str,int)) or str(r['table']) in pair_tables
                or set(r)-{'priority','src','dst','fwmark','fwmask','table','protocol'} or type(r.get('priority')) is not int or r['priority']>=9910
                or r.get('src','all') not in ('all','0.0.0.0/0') or r.get('dst','all') not in ('all','0.0.0.0/0')):raise Unverified('lane-rules:'+key)
        result.append({'-m':('addrtype',),'! --dst-type':'LOCAL','-j':chain})
    return result


def attest(policy,selection,mangle,ip_rules,carry=None):
    from native_switch import section_id
    from pair_policy import proof,role
    from process_policy import mark
    identity=proof(selection);selected=role(identity,selection['order'])
    if identity['direction']!='first':raise Unverified('attest-direction')  # Pinned FW3 zero-mark rules run in list order.
    chains=parse_mangle(mangle)
    if not isinstance(ip_rules,list) or len(ip_rules)>400:raise Unverified('rules-shape')
    prerouting=[fields(tokens) for tokens in chains.get('PREROUTING',[])]
    if prerouting.count({'-j':'VPN_PREROUTING_HOOK'})!=1:raise Unverified('prerouting')
    def harmless(chain,seen=()):
        if chain in seen or chain not in chains:raise Unverified('prerouting')
        for tokens in chains[chain]:
            entry=fields(tokens);target=entry.get('-j')
            if target in ('TTL','TCPMSS','RETURN'):continue
            if target not in ('PORTAL_TTL',):raise Unverified('prerouting')
            harmless(target,seen+(chain,))
    for entry in prerouting:
        if entry=={'-j':'VPN_PREROUTING_HOOK'}:continue
        if entry.get('-j') in ('TCPMSS','TTL'):continue
        if entry.get('-j')=='PORTAL_TTL':harmless('PORTAL_TTL');continue
        raise Unverified('prerouting')
    hook=[fields(tokens) for tokens in chains.get('VPN_PREROUTING_HOOK',[])]
    if hook.count({'-i':'br-lan','-j':'ROUTE_POLICY'})!=1:raise Unverified('hook')
    for entry in hook:
        if entry=={'-i':'br-lan','-j':'ROUTE_POLICY'}:continue
        target=entry.get('-j')
        if entry=={'-j':target} and target in ('vpn_in_new_mark','wan_in_new_mark'):
            if target not in chains:raise Unverified('hook')
            for tokens in chains[target]:
                # These stock ingress rules are explicitly bound to a non-LAN device.
                ingress=fields(tokens);interface=ingress.get('-i')
                if not interface or interface=='br-lan' or not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',interface):raise Unverified('hook')
            continue
        if target=='CONNMARK' and entry.get('--save-mark') is True and '--restore-mark' not in entry:continue
        if entry.get('-i') not in (None,'br-lan') and re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',entry['-i']):continue
        raise Unverified('hook')
    sections={section_id(row,selection.get('process_bindings')):row for row in policy['sections']}
    expected=[];marks={}
    for rule_id in sorted(identity['generic_rules'],key=selection['order'].index):
        row=sections[rule_id];tunnel=row.get('tunnel_id')
        if not isinstance(tunnel,str) or not re.fullmatch(r'[0-9]{1,12}',tunnel):raise Unverified('tunnel-id')
        chain='TUNNEL'+tunnel+'_ROUTE_POLICY';expected.append({'-m':('addrtype',),'! --dst-type':'LOCAL','-j':chain})
        value=mark(row.get('mark'));marks[rule_id]=value
        zero='0/'+str(MASK)
        wanted=[{'-m':('mark',),'--mark':zero,'-j':'MARK','--set-xmark':str(value)+'/'+str(MASK)},
                {'-m':('mark',),'--mark':zero,'-j':'DROP'}]
        if [fields(tokens) for tokens in chains.get(chain,[])]!=wanted:raise Unverified('chain:'+chain)
    pair_tables={str(selection[k].get('kernel_binding',{}).get('table')) for k in ('source','target')}
    lanes=lane_expected(sections,identity['generic_rules'],expected,marks,chains,ip_rules,pair_tables)
    route=[fields(tokens) for tokens in chains.get('ROUTE_POLICY',[])]
    restore={'-m':('connmark',),'! --mark':'0/'+str(MASK),'-j':'CONNMARK','--restore-mark':True,'--nfmask':str(MASK),'--ctmask':str(MASK)}
    dns={'-m':('addrtype','udp'),'--dst-type':'LOCAL','-p':'udp','--dport':'53','-j':'RETURN'}
    if route!=[restore,dns]+lanes+expected:raise Unverified('route-policy')
    rule_bindings(selection,marks,ip_rules,carry)
    return {'verified':True,'role':selected,'profile_id':selection[selected]['id'],
            'policy_hash':selection['hash'],'order':list(selection['order']),
            'scope':'new IPv4 LAN catch-all marking; no external-client proof'}
