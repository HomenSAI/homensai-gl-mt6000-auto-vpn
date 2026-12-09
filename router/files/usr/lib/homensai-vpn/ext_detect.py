# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины» framework (owner 22.11.2026 14:05 / 14:12 / 14:15 / 14:17 / 14:30): the registry of group modules, the
slider «Проверка провайдера» (setting provider_check), the one-shot check, the resident passive watch, the findings with their
start / history, Telegram texts. Contract for the group modules: the internal design notes. Target version -71.

Modes (STEPS, a data table the owner may change): manual - only the button; week / day / 6h / 1h - the scheduled ACTIVE
one-shot check at that interval (day / week at the quiet hour: the hour of least use from the traffic history, else 04:00
local; 1h returns to day after REVERT_1H s: VPN-EXT-008); inf - the PASSIVE resident watch (no extra login: `pass` events of
every monitor pass into the group modules, fixed-size states) + the active check once a day. The one-shot check: at most
CHECK_MAX attempts, ONE at a time (never more than one extra session), OpenVPN logins CHECK_GAP s apart, skipped at a full
account, during an AUTH pause or without the WAN link; codes EXT-CHECK-STARTED / EXT-CHECK-FINISHED (VPN-EXT-006 / 007);
then a report (the last CHECK_KEEP kept in RAM) and nothing stays running. Every finding says «вероятно» / «likely» with
its evidence numbers; nothing here switches anything.
Lua twin: lua/ext_detect.lua (the same names and texts; shared cases router/tests/ext_provider_cases.json 'framework'); there the
one-shot check runs as a child process (`lua ext_detect.lua check <request>`), never blocking the monitor loop.
"""
import importlib
import json
import re
import time

FILE='ext-causes.json'
PERSIST_FILE='ext-mode.json'  # the stored step and since when (the 48 h deadline of «Каждый час» survives a reboot)
DELTA='ext-uci-delta'         # private uci change directory of the 1h -> day revert (never another writer's staged changes)
REVERT_RETRY=300
IFACE={'openvpn':re.compile(r'ovpnclient[0-9]{1,4}'),'wireguard':re.compile(r'wgclient[0-9]{1,4}')}
RUNTIME='/var/run/homensai-vpn'
REQUEST='ext-check.request'
REGISTRY=('ext_provider','ext_isp','ext_devices','ext_sites','ext_gl','ext_router','ext_uplink','ext_provider2')
# step -> (interval s or None = only the button, passive resident watch)
STEPS={'manual':(None,False),'week':(7*86400,False),'day':(86400,False),'6h':(6*3600,False),'1h':(3600,False),'inf':(86400,True)}
STEP_ORDER=('manual','week','day','6h','1h','inf')
QUIET_DEFAULT=4        # 04:00 local when the traffic history gives no quiet hour
REVERT_1H=48*3600      # owner 14:30: «Каждый час» returns to «Раз в день» after 48 h
CHECK_MAX=6;CHECK_PER_PROTOCOL=3;CHECK_GAP=30;CHECK_WG_GAP=5;CHECK_TIMEOUT=300
CHECK_KEEP=3;HISTORY_MAX=8;NOTICE_EVERY=86400
HOSTS_DEFAULT=2
STARTED='EXT-CHECK-STARTED';FINISHED='EXT-CHECK-FINISHED';REVERTED='EXT-CHECK-HOURLY-REVERTED'
TOO_SOON='EXT-CHECK-TOO-SOON'  # a12-71 Nano 401d17f7 X3: the server-side limit of rpc ext_check_start (rpcd + agent.py)
REQUEST_GAP=600;REQUEST_STAMP='ext-check.last'
REQUEST_FAILED='EXT-CHECK-REQUEST-FAILED'  # agent.py --ext-check-start could not write the request file
# Codex 22.11 M1: the OpenVPN step runs server_pick's pre-switch check (a12-69: local profile + switch gates, NO session, NO
# network login), so its exit 0 is 'precheck_ok', never 'ok' («login accepted»). The detectors that need a real login result
# (ext_provider CHECK_VERDICTS, ext_isp, ext_provider2 REACH) list their verdicts explicitly and ignore it.
PRECHECK_OK='precheck_ok'
NO_WAN='NO-WAN'                            # the check is skipped: no uplink holds the default route
WAN_LOST='EXT-CHECK-WAN-LOST'              # Nano a17bf2d4 #3: the WAN fell during the check (per step or at the end): never A5
# Codex 22.11 M2: the explicit failure contract of the one-shot check. START_FAILED: the child / thread never started (no login
# was made) -> the accepted button request is restored and last_check kept, retried after START_RETRY s (never every pass).
# CHILD_FAILED: it started and ended without a report (timeout, exit code, an exception) -> a failure record in the checks ring
# with the code, last_check stays at the start (no automatic repeat of possible logins) and the rpc limit stamp REQUEST_STAMP
# is removed, so the button may start a new check at once (VPN-EXT-009 never blocks the retry of a lost check).
START_FAILED='EXT-CHECK-START-FAILED';CHILD_FAILED='EXT-CHECK-CHILD-FAILED';START_RETRY=60
AREA='VPN-EXT-';NUMERIC='005-016-'
_CODES={STARTED:('006','Проверка внешних причин запущена','The external causes check started'),
        FINISHED:('007','Проверка внешних причин завершена','The external causes check finished'),
        REVERTED:('008','Проверка «каждый час» вернулась к «раз в день»','The hourly check returned to daily'),
        TOO_SOON:('009','Проверка провайдера уже запрашивалась недавно','The provider check was requested recently'),
        REQUEST_FAILED:('010','Запрос проверки провайдера не записан','The provider check request was not saved'),
        NO_WAN:('011','Проверка провайдера пропущена: нет интернета (WAN)','The provider check was skipped: no Internet (WAN)'),
        WAN_LOST:('012','WAN пропал во время проверки','The WAN was lost during the check'),
        START_FAILED:('013','Проверка провайдера не запустилась, повтор через минуту','The provider check did not start, retried in a minute'),
        CHILD_FAILED:('014','Проверка провайдера оборвалась без отчёта, её можно запустить снова','The provider check ended without a report, it can be started again')}
CODES={code:(AREA+n,NUMERIC+n,ru,en) for code,(n,ru,en) in _CODES.items()}
_HOST=re.compile(r'[A-Za-z0-9][A-Za-z0-9.:_-]{0,252}')
_NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._:+-]{0,39}')
_CONF={'low':('низкая','low'),'medium':('средняя','medium'),'high':('высокая','high')}


def _int(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and 0<=v<2**53 else None


def name_of(v):
    return v if isinstance(v,str) and _NAME.fullmatch(v) else None


def mode_of(v):
    """The setting provider_check -> a STEPS key; anything else 'manual' (DEFAULT)."""
    return v if isinstance(v,str) and v in STEPS else 'manual'


_MODULES=None


def modules():
    """The installed group modules of REGISTRY, in order (a missing module is skipped); looked up once per process (no file
    system search on every monitor pass)."""
    global _MODULES
    if _MODULES is None:
        out=[]
        for name in REGISTRY:
            try:out.append(importlib.import_module(name))
            except ImportError:continue
        _MODULES=tuple(out)
    return _MODULES


def new_state():
    return {'groups':{},'since':{},'subject':{},'notified':{},'history':[],'checks':[],'last_check':None,'mode':'manual','mode_since':None,'running':False}


def load(text):
    """The persisted part (RAM file): notified, history, checks, last_check, mode, mode_since; the group states start fresh."""
    st=new_state()
    try:raw=json.loads(text) if isinstance(text,str) else None
    except ValueError:raw=None
    if not isinstance(raw,dict):return st
    if isinstance(raw.get('notified'),dict):st['notified']={k:raw['notified'][k] for k in sorted(raw['notified']) if isinstance(k,str) and _int(raw['notified'][k]) is not None}
    if isinstance(raw.get('history'),list):st['history']=[h for h in raw['history'] if isinstance(h,dict) and isinstance(h.get('pattern'),str) and _int(h.get('since')) is not None][-HISTORY_MAX:]
    if isinstance(raw.get('checks'),list):st['checks']=[c for c in raw['checks'] if isinstance(c,dict) and _int(c.get('started')) is not None][-CHECK_KEEP:]
    st['last_check']=_int(raw.get('last_check'));st['mode']=mode_of(raw.get('mode'));st['mode_since']=_int(raw.get('mode_since'))
    return st


def load_persist(state,text):
    """The persisted step (PERSIST_FILE, flash, written only when the step changes): mode + mode_since override the RAM copy."""
    try:raw=json.loads(text) if isinstance(text,str) else None
    except ValueError:raw=None
    if isinstance(raw,dict) and raw.get('mode') in STEPS and _int(raw.get('mode_since')) is not None:
        state['mode']=raw['mode'];state['mode_since']=raw['mode_since']
    return state


def encode_persist(state):
    return json.dumps({'mode':state['mode'],'mode_since':state['mode_since']},sort_keys=True,separators=(',',':'))


def revert_steps(delta):
    """The uci argv of the 1h -> day revert (the page then shows «Раз в день», and it survives a reboot)."""
    return [['uci','-q','-t',delta,'set','homensai_vpn.main.provider_check=day'],['uci','-q','-t',delta,'commit','homensai_vpn']]


def device_of(uci,tunnel_id,protocol):
    """The GL interface (wgclientN / ovpnclientN) of a tunnel when server_pick published none (shared cases 'device_of'):
    route_policy 'via' of the rule with this tunnel_id, else the network section of that kind whose config is the rule's current
    server (<group>_<client_id> / peer_<peer_id>), else the only network section of that kind, else None."""
    if protocol not in IFACE or _int(tunnel_id) is None or not isinstance(uci,dict):return None
    want=None
    rules=uci.get('route_policy') if isinstance(uci.get('route_policy'),dict) else {}
    for name in sorted(rules):
        s=rules[name]
        if not isinstance(s,dict) or s.get('tunnel_id')!=str(tunnel_id) or s.get('via_type')!=protocol:continue
        if isinstance(s.get('via'),str) and IFACE[protocol].fullmatch(s['via']):return s['via']
        cur=s.get('client_id' if protocol=='openvpn' else 'peer_id')
        if isinstance(cur,str) and cur.isdigit():want=('%s_%s'%(s.get('group_id'),cur)) if protocol=='openvpn' else 'peer_'+cur
        break
    net=uci.get('network') if isinstance(uci.get('network'),dict) else {}
    kind=[n for n in sorted(net) if IFACE[protocol].fullmatch(n) and isinstance(net[n],dict)]
    for n in kind:
        if want is not None and net[n].get('config')==want:return n
    return kind[0] if len(kind)==1 else None


def encode(state):
    keep={k:state[k] for k in ('notified','history','checks','last_check','mode','mode_since')}
    return json.dumps(keep,sort_keys=True,separators=(',',':'),ensure_ascii=False)


def quiet_hour(hourly):
    """The hour 0..23 of least use from a 24-value traffic history (bytes or samples per local hour), else QUIET_DEFAULT."""
    if not isinstance(hourly,list) or len(hourly)!=24 or not all(_int(x) is not None for x in hourly) or not any(hourly):return QUIET_DEFAULT
    return min(range(24),key=lambda h:(hourly[h],(h-QUIET_DEFAULT)%24))


def effective_mode(state,mode,now):
    """(mode, revert_at, reverted): 1h older than REVERT_1H s since it was first seen becomes day (VPN-EXT-008)."""
    mode=mode_of(mode)
    if mode!='1h':return mode,None,False
    since=state['mode_since'] if state['mode']=='1h' and state['mode_since'] is not None else now
    if now-since>=REVERT_1H:return 'day',None,True
    return mode,since+REVERT_1H,False


def note_mode(state,mode,now):
    """Remembers when the stored step changed (the 48 h of «Каждый час» count from here)."""
    mode=mode_of(mode)
    if state['mode']!=mode or state['mode_since'] is None:
        state['mode']=mode;state['mode_since']=int(now);return True
    return False


def due(state,mode,now,local_hour,quiet):
    """True when the scheduled active check of this step is due now. day / week / inf: at the quiet hour once the interval
    (minus one hour of slack) passed; 6h / 1h: when the interval passed. manual: never."""
    interval,_=STEPS[mode_of(mode)]
    if interval is None or state['running']:return False
    last=state['last_check']
    if interval>=86400:return local_hour==quiet and (last is None or now-last>=interval-3600)
    return last is None or now-last>=interval


def next_check(state,mode,now,local_hour,quiet):
    """The time of the next scheduled check (for the page), or None: the FIRST moment >= now at which due() holds (Codex
    22.11 L1: the old formula moved the current hour's offset onto a base in another day and could show a time earlier than
    due() allows, e.g. last 04:50, quiet 04 -> «03:00 tomorrow»). day / week / inf: the first local quiet hour whose window
    [start, start+3600) reaches the earliest allowed moment last+interval-3600 (whole-hour local offsets, as due() reads the
    local hour); without the local hour: that earliest moment."""
    interval,_=STEPS[mode_of(mode)]
    if interval is None:return None
    last=state['last_check']
    if interval<86400:return now if last is None else max(now,last+interval)
    earliest=now if last is None else max(now,last+interval-3600)
    if local_hour is None:return earliest
    start=now-now%3600+((quiet-local_hour)%24)*3600  # the start of the first quiet hour at or after the current hour
    while start+3600<=earliest:start+=86400
    return max(start,earliest)


def skip_reason(picked,wan_ok,budget):
    """Why the active check must not run now, or None: the account limit is full, the AUTH pause is active, no WAN link."""
    if wan_ok is not True:return NO_WAN
    if isinstance(picked,dict) and isinstance(picked.get('account_limit'),dict):return 'ACCOUNT-SESSION-LIMIT-SUSPECTED'
    if _budget_full(budget):return 'ACCOUNT-SESSION-BUDGET-FULL'
    return None


def account_of(picked):
    for a in (picked or {}).get('accounts') or [] if isinstance(picked,dict) else []:
        if isinstance(a,dict) and _int(a.get('openvpn')) and a['openvpn']>0:return a
    return None


def _budget_full(budget):
    return isinstance(budget,dict) and _int(budget.get('used')) is not None and _int(budget.get('limit')) is not None and budget['used']+1>budget['limit']


def check_plan(health,picked,now,budget=None):
    """The bounded plan (shared cases 'check_plan'): at most CHECK_PER_PROTOCOL servers (distinct hosts) per protocol from the
    published candidates, CHECK_MAX attempts in total, ONE at a time (never more than one extra session), WireGuard probes
    CHECK_WG_GAP s apart first, then OpenVPN logins CHECK_GAP s apart. Servers with server_health evidence go first (the check
    confirms them), then the rest by profile. No free account session -> no step (ACCOUNT-SESSION-BUDGET-FULL).
    -> {'code','started','steps':[{'n','kind','tunnel_id','profile','host','provider','at'}],'skipped'}"""
    plan={'code':STARTED,'started':now,'steps':[],'skipped':None}
    if _budget_full(budget):
        plan['skipped']='ACCOUNT-SESSION-BUDGET-FULL';return plan
    servers=health.get('servers') if isinstance(health,dict) and isinstance(health.get('servers'),dict) else {}
    pools={'wireguard':[],'openvpn':[]}
    for row in (picked or {}).get('tunnels') or [] if isinstance(picked,dict) else []:
        if not isinstance(row,dict) or row.get('protocol') not in pools or _int(row.get('tunnel_id')) is None:continue
        for c in row.get('candidates') or []:
            if not isinstance(c,dict) or not isinstance(c.get('profile'),str) or not _HOST.fullmatch(c['profile']):continue
            host=c.get('endpoint') if isinstance(c.get('endpoint'),str) and _HOST.fullmatch(c['endpoint']) else None
            e=servers.get('%d:%s'%(row['tunnel_id'],c['profile']))
            marked=1 if isinstance(e,dict) and e.get('evidence') else 0
            pools[row['protocol']].append((1-marked,c['profile'],row['tunnel_id'],host or '',name_of(row.get('provider')) or ''))
    at=0;n=0
    for kind,gap in (('wireguard',CHECK_WG_GAP),('openvpn',CHECK_GAP)):
        seen=[]
        for _,profile,tid,host,prov in sorted(pools[kind]):
            if len(seen)>=CHECK_PER_PROTOCOL or n>=CHECK_MAX:break
            if (host or profile) in seen:continue
            seen.append(host or profile)
            if n:at+=gap
            n+=1
            plan['steps'].append({'n':n,'kind':kind,'tunnel_id':tid,'profile':profile,'host':host or None,'provider':prov or None,'at':at})
    return plan




def merge(state,findings,now):
    """Keeps the start of every active pattern (state['since']); a pattern that ended goes to the history ring.
    -> (findings with 'since', the patterns that became active now)."""
    active={f['pattern']:f for f in findings}
    for p in sorted(state['since']):
        if p not in active:
            state['history']=(state['history']+[{'pattern':p,'subject':state['subject'].get(p),'since':state['since'][p],'until':now}])[-HISTORY_MAX:]
            del state['since'][p];state['subject'].pop(p,None)
    new=[]
    out=[]
    for f in findings:
        p=f['pattern']
        if p not in state['since']:state['since'][p]=f['since'];new.append(p)
        state['subject'][p]=f.get('subject')
        out.append(dict(f,since=state['since'][p]))
    return out,new


def watch_pass(state,event):
    """The resident watch: one `pass` event into every group module (fixed-size states), then detect. -> findings."""
    found=[]
    for m in modules():
        st=state['groups'].get(m.NAME)
        if st is None:st=state['groups'][m.NAME]=m.new_state()
        try:
            m.observe(st,event);found+=m.detect(st,event['t'])
        except Exception:continue
    return found


def code_line(code,lang,db=None,numeric=None,title=None):
    if code in CODES:db,numeric,ru,en=CODES[code];title=ru if lang=='ru' else en
    return '%s (%s) %s — %s'%(db,numeric,code,title)


def _title(f,lang):
    for m in modules():
        if f['pattern'] in getattr(m,'CODES',{}):
            c=m.CODES[f['pattern']];return c[2] if lang=='ru' else c[3]
    return f['pattern']


def evidence_text(f,lang):
    ev=f.get('evidence') or {}
    parts=['%s %s'%(k,ev[k]) for k in sorted(ev) if ev[k] is not None]
    return ('Улики: ' if lang=='ru' else 'Evidence: ')+', '.join(parts)+('; уверенность ' if lang=='ru' else '; confidence ')+_CONF.get(f.get('confidence'),('?','?'))[0 if lang=='ru' else 1]


def telegram_text(f,lang=None):
    """One finding: code + numeric code + decoding, the subject, what / why, the evidence, what Auto does / what you can do."""
    def block(l):
        ru=l=='ru'
        lines=[code_line(f['pattern'],l,f['db'],f['numeric'],_title(f,l)),
               ('У вашего VPN-провайдера (%s), вероятно, проблема:' if ru else 'Your VPN provider (%s) likely has a problem:')%(f.get('subject') or ('VPN-провайдер' if ru else 'VPN provider'))
               if f.get('group')=='A' else ('Вероятно, внешняя причина:' if ru else 'Likely an external cause:'),
               (f.get('explain') or {}).get(l,''),evidence_text(f,l)]
        if f.get('servers'):lines.append(('Серверы: ' if ru else 'Servers: ')+', '.join(f['servers']))
        lines.append((f.get('advice') or {}).get(l,''))
        return '\n'.join(x for x in lines if x)
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def notice_due(state,f,now):
    """Telegram at most once per NOTICE_EVERY s per pattern."""
    t=state['notified'].get(f['pattern'])
    return t is None or not 0<=now-t<NOTICE_EVERY


def log_line(f):
    return 'ext-causes: %s; subject %s; since %d; %s'%(code_line(f['pattern'],'en',f['db'],f['numeric'],_title(f,'en')),f.get('subject') or '?',f['since'],evidence_text(f,'en'))


def check_report(plan,results,now,wan_ok=True):
    """Feeds the results ([{'n','verdict','t'}]) of a plan as `check_result` events into FRESH states of every group module,
    then detect (the same pattern logic and codes as the watch). -> the report."""
    steps={s['n']:s for s in plan.get('steps') or [] if isinstance(s,dict) and _int(s.get('n')) is not None}
    rows=[];found=[]
    states={m.NAME:(m,m.new_state()) for m in modules()}
    for r in results if isinstance(results,list) else []:
        if not isinstance(r,dict) or r.get('n') not in steps or _int(r.get('t')) is None or not isinstance(r.get('verdict'),str):continue
        s=steps[r['n']]
        rows.append({'n':s['n'],'kind':s['kind'],'profile':s['profile'],'host':s['host'],'verdict':r['verdict']})
        for name in sorted(states):
            m,st=states[name]
            try:m.observe(st,{'kind':'check_result','t':r['t'],'step':s,'verdict':r['verdict'],'budget':plan.get('budget'),'wan_ok':wan_ok is not False})
            except Exception:continue
    for name in sorted(states):
        m,st=states[name]
        try:found+=m.detect(st,now)
        except Exception:continue
    report={'code':FINISHED,'started':plan.get('started'),'finished':now,'attempts':len(rows),'results':rows,
            'active':[{'pattern':f['pattern'],'db':f['db'],'numeric':f['numeric'],'provider':f.get('subject'),'confidence':f['confidence'],
                       'evidence':f['evidence'],'servers':f.get('servers') or []} for f in found],
            'skipped':plan.get('skipped')}
    if wan_ok is False:  # Nano a17bf2d4 #3: the report says so with its code (no A5: the modules got wan_ok false)
        db,numeric,ru,en=CODES[WAN_LOST];report['wan_lost']={'code':WAN_LOST,'db':db,'numeric':numeric,'ru':ru,'en':en}
    return report


def check_run(state,io,plan,probe):
    """Runs a plan step by step (io['now'], io['sleep'], io['log']); probe(step) -> 'ok' | 'precheck_ok' | 'silent' | 'loaded' | 'auth_failed' |
    'no_connect' | None (no verdict). Bounded by CHECK_TIMEOUT s. The report goes to state['checks'] (ring). -> the report."""
    log=io.get('log') if callable(io.get('log')) else (lambda line:None)
    state['running']=True
    try:
        log('ext-causes: %s; steps %d; skipped %s'%(code_line(STARTED,'en'),len(plan['steps']),plan.get('skipped') or '-'))
        results=[];start=io['now']();lost=False
        def wan_down():  # False only when the io can tell (server_pick.wan_ok: unknown -> up); an error is no evidence
            try:return callable(io.get('wan_ok')) and io['wan_ok']() is False
            except Exception:return False
        for s in plan['steps']:
            if io['now']()-start>CHECK_TIMEOUT:break
            wait=start+s['at']-io['now']()
            if wait>0:io['sleep'](wait)
            try:v=probe(s)
            except Exception:v=None
            if isinstance(v,str):results.append({'n':s['n'],'verdict':v,'t':int(io['now']())})
            if wan_down():lost=True;break  # Nano a17bf2d4 #3: after every step (one `ip route`): no more logins without a WAN
        if not lost and plan['steps'] and wan_down():lost=True  # Nano 06bfd8c3 X2: and at the end of the check
        report=check_report(plan,results,int(io['now']()),not lost)
        state['checks']=(state['checks']+[report])[-CHECK_KEEP:];state['last_check']=report['finished']
        if lost:log('ext-causes: %s; after %d attempts'%(code_line(WAN_LOST,'en'),report['attempts']))
        log('ext-causes: %s; attempts %d; found %s'%(code_line(FINISHED,'en'),report['attempts'],', '.join(f['pattern'] for f in report['active']) or 'none'))
        return report
    finally:
        state['running']=False


def failure_record(code,started,now,kind):
    """Codex 22.11 M2: the checks-ring record of a check that did not start / ended without a report (code + numeric + decoding)."""
    db,numeric,ru,en=CODES[code]
    return {'code':code,'started':started,'finished':int(now),'attempts':0,'results':[],'active':[],'skipped':None,
            'failed':{'code':code,'db':db,'numeric':numeric,'ru':ru,'en':en,'kind':str(kind)[:40]}}


def view(state,mode,findings,watch,revert_at=None,next_at=None):
    """status['external_causes'] (EXT-CONTRACT.md) -> and the group-A subset is status['provider_diagnosis']."""
    return {'mode':mode,'watch':watch is True,'running':state['running'] is True,'next_check':next_at,'revert_at':revert_at,
            'active':findings,'history':list(state['history']),'checks':list(state['checks'])}


def provider_diagnosis(findings):
    return [{'provider':f.get('subject'),'pattern':f['pattern'],'db':f['db'],'numeric':f['numeric'],'since':f['since'],
             'evidence':f['evidence'],'confidence':f['confidence']} for f in findings if f.get('group')=='A']


# ---- the monitor pass (Python agent; I/O) -------------------------------------------------------------------------------
def request_reply(last_text,pending,now):
    """a12-71 (Nano 401d17f7 X3): the server-side limit of rpc ext_check_start, the same as the rpcd shell case. last_text = the
    RAM stamp REQUEST_STAMP of the last ACCEPTED request (unix time), pending = the request file still waits for the monitor.
    -> (reply, write): a pending request is not rewritten (reply ok, pending); a request within REQUEST_GAP s of the last
    accepted one is refused with VPN-EXT-009 (code + numeric + decoding + retry_after); a refused call never moves the stamp."""
    now=int(now)
    if pending:return {'ok':True,'pending':True},False
    try:last=int(str(last_text or '').strip())
    except ValueError:last=None
    if last is not None and 0<=now-last<REQUEST_GAP:
        db,num,ru,en=CODES[TOO_SOON];wait=REQUEST_GAP-(now-last)
        return {'ok':False,'code':TOO_SOON,'error_code':db,'numeric':num,'retry_after':wait,
                'message':{'ru':'%s %s (%s): %s; следующая — через %d с.'%(db,num,TOO_SOON,ru,wait),
                           'en':'%s %s (%s): %s; the next one in %d s.'%(db,num,TOO_SOON,en,wait)}},False
    return {'ok':True},True


def inputs_pass(state,status,io,now):
    """a12-71: status['ext_inputs'] while the watch is active - ext_inputs.sample(io) at most once per ext_inputs.EVERY s; the
    last sample is kept in state['inputs'] (one dict of constant size, replaced, never grown). Never raises."""
    import ext_inputs
    now=int(now);last=state.get('inputs_t')
    if not isinstance(state.get('inputs'),dict) or not isinstance(last,int) or not 0<=now-last<ext_inputs.EVERY:
        try:got=ext_inputs.sample(io) if isinstance(io,dict) else {}
        except Exception:got={}
        state['inputs']=got;state['inputs_t']=now
    status['ext_inputs']=state['inputs']
    return state['inputs']


def agent_pass(state,io,status,settings,now,probe=None,start_thread=None,local_hour=None,hourly=None):
    """One agent pass: the mode (1h -> day after 48 h, logged VPN-EXT-008), the button request (RAM file REQUEST) or the
    schedule start the one-shot check through start_thread(fn) (the agent runs it in a daemon thread: nothing stays after it),
    inf feeds the resident watch. -> status['external_causes']."""
    settings=settings if isinstance(settings,dict) else {}
    log=io.get('log') if callable(io.get('log')) else (lambda line:None)
    stored=mode_of(settings.get('provider_check'))
    if note_mode(state,stored,now) and callable(io.get('persist_write')):
        try:io['persist_write'](encode_persist(state))
        except Exception:pass
    mode,revert_at,reverted=effective_mode(state,stored,now)
    if reverted:
        # the stored step is written back to «day» (uci, the page and a reboot see it); the next pass then notes 'day'
        if state.get('reverted_logged')!=state['mode_since']:
            state['reverted_logged']=state['mode_since'];log('ext-causes: %s'%code_line(REVERTED,'en'))
        if callable(io.get('uci_revert')) and now-(state.get('revert_try') or 0)>=REVERT_RETRY:
            state['revert_try']=now
            try:io['uci_revert']()
            except Exception:pass
    picked=status.get('server_pick') if isinstance(status.get('server_pick'),dict) else None
    wan_ok=(status.get('uplink_observation') or {}).get('state')=='LINK-UP' if isinstance(status.get('uplink_observation'),dict) else None
    health=status.get('_health_state') if isinstance(status.get('_health_state'),dict) else None
    quiet=quiet_hour(hourly);hour=local_hour if isinstance(local_hour,int) else time.localtime(now).tm_hour
    requested=False
    try:requested=bool(io['read'](io['runtime']+'/'+REQUEST))
    except Exception:requested=False
    retry_ok=not isinstance(state.get('start_retry_at'),int) or now>=state['start_retry_at']
    if (requested or due(state,mode,now,hour,quiet)) and not state['running'] and retry_ok and callable(start_thread) and callable(probe):
        if requested:
            try:io['remove'](io['runtime']+'/'+REQUEST)
            except Exception:pass
        budget=account_of(picked)
        plan=check_plan(health,picked,int(now),budget)
        plan['budget']=budget
        why=skip_reason(picked,wan_ok,budget)
        if why:plan['steps']=[];plan['skipped']=why
        state['running']=True;started=int(now)
        def job():
            try:check_run(state,io,plan,probe)
            except Exception as e:  # Codex 22.11 M2: ended without a report -> the code, the retry allowed at once
                state['checks']=(state['checks']+[failure_record(CHILD_FAILED,started,io['now']() if callable(io.get('now')) else started,type(e).__name__)])[-CHECK_KEEP:]
                state['last_check']=started;state['running']=False
                log('ext-causes: %s; %s'%(code_line(CHILD_FAILED,'en'),type(e).__name__))
                try:io['remove'](io['runtime']+'/'+REQUEST_STAMP)
                except Exception:pass
        try:
            start_thread(job);state.pop('start_retry_at',None);state.pop('start_failed',None)
        except Exception as e:  # Nano 5166cb6c X2 + Codex 22.11 M2: never started -> 'running' cleared, the request kept, retried later
            state['running']=False;state['start_retry_at']=int(now)+START_RETRY
            if not state.get('start_failed'):
                state['start_failed']=True
                state['checks']=(state['checks']+[failure_record(START_FAILED,started,now,type(e).__name__)])[-CHECK_KEEP:]
                log('ext-causes: %s; %s'%(code_line(START_FAILED,'en'),type(e).__name__))
            if requested:
                try:io['write'](io['runtime']+'/'+REQUEST,'1')
                except Exception:pass
    findings=[]
    watch=STEPS[mode][1]
    if watch:
        try:inputs_pass(state,status,io.get('inputs_io'),now)
        except Exception:pass
        try:auth_recent=json.loads(io['read'](io['runtime']+'/server-pick-state.json') or '{}').get('auth_recent')
        except Exception:auth_recent=None
        found=watch_pass(state,{'kind':'pass','t':int(now),'status':status,'health':health,'picked':picked,'wan_ok':wan_ok,
                                 'auth_recent':auth_recent,'settings':settings})
        findings,new=merge(state,found,int(now))
        for f in findings:
            if f['pattern'] in new:log(log_line(f))
    else:
        state['groups']={};state['inputs']=None;state['inputs_t']=None;findings,_=merge(state,[],int(now))
    try:io['write'](io['runtime']+'/'+FILE,encode(state))
    except Exception:pass
    return view(state,mode,findings,watch,revert_at,next_check(state,mode,int(now),hour,quiet))


def probe_with(server_pick,io,tunnels_by_id,uci=None):
    """A probe(step) bound to server_pick.probe (the existing WireGuard probe handshake / OpenVPN connect test): the step's
    profile 'group_profile' -> target, verdicts mapped to the check verdicts; 'wait' / 'neighbour' / None -> no verdict."""
    def probe(step):
        tunnel=tunnels_by_id.get(step['tunnel_id'])
        if not isinstance(tunnel,dict):return None
        dev=tunnel.get('interface')
        if not (isinstance(dev,str) and len(dev)<=14 and step['kind'] in IFACE and IFACE[step['kind']].fullmatch(dev)):
            # server_pick publishes 'interface' only from route_policy 'via' (a GL name): otherwise the GL uci gives the device
            try:dev=device_of(uci() if callable(uci) else None,step['tunnel_id'],step['kind'])
            except Exception:dev=None
            if dev is None:return None
        tunnel=dict(tunnel,interface=dev,protocol=step['kind'])  # Nano 5166cb6c X1: the same as the Lua twin
        group,_,profile=str(step['profile']).rpartition('_')
        v=server_pick.probe(io,tunnel,{'group_id':group.split(':')[-1],'profile_id':profile},lock_wait=0)
        if v=='ok' and step['kind']=='openvpn':return PRECHECK_OK  # Codex 22.11 M1: the local pre-check, never a network login
        return {'ok':'ok','silent':'silent','loaded':'loaded','auth-failed':'auth_failed','tls-error':'no_connect'}.get(v)
    return probe
