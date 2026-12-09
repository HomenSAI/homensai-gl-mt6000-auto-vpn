# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Small shared helpers of the «Внешние причины» G2 group modules (ext_gl, ext_router, ext_uplink, ext_provider2; a12-70,
owner 22.11.2026, contract the internal design notes). Pure, no I/O. Lua twin: lua/ext2_lib.lua.

Rings are plain lists capped at a constant (push drops the oldest). Findings carry ints and strings only."""

CONFIDENCE=('low','medium','high')
AREA='VPN-EXT-';NUMERIC='005-016-'


def num(x):
    """An int from a JSON number (bools and non-finite values are not numbers); None otherwise."""
    if isinstance(x,bool) or not isinstance(x,(int,float)):return None
    if x!=x or x in (float('inf'),float('-inf')):return None
    return int(x//1)


def obj(x):
    return x if isinstance(x,dict) else {}


def push(ring,item,cap):
    ring.append(item)
    while len(ring)>cap:del ring[0]


def fill(text,evidence):
    for k in sorted(evidence):
        v=evidence[k]
        text=text.replace('{'+k+'}','-' if v is None else str(v))
    return text


def new_codes(state,status,cap=300):
    """[(time, code)] of status.events newer than state['seen'] (the last event time already read), oldest first."""
    out=[];seen=num(state.get('seen')) or 0;top=seen
    events=obj(status).get('events')
    if not isinstance(events,list):return out
    for e in events[-cap:]:
        if not isinstance(e,dict):continue
        t=num(e.get('time'));code=e.get('code')
        if t is None or not isinstance(code,str) or t<=seen:continue
        out.append((t,code))
        if t>top:top=t
    state['seen']=top
    return out


def delta(state,key,total):
    """The growth of a cumulative counter since the last pass (a smaller value = a restart: no growth)."""
    total=num(total)
    if total is None:return 0
    last=num(state.get(key));state[key]=total
    if last is None or total<last:return 0
    return total-last


def lower_median(values):
    v=sorted(values)
    return v[(len(v)-1)//2] if v else None


def finding(group,codes,alias,confidence,since,subject,evidence,servers,texts):
    db,numeric,_ru,_en=codes[alias]
    t=texts[alias]
    return {'group':group,'pattern':alias,'code':alias,'db':db,'numeric':numeric,'confidence':CONFIDENCE[confidence],
            'since':since,'subject':subject,'evidence':evidence,'servers':list(servers)[:8],
            'explain':{'ru':fill(t[0],evidence),'en':fill(t[1],evidence)},
            'advice':{'ru':fill(t[2],evidence),'en':fill(t[3],evidence)}}


def make_codes(table):
    return {alias:(AREA+n,NUMERIC+n,ru,en) for alias,(n,ru,en) in table.items()}


def near(t,times,grace):
    for o in times:
        if abs(t-o)<=grace:return True
    return False
