# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group D: the GL firmware (a12-70, owner 22.11.2026; catalogue the internal design notes,
contract the internal design notes). Lua twin: lua/ext_gl.lua (shared cases router/tests/ext2_cases.json).

Only REPORTS, never switches. Inputs of a 'pass' event (status = the monitor status of that pass):
  D1 GL-WORKER-BUSY-LONG       GL's own scripts (rtp2 / tunnel switch) busy >= BUSY_LONG s in a row: status.code or
                               status.native_failover.code VENDOR-WORKER-BUSY, or status.ext_inputs.vendor_busy; a busy spell
                               started by OUR transaction (ext_inputs.ours_busy) is not counted;
  D2 GL-OVPN-LOGIN-STORM       the GL OpenVPN client repeats its login: growth of ext_inputs.gl_auth_total (AUTH_FAILED lines of
                               GL ovpnclient in the system log) >= STORM_N within STORM_WINDOW s, plus the product's lane hold
                               OVPN-AUTH-CLIENT-HELD (VPN-SRV-071) in status.events; refusals right after OUR change: OURS_ALLOW
                               of them are ours;
  D3 GL-RULES-REWRITTEN        firewall reloads (growth of ext_inputs.fw_reload_total) or a foreign route_policy order
                               (ext_inputs.policy_foreign turning true) NOT within OUR_GRACE s of our own write
                               (ext_inputs.our_write_t): >= REWRITE_MIN within an hour;
  D4 GL-SCRIPTS-CHANGED        the hash of the GL scripts (ext_inputs.gl_hash) differs from the first one seen; the firmware
                               version (ext_inputs.firmware) changed too = a firmware update; shown HASH_SHOW s;
  D5 GL-SETTINGS-CHANGED-OUTSIDE VPN settings changed outside the product: PAIR-EXTERNAL-CONFIG-CHANGE / PAIR-OUTSIDE-CHANGE-*
                               in status.events, a profile change of status.vendor_observation.events, ext_inputs.config_change_t,
                               never within OUR_GRACE s of our own write;
  D6 GL-RPC-OVERLOADED         rpcd/ubus calls of the product time out: growth of ext_inputs.rpc_total / rpc_timeout_total,
                               >= RPC_MIN timeouts in RPC_WINDOW s and at least half of the calls.
