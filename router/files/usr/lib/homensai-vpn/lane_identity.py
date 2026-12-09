# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-65 F1 (C2 of the 19-21.11 marathon): a chosen lane survives GL's renumbering of its tunnel_id.

The lane id of lanes_auto is the GL tunnel_id of protocol 1 of the lane (lanes.py), and GL gives a rule a NEW tunnel_id when it
re-creates it: lanes_auto=7749 named a lane that no longer existed, the dispatcher answered 'none / not-found' 1702 times out of
1702 and said nothing. Python counterpart of lua/lane_identity.lua (shared cases router/tests/lane_identity_cases.json). Pure
logic, no I/O:
  remember()  the identity of every chosen lane that is found - the rule signature (server_pick.rule_of: what the rule sends into
              the lane), the sorted tunnel interfaces (via) and the rule kind - kept on flash by the monitor (written only when
              it changes);
  resolve()   a chosen lane that is not found is re-bound to the ONE lane (not the pair's, not chosen already) with the same
              remembered signature (two or more: the same interfaces too; still not one: no guess) - owner setting lanes_rebind,
              ON by default (option absent or '1'); the monitor rewrites lanes_auto / lanes_character / section lane_<id> in UCI
              (LANE-AUTO-REMAPPED); otherwise LANE-AUTO-NOT-FOUND;
  findings()  both codes as lane audit findings: the system log and the page journal once, Telegram once (lane_audit plumbing),
              red NOT-FOUND while the lane is missing (with the lane wizard), yellow REMAPPED for REMAP_SHOW seconds.
"""
import re

FILE='lane-identity.json'
SCHEMA=1
NOT_FOUND='LANE-AUTO-NOT-FOUND'
REMAPPED='LANE-AUTO-REMAPPED'
REMAP_SHOW=86400
MAX_LANES=8
MAX_REMAPPED=8
DELTA='lane-rebind'  # the private uci change directory under the runtime directory (never another writer's staged changes)

_HEX8=re.compile(r'[0-9a-f]{8}')
_ID=re.compile(r'[0-9]{1,9}')


def _dict(v):return v if isinstance(v,dict) else {}
def _list(v):return v if isinstance(v,list) else []
def _hex8(v):return isinstance(v,str) and _HEX8.fullmatch(v) is not None
def _num(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or v!=v or not -1e15<v<1e15:return None
    return v
def _idtext(v):
    if isinstance(v,int) and not isinstance(v,bool) and -2**53<v<2**53:return '%d'%v
    if isinstance(v,str) and _ID.fullmatch(v):return v
    return None
def _fill(text,fields):return re.sub(r'\{([A-Za-z])\}',lambda m:fields[m.group(1)],text)


def rebind_on(settings):
    """The owner setting (inventory: main.lanes_rebind = option != '0'); absent = on."""
    return _dict(settings).get('lanes_rebind') is not False


def identity(lane):
    """{signature, vias, kind} of a lanes.view lane, or None (no readable rule signature)."""
    if not isinstance(lane,dict) or not isinstance(lane.get('rule'),dict) or not _hex8(lane['rule'].get('signature')):return None
    vias=sorted(p['interface'] for p in _list(lane.get('protocols')) if isinstance(p,dict) and isinstance(p.get('interface'),str) and len(p['interface'])<=15)
    kind=lane['rule'].get('kind')
    return {'signature':lane['rule']['signature'],'vias':','.join(vias),'kind':kind if isinstance(kind,str) else None}


def _chosen(settings):
    import lane_dispatch
    return lane_dispatch.chosen(settings if isinstance(settings,dict) else {})


def _lanes(view):return _list(_dict(view).get('lanes'))


def _find(view,lane_id):
    return next((l for l in _lanes(view) if isinstance(l,dict) and _idtext(l.get('lane_id'))==lane_id),None)


def remember(memory,view,settings,now,applied=None):
    """The memory to keep: the identities of the chosen lanes found now (not the pair's), the earlier identities of the chosen lanes
    not found now, the remaps younger than REMAP_SHOW (applied: this pass's remaps {from,to,signature})."""
    memory=_dict(memory);now=_num(now) or 0
    old=_dict(memory.get('lanes'))
    lanes={}
    for lane_id in _chosen(settings):
        lane=_find(view,lane_id)
        ident=identity(lane) if lane is not None and lane.get('standard') is not True else None
        if ident:lanes[lane_id]=ident
        elif isinstance(old.get(lane_id),dict) and _hex8(old[lane_id].get('signature')):
            row=old[lane_id]
            lanes[lane_id]={'signature':row['signature'],'vias':row['vias'] if isinstance(row.get('vias'),str) else '',
                            'kind':row['kind'] if isinstance(row.get('kind'),str) else None}
    remapped=[]
    for r in _list(memory.get('remapped')):
        t=_num(r.get('time')) if isinstance(r,dict) else None
        if t is not None and 0<=now-t<REMAP_SHOW and _idtext(r.get('from')) and _idtext(r.get('to')):
            remapped.append({'from':_idtext(r['from']),'to':_idtext(r['to']),'time':t})
    for r in _list(applied):
        if isinstance(r,dict) and _idtext(r.get('from')) and _idtext(r.get('to')):remapped.append({'from':r['from'],'to':r['to'],'time':now})
    return {'schema':SCHEMA,'lanes':lanes,'remapped':remapped[-MAX_REMAPPED:]}


def _rewrite(text,mapping,characters):
    if not isinstance(text,str) or text=='':return text
    if not characters:text=text.replace(',',' ')  # lane_dispatch.chosen reads '6010,6020' too
    out=[]
    for word in text.split():
        if characters:
            if ':' in word:
                lane_id,name=word.split(':',1)
                if lane_id in mapping:word=mapping[lane_id]+':'+name
        elif word in mapping:word=mapping[word]
        out.append(word)
    return ' '.join(out)


def resolve(view,settings,memory,now=None):
    """{missing, remaps:[{from,to,signature}], rebind, lanes_auto, lanes_character} for this pass; nothing to do: the settings words
    as they are. Only with option lanes on."""
    settings=_dict(settings);memory=_dict(memory)
    out={'missing':[],'remaps':[],'rebind':rebind_on(settings),'lanes_auto':settings.get('lanes_auto'),'lanes_character':settings.get('lanes_character')}
    if settings.get('lanes') is not True:return out
    ids=_chosen(settings)
    taken=set(ids)
    known=_dict(memory.get('lanes'))
    mapping={}
    for lane_id in ids:
        if _find(view,lane_id) is not None:continue
        mem=known.get(lane_id) if isinstance(known.get(lane_id),dict) and _hex8(known[lane_id].get('signature')) else None
        pick=None
        if out['rebind'] and mem:
            same=[]
            for lane in _lanes(view):
                lid=_idtext(lane.get('lane_id')) if isinstance(lane,dict) else None
                if lid and lane.get('standard') is not True and lid not in taken:
                    ident=identity(lane)
                    if ident and ident['signature']==mem['signature']:same.append((lid,ident))
            if len(same)>1:same=[c for c in same if c[1]['vias']==mem.get('vias')]
            if len(same)==1:pick=same[0][0]
        if pick:
            taken.add(pick);mapping[lane_id]=pick
            out['remaps'].append({'from':lane_id,'to':pick,'signature':mem['signature']})
        else:out['missing'].append(lane_id)
    if out['remaps']:
        out['lanes_auto']=_rewrite(settings.get('lanes_auto'),mapping,False)
        out['lanes_character']=_rewrite(settings.get('lanes_character'),mapping,True) if settings.get('lanes_character') is not None else None
    return out


def uci_steps(plan,settings,delta):
    """The uci argv steps of the remaps (the private change directory delta: never another writer's staged changes): lanes_auto,
    lanes_character, the per-lane section lane_<from> -> lane_<to> when it exists and lane_<to> does not, commit."""
    plan=_dict(plan);settings=_dict(settings)
    if not _list(plan.get('remaps')):return []
    def uci(*args):return ['uci','-q','-t',delta]+list(args)
    lanes_auto=plan.get('lanes_auto')
    steps=[uci('set','homensai_vpn.main.lanes_auto='+(lanes_auto if isinstance(lanes_auto,str) else 'None'))]
    character=plan.get('lanes_character')
    if isinstance(character,str) and character!=settings.get('lanes_character'):
        steps.append(uci('set','homensai_vpn.main.lanes_character='+character))
    have=set()
    for row in _list(settings.get('lanes_config'))[:64]:
        lane_id=_idtext(row.get('lane_id')) if isinstance(row,dict) else None
        if lane_id:have.add(lane_id)
    for r in plan['remaps']:
        if r['from'] in have and r['to'] not in have:
            steps.append(uci('rename','homensai_vpn.lane_%s=lane_%s'%(r['from'],r['to'])));have.add(r['to'])
    steps.append(uci('commit','homensai_vpn'))
    return steps


def apply(settings,plan):
    """The settings of this pass after a committed remap (lanes_auto, lanes_character, lanes_config ids), in place."""
    if not isinstance(settings,dict):return settings
    mapping={r['from']:r['to'] for r in _list(_dict(plan).get('remaps'))}
    if not mapping:return settings
    settings['lanes_auto']=plan.get('lanes_auto')
    if isinstance(plan.get('lanes_character'),str):settings['lanes_character']=plan['lanes_character']
    rows=_list(settings.get('lanes_config'))
    present={_idtext(r.get('lane_id')) for r in rows if isinstance(r,dict) and _idtext(r.get('lane_id'))}
    for row in rows:
        lane_id=_idtext(row.get('lane_id')) if isinstance(row,dict) else None
        if lane_id and lane_id in mapping and mapping[lane_id] not in present:
            row['lane_id']=int(mapping[lane_id]);present.add(mapping[lane_id])
    return settings


def _purpose(settings,lane_id):
    import lane_free
    for row in _list(_dict(settings).get('lanes_config'))[:64]:
        if isinstance(row,dict) and _idtext(row.get('lane_id'))==lane_id:return lane_free._purpose(row.get('purpose'))
    return ''


_NF_RU='Полоса {i} из настройки Auto полос не найдена среди правил GL: GL пересоздал правило с новым номером или полоса удалена. Auto этой полосы не работает.'
_NF_EN='Lane {i} of the Auto lanes setting is not among the GL rules: GL re-created the rule with a new number or the lane was removed. Auto does not run for this lane.'
_NF_FIX_RU='Откройте мастер «Архитектура полос» и выберите полосу заново. С включённой перепривязкой продукт сам находит полосу по её правилу, если видел её раньше.'
_NF_FIX_EN="Open the 'Lanes architecture' wizard and choose the lane again. With rebinding on the product finds the lane by its rule by itself when it has seen it before."
_RM_RU='GL дал правилу полосы новый номер: {a} → {b}. Полоса найдена по своему правилу (те же цели), настройка Auto полос переписана на {b}.'
_RM_EN='GL gave the lane rule a new number: {a} -> {b}. The lane was found by its rule (the same targets); the Auto lanes setting now names {b}.'
_RM_FIX_RU='Делать ничего не нужно. Проверьте в мастере полос, что выбрана нужная полоса.'
_RM_FIX_EN='Nothing to do. Check in the lanes wizard that the right lane is chosen.'
STATE={NOT_FOUND:{'ru':'красный: Auto полосы не работает','en':'red: Auto does not run for the lane'},
       REMAPPED:{'ru':'полоса перепривязана к новому номеру правила','en':'the lane is rebound to the new rule number'}}


def _finding(lane,purpose,code,severity,fields):
    nf=code==NOT_FOUND
    return {'lane':int(lane),'purpose':purpose,'code':code,'severity':severity,'country':'','protocol':None,
            'detail_ru':_fill(_NF_RU if nf else _RM_RU,fields),'detail_en':_fill(_NF_EN if nf else _RM_EN,fields),
            'fix_ru':_NF_FIX_RU if nf else _RM_FIX_RU,'fix_en':_NF_FIX_EN if nf else _RM_FIX_EN,
            'state_ru':STATE[code]['ru'],'state_en':STATE[code]['en']}


def findings(plan,memory,settings,now):
    """The lane audit findings of this pass: red NOT-FOUND per missing chosen lane, yellow REMAPPED per remembered remap."""
    now=_num(now) or 0
    out=[_finding(lane_id,_purpose(settings,lane_id),NOT_FOUND,'red',{'i':lane_id}) for lane_id in _list(_dict(plan).get('missing'))]
    for r in _list(_dict(memory).get('remapped')):
        t=_num(r.get('time')) if isinstance(r,dict) else None
        if t is not None and 0<=now-t<REMAP_SHOW and _idtext(r.get('from')) and _idtext(r.get('to')):
            out.append(_finding(_idtext(r['to']),_purpose(settings,_idtext(r['to'])),REMAPPED,'yellow',{'a':_idtext(r['from']),'b':_idtext(r['to'])}))
    return out


def public(plan):
    """The published block status.lanes.identity."""
    plan=_dict(plan)
    return {'rebind':plan.get('rebind') is not False,'missing':list(_list(plan.get('missing'))),
            'remaps':[{'from':r['from'],'to':r['to']} for r in _list(plan.get('remaps'))],
            'deferred':list(_list(plan.get('deferred')))}  # the control lock was busy: the remap runs in the next pass


def log_line(r):
    """The system log line of a remap."""
    return '%s: lane %s -> %s (rule signature %s): lanes_auto rewritten'%(REMAPPED,r.get('from'),r.get('to'),r.get('signature'))
