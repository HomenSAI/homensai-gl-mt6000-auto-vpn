# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes: the "free route" option, level 1 "any country", the DECISION only (owner spec 12.11.2026 "Свободный маршрут").

Python counterpart of lua/free_route.lua (shared cases: router/tests/free_route_cases.json). Pure logic, no I/O and
no writes. plan(lane, measured, settings, now) says which servers the lane's own tunnels may take, and in what order.
It applies nothing. A server change stays with the Auto supervisor (the server_pick stage 2/3 hand-off and its gate();
with Auto off or after the owner's Stop that gate refuses with SERVER-PICK-OFF, so the owner's Stop always wins).
Level 2 (lending another lane's tunnel, lane_apply) is a later step.

Hard rules kept by construction:
  * never a WAN candidate: a row is a WireGuard or OpenVPN server with a valid profile id of one of the lane's own
    protocols, or it is left out (no 'wan', no direct route, no foreign protocol);
  * the GL route rule FILTER is never read for a change and never changed: level 1 only ranks servers inside the
    lane's own tunnels;
  * at most MAX_ROWS rows (server_pick.MAX_CANDIDATES), deduplicated by profile id (the lane's chain wins over the pool).

Inputs (junk anywhere is skipped, never raised on):
  lane      one lane of lanes.view(): protocols[] {protocol, tunnel_id, servers[] {profile, profile_id, country, current,
            alive, latency_ms}}, character, free_route, and the extra `pool` (all GL profiles of a protocol with their
            country: a list of rows with `protocol`, or {protocol: [rows]});
  measured  server_pick-style readings per profile id ({profile_id: row} or [row with profile_id]): alive, latency_ms,
            handshake_alive (CR-10: a fresh WireGuard handshake = alive without a latency), failures, optional time.
            A missing, junk or stale row is UNKNOWN (alive None), never dead;
  settings  this lane's settings (lanes.<id>.*): free_route 0/1/2 (UCI strings too), stable_confirmed, country, character.

Decision:
  level 0   free_route 0 (FREE-ROUTE-OFF), or a 'stable' lane without stable_confirmed (FREE-ROUTE-STABLE-LOCKED):
            the lane's own chain exactly as today: the lane's country on protocol 1, then on protocol 2, then the
            chain's servers of other countries (GL's own list, in its order);
  level 1   the same own chain; once every own server is proven dead (an unknown one is not), every other server of
            the lane's protocols (the chain's other countries and the pool) follows: alive first, then latency, then
            failures, then profile id (FREE-ROUTE-ANY-COUNTRY); level 2 requested is decided as level 1
            (FREE-ROUTE-L2-PENDING).