State: fixed-size rings only (caps below)."""
import ext2_lib as L

GROUP='D';NAME='gl'
BUSY_LONG=600;BUSY_HIGH=1800;BUSY_DAY=86400;BUSY_EPISODES=3;EP_MAX=8
STORM_WINDOW=300;STORM_N=10;STORM_HIGH=30;HELD_N=5;AUTH_MAX=32;OURS_ALLOW=2
OUR_GRACE=60;OURS_MAX=8
REWRITE_WINDOW=3600;REWRITE_MIN=2;REWRITE_HIGH=4;REWRITE_MAX=16
HASH_SHOW=7*86400
CFG_WINDOW=86400;CFG_MEDIUM=2;CFG_HIGH=4;CFG_MAX=16
RPC_WINDOW=600;RPC_MIN=3;RPC_HIGH=6;RPC_MAX=16
OUTSIDE_CODES=('PAIR-EXTERNAL-CONFIG-CHANGE','PAIR-OUTSIDE-CHANGE-ADOPTED','PAIR-OUTSIDE-CHANGE-HELD')
HELD_CODE='OVPN-AUTH-CLIENT-HELD';BUSY_CODE='VENDOR-WORKER-BUSY'
BUSY='GL-WORKER-BUSY-LONG';STORM='GL-OVPN-LOGIN-STORM';REWRITE='GL-RULES-REWRITTEN';SCRIPTS='GL-SCRIPTS-CHANGED'
OUTSIDE='GL-SETTINGS-CHANGED-OUTSIDE';RPC='GL-RPC-OVERLOADED'
PATTERNS=(BUSY,STORM,REWRITE,SCRIPTS,OUTSIDE,RPC)
CODES=L.make_codes({
    BUSY:('070','Вероятно, скрипты прошивки GL надолго заняты','The GL firmware scripts are likely busy for a long time'),
    STORM:('071','Вероятно, клиент OpenVPN прошивки GL повторяет вход без остановки','The GL firmware OpenVPN client likely repeats its login non-stop'),
    REWRITE:('072','Вероятно, прошивка GL переписывает правила маршрутизации','The GL firmware likely rewrites the routing rules'),
    SCRIPTS:('073','Скрипты прошивки GL изменились (вероятно, обновление прошивки)','The GL firmware scripts changed (likely a firmware update)'),
    OUTSIDE:('074','Вероятно, настройки VPN меняются снаружи (приложение или облако GL)','VPN settings are likely changed from outside (GL app or cloud)'),
    RPC:('075','Вероятно, служба управления роутером перегружена','The router management service is likely overloaded'),
})
TEXTS={
    BUSY:('Скрипты прошивки GL заняты уже {busy_min} мин подряд (долгих периодов за сутки: {episodes}). Пока они заняты, переключить канал нельзя. Вероятно, прошивка выполняет долгую задачу или зависла: это прошивка, а не продукт.',
          'The GL firmware scripts have been busy for {busy_min} min in a row (long spells in a day: {episodes}). While they are busy the channel cannot be switched. The firmware is likely running a long task or stuck: this is the firmware, not the product.',
          'Auto ждёт, когда скрипты GL освободятся, и ничего не ломает. Если так часто: перезагрузите роутер, обновите прошивку GL или напишите в поддержку GL.',
          'Auto waits until the GL scripts are free and breaks nothing. If this is frequent: reboot the router, update the GL firmware or contact GL support.'),
    STORM:('Клиент OpenVPN прошивки GL получил отказ во входе {fails} раз за {window_min} мин (примерно раз в {gap_s} с; удержаний продуктом: {held}). Вероятно, так быстро повторяет вход сама прошивка; провайдер может временно заблокировать аккаунт.',
           'The GL firmware OpenVPN client got {fails} login refusals in {window_min} min (about one every {gap_s} s; product holds: {held}). The firmware itself likely repeats the login this fast; the provider may lock the account for a while.',
           'Auto не добавляет свои входы, пока идёт шторм. Проверьте логин и пароль OpenVPN в настройках провайдера, отключите лишние профили OpenVPN в интерфейсе GL.',
           'Auto adds no logins of its own during the storm. Check the OpenVPN login and password at the provider, turn off unused OpenVPN profiles in the GL interface.'),
    REWRITE:('Прошивка GL перезагрузила брандмауэр или поменяла порядок правил маршрутизации {rewrites} раз за {window_min} мин без участия продукта. Вероятно, это делает прошивка (её служба VPN или правила), и продукт восстанавливает свои правила после неё.',
             'The GL firmware reloaded the firewall or reordered the routing rules {rewrites} times in {window_min} min without the product. The firmware (its VPN service or rules) likely does it, and the product restores its rules after it.',
             'Auto восстанавливает свои правила. Не меняйте VPN-политики в интерфейсе GL, пока работает Auto; если повторяется, обновите прошивку GL.',
             'Auto restores its rules. Do not change VPN policies in the GL interface while Auto runs; if it repeats, update the GL firmware.'),
    SCRIPTS:('Хэш скриптов прошивки GL изменился (версия прошивки изменилась: {firmware_changed}). Вероятно, прошивку обновили: продукт проверял старые скрипты.',
             'The hash of the GL firmware scripts changed (firmware version changed: {firmware_changed}). The firmware was likely updated: the product was checked against the old scripts.',
             'Продукт продолжает работать с проверками готовности. Проверьте, что версия прошивки поддерживается (README), и при сбоях переустановите продукт.',
             'The product keeps running with its readiness checks. Check that the firmware version is supported (README) and reinstall the product if something fails.'),
    OUTSIDE:('Настройки VPN изменились снаружи продукта {changes} раз за сутки. Вероятно, их меняет приложение GL, облако GL (GoodCloud) или кто-то в интерфейсе GL.',
             'VPN settings changed outside the product {changes} times in a day. The GL app, the GL cloud (GoodCloud) or someone in the GL interface likely changes them.',
             'Auto принимает или удерживает такие изменения по своим правилам. Отключите управление VPN из облака GL и приложения, если не пользуетесь им.',
             'Auto adopts or holds such changes by its rules. Turn off VPN control from the GL cloud and app if you do not use it.'),
    RPC:('Служба управления роутером (rpcd/ubus) не ответила {timeouts} раз из {calls} запросов за 10 мин. Вероятно, роутер перегружен другими службами или прошивкой.',
         'The router management service (rpcd/ubus) did not answer {timeouts} of {calls} calls in 10 min. The router is likely overloaded by other services or the firmware.',
         'Auto повторяет запросы позже. Закройте лишние вкладки интерфейса GL, отключите ненужные службы, перезагрузите роутер.',
         'Auto retries later. Close extra GL interface tabs, turn off unneeded services, reboot the router.'),
}


def new_state():
    return {'seen':0,'busy_since':None,'eps':[],'auth':[],'held':[],'auth_total':None,'ours':[],'rewrites':[],'fw_total':None,
            'policy_foreign':False,'hash':None,'hash_fw':None,'changed':None,'cfg':[],'cfg_last':None,'rpc':[],'rpc_total':None,
            'rpc_to_total':None,'our_last':None,'vo_seen':0}


def _pass(s,t,status):
    status=L.obj(status);inp=L.obj(status.get('ext_inputs'))
    ours=L.num(inp.get('our_write_t'))
    if ours is not None and ours!=s['our_last']:s['our_last']=ours;L.push(s['ours'],ours,OURS_MAX)
    codes=L.new_codes(s,status)
    # D1
    busy=(status.get('code')==BUSY_CODE or L.obj(status.get('native_failover')).get('code')==BUSY_CODE or inp.get('vendor_busy') is True)
    if busy and inp.get('ours_busy') is not True:
        if s['busy_since'] is None:s['busy_since']=t
    elif s['busy_since'] is not None:
        if t-s['busy_since']>=BUSY_LONG:L.push(s['eps'],[s['busy_since'],t],EP_MAX)
        s['busy_since']=None
    # D2
    d=L.delta(s,'auth_total',inp.get('gl_auth_total'))
    if d>0 and L.near(t,s['ours'],OUR_GRACE):d=max(0,d-OURS_ALLOW)
    if d>0:L.push(s['auth'],[t,d],AUTH_MAX)
    for ct,code in codes:
        if code==HELD_CODE:L.push(s['held'],ct,AUTH_MAX)
        if code in OUTSIDE_CODES:L.push(s['cfg'],ct,CFG_MAX)
    # D3
    if L.delta(s,'fw_total',inp.get('fw_reload_total'))>0:L.push(s['rewrites'],t,REWRITE_MAX)
    pf=inp.get('policy_foreign') is True
    if pf and not s['policy_foreign']:L.push(s['rewrites'],t,REWRITE_MAX)
    s['policy_foreign']=pf
    # D4
    h=inp.get('gl_hash');fw=inp.get('firmware') if isinstance(inp.get('firmware'),str) else None
    if isinstance(h,str) and h:
        if s['hash'] is None:s['hash']=h;s['hash_fw']=fw
        elif h==s['hash']:s['changed']=None
        elif s['changed'] is None:s['changed']=[t,1 if fw!=s['hash_fw'] else 0]
        elif t-s['changed'][0]>=HASH_SHOW:s['hash']=h;s['hash_fw']=fw;s['changed']=None
    # D5
    cfg=L.num(inp.get('config_change_t'))
    if cfg is not None and cfg!=s['cfg_last']:s['cfg_last']=cfg;L.push(s['cfg'],cfg,CFG_MAX)
    vo=L.obj(status.get('vendor_observation')).get('events')
    if isinstance(vo,list):
        for e in vo[-CFG_MAX:]:
            et=L.num(L.obj(e).get('time'))
            if et is not None and et>s['vo_seen'] and L.obj(e).get('previous_profile') is not None:
                s['vo_seen']=et;L.push(s['cfg'],et,CFG_MAX)
    # D6
    calls=L.delta(s,'rpc_total',inp.get('rpc_total'));tos=L.delta(s,'rpc_to_total',inp.get('rpc_timeout_total'))
    if calls>0 or tos>0:L.push(s['rpc'],[t,calls,tos],RPC_MAX)


def observe(state,event):
    e=L.obj(event);t=L.num(e.get('t'))
    if e.get('kind')=='pass' and t is not None:_pass(state,t,e.get('status'))


def detect(state,now):
    s=state;out=[]
    def add(alias,conf,since,ev,subject=None,servers=()):
        out.append(L.finding(GROUP,CODES,alias,conf,since,subject,ev,servers,TEXTS))
    # D1
    cur=now-s['busy_since'] if s['busy_since'] is not None else 0
    eps=[e for e in s['eps'] if 0<=now-e[1]<BUSY_DAY]
    n=len(eps)+(1 if cur>=BUSY_LONG else 0)
    conf=2 if cur>=BUSY_HIGH else (1 if cur>=BUSY_LONG or n>=BUSY_EPISODES else None)
    if conf is not None:
        since=s['busy_since'] if cur>=BUSY_LONG else eps[0][0]
        add(BUSY,conf,since,{'busy_min':cur//60,'episodes':n})
    # D2
    rows=[r for r in s['auth'] if 0<=now-r[0]<STORM_WINDOW]
    fails=sum(r[1] for r in rows);held=len([x for x in s['held'] if 0<=now-x<REWRITE_WINDOW])
    conf=2 if fails>=STORM_HIGH else (1 if fails>=STORM_N or (held>0 and fails>=HELD_N) else None)
    if conf is not None:
        add(STORM,conf,rows[0][0],{'fails':fails,'window_min':STORM_WINDOW//60,'gap_s':STORM_WINDOW//fails,'held':held})
    # D3
    rw=[x for x in s['rewrites'] if 0<=now-x<REWRITE_WINDOW and not L.near(x,s['ours'],OUR_GRACE)]
    if len(rw)>=REWRITE_MIN:add(REWRITE,2 if len(rw)>=REWRITE_HIGH else 1,rw[0],{'rewrites':len(rw),'window_min':REWRITE_WINDOW//60})
    # D4
    c=s['changed']
    if c is not None and 0<=now-c[0]<HASH_SHOW:add(SCRIPTS,2 if c[1] else 1,c[0],{'firmware_changed':c[1]})
    # D5
    cf=sorted(x for x in s['cfg'] if 0<=now-x<CFG_WINDOW and not L.near(x,s['ours'],OUR_GRACE))
    if cf:add(OUTSIDE,2 if len(cf)>=CFG_HIGH else (1 if len(cf)>=CFG_MEDIUM else 0),cf[0],{'changes':len(cf)})
    # D6
    rr=[r for r in s['rpc'] if 0<=now-r[0]<RPC_WINDOW]
    calls=sum(r[1] for r in rr);tos=sum(r[2] for r in rr)
    if tos>=RPC_MIN and tos*2>=max(calls,tos):
        add(RPC,2 if tos>=RPC_HIGH else 1,rr[0][0],{'timeouts':tos,'calls':max(calls,tos)})
    return out
