# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes: the "free route" option, level 2 "any tunnel", the DONOR CHOICE only (owner spec 12.11.2026 "Свободный маршрут").

Python counterpart of lua/free_route_borrow.lua (shared cases: router/tests/free_route_borrow_cases.json). Pure logic,
no I/O and no writes. borrow(lanes, health, settings, now) names at most ONE lane that may point its route rule at a
donor lane's tunnel, or at most ONE borrowing lane that goes back to its own tunnel, and says why the other lanes wait.
It applies nothing. The apply stays with lane_apply (journal, copy, rollback) behind the Auto supervisor gate. With Auto
off or after the owner's Stop that gate refuses, so the owner's Stop always wins.

Hard rules kept by construction:
  * never WAN: a donor tunnel is the tunnel_id of a WireGuard/OpenVPN protocol of ANOTHER lane whose current server
    reads alive. A 'wan' row, or a tunnel without a whole id, is never one. A donor tunnel is never one of the
    borrower's own tunnels;
  * the GL rule FILTER is never read for a change. Only the rule's destination (a tunnel) is proposed;
  * one change a round (the shared dispatcher): at most one borrow or one return, and a return comes first.

Inputs (junk anywhere is skipped, never raised on):
  lanes     the lanes.view() result or its `lanes` list. Each lane is read the way free_route.plan reads it
            (protocols -> servers with current/country/profile_id, optional pool). A lane is keyed by its whole
            `lane_id`, and the first lane of an id wins;
  health    {'measured': server_pick-style readings (as free_route.plan),
             'rows': [{lane, borrowing (donor lane id or null), tunnel (the borrowed tunnel id),
                       alive_since (time since which the lane's own ladder has an alive candidate again)}]};
  settings  {'return_hold': s (a UCI string too; default RETURN_HOLD),
             'lanes': {'<id>': lanes.<id>.* (free_route, stable_confirmed, character, country)}}.

Decision:
  ladder    free_route.plan per lane gives one of three states:
              'alive'    at least one row is alive;
              'dead'     there are rows and every one is proven dead (own chain, both protocols, and the pool at level 1);
              'unknown'  anything else. An unknown row may work, so a lane never borrows on it;
  return    a borrowing lane goes back to its own tunnel with one of these reasons:
              FREE-ROUTE-RETURN-OFF   level 2 is no longer allowed (the owner set 0/1, or a 'stable' lane has no
                                      stable_confirmed);
              FREE-ROUTE-DONOR-LOST   the donor is gone or unhealthy, the donor is itself borrowing, the borrowed tunnel
                                      is dead, or this lane is a second borrower of one donor;
              FREE-ROUTE-RETURN-OWN   the own ladder has been alive for >= return_hold s (counted from alive_since).
            Priority follows that order, then the lowest lane id;
  borrow    a candidate is a lane with free_route 2 that is not borrowing and whose ladder is 'dead'. Candidates are
            taken in lane id order:
              FREE-ROUTE-STABLE-LOCKED  a 'stable' lane without confirmation;
              FREE-ROUTE-ALL-DOWN       every lane with servers is dead. That is the internet, so nothing is borrowed;
              FREE-ROUTE-NO-DONOR       no donor qualifies;
            otherwise the first candidate gets {lane, donor, donor_tunnel, reason LANE-ROUTE-BORROWED} and the rest
            get FREE-ROUTE-BORROW-WAIT. They all get WAIT when a return is due;
  donor     another lane that is not borrowing, not lending (no health row borrows from it), and has a tunnel whose
            current server is alive (the first such tunnel in lane order). A 'stable' donor lends only while its
            protocol 1 tunnel is alive (in trouble it never lends). Preference: the donor's exit country equals the
            borrower's (free_route.lane_country), then the lowest latency (unknown last), then the lowest lane id.
"""
import math
import re

import free_route

BORROWED='LANE-ROUTE-BORROWED'
ALL_DOWN='FREE-ROUTE-ALL-DOWN'
NO_DONOR='FREE-ROUTE-NO-DONOR'
WAIT='FREE-ROUTE-BORROW-WAIT'
STABLE_LOCKED=free_route.STABLE_LOCKED
RETURN_OFF='FREE-ROUTE-RETURN-OFF'
DONOR_LOST='FREE-ROUTE-DONOR-LOST'
RETURN_OWN='FREE-ROUTE-RETURN-OWN'
BLOCK_CODES=(STABLE_LOCKED,ALL_DOWN,NO_DONOR,WAIT)
RETURN_CODES=(RETURN_OFF,DONOR_LOST,RETURN_OWN)  # priority: the owner first, then a lost donor, then recovery
RESULT_KEYS=('borrow','return','return_reason','blocked')
BORROW_KEYS=('lane','donor','donor_tunnel','reason')
RETURN_HOLD=120        # s: the own ladder must stay alive this long before the lane goes back
RETURN_HOLD_MAX=86400
MAX_LANES=16           # lanes read (lanes.MAX_LANES is 8)
MAX_INPUT=free_route.MAX_INPUT
TUNNEL_MAX=free_route.TUNNEL_MAX
_HOLD=re.compile(r'[0-9]{1,5}')


def _dict(value):return value if isinstance(value,dict) else {}


def _list(value):return value if isinstance(value,list) else []


def _num(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value==value and -1e15<value<1e15 else None


def _whole(value,high):
    """A whole number 0..high (an integral float too, the same as Lua), else None."""
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0<=value<=high or value!=math.floor(value):return None
    return int(value)


def return_hold(settings):
    """settings.return_hold in whole seconds 0..RETURN_HOLD_MAX (a UCI digit string too), else RETURN_HOLD."""
    value=_dict(settings).get('return_hold')
    if isinstance(value,str):
        return int(value) if _HOLD.fullmatch(value) and int(value)<=RETURN_HOLD_MAX else RETURN_HOLD
    held=_whole(value,RETURN_HOLD_MAX)
    return RETURN_HOLD if held is None else held


def lane_settings(settings,ident):
    """settings.lanes['<id>'] (the UCI section lanes.<id>), else {}."""
    row=_dict(_dict(settings).get('lanes')).get(str(ident))
    return row if isinstance(row,dict) else {}


def _lanes(raw):
    if isinstance(raw,dict):raw=raw.get('lanes')
    out=[];seen=set()
    for lane in _list(raw)[:MAX_LANES]:
        ident=_whole(lane.get('lane_id'),TUNNEL_MAX) if isinstance(lane,dict) else None
        if ident is None or ident in seen:continue
        seen.add(ident);out.append((ident,lane))
    return out


def _health(health):
    """{lane id: {borrowing, tunnel, alive_since}} of the health rows (the first row of a lane wins)."""
    rows={}
    for row in _list(_dict(health).get('rows'))[:MAX_INPUT]:
        if not isinstance(row,dict):continue
        ident=_whole(row.get('lane'),TUNNEL_MAX)
        if ident is None or ident in rows:continue
        donor=_whole(row.get('borrowing'),TUNNEL_MAX)
        if donor==ident:donor=None  # borrowing from itself is junk
        rows[ident]={'borrowing':donor,'tunnel':_whole(row.get('tunnel'),TUNNEL_MAX) if donor is not None else None,
                     'alive_since':_num(row.get('alive_since'))}
    return rows


def _readings(measured):
    """{profile id: row} of `measured`, the same way free_route reads it."""
    out={}
    if isinstance(measured,dict):
        for key,row in measured.items():
            if isinstance(key,str) and isinstance(row,dict):out[key]=row
    else:
        for row in _list(measured)[:MAX_INPUT]:
            if isinstance(row,dict) and isinstance(row.get('profile_id'),str) and row['profile_id'] not in out:out[row['profile_id']]=row
    return out


def tunnels(lane,readings,clock):
    """The lane's tunnels in lane order: [{tunnel, alive, latency, country}] of each WireGuard/OpenVPN protocol with a
    whole tunnel_id. The reading is that of its current server; alive is True only for a proven alive one."""
    out=[]
    for p in _list(_dict(lane).get('protocols'))[:MAX_INPUT]:
        if not isinstance(p,dict) or not isinstance(p.get('protocol'),str) or p['protocol'] not in free_route.PROTOCOLS:continue
        tunnel=_whole(p.get('tunnel_id'),TUNNEL_MAX)
        if tunnel is None:continue  # never a tunnel without an id (never 'wan')
        entry={'tunnel':tunnel,'alive':False,'latency':None,'country':''}
        for s in _list(p.get('servers'))[:MAX_INPUT]:
            if not isinstance(s,dict) or s.get('current') is not True:continue
            pid=free_route.profile_id(p['protocol'],s)
            if pid is None:continue
            m=readings.get(pid)
            alive,latency,_=free_route.reading(m if isinstance(m,dict) else s,clock)
            entry.update(alive=alive is True,latency=latency,country=free_route.iso2(s.get('country')))
            break
        out.append(entry)
    return out


def _chain_countries(lane):
    """[{'country'}] of the lane's chain servers in lane order (free_route.lane_country input)."""
    rows=[];seen=set()
    for p in _list(lane.get('protocols'))[:MAX_INPUT]:
        if not isinstance(p,dict) or not isinstance(p.get('protocol'),str) or p['protocol'] not in free_route.PROTOCOLS:continue
        for s in _list(p.get('servers'))[:MAX_INPUT]:
            pid=free_route.profile_id(p['protocol'],s)
            if pid is None or pid in seen:continue
            seen.add(pid);rows.append({'country':free_route.iso2(s.get('country'))})
    return rows


def ladder_state(order):
    """'alive' (an alive row), 'dead' (rows, all proven dead) or 'unknown' of a free_route.plan order."""
    rows=[row for row in _list(order) if isinstance(row,dict)]
    if any(row.get('alive') is True for row in rows):return 'alive'
    return 'dead' if rows and all(row.get('alive') is False for row in rows) else 'unknown'


def donor_tunnel(entries,stable,tunnel):
    """The tunnel entry a lane can lend (the given tunnel only, when one is given), or None. A 'stable' lane in
    trouble (its protocol 1 tunnel is not alive) never lends."""
    if not entries:return None
    if stable and not entries[0]['alive']:return None
    for entry in entries:
        if entry['alive'] and (tunnel is None or entry['tunnel']==tunnel):return entry
    return None


def _donor(item,items,lender):
    own={entry['tunnel'] for entry in item['entries']}
    best=None
    for other in items:
        if other['id']==item['id'] or other['row'].get('borrowing') is not None or other['id'] in lender:continue
        entry=donor_tunnel(other['entries'],other['stable'],None)
        if entry is None or entry['tunnel'] in own:continue
        key=(0 if item['country'] and entry['country']==item['country'] else 1,
             free_route.UNKNOWN_MS if entry['latency'] is None else entry['latency'],other['id'])
        if best is None or key<best[0]:best=(key,other,entry)
    return best


def borrow(lanes,health,settings,now):
    """-> {'borrow': None | {lane, donor, donor_tunnel, reason}, 'return': None | lane id, 'return_reason': None | code,
    'blocked': [{lane, code}]} (never raises)."""
    settings=_dict(settings);health=_dict(health)
    hold=return_hold(settings);clock=_num(now)
    measured=health.get('measured');readings=_readings(measured);rows=_health(health)
    items=[];by_id={}
    for ident,lane in _lanes(lanes):
        own=lane_settings(settings,ident)
        planned=free_route.plan(lane,measured,own,now)
        item={'id':ident,'want':free_route.requested_level(own,lane),'plan':planned,'state':ladder_state(planned['order']),
              'stable':free_route.character(own,lane)=='stable',
              'country':free_route.lane_country(own,lane,_chain_countries(lane)),
              'entries':tunnels(lane,readings,clock),'row':rows.get(ident,{})}
        items.append(item);by_id[ident]=item
    lender={}  # donor lane id -> the lowest borrower lane id that claims it (any health row, listed lane or not)
    for ident in sorted(rows):
        donor=rows[ident]['borrowing']
        if donor is not None and donor not in lender:lender[donor]=ident
    back=None
    for item in items:
        donor_id=item['row'].get('borrowing')
        if donor_id is None:continue
        if item['want']!=2 or item['plan']['level']!=1:code=RETURN_OFF
        else:
            donor=by_id.get(donor_id)
            healthy=(donor is not None and lender.get(donor_id)==item['id'] and donor['row'].get('borrowing') is None
                     and donor_tunnel(donor['entries'],donor['stable'],item['row'].get('tunnel')) is not None)
            since=item['row'].get('alive_since')
            if not healthy:code=DONOR_LOST
            elif item['state']=='alive' and clock is not None and since is not None and clock-since>=hold:code=RETURN_OWN
            else:continue
        key=(RETURN_CODES.index(code),item['id'],code)
        if back is None or key<back:back=key
    with_rows=[item for item in items if item['plan']['order']]
    all_down=bool(with_rows) and all(item['state']=='dead' for item in with_rows)
    candidates=sorted((item for item in items if item['row'].get('borrowing') is None and item['want']==2 and item['state']=='dead'),
                      key=lambda item:item['id'])
    borrowed=None;blocked=[]
    for item in candidates:
        if item['plan']['reason']==STABLE_LOCKED:code=STABLE_LOCKED
        elif all_down:code=ALL_DOWN
        else:
            found=_donor(item,items,lender)
            if found is None:code=NO_DONOR
            elif borrowed is None and back is None:
                _,donor,entry=found
                borrowed={'lane':item['id'],'donor':donor['id'],'donor_tunnel':entry['tunnel'],'reason':BORROWED}
                continue
            else:code=WAIT
        blocked.append({'lane':item['id'],'code':code})
    return {'borrow':borrowed,'return':back[1] if back else None,'return_reason':back[2] if back else None,'blocked':blocked}
