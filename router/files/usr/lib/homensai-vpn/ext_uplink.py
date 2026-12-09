# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group C: the Wi-Fi uplink of a repeater (apcli0) (a12-70, owner 22.11.2026; contract
the internal design notes). Lua twin: lua/ext_uplink.lua (shared cases router/tests/ext2_cases.json). Only REPORTS.

Input: status.ext_inputs.apcli {up:bool, signal:int dBm, channel:int, auth_fail_total:int} (iwinfo apcli0 info +
the wpa_supplicant refusal counter; ext_inputs.parse_iwinfo). No apcli block = not a repeater = nothing.
  C1 UPLINK-WIFI-WEAK     the median signal of the connected passes of the last WEAK_WINDOW s <= WEAK_DBM (>= WEAK_SAMPLES
                          passes), or >= DROP_MIN disconnects (up -> down) within DROP_WINDOW s;
  C2 UPLINK-WIFI-CHANGED  the upstream router refuses our password (refusals >= AUTHF_MIN in DROP_WINDOW s) or it moved to
                          another channel (a channel change right before a disconnect = medium; a change alone = low)."""
import ext2_lib as L

GROUP='C';NAME='uplink'
WEAK_DBM=-75;BAD_DBM=-82;WEAK_SAMPLES=3;WEAK_WINDOW=900;AP_MAX=16
DROP_WINDOW=1800;DROP_MIN=3;DROP_HIGH=6;DROP_MAX=16
AUTHF_MIN=2;AUTHF_HIGH=5;AUTHF_MAX=16;CHAN_SHOW=3600;CHAN_DROP=120
WEAK='UPLINK-WIFI-WEAK';CHANGED='UPLINK-WIFI-CHANGED'
PATTERNS=(WEAK,CHANGED)
CODES=L.make_codes({
    WEAK:('090','Вероятно, слабый сигнал Wi-Fi от верхнего роутера','The Wi-Fi signal from the upstream router is likely weak'),
    CHANGED:('091','Вероятно, верхний роутер сменил канал или пароль Wi-Fi','The upstream router likely changed its Wi-Fi channel or password'),
})
TEXTS={
    WEAK:('Роутер подключён к интернету по Wi-Fi (режим репитера). Сигнал от верхнего роутера {signal} дБм, разрывов связи за 30 мин: {drops}. Вероятно, при таком сигнале связь рвётся, и VPN падает не по вине провайдера.',
          'The router reaches the internet over Wi-Fi (repeater mode). The upstream signal is {signal} dBm, disconnects in 30 min: {drops}. With such a signal the link likely drops, and the VPN fails not because of the provider.',
          'Auto не наказывает VPN-серверы за разрывы Wi-Fi. Поставьте роутер ближе к верхнему роутеру или подключите его кабелем.',
          'Auto does not penalise VPN servers for Wi-Fi drops. Move the router closer to the upstream router or connect it with a cable.'),
    CHANGED:('Верхний роутер отказал в подключении {auth_fails} раз за 30 мин; канал Wi-Fi: был {old_channel}, стал {new_channel}. Вероятно, на верхнем роутере сменили пароль или канал Wi-Fi.',
             'The upstream router refused the connection {auth_fails} times in 30 min; the Wi-Fi channel was {old_channel}, now {new_channel}. The upstream router password or Wi-Fi channel was likely changed.',
             'Проверьте пароль сети в интерфейсе GL (Интернет -> Репитер) и переподключитесь к верхнему роутеру.',
             'Check the network password in the GL interface (Internet -> Repeater) and reconnect to the upstream router.'),
}


def new_state():
    return {'ap':[],'drops':[],'authf':[],'auth_total':None,'up':None,'channel':None,'chan':None}


def _pass(s,t,status):
    a=L.obj(L.obj(L.obj(status).get('ext_inputs')).get('apcli'))
    if not isinstance(a.get('up'),bool):return
    up=a['up'];sig=L.num(a.get('signal'));ch=L.num(a.get('channel'))
    if s['up'] is True and not up:L.push(s['drops'],t,DROP_MAX)
    s['up']=up
    if up:
        if sig is not None and -120<sig<0:L.push(s['ap'],[t,sig],AP_MAX)
        if ch is not None and ch>0:
            if s['channel'] is not None and ch!=s['channel']:s['chan']=[t,s['channel'],ch]
            s['channel']=ch
    d=L.delta(s,'auth_total',a.get('auth_fail_total'))
    if d>0:L.push(s['authf'],[t,d],AUTHF_MAX)


def observe(state,event):
    e=L.obj(event);t=L.num(e.get('t'))
    if e.get('kind')=='pass' and t is not None:_pass(state,t,e.get('status'))


def detect(state,now):
    s=state;out=[]
    sig=[x for x in s['ap'] if 0<=now-x[0]<WEAK_WINDOW];drops=[x for x in s['drops'] if 0<=now-x<DROP_WINDOW]
    med=L.lower_median([x[1] for x in sig]) if len(sig)>=WEAK_SAMPLES else None
    conf=None
    if med is not None and med<=WEAK_DBM:conf=2 if med<=BAD_DBM else 1
    if len(drops)>=DROP_MIN:conf=max(conf or 0,2 if len(drops)>=DROP_HIGH else 1)
    if conf is not None:
        cand=([sig[0][0]] if med is not None and med<=WEAK_DBM else [])+([drops[0]] if len(drops)>=DROP_MIN else [])
        since=min(cand)
        out.append(L.finding(GROUP,CODES,WEAK,conf,since,None,{'signal':med,'drops':len(drops)},(),TEXTS))
    af=[x for x in s['authf'] if 0<=now-x[0]<DROP_WINDOW];fails=sum(x[1] for x in af)
    ch=s['chan'] if s['chan'] is not None and 0<=now-s['chan'][0]<CHAN_SHOW else None
    conf=None
    if fails>=AUTHF_MIN:conf=2 if fails>=AUTHF_HIGH else 1
    if ch is not None:
        dropped=any(0<=ch[0]-x<=CHAN_DROP or 0<=x-ch[0]<=CHAN_DROP for x in s['drops'])
        conf=max(conf if conf is not None else 0,1 if dropped else 0)
    if conf is not None:
        cand=([af[0][0]] if fails>=AUTHF_MIN else [])+([ch[0]] if ch is not None else [])
        since=min(cand)
        out.append(L.finding(GROUP,CODES,CHANGED,conf,since,None,
                             {'auth_fails':fails,'old_channel':ch[1] if ch else None,'new_channel':ch[2] if ch else None},(),TEXTS))
    return out
