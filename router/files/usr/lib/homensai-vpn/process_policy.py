"""Exact derived GL.iNet process binding, scoped to the selected VPN pair.

The adapter aligns gl_process_vpn with the first enabled VPN rule before RTP;
the observed stock reload can otherwise retain its earlier binding. Other
fields and the exact pair stay hashed; a third interface/mark is foreign.

a12-54 (L3): GL always points gl_process_vpn at the FIRST VPN rule. With the owner's lane rules above the pair (special
rules must precede the generic ones) the first rule is a lane rule: its interface and mark are bound too (selected_bindings,
lane_bindings: an enabled, kill-switch, constrained rule standing above the pair's rules), so GL's own rewrite of
gl_process_vpn between these values is derived state, never an outside change of the pair.
"""
import re
import json


MAX_BINDINGS=16  # the pair + the lane rules above it
_LANE_IFACE=re.compile(r'(?:wgclient|ovpnclient)[0-9]{1,4}')
_CONSTRAINT=('from_type','from','to_type','to','to_manual','to_list_external')


def mark(value):
    if type(value) is not str or not re.fullmatch(r'(?:0x[0-9a-fA-F]{1,8}|[0-9]{1,10})', value):
        raise ValueError('POLICY-IDENTITY-CHANGED')
    number=int(value,16 if value.startswith('0x') else 10)
    if not 0<number<=0xffffffff:raise ValueError('POLICY-IDENTITY-CHANGED')
    return number


def validate(bindings):
    if bindings is None:return None
    if (not isinstance(bindings,dict) or not 2<=len(bindings)<=MAX_BINDINGS
            or any(type(k)is not str or not re.fullmatch(r'(?:wgclient|ovpnclient)[0-9]{1,4}',k)
                   or type(v)is not int or not 0<v<=0xffffffff for k,v in bindings.items())
            or len(set(bindings.values()))!=len(bindings)):
        raise ValueError('POLICY-IDENTITY-CHANGED')
    return dict(bindings)


def system_section(section):
    return (section.get('.name')=='gl_process_vpn' and section.get('.type')=='rule_process'
            and section.get('enabled')=='1' and section.get('from_type')=='process_gid')


def recognizes(section,bindings):
    try:
        return (bindings is not None and system_section(section)
                and section.get('via') in bindings and mark(section.get('mark'))==bindings[section['via']])
    except ValueError:return False


def _constrained(section):
    for key in _CONSTRAINT:
        value=section.get(key)
        if isinstance(value,str) and value.strip()!='':return True
        if isinstance(value,list) and any(isinstance(v,str) and v.strip()!='' for v in value):return True
    return False


def lane_bindings(sections,interfaces,taken):
    """{interface: mark} of the SPECIAL rules above the pair: enabled, kill switch, constrained (devices / targets), a VPN interface
    that is not the pair's, a valid mark that no other binding uses, standing before the first rule of the pair."""
    rows=[s for s in sections if s.get('.type')=='rule']
    first=next((i for i,s in enumerate(rows) if s.get('via') in interfaces),None)
    out={};used=set(taken.values())
    for s in rows[:first] if first is not None else []:
        via=s.get('via')
        if (s.get('enabled')!='1' or s.get('killswitch')!='1' or type(via) is not str or not _LANE_IFACE.fullmatch(via)
                or via in interfaces or via in out or not _constrained(s)):continue
        try:value=mark(s.get('mark'))
        except ValueError:continue
        if value in used:continue
        used.add(value);out[via]=value
    return out


def selected_bindings(sections,interfaces):
    system=[s for s in sections if s.get('.name')=='gl_process_vpn']
    if not system or not system_section(system[0]):return None
    if len(system)!=1:raise ValueError('POLICY-DUPLICATE-IDENTITY')
    result={}
    for interface in interfaces:
        rows=[s for s in sections if s.get('.type')=='rule' and s.get('enabled')=='1' and s.get('via')==interface]
        if len(rows)!=1:raise ValueError('POLICY-IDENTITY-CHANGED')
        result[interface]=mark(rows[0].get('mark'))
    result.update(lane_bindings(sections,tuple(interfaces),result))
    result=validate(result)
    if not recognizes(system[0],result):raise ValueError('POLICY-IDENTITY-CHANGED')
    return result


def applied(sections,bindings):
    """After RTP, require its deterministic first enabled VPN rule binding."""
    if bindings is None:return True
    first=next((s for s in sections if s.get('.type')=='rule' and s.get('enabled')=='1' and s.get('via')!='novpn'),None)
    system=next((s for s in sections if s.get('.name')=='gl_process_vpn'),None)
    return bool(first and system and recognizes(system,bindings)
                and system.get('via')==first.get('via') and mark(system.get('mark'))==mark(first.get('mark')))


def synchronization_script(sections,bindings,stage):
    """CAS only the two already-owned derived fields before stock RTP.

    The observed FW3 order can preserve the old process rule on RTP reload.
    Both values must change atomically: an intermediate new-via/old-mark pair
    is deliberately foreign to the policy identity checks.
    """
    bindings=validate(bindings)
    if bindings is None or applied(sections,bindings):return None
    system=next((s for s in sections if s.get('.name')=='gl_process_vpn'),None)
    first=next((s for s in sections if s.get('.type')=='rule'and s.get('enabled')=='1'and s.get('via')!='novpn'),None)
    if (not system or not recognizes(system,bindings)or not first or first.get('via')not in bindings
            or mark(first.get('mark'))!=bindings[first['via']]):
        raise ValueError('POLICY-IDENTITY-CHANGED')
    if not isinstance(stage,str)or not re.fullmatch(r'/[A-Za-z0-9_./-]{1,240}',stage):
        raise ValueError('POLICY-IDENTITY-CHANGED')
    # Only validated interface names and mark literals enter this Lua source.
    values=[stage,system['via'],system['mark'],first['via'],first['mark']]
    quoted=[json.dumps(x)for x in values]
    return """local u=require('uci')
local pending=u.cursor():changes('route_policy');assert(not pending or next(pending)==nil,'pending')
local c=u.cursor('/etc/config',%s)
local s=c:get_all('route_policy','gl_process_vpn')
assert(s and s['.type']=='rule_process'and s.enabled=='1'and s.from_type=='process_gid','identity')
assert(s.via==%s and s.mark==%s,'changed')
local first=nil
c:foreach('route_policy','rule',function(r)if not first and r.enabled=='1'and r.via~='novpn'then first=r end end)
assert(first and first.via==%s and first.mark==%s,'order')
assert(c:set('route_policy','gl_process_vpn','via',first.via))
assert(c:set('route_policy','gl_process_vpn','mark',first.mark))
assert(c:save('route_policy'));assert(c:commit('route_policy'))
local fresh=u.cursor('/etc/config',%s)
assert(fresh:get('route_policy','gl_process_vpn','via')==first.via and fresh:get('route_policy','gl_process_vpn','mark')==first.mark,'readback')
""" % tuple(quoted+[quoted[0]])
