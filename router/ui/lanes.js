/* «Полосы» / "Lanes" (mode 1 "GL auto-built ladders", step 1 "only watch", docs/architecture/LANES-GL-2026-11-09.ru.md): an
   optional module lanes<N>.js (router/build_sidebar_ui.py), loaded only when the owner presses «Полосы» in the «Пульт» view,
   Servers tab (ui/views.js), so the main page grows by the hook only. Read-only view of status.lanes (lanes.py / lanes.lua):
   one card per lane with its lamp, the routing rule in words, the current server, the chain protocol 1 -> protocol 2 with the
   servers in order, the ladder statistics and the last event; since step 2 also the advice of each lane (lanes.advise: a
   better server inside a protocol, protocol 1 blocked while protocol 2 works, everything down = the internet) with its plain
   reason. Advice is only shown: nothing here writes and no switching button exists. Every text is one RU/EN pair of this file (t(ru,en)); names from GL (locations, hosts) are escaped. */
function lnCreate(c){
  /* a12-108 UI audit: a code = code + numeric code + decoding (the page's codeFull); the bare link only when the page gives none */
  function lcf(k){return (c.codeFull&&c.codeFull(k))||'<a class="code" href="#" data-act="code" data-code="'+esc(k)+'">'+esc(k)+'</a>';}
  var t=c.t,esc=c.esc,SL=srvLine(t,esc,SRV_PLACES);  // the server display standard (ui/srvline.js, names of places.json)
  var KIND={all:['весь трафик','all traffic'],targets:['только адреса и домены','only addresses and domains'],devices:['только устройства','only devices'],
    vlan:['только VLAN (гостевая или другая сеть)','only a VLAN (guest or another network)'],mixed:['устройства и адреса','devices and addresses']};
  var STATE={up:['работает','working'],down:['не работает','failed'],idle:['не подключён','not connected'],unknown:['нет свежих данных','no fresh data']};
  function tr(p){return t(p[0],p[1]);}
  function proto(p){return p==='wireguard'?'WireGuard':p==='openvpn'?'OpenVPN':esc(p||'?');}
  function pct(pm){return pm==null?'—':(pm/10).toFixed(1).replace(/\.0$/,'')+' %';}
  function ago(now,ts){var s=Math.max(0,Math.round(now-ts));return s<90?t(s+' с назад',s+' s ago'):s<5400?t(Math.round(s/60)+' мин назад',Math.round(s/60)+' min ago'):s<172800?t(Math.round(s/3600)+' ч назад',Math.round(s/3600)+' h ago'):t(Math.round(s/86400)+' дн. назад',Math.round(s/86400)+' days ago');}
  function rule(l){
    var r=l.rule;if(!r)return t('правило не прочитано (старая версия данных)','rule not read (older data)');
    var w=tr(KIND[r.kind]||KIND.all);
    if(r.kind==='targets')w+=' ('+r.to_count+')';else if(r.kind==='devices')w+=' ('+r.from_count+')';else if(r.kind==='mixed')w+=' ('+r.from_count+' / '+r.to_count+')';
    return w;
  }
  function name(l){return l.purpose?esc(l.purpose):l.standard?t('Весь трафик (стандартная пара)','All traffic (standard pair)'):tr(KIND[(l.rule||{}).kind]||KIND.all).replace(/^./,function(x){return x.toUpperCase();});}
  /* every server by the standard line (ui/srvline.js, owner 12.11.2026): protocol · country, city · real IP (GL id) */
  function server(s,p){
    var m=s.alive===true?(s.latency_ms!=null?s.latency_ms+' '+t('мс','ms')+' · ':'')+t('отвечает','answers'):s.alive===false?t('не отвечает','no answer'):t('не измерен','not measured');
    if(s.stats&&s.stats.availability_pm!=null)m+=' · '+pct(s.stats.availability_pm);
    return '<div class="ln-step'+(s.current?' cur':'')+'"><span class="n mono">'+s.order+'</span><span>'+SL.html(s,p.protocol)+(s.current?' · <b>'+t('текущий','current')+'</b>':'')+'</span><span class="m tiny mute">'+m+'</span></div>';
  }
  function step(p){
    var role=p.role==='source'?t('основной пары','primary of the pair'):p.role==='target'?t('резерв пары','reserve of the pair'):'';
    var head='<div class="small"><b>'+t('Протокол','Protocol')+' '+p.position+' · '+proto(p.protocol)+'</b> · '+t('туннель','tunnel')+' '+esc(String(p.tunnel_id))+
      (p.interface?' <span class="mono tiny">'+esc(p.interface)+'</span>':'')+(role?' · '+role:'')+(p.provider?' · '+esc(p.provider):'')+' · '+tr(STATE[p.state]||STATE.unknown)+
      (p.rule_enabled===false?' · '+t('правило выключено в GL','rule off in GL'):'')+(p.killswitch===false?' · '+t('без блокировки трафика без VPN','no block without VPN'):'')+'</div>';
    var list=(p.servers||[]).map(function(x){return server(x,p);}).join('')||'<p class="tiny mute">'+t('Список серверов туннеля пуст.','The tunnel server list is empty.')+'</p>';
    return head+list;
  }
  /* step 2: the reason line of each advice item (lanes.py advise / lanes.lua M.advise), one RU/EN source */
  var LANE=null;  // the lane of the advice being written (advices): its servers give the standard line of a.to / a.from
  function find(id,pos,lane){var out=null;((lane||LANE||{}).protocols||[]).forEach(function(p){if(pos==null||p.position===pos)(p.servers||[]).forEach(function(s){if(s.profile===id)out=SL.text(s,p.protocol);});});return out;}
  function srv(a){var s=find(a.to,a.position);return '<b>'+esc(s||(a.to_location?a.to_location+' · '+a.to:a.to))+'</b>';}
  function ms(v){return v==null?'?':v+' '+t('мс','ms');}
  function pname(n,p){return t('протокол','protocol')+' '+n+' ('+proto(p)+')';}
  function advice(a){
    var r=a.reason,w;
    if(r==='faster')w=t('перейти на сервер ','move to server ')+srv(a)+t(': он быстрее на 20 % и больше — ',': it is at least 20 % faster — ')+ms(a.to_ms)+t(' против ',' against ')+ms(a.from_ms)+t(' у текущего',' of the current one');
    else if(r==='current-dead')w=t('перейти на сервер ','move to server ')+srv(a)+t(': текущий ',': the current ')+'<span class="mono">'+esc(find(a.from,a.position)||a.from||'?')+'</span>'+t(' не отвечает, этот отвечает (',' does not answer, this one answers (')+ms(a.to_ms)+')';
    else if(r==='current-unmeasured')w=t('перейти на сервер ','move to server ')+srv(a)+t(': текущий в последнем раунде не измерен, этот отвечает (',': the current one was not measured in the last round, this one answers (')+ms(a.to_ms)+')';
    else if(r==='no-current')w=t('перейти на сервер ','move to server ')+srv(a)+t(': текущего сервера туннеля нет в его списке GL, этот отвечает (',': the tunnel current server is not in its GL list, this one answers (')+ms(a.to_ms)+')';
    else if(r==='protocol-blocked')w=pname(a.position,a.protocol)+t(' похоже заблокирован: не ответили '+a.dead+' сервера, ни один не отвечает; ',' looks blocked: '+a.dead+' servers did not answer, none answers; ')+pname(a.to_position,a.to_protocol)+t(' работает — помог бы переход на него',' works — moving to it would help');
    else if(r==='protocol-failing')w=pname(a.position,a.protocol)+t(' сейчас не работает, ',' is failing now, ')+pname(a.to_position,a.to_protocol)+t(' работает — помог бы переход на него',' works — moving to it would help');
    else if(r==='all-down')w=t('не работают все протоколы и ни один сервер не отвечает — скорее всего, нет интернета (WAN): ничего не менять, ждать','every protocol fails and no server answers — most likely no internet (WAN): change nothing, wait');
    else w=esc(r||'?');
    return '<p class="small"><span class="chip warn">'+t('Совет','Advice')+'</span> '+(a.level==='server'?pname(a.position,a.protocol)+': ':'')+w+'</p>';
  }
  function advices(l){
    var list=Array.isArray(l.advice)?l.advice:[];
    if(!list.length)return '<p class="tiny mute">'+t('Советов нет: текущие серверы в порядке.','No advice: the current servers are fine.')+'</p>';
    LANE=l;var out=list.map(advice).join('');LANE=null;
    return out+'<p class="tiny mute">'+(l.mode==='pair'?t('Эту полосу ведёт Auto сам; совет — только для сведения, ничего не выполняется.','Auto manages this lane itself; the advice is for information only, nothing is done.'):t('Только совет: эту полосу программа не ведёт (Auto ведёт только полосы из option lanes_auto).','Advice only: the program does not manage this lane (Auto manages only the lanes of option lanes_auto).'))+'</p>';
  }
  /* step 3: the dispatcher's decision for the ONE chosen lane (lane_dispatch.py / .lua); step 3b: Auto applies an
     executable one inside its lock (pair_auto.lane_start), the last apply is status.lanes.apply */
  var WHY={healthy:['протокол, который везёт трафик, работает','the carrying protocol works'],
    wan:['упали все полосы или есть свежее событие интернета — это интернет (WAN), ничего не переключается','every lane is down or a fresh internet event — this is the internet (WAN), nothing is switched'],
    'pair-busy':['ждёт очереди: сейчас переключает пара','waits its turn: the pair is switching now'],
    'vendor-busy':['ждёт очереди: прошивка GL сама меняет туннель','waits its turn: the GL firmware is changing a tunnel'],
    budget:['ждёт: общий лимит переключений роутера (3 за 15 минут) исчерпан','waits: the shared switch budget of the router (3 per 15 minutes) is used up'],
    backoff:['ждёт паузы: прошлое изменение нельзя было проверить','waits for a pause: the last change could not be checked'],
    blocked:['лучшего сервера нет: трафик полосы заблокирован правилом «без VPN — блок», мимо VPN он не идёт','no better server: the lane traffic is blocked by its kill switch, it does not go around the VPN'],
    'no-killswitch':['не ведётся: у туннеля полосы нет блокировки трафика без VPN в GL','not managed: a tunnel of the lane has no GL kill switch'],
    standard:['это полоса пары, её ведёт Auto','this is the pair lane, Auto manages it'],'not-found':['выбранная полоса не найдена','the chosen lane was not found'],
    server:['меняет сервер внутри того же туннеля','changes the server inside the same tunnel'],
    protocol:['переходит на протокол 2: меняется только порядок двух правил полосы, не фильтр','moves to protocol 2: only the order of the two lane rules changes, not the filter'],
    'return':['возвращается на протокол 1: он стабильно работает (стабильная полоса — 15 минут, обычная — 5, быстрая — 2)','returns to protocol 1: it works stably (stable lane 15 minutes, normal 5, fast 2)'],
    faster:['быстрая полоса: переходит на сервер быстрее на 20 % и больше, хотя текущий работает','fast lane: moves to a server at least 20 % faster although the current one works'],
    confirming:['отказ подтверждается ещё на одном проходе','the failure is confirmed on one more pass'],
    /* a12-65 (owner 21.11.2026): the dead-server repair of a lane (lane_dispatch.decide_repair), option lane_server_repair */
    repair:['текущий сервер полосы мёртв (её проверка через туннель не проходит): ставит другой живой сервер того же туннеля и проверяет его','the current server of the lane is dead (its check through the tunnel fails): puts another live server of the same tunnel in and checks it'],
    measuring:['ждёт свежего замера серверов этого туннеля (после начала отказа)','waits for a fresh measurement of this tunnel\'s servers (after the failure began)'],
    'no-server':['живого сервера на замену нет (другие не отвечают, отвергнуты или в другой стране для «Строгой»)','no live server to replace it (the others do not answer, were rejected or are in another country for a Stable lane)'],
    'no-spare':['в списке туннеля в GL один сервер — заменить нечем','the tunnel\'s GL list has one server only — nothing to replace it with'],
    exhausted:['три сервера этого туннеля за час не заработали — замены остановлены на 1 ч или до восстановления полосы','three servers of this tunnel failed within an hour — replacements stop for 1 h or until the lane recovers'],
    dwell:['сервер этого туннеля менялся меньше 2 минут назад — ждёт','this tunnel\'s server changed less than 2 minutes ago — waits'],
    limit:['предел 4 смены сервера в час для туннеля исчерпан','the limit of 4 server changes per hour of the tunnel is used up'],
    country:['стабильная полоса: у протокола 2 сервер другой страны — переход не выполняется','stable lane: protocol 2 has a server in another country — no jump'],
    'lane-queued':['ждёт очереди: сейчас применяется другая полоса (по одной за раз: стабильные первыми)','waits its turn: another lane applies now (one at a time, stable lanes first)'],
    'apply-pending':['ждёт: предыдущее изменение полосы ещё проверяется или требует владельца','waits: the previous lane change is still being checked or needs the owner'],
    'free-route':['свободный маршрут: свои серверы недоступны — сервер из общего списка протокола, внутри туннеля полосы','free route: own servers unavailable — a server of the shared list of the protocol, inside the lane tunnel']};
  /* a12-19: the free route level 2 decision (lane_free.borrow, status.lanes.borrow) is shown only: FREE-ROUTE-L2-PENDING */
  function borrowLine(B,id){if(!B||typeof B!=='object')return '';var b=B.borrow;
    if(b&&b.lane===id)return '<p class="small"><span class="chip">'+t('Свободный маршрут 2','Free route 2')+'</span> '+t('взял бы туннель ','would borrow the tunnel ')+esc(String(b.donor_tunnel))+t(' полосы ',' of lane ')+esc(String(b.donor))+' · <a class="code" href="#" data-act="code" data-code="'+esc(B.applied||'FREE-ROUTE-L2-PENDING')+'">'+esc((c.codeText?c.codeText(B.applied||'FREE-ROUTE-L2-PENDING'):'')||B.applied||'FREE-ROUTE-L2-PENDING')+'</a> '+t('(в этой версии не выполняется)','(not applied in this version)')+'</p>';
    var w=(B.blocked||[]).filter(function(x){return x&&x.lane===id;})[0];
    return w?'<p class="small"><span class="chip">'+t('Свободный маршрут 2','Free route 2')+'</span> <a class="code" href="#" data-act="code" data-code="'+esc(w.code)+'">'+esc((c.codeText?c.codeText(w.code):'')||w.code)+'</a></p>':'';}
  var PHASE={DONE:['выполнено и проверено','done and verified'],'ROLLED-BACK':['не прошло проверку — возвращено как было','failed its check — put back as it was'],
    FAILED:['откат не удался — нужен владелец','the rollback failed — the owner is needed'],REFUSED:['отказ: правила GL уже другие','refused: the GL rules changed meanwhile'],
    APPLYING:['применяется','applying'],VERIFYING:['проверяется через туннель','being checked through the tunnel'],'ROLLING-BACK':['возвращается','being put back']};
  var NOTE={'PAIR-LANE-ABORTED-BY-OWNER':['проверку прервала команда владельца (например, Stop), изменение возвращено за несколько секунд','an owner command (e.g. Stop) interrupted the check, the change was put back within seconds'],
    'PAIR-LANE-PROFILE-UNKNOWN':['туннеля полосы нет в списке профилей Auto, проверить его нельзя — повтор с паузой','the lane tunnel is not in the profile list of Auto, it cannot be checked — retried after a pause'],
    'PAIR-LANE-NOT-ONE-LANE':['у двух туннелей разные правила маршрута','the two tunnels have different routing rules'],'PAIR-LANE-STALE':['сервер уже сменился, решение устарело','the server changed meanwhile, the decision is out of date'],
    'PAIR-LANE-REBIND-FAILED':['в это время была чужая правка, она не принята','an outside edit happened meanwhile, it is not adopted'],
    'LANE-SERVER-REPAIR-FAILED':['новый сервер не прошёл проверку полосы за 60 с — прежний возвращается, этот 30 мин не выбирается','the new server did not pass the lane check within 60 s — the previous one comes back, this one is skipped for 30 min'],
    'WG-SERVER-NO-HANDSHAKE':['новый сервер WireGuard не ответил за 20 с — прежний возвращается, этот 30 мин не выбирается','the new WireGuard server did not answer within 20 s — the previous one comes back, this one is skipped for 30 min']};
  var CHAR={stable:['стабильная','stable'],normal:['обычная','normal'],fast:['быстрая','fast']};
  function dispatchLine(l,d){
    if(Array.isArray(DISPATCHES))d=DISPATCHES.filter(function(x){return x&&x.lane_id===l.lane_id;})[0]||d;
    if(!d||d.lane_id!==l.lane_id)return '';
    var w=WHY[d.reason]||[d.reason||'?',d.reason||'?'];
    var to=d.action==='server'&&d.to?' → <span class="mono">'+esc(find(d.to,null,l)||d.to)+'</span>':'';
    var why=APPLY&&NOTE[APPLY.note]?' — '+tr(NOTE[APPLY.note]):'',again=APPLY&&typeof APPLY.retry_after==='number'?' '+t('Следующая попытка не раньше чем через','Next try in no less than')+' '+Math.max(1,Math.ceil((APPLY.retry_after-Date.now()/1000)/60))+' '+t('мин','min')+'.':'';
    var code=APPLY&&typeof APPLY.code==='string'&&/^[A-Z0-9-]{3,48}$/.test(APPLY.code)?' <a class="code" href="#" data-act="code" data-code="'+esc(APPLY.code)+'">'+esc(APPLY.code)+'</a>':'';
    var ap=APPLY&&APPLY.lane_id===l.lane_id&&PHASE[APPLY.phase]?'<p class="tiny mute">'+t('Последнее изменение','Last change')+': '+tr(PHASE[APPLY.phase])+why+(APPLY.note&&/^PAIR-LANE-/.test(APPLY.note)?' (<span class="mono">'+esc(APPLY.note)+'</span>)':'')+code+again+'</p>':'';
    var ch=d.character&&CHAR[d.character]?' <span class="chip">'+tr(CHAR[d.character])+'</span>':'';
    var cc=d.country_change&&d.country_change.from&&d.country_change.to?' · <b>'+esc(d.country_change.from+' → '+d.country_change.to)+'</b> <a class="code" href="#" data-act="code" data-code="LANE-COUNTRY-CHANGED">LANE-COUNTRY-CHANGED</a>':'';
    var rc=d.reason==='repair'?' <a class="code" href="#" data-act="code" data-code="LANE-SERVER-REPAIR">LANE-SERVER-REPAIR</a>':'';
    return '<p class="small"><span class="chip acc">'+t('Диспетчер','Dispatcher')+'</span>'+ch+' '+tr(w)+to+cc+rc+(d.queued?' ('+esc(d.queued)+')':'')+'</p>'+ap+borrowLine(BORROW,l.lane_id);
  }
  /* a12-65: the dead-server repair is off, the lane's current server is dead and another one answers: advice only, with its code */
  function repairOff(l){
    if(REPAIR_ON||!Array.isArray(l.advice)||l.mode==='pair')return '';
    var dead=l.advice.some(function(a){return a&&a.level==='server'&&a.reason==='current-dead';});
    return dead?'<p class="tiny mute">'+t('Замена сервера полосы, не проходящего проверку, выключена — показан только совет','Replacing a lane server that fails its checks is off — advice only')+' · <a class="code" href="#" data-act="code" data-code="LANE-SERVER-REPAIR-OFF">LANE-SERVER-REPAIR-OFF</a></p>':'';
  }
  function stats(l){
    var s=l.stats||{},e=s.errors||{},out=[t('Доступность','Availability')+': '+pct(s.availability_pm),t('смен сервера','server changes')+': '+(s.server_changes||0)];
    if(s.switches)out.push(t('переключения за 7 дней','switches, 7 days')+': '+t('сервер','server')+' '+s.switches.server+', '+t('протокол','protocol')+' '+s.switches.protocol);
    if(s.minutes_without_vpn!=null)out.push(t('за 24 ч без VPN','24 h without VPN')+': '+s.minutes_without_vpn+' '+t('мин','min')+', '+t('на резерве','on the reserve')+': '+s.minutes_on_reserve+' '+t('мин','min'));
    out.push(t('ошибки по ступеням','errors by level')+': '+t('сервер','server')+' '+(e.server||0)+(e.protocol!=null?', '+t('протокол','protocol')+' '+e.protocol:'')+(e.lane!=null?', '+t('вся полоса','whole lane')+' '+e.lane:''));
    return '<p class="tiny mute">'+out.join(' · ')+'</p>';
  }
  function card(l,now){
    var cur=null;(l.protocols||[]).some(function(p){return (p.servers||[]).some(function(s){if(s.current&&p.state==='up'){cur=[p,s];return true;}return false;});});
    var tag=l.mode==='pair'?'<span class="chip acc">'+t('ведёт Auto (пара)','managed by Auto (pair)')+'</span>':'<span class="chip">'+t('только наблюдение','observe only')+'</span>';
    var ev=l.last_event?t('Последнее событие','Last event')+': <span class="mono">'+esc(l.last_event.code)+'</span>, '+ago(now,l.last_event.time):t('Событий по этой полосе нет.','No events for this lane.');
    var id='<div class="ln-id"><div class="row"><i class="lamp '+(({g:1,y:1,r:1,n:1})[l.lamp]?l.lamp:'n')+'" role="img" aria-label="'+esc(t('лампа полосы','lane lamp'))+'"></i><h3>'+name(l)+'</h3>'+tag+'</div>'+
      '<p class="small">'+t('Полоса','Lane')+' '+esc(String(l.lane_id))+' · <b>'+rule(l)+'</b></p>'+
      '<p class="small">'+t('Сейчас','Now')+': '+(cur?esc(SL.text(cur[1],cur[0].protocol)):t('нет работающего сервера','no working server'))+'</p>'+
      '<p class="tiny mute">'+ev+'</p>'+stats(l)+advices(l)+dispatchLine(l,DISPATCH)+repairOff(l)+'</div>';
    return '<article class="card ln-lane">'+id+'<div class="ln-chain">'+(l.protocols||[]).map(step).join('')+'</div></article>';
  }
  var DISPATCH=null,APPLY=null,DISPATCHES=null,BORROW=null,REPAIR_ON=true;
  /* a12-65 (owner 21.11.2026): the switch «Заменять мёртвый сервер внутри полосы» (option lane_server_repair, absent = on), saved
     at once by setup_response {metric, lane_server_repair} (the same write as the Settings switch) */
  function repairBlock(a){
    var s=((a&&a.inv)||{}).settings||{};REPAIR_ON=s.lane_server_repair!==false;
    return '<div class="card"><p class="row"><b>'+t('Заменять сервер полосы, который не проходит проверку','Replace a lane server that fails its checks')+'</b> <span class="chip'+(REPAIR_ON?' acc':'')+'">'+(REPAIR_ON?t('вкл.','on'):t('выкл.','off'))+'</span> '+
      '<button class="btn sm" data-act="lanes" data-v="'+(REPAIR_ON?'rep0':'rep1')+'">'+(REPAIR_ON?t('Выключить','Turn off'):t('Включить','Turn on'))+'</button></p>'+
      '<p class="tiny mute">'+t('Если собственная проверка полосы (DNS и HTTPS через её туннель) дважды подряд не проходит на текущем сервере, Auto ставит в этот же туннель другой живой сервер из его списка в GL (тот же протокол; сначала та же страна; для полосы «Строгая» — только та же страна) и проверяет его. То же делается с запасным протоколом полосы, который сейчас не везёт трафик (например, OpenVPN-член полосы, пока её везёт WireGuard): если его проверка не проходит или он шлёт, но ничего не получает (TUNNEL-DATA-SILENT), Auto меняет сервер внутри ЕГО туннеля по тем же правилам, не трогая несущий протокол и пару; если несущий протокол тоже упал, первым чинится он. Не заработал за 60 с — возвращает прежний и 30 мин этот сервер не берёт. Порядок перебора (золотое правило): СНАЧАЛА все серверы этого же туннеля по очереди, ТОЛЬКО ПОТОМ другой протокол или канал. Какой сервер следующий, решает настройка «Порядок серверов при отказе» (server_order; Настройки › Система › Экспертные настройки продукта › Детектор и датчики, рядом с «Отказал сервер: сначала все серверы канала»): «самые быстрые» (по умолчанию) — следующий ЖИВОЙ сервер с наименьшей задержкой; «по списку GL» — сервер ПОСЛЕ отказавшего в списке GL (№1, №2, №3 ...), в конце списка по кругу, задержка порядок не меняет. Настройка действует одинаково в ремонте полосы, у полос «Auto для полос» (при «по списку» их собственный совет по задержке при отказе сервера не используется) и в паре (основной и резерв). При «по списку» Auto не пересортировывает список GL туннелей по задержке. Признак «жив» у кандидата WireGuard — ответ на ping, а не рукопожатие (на стенде все 10 серверов полосы были «живы», а 5 из 7 при прямой проверке не отвечали рукопожатием), поэтому он пробу НЕ заменяет: каждый сервер WireGuard перед сменой проверяется пробным рукопожатием (отдельный временный интерфейс без маршрутов, трафик полосы не затрагивается; нет ответа — сервер отвергается и берётся следующий), без пробы ставится только сервер с подтверждённым рукопожатием не старше 3 мин; порядок перебора от признака «жив» не зависит (при «самых быстрых» живые идут раньше непроверенных, при «по списку» — по списку); заведомо мёртвый, отвергнутый и сервер того же хоста пропускаются. Неудачный сервер не задерживает следующий. Когда живых и непроверенных серверов не осталось, полоса показывает код SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059: «в канале нет живых серверов»), один раз за период пишет строку в журнал и ждёт; переход на протокол 2 происходит только у полосы «Auto для полос», если её характер это разрешает (стабильная — только при той же стране). У OpenVPN пробного сеанса нет (лимит провайдера на сеансы). Устаревший номер в lanes_auto (такой полосы больше нет) игнорируется и показывается кодом LANE-AUTO-NOT-FOUND. Не больше 4 смен в час на туннель — только для смены на лучший сервер; ремонт ОТКАЗАВШЕЙ полосы перебирает все серверы канала без ограничений, как GL. Каналы «основной/резерв», которые везут весь трафик, не трогаются никогда. Работает, пока включены Auto и полосы.',
        'If a lane\'s own check (DNS and HTTPS through its tunnel) fails twice in a row on its current server, Auto puts another live server from the same GL tunnel list into that tunnel (same protocol; same country first; a "Stable" lane: same country only) and checks it. The same is done for the standby protocol of the lane that does not carry the traffic now (for example the OpenVPN member of a lane carried by WireGuard): if its check fails or it sends but receives nothing (TUNNEL-DATA-SILENT), Auto changes the server inside ITS own tunnel by the same rules without touching the carrying protocol or the pair; if the carrying protocol has failed too, it is repaired first. If it does not work within 60 s the previous server comes back and the failed one is skipped for 30 min. Order (the golden rule): FIRST every server of the same tunnel in turn, ONLY THEN another protocol or channel. Which server is next is set by the setting «Order of servers when one fails» (server_order; Settings › System › Expert settings of the product › Detector and sensors, next to «A failed server: first all servers of the channel»): «fastest» (default) - the next LIVE server with the lowest latency; «by the GL list» - the server AFTER the failed one in the GL list (No.1, No.2, No.3 ...), wrapping round at the end, latency never changes the order. The setting works the same in the repair of a lane, in the lanes of Auto for lanes (with «by the GL list» their own latency advice is not used when a server fails) and in the pair (primary and reserve). With «by the GL list» Auto does not re-sort the GL list of the tunnels by latency. The «alive» mark of a WireGuard candidate is the answer to a ping, not a handshake (on the stand all 10 servers of a lane were «alive» while 5 of 7 gave no handshake in a direct test), so it does NOT replace the probe: every WireGuard server is probed with a test handshake before the move (a separate temporary interface without routes, the lane traffic is not touched; no answer - the server is rejected and the next one is taken); only a server with a confirmed handshake not older than 3 min is applied without a probe; the order of the walk does not depend on «alive» (with «fastest» live ones go before unchecked ones, with «by the GL list» the list order); a known-dead one, a rejected one and a server of the same host are skipped. A failed server does not delay the next one. When no live or unchecked server is left the lane shows the code SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059: no live server in the channel), writes one line to the log per episode, and waits; the jump to protocol 2 happens only for a lane in «Auto for lanes» and only if its character allows it (Stable: the same country only). OpenVPN has no probe session (the provider limits sessions). A stale number in lanes_auto (no such lane any more) is ignored and shown with the code LANE-AUTO-NOT-FOUND. At most 4 changes per hour per tunnel. The primary/reserve channels that carry all traffic are never touched. Works while Auto and lanes are on.')+'</p></div>';
  }
  function saveRepair(a,on){
    var s=((a&&a.inv)||{}).settings||{};
    return c.rpcCall('setup_response',['metric','lane_server_repair'])(s.response_metric||'icmp-1.1.1.1',on).then(function(r){
      if(r&&r.saved===true){s.lane_server_repair=on;return true;}
      c.modal({title:t('Полосы','Lanes'),body:'<p>'+lcf((r&&r.code)||'SETUP-SAVE-FAILED')+'</p>'});return false;
    },function(){c.modal({title:t('Полосы','Lanes'),body:'<p>'+lcf('SETUP-SAVE-UNCONFIRMED')+'</p>'});return false;});
  }
  function html(a){
    var st=(a&&a.st)||{},L=st.lanes,now=Number(st.server_time||st.time||Date.now()/1000);
    var head='<p class="small">'+t('Просмотр и советы. Программа сама собрала лестницы из туннелей GL: туннели с одинаковым правилом маршрута — одна полоса, WireGuard — протокол 1, OpenVPN — протокол 2, серверы — по замеру. Auto ведёт стандартную пару и, только по настройке эксперта, одну выбранную дополнительную полосу; остальные полосы показаны и ничего не переключают. Советы («лучше перейти на сервер X», «протокол 1 похоже заблокирован») показываются. Фильтр правила маршрута программа никогда не меняет.',
      'View and advice. The program built the ladders from the GL tunnels itself: tunnels with the same routing rule form one lane, WireGuard is protocol 1, OpenVPN protocol 2, servers by measurement. Auto manages the standard pair and, only with the expert setting, one chosen extra lane; the other lanes are shown and switch nothing. Advice ("better move to server X", "protocol 1 looks blocked") is shown. The program never changes the filter of a routing rule.')+'</p>';
    if(!L||!Array.isArray(L.lanes))return head+'<p role="status">'+t('Данных о полосах ещё нет: роутер читает туннели GL при проверке серверов (до 10 минут после запуска мониторинга).','No lane data yet: the router reads the GL tunnels at its server check (up to 10 minutes after the monitor starts).')+'</p>';
    var exp='<p class="tiny mute">'+t('Расширенный режим «Полосы» (настройка эксперта): ','Advanced "Lanes" mode (expert setting): ')+(L.enabled?t('включён — Auto ведёт выбранные полосы (option lanes_auto, характер — option lanes_character)','on — Auto manages the chosen lanes (option lanes_auto, character: option lanes_character)'):t('выключен','off'))+
      ' · '+t('наблюдаемых полос','observed lanes')+': '+(L.observed||0)+' · '+t('советов','advice')+': '+(L.advice||0)+(L.internet_events?' · '+t('событий интернета (WAN)','internet (WAN) events')+': '+L.internet_events:'')+'</p>';
    DISPATCH=L.dispatch||null;APPLY=L.apply||null;DISPATCHES=Array.isArray(L.dispatches)?L.dispatches:null;BORROW=L.borrow||null;
    if(DISPATCH&&DISPATCH.reason!=='off')exp+='<p class="tiny mute">'+t('Auto для дополнительных полос, сейчас первая в очереди ','Auto for the extra lanes, first in turn now ')+esc(String(DISPATCH.lane_id))+t(': решение выполняет Auto внутри своего замка, с проверкой через туннель и откатом; фильтр правил не меняется.',': Auto applies the decision inside its lock, checked through the tunnel, rolled back on failure; the rule filter never changes.')+'</p>';
    return head+exp+repairBlock(a)+(L.lanes.map(function(l){return card(l,now);}).join('')||'<p>'+t('Туннели GL не найдены.','No GL tunnels found.')+'</p>');
  }
  /* a12-18: the wizard «Архитектура полос» and the page «Многополосный режим» (ui/lanewiz.js, the same module); a.lv is the
     button's data-v (w = wizard, s = statistics), set by the main page's action «lanes» */
  var LW=lwCreate(c,SL,{rule:rule,name:name,proto:proto,tr:tr,borrow:function(B,id){return borrowLine(B,id);}});
  function open(a){var v=a&&a.lv;if(a)a.lv='';
    if(v==='w')return LW.wizard(a);if(v==='s')return LW.stats(a);
    if(v==='rep0'||v==='rep1')return saveRepair(a,v==='rep1').then(function(){return open(a);});
    c.modal({title:t('Полосы','Lanes'),wide:true,body:'<p class="row"><button class="btn sm acc" data-act="lanes" data-v="w">'+t('Мастер «Архитектура полос»','Wizard «Lane architecture»')+'</button> <button class="btn sm" data-act="lanes" data-v="s">'+t('Многополосный режим: статистика','Multi-lane mode: statistics')+'</button></p>'+html(a)});}
  return {open:open,html:html,invite:LW.invite,wizard:LW.wizard,stats:LW.stats,lw:LW,borrowLine:borrowLine};
}