country_change: {from, to} when the first alive row of the order lies in another known country than the lane's
(settings.country, lane.country, else the most frequent country of the chain): a free-route jump at level 1, a forced
jump inside GL's own list at level 0 (both are LANE-COUNTRY-CHANGED). A lane that is not a mapping: FREE-ROUTE-NO-LANE.
"""
import math
import re

OFF='FREE-ROUTE-OFF'
STABLE_LOCKED='FREE-ROUTE-STABLE-LOCKED'
ANY_COUNTRY='FREE-ROUTE-ANY-COUNTRY'
L2_PENDING='FREE-ROUTE-L2-PENDING'
NO_LANE='FREE-ROUTE-NO-LANE'
REASONS=(OFF,STABLE_LOCKED,ANY_COUNTRY,L2_PENDING,NO_LANE)
PROTOCOLS=('wireguard','openvpn')
CHARACTERS=('stable','normal','fast')
MAX_ROWS=32         # server_pick.MAX_CANDIDATES
MAX_INPUT=256       # rows read from one input list (bounded work on junk)
LATENCY_MAX=60000   # server_pick.whole_ms
UNKNOWN_MS=60001    # server_pick.rank: no latency sorts after every reading
FAILURES_MAX=10**9
TUNNEL_MAX=999999999
MEASURE_STALE=1800  # s: three server_pick rounds (MEASURE_EVERY 600); an older reading is unknown
MEASURE_AHEAD=60    # s: a reading this far in the future is not believed
ROW_KEYS=('profile_id','profile','protocol','tunnel_id','country','alive','latency_ms','failures','current','source')
STATE_RANK={True:0,None:1,False:2}  # alive, unknown (it may work), dead

_LINE=re.compile(r'(?:([a-z]{1,16}):)?([0-9]{1,9})_([0-9]{1,9})')
_PID={'openvpn':re.compile(r'openvpn:[0-9]{1,9}_[0-9]{1,9}'),'wireguard':re.compile(r'wireguard:peer_[0-9]{1,9}')}
_ISO2=re.compile(r'[A-Za-z]{2}')


def _dict(value):return value if isinstance(value,dict) else {}


def _list(value):return value if isinstance(value,list) else []


def _num(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value==value and -1e15<value<1e15 else None


def _whole(value,high):
    """A whole number 0..high (an integral float too, the same as Lua), else None."""
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0<=value<=high or value!=math.floor(value):return None
    return int(value)


def iso2(value):
    """Upper-case ISO2 of a country field, '' when unknown (a name such as 'Germany' is not a code)."""
    return value.upper() if isinstance(value,str) and _ISO2.fullmatch(value) else ''


def profile_id(protocol,server):
    """The pair profile id of a server row (server_pick.profile_id): its own profile_id when it fits the protocol, else
    derived from its profile line; None for anything else (a wrong given id is not replaced by a derived one)."""
    if not isinstance(protocol,str) or protocol not in _PID or not isinstance(server,dict):return None
    pid=server.get('profile_id')
    if isinstance(pid,str):return pid if _PID[protocol].fullmatch(pid) else None
    line=server.get('profile')
    match=_LINE.fullmatch(line) if isinstance(line,str) else None
    if match is None:return None
    return 'openvpn:%s_%s'%(match.group(2),match.group(3)) if protocol=='openvpn' else 'wireguard:peer_'+match.group(3)


def requested_level(settings,lane):
    """free_route of the settings (else of the lane): 0, 1 or 2 (UCI '0'/'1'/'2' too); anything else is 0."""
    value=settings.get('free_route')
    if value is None:value=lane.get('free_route')
    if isinstance(value,str):return int(value) if value in ('0','1','2') else 0
    if isinstance(value,bool) or not isinstance(value,(int,float)):return 0
    return int(value) if value in (0,1,2) else 0


def character(settings,lane):
    """The lane character: absent = 'normal' (the lanes.view default); an unknown value is 'stable' (fail closed)."""
    value=settings.get('character')
    if value is None:value=lane.get('character')
    if value is None:return 'normal'
    return value if isinstance(value,str) and value in CHARACTERS else 'stable'


def confirmed(settings):
    """The owner's explicit confirmation for a 'stable' lane (True, or UCI '1')."""
    value=settings.get('stable_confirmed')
    return value is True or value=='1'


def reading(row,clock):
    """(alive, latency_ms, failures) of one reading row: alive True / False / None (unknown). CR-10: handshake_alive
    True is alive without a latency. A row with a time older than MEASURE_STALE, too far ahead, or no clock to check it
    is unknown."""
    if not isinstance(row,dict):return None,None,0
    stamp=row.get('time')
    if stamp is not None:
        t=_num(stamp)
        if t is None or clock is None or not -MEASURE_AHEAD<=clock-t<=MEASURE_STALE:return None,None,0
    failures=_whole(row.get('failures'),FAILURES_MAX) or 0
    if row.get('alive') is True or row.get('handshake_alive') is True:alive=True
    elif row.get('alive') is False:alive=False
    else:alive=None
    latency=_whole(row.get('latency_ms'),LATENCY_MAX) if alive is True else None
    return alive,latency,failures


def _readings(measured):
    """{profile id: row} of `measured` ({id: row} or [row with profile_id]; the first row of an id wins)."""
    out={}
    if isinstance(measured,dict):
        for key,row in measured.items():
            if isinstance(key,str) and isinstance(row,dict):out[key]=row
    else:
        for row in _list(measured)[:MAX_INPUT]:
            if isinstance(row,dict) and isinstance(row.get('profile_id'),str) and row['profile_id'] not in out:out[row['profile_id']]=row
    return out


def _row(pid,protocol,tunnel,server,readings,clock,source,index):
    m=readings.get(pid)
    alive,latency,failures=reading(m if isinstance(m,dict) else server,clock)
    line=server.get('profile')
    return {'profile_id':pid,'profile':line if isinstance(line,str) and _LINE.fullmatch(line) else None,'protocol':protocol,
            'tunnel_id':tunnel,'country':iso2(server.get('country')),'alive':alive,'latency_ms':latency,'failures':failures,
            'current':server.get('current') is True,'source':source,'index':index}


def _chain(lane,readings,clock):
    """The lane's protocols (position, tunnel of the first entry) and its chain rows in lane order."""
    positions={};tunnels={};chain=[];seen=set()
    for p in _list(lane.get('protocols'))[:MAX_INPUT]:
        if not isinstance(p,dict) or not isinstance(p.get('protocol'),str) or p['protocol'] not in PROTOCOLS:continue
        name=p['protocol'];tunnel=_whole(p.get('tunnel_id'),TUNNEL_MAX)
        if name not in positions:positions[name]=len(positions);tunnels[name]=tunnel
        for s in _list(p.get('servers'))[:MAX_INPUT]:
            pid=profile_id(name,s)
            if pid is None or pid in seen:continue
            seen.add(pid);chain.append(_row(pid,name,tunnel,s,readings,clock,'chain',len(chain)))
    return positions,tunnels,chain,seen


def _pool(lane,positions,tunnels,seen,readings,clock):
    """The pool rows of the lane's own protocols that are not in its chain (level 1 only)."""
    raw=lane.get('pool');pairs=[]
    if isinstance(raw,dict):
        for name in PROTOCOLS:
            for row in _list(raw.get(name))[:MAX_INPUT]:
                if isinstance(row,dict) and row.get('protocol') in (None,name):pairs.append((name,row))
    else:
        for row in _list(raw)[:MAX_INPUT]:
            if isinstance(row,dict):pairs.append((row.get('protocol'),row))
    out=[]
    for name,row in pairs:
        if not isinstance(name,str) or name not in positions:continue  # never another protocol, never 'wan'
        pid=profile_id(name,row)
        if pid is None or pid in seen:continue
        seen.add(pid);out.append(_row(pid,name,tunnels[name],row,readings,clock,'pool',len(out)))
    return out


def lane_country(settings,lane,chain):
    """The lane's country: settings.country, lane.country, else the most frequent known country of its chain (ties:
    the first seen); '' when none is known. Never the current server's (after a jump it is the new country)."""
    for value in (settings.get('country'),lane.get('country')):
        found=iso2(value)
        if found:return found
    counts={};first=[]
    for row in chain:
        c=row['country']
        if c:
            if c not in counts:counts[c]=0;first.append(c)
            counts[c]+=1
    best=''
    for c in first:
        if best=='' or counts[c]>counts[best]:best=c
    return best


def _ms(row):return UNKNOWN_MS if row['latency_ms'] is None else row['latency_ms']


def _result(level,rows,reason,change):
    return {'level':level,'order':[{key:row[key] for key in ROW_KEYS} for row in rows],'reason':reason,'country_change':change}


def plan(lane,measured,settings,now):
    """-> {'level': 0 | 1, 'order': [rows], 'reason': code, 'country_change': None | {'from','to'}} (never raises)."""
    if not isinstance(lane,dict):return _result(0,[],NO_LANE,None)
    settings=_dict(settings)
    want=requested_level(settings,lane)
    if want==0:level,reason=0,OFF
    elif character(settings,lane)=='stable' and not confirmed(settings):level,reason=0,STABLE_LOCKED
    else:level,reason=1,(ANY_COUNTRY if want==1 else L2_PENDING)
    readings=_readings(measured);clock=_num(now)
    positions,tunnels,chain,seen=_chain(lane,readings,clock)
    country=lane_country(settings,lane,chain)
    def own_row(row):return country=='' or row['country'] in ('',country)  # an unlocated chain server stays own
    own=[row for row in chain if own_row(row)];rest=[row for row in chain if not own_row(row)]
    def chain_key(row):
        return (positions[row['protocol']],STATE_RANK[row['alive']],0 if row['current'] else 1,_ms(row),row['failures'],row['index'])
    own.sort(key=chain_key);rest.sort(key=chain_key)
    if level==1 and all(row['alive'] is False for row in own):
        extra=rest+_pool(lane,positions,tunnels,seen,readings,clock)
        extra.sort(key=lambda row:(STATE_RANK[row['alive']],_ms(row),row['failures'],row['profile_id']))
        order=own+extra
    else:order=own+rest
    order=order[:MAX_ROWS]
    first=next((row for row in order if row['alive'] is True),None)
    change=({'from':country,'to':first['country']}
            if first is not None and country and first['country'] and first['country']!=country else None)
    return _result(level,order,reason,change)
