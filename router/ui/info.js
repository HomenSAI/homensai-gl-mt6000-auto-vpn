/* ONE information module (owner 26.11.2026, decisions 22-25): every lamp, card, number, list, journal line and «За 24 часа» of the page
   reads the ONE snapshot infoSnap() builds from the store of the router answers. The store is fed by this module only - it is the only
   caller of the status RPCs: `status` (the product / Auto, infoAutoRead) and `ownvpn_status` (the own VPN module, infoOwnRead); the optional
   page modules get both readers through their ctx (lazyMod), never their own call. With «Свой VPN» the snapshot comes from the module
   (mode, carrier, members, servers, events, transitions VPN-OWN-203, the held country, the held block of the return to GL) and the Auto
   line says «Auto не используется — ведёт свой VPN»; with «GL» it comes from the product status (Auto's monitor). «Нет данных» is
   said ONCE (snapshot.nodata) with the real reason: no answer from the router / the answer is older than INFO_STALE s / not read yet -
   never «файл режима повреждён» for a missing answer (VPN-OWN-147 / 227 only when the MODULE reports an unknown mode). */
var INFO={busy:null,stale:90};
var INFO_STALE=90;
/* a12-97 (review CRITIC-96 B-01): the legacy readers (LuCI load(), the poll, loadInventory; legacy statusRpc / inventoryCall) take the page's
   RPC wrapper (core.js rpcCall: the admin/ubus fallback) - bound here, once, when the page module is evaluated */
statusRpc=rpcCall('status');inventoryCall=rpcCall('inventory');
/* the product status (Auto): views.refreshNow, the LuCI load, actions, the lane wizard */
function infoAutoRead(){return statusCall();}
/* the own VPN module status: one call in flight, every reader shares it; a usable answer goes into the store at once (ovTake) */
/* a13-137 «единое ядро данных»: ONE read - ownvpn_state (the state the router's daemon wrote + its age, nothing written by the read). The store takes the
   whole state (ovTakeState); the callers of this reader (the optional page modules: ctx.ownStatus) get its `detail` = the module status they knew. */
function infoOwnRead(){
  if(INFO.busy)return INFO.busy;
  var p;try{p=Promise.resolve(rpcCall('ownvpn_state',[])());}catch(e){p=Promise.reject(e);}
  INFO.busy=p.then(function(r){INFO.busy=null;var isSt=typeof ovIsState==='function'&&ovIsState(r);
    if(isSt&&typeof ovTakeState==='function')ovTakeState(r);
    return isSt?(r.detail&&typeof r.detail==='object'&&!Array.isArray(r.detail)?r.detail:null):r;},
    function(e){INFO.busy=null;throw e;});
  return INFO.busy;
}

/* ---------- codes: code + numeric code + plain decoding, one renderer for every code of the page ---------- */
function codeNum(code){
  if(typeof OV_TITLES!=='undefined'&&OV_TITLES[code])return OV_TITLES[code][0];
  if(/^VPN-OWN-\d{3}$/.test(code||''))return '005-015-'+code.slice(-3);
  var h=typeof errorDbOf==='function'?errorDbOf(code):null;
  if(!h&&typeof errorDbNeed==='function')errorDbNeed(code);  // a12-111: the table is read at the first former code shown (ui/error_db.js)
  return h?h[1]:null;
}
function codeTitle(code){
  if(typeof OV_TITLES!=='undefined'&&OV_TITLES[code])return t(OV_TITLES[code][2],OV_TITLES[code][3]);
  var r=errorRow(code);return r?t(r[3],r[2]):'';  // a12-97 E-21: the hand table OVC is gone (OV_TITLES above has every own VPN code)
}
/* a12-98 (review ERRDB-96 E-33): ONE pattern on the page, in Telegram (errdb.code_line) and in Help: «VPN-OWN-034 (005-015-034) — Канал переходит на другой туннель»;
   a former product code stands after the database code: «VPN-PAIR-147 (005-001-147) PAIR-OUTSIDE-CHANGE-HELD — text» (the page knows the database code once errdb.txt is read) */
function codeDb(code){
  if(typeof OV_TITLES!=='undefined'&&OV_TITLES[code])return code;
  if(/^VPN-OWN-\d{3}$/.test(code||''))return code;
  var h=typeof errorDbOf==='function'?errorDbOf(code):null;if(!h&&typeof errorDbNeed==='function')errorDbNeed(code);return h?h[0]:null;
}
/* the plain text form (toasts, titles): «VPN-OWN-034 (005-015-034) — Канал переходит на другой туннель» */
function codeText(code){
  if(!codeOk(code))return '';var n=codeNum(code),d=codeTitle(code),db=codeDb(code);
  return (db&&db!==code?db+(n?' ('+n+')':'')+' '+code:code+(n?' ('+n+')':''))+(d?' — '+d:'');
}
function codeFull(code,bold){
  if(!codeOk(code))return '';var n=codeNum(code),d=codeTitle(code),db=codeDb(code),a='<a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a>',nn=n?'(<span class="mono cnum">'+esc(n)+'</span>)':'';
  return '<span class="cfull" data-cfull="'+esc(code)+'">'+(db&&db!==code?'<span class="mono cdb">'+esc(db)+'</span> '+(nn?nn+' ':'')+a:a+(nn?' '+nn:''))+
    (d?' — <span class="cdec">'+(bold?'<b>'+esc(d)+'</b>':esc(d))+'</span>':'')+'</span>';
}

/* ---------- small readers of the module answer ---------- */
function infoArr(v){return Array.isArray(v)?v:[];}
function infoObj(v){return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}
var INFO_CC={de:['Германия','Germany'],nl:['Нидерланды','Netherlands'],pl:['Польша','Poland'],se:['Швеция','Sweden'],ch:['Швейцария','Switzerland'],
  fr:['Франция','France'],at:['Австрия','Austria'],ua:['Украина','Ukraine'],us:['США','USA'],gb:['Великобритания','United Kingdom'],fi:['Финляндия','Finland'],
  cz:['Чехия','Czechia'],es:['Испания','Spain'],it:['Италия','Italy'],no:['Норвегия','Norway'],dk:['Дания','Denmark'],be:['Бельгия','Belgium'],lt:['Литва','Lithuania'],
  lv:['Латвия','Latvia'],ee:['Эстония','Estonia'],ro:['Румыния','Romania'],jp:['Япония','Japan'],ca:['Канада','Canada']};
function infoCountry(cc){if(typeof cc!=='string'||!cc)return null;var x=INFO_CC[cc.toLowerCase()];return x?t(x[0],x[1]):cc.toUpperCase();}
/* a12-98 U-03: a lane is shown by its own name; when that is only a technical id (dst_net676, copy83, t2, ...) - «Линия 2 · Украина» / «Line 2 · Ukraine» (a13-149: one word for it, as the page «Серверы и линии») */
function infoTechName(n){return !n||/^(dst_net|copy|lane|line|ch|tun|tunnel|wg|ovo?|[tvsh])[_-]?[0-9]+$/i.test(String(n));}
function infoLaneName(l,n,country){return !infoTechName(l.name)?String(l.name):t('Линия ','Line ')+n+' · '+(country||t('любая страна','any country'));}  // a12-110: never a bare «Полоса 2»
/* the order of every server list (owner 25.11, decision 26 (7)): working (fastest last ping first), not checked, paused, no answer, off */
var SRV_TIER={work:0,unchecked:1,pause:2,dead:3,off:4};
function srvTier(s){return SRV_TIER[s&&s.state]!=null?SRV_TIER[s.state]:1;}
function srvSort(list){return list.slice().sort(function(a,b){var x=srvTier(a)-srvTier(b);if(x)return x;
  var p=a.ping==null?1e9:a.ping,q=b.ping==null?1e9:b.ping;return p-q||String(a.name||a.id).localeCompare(String(b.name||b.id));});}
/* the servers of the module copy with their state: work | unchecked | pause | dead | off (status servers / warm / blocked / tunnels) */
/* a12-119: ONE event line [time, code, fields(, n)] -> the row of the journal (the same words on «Главная» and in the full journal); real = the time is the
   wall clock already (the journal by time), else the router's uptime (status.events) */
function infoEvRow(e,real){var w=real?e[0]:ovWall(e[0]),code=e[1],cls=typeof OV_TITLES!=='undefined'&&OV_TITLES[code]?OV_TITLES[code][1]:'i';
    var sw=!!OWN_SW[code],mine=!!OWN_MINE[code]||/\b(reason|by|who)=owner\b/.test(String(e[2]||'')),problem=cls==='p'||cls==='t';
    var title=codeTitle(code)||code,f=String(e[2]||''),km=f.match(/(?:^| )kind=([a-z-]+)/),sm=f.match(/(?:^| )seconds=([0-9.]+)/);
    /* a12-119 (owner 03.12 «проба есть, а результата нет»): the result of the OpenVPN host probe (VPN-OWN-664 n= alive= dead= refused= other= ms=) said in the line itself */
    if(code==='VPN-OWN-664'){var pf={};f.split(/\s+/).forEach(function(kv){var q=kv.match(/^([a-z_]+)=(-?\d+)$/);if(q)pf[q[1]]=Number(q[2]);});
      if(typeof pf.n==='number'&&typeof pf.alive==='number')title+=' · '+t('ответили ','answered ')+pf.alive+t(' из ',' of ')+pf.n+(typeof pf.ms==='number'?' · '+secs(pf.ms/100):'');}  // a13-149: the split (dead / refused / other) stays in the developers' line
    /* a12-119 (owner 03.12): the auto-pool of the provider (VPN-OWN-684 added= dead= gone= unused= total=) says what it did: how many were added, how many removed, how many are left */
    if(code==='VPN-OWN-684'){var af={};f.split(/\s+/).forEach(function(kv){var q=kv.match(/^([a-z_]+)=(-?\d+)$/);if(q)af[q[1]]=Number(q[2]);});
      if(typeof af.added==='number'&&typeof af.total==='number'){var rm=(af.dead||0)+(af.gone||0)+(af.unused||0);
        title+=' · '+t('добавлено ','added ')+af.added+', '+t('убрано ','removed ')+rm+(rm?' ('+[af.dead?t('не отвечали ','dead ')+af.dead:'',af.gone?t('пропали ','gone ')+af.gone:'',af.unused?t('лишних ','unused ')+af.unused:''].filter(Boolean).join(', ')+')':'')+', '+t('осталось серверов: ','servers left: ')+af.total;}}
    if(code==='VPN-OWN-203'&&km&&TRANS_KIND[km[1]])title=t(TRANS_KIND[km[1]][0],TRANS_KIND[km[1]][1])+(sm?' · '+secs(Math.round(Number(sm[1])*10)):'');  // the transition said in words
    return {time:w,n:(typeof e[3]==='number'?e[3]:1),code:code,title:title,why:f,sw:sw,problem:problem,mine:mine,lamp:problem?(cls==='p'?'r':'y'):sw?'g':'n'};}
var INFO_SRV={};  /* a13-122: server id -> {name,country}: the journal names the servers of a switch with their country */
/* a13-122 (owner 04.12 «пропало интернета» in the problem codes, but «последняя пропажа» 7 hours ago): VPN-OWN-669 opens an episode after 3 s without an answer; when it ends
   shorter than the threshold (10 s) it is a SHORT DROP (VPN-OWN-676, same id=) - not a loss, not in «последняя пропажа». Such a 669 is no problem line any more (the row stays in the
   journal, grey, with the word «короткий провал»); a 669 without 676/670 is the episode still going. */
function infoBlipFix(rows){var blip={};rows.forEach(function(e){if(e.code==='VPN-OWN-676'){var m=String(e.why||'').match(/(?:^| )id=(\d+)/);if(m)blip[m[1]]=1;}});
  rows.forEach(function(e){if(e.code!=='VPN-OWN-669')return;var m=String(e.why||'').match(/(?:^| )id=(\d+)/);
    if(m&&blip[m[1]]&&e.problem){e.problem=false;e.lamp='n';e.title+=' · '+t('короткий провал, не потеря','a short drop, not a loss');}});
  return rows;}
function infoServers(s){var r=infoServers0(s);r.forEach(function(x){INFO_SRV[x.id]={name:x.name,country:x.country,host:x.host};});return r;}
function infoServers0(s){
  var warm=infoObj(s.warm),blocked=infoObj(s.blocked),tun={},ov=infoObj(s.ovpn);
  infoArr(s.tunnels).forEach(function(x){if(x&&x.tunnel)tun[x.tunnel]=x;});
  return infoArr(s.servers).filter(function(x){return x&&typeof x.id==='string';}).map(function(x){
    var w=warm[x.id],carrier=infoArr(s.tunnels).some(function(z){return z&&z.server===x.id;}),st;
    if(x.usable===false||x.enabled===false)st='off';
    else if(typeof blocked[x.id]==='number'&&(typeof s.clock!=='number'||blocked[x.id]>s.clock))st='pause';
    else if(carrier){var tx=infoArr(s.tunnels).filter(function(z){return z&&z.server===x.id;})[0];st=tx&&tx.fails>0?'dead':'work';}
    else if(w&&w.state==='alive'&&w.fresh!==false)st='work';
    else if(w&&w.state==='dead')st='dead';
    else st='unchecked';
    var lm0=infoObj(infoObj(s.ctl).loss)[x.id];  // a12-117 (owner 03.12 «25 серверов, рабочих 3»): the loss probe measures EVERY server - a measured one answers
    if(st==='unchecked'&&Array.isArray(lm0)&&typeof lm0[0]==='number'&&lm0[0]<100)st='work';
    var tx2=infoArr(s.tunnels).filter(function(z){return z&&z.server===x.id;})[0];
    var proto='wg';  // status.servers = the WireGuard servers of the copy; the OpenVPN hosts come from status.hosts (infoHosts)
    return {id:x.id,name:typeof x.name==='string'&&x.name?x.name:(x.host||x.id),host:x.host||null,country:x.country||null,tunnel:x.tunnel||null,proto:proto,
      state:st,ping:tx2&&typeof tx2.rtt==='number'?tx2.rtt:(w&&typeof w.rtt==='number'?w.rtt:null)};}).concat(infoHosts(s));
}
/* the OpenVPN hosts of the copy (status.hosts) with the executor's state (status.ovpn: the member's host and verdict, held = paused hosts) */
function infoHosts(s){
  var ov=infoObj(s.ovpn),held=infoObj(ov.held),now=typeof s.clock==='number'?s.clock:null;
  return infoArr(s.hosts).filter(function(h){return h&&typeof h.id==='string';}).map(function(h){
    var m=infoObj(ov[h.entry]),cur=m.host&&m.host===h.host,hd=held[h.host],mh=infoObj(m.held)[h.host],st;
    if(h.enabled===false)st='off';
    else if((Array.isArray(hd)&&typeof hd[0]==='number'&&(now==null||hd[0]>now))||(typeof mh==='number'&&(now==null||mh>now)))st='pause';
    else if(cur&&m.verdict==='alive')st='work';
    else if(cur&&m.verdict==='dead')st='dead';
    else st='unchecked';
    var lh=infoObj(infoObj(s.ctl).loss)['h:'+String(h.host||'').split(':')[0]];
    if(st==='unchecked'&&Array.isArray(lh)&&typeof lh[0]==='number'&&lh[0]<100)st='work';
    return {id:h.id,name:typeof h.name==='string'&&h.name?h.name:(h.host||h.id),host:h.host||null,country:h.country||null,tunnel:h.entry||null,proto:'ovpn',state:st,ping:null};});
}
/* a12-97 (review UI-WALK-96 U-02): the detail tail of a module event («tunnel=t1 do=restart server=», «kind=protocol-change channel=c1 from=t1 …
   tried=0 bridge=0 wan=0», «retry_at=… rule=ovpn_login_gap», «setting=set:fails_needed value=4 applies=now») is said in plain words for the
   common keys; the raw line itself is folded into «★ для разработчиков» (never deleted: the developer still sees every field). A text that
   is not key=value (a product reason) is shown as before. */
var EV_WORDS={channel:['',''],lane:['',''],line:['',''],tunnel:['туннель','tunnel'],server:['сервер','server'],from:['с','from'],to:['на','to'],host:['адрес','host'],
  country:['страна','country'],seconds:['длительность','duration'],cause:['причина:','reason:'],code:['код','code'],tried:['попыток','tries'],
  probed:['пропущено, не ответили на проверку','skipped, no answer to the check'],loss:['потери','losses'],rtt:['задержка','delay'],hs_age:['сервер отвечал','the server answered'],
  retry_in:['следующая попытка через','next attempt in']};  /* a12-111 probeguard: VPN-OWN-203 probed (VPN-OWN-665 hosts, never tries) */
/* a13-122 (owner 04.12 «писать конкретно: с какого провайдера, какой канал, какой IP, на какой, какой протокол»): the end of a transition in words -
   provider · protocol · channel · IP (country); the tunnel / server ids of the module (t5 / s67, v1 / h9) are resolved from the status */
/* a13-149 (owner 22.12 «чтобы человек мог понимать»): the ids of a journal line are said as the page names them: c1 = the main VPN, c2 = the name of the
   line, t2 / v1 = the tunnel with its protocol, s29 = the server (name or address, country); an id the state does not know stays, with the word before it */
function evLine(id){var l=null;if(id==='c1')return t('основной VPN','the main VPN');
  try{l=infoArr(typeof S0==='function'?S0().lines:[]).filter(function(x){return x&&x.id===id;})[0]||null;}catch(e){l=null;}
  if(!l)return t('линия ','line ')+id;return /^(Линия|Line) \d/.test(l.name)?l.name:t('линия «','line «')+l.name+'»';}
function evTunnel(id){return t('туннель ','tunnel ')+id+(/^t\d+$/.test(id)?' (WireGuard)':/^v\d+$/.test(id)?' (OpenVPN)':'');}
function evSrvName(id){var x=INFO_SRV[id];if(!x)return id;var ip=String(x.host||'').replace(/:\d+$/,'');
  return (infoTechName(x.name)&&ip?ip:x.name||ip||id)+(x.country?' ('+infoCountry(x.country)+')':'');}
/* why an interruption happened (VPN-OWN-670 cause=), as ov_netlog names it */
var EV_CAUSE={wan:['нет интернета у самого роутера','the router itself had no internet'],server:['сервер перестал отвечать','the server stopped answering'],
  'all-dead':['не отвечал ни один сервер','no server answered'],provider:['переход на резервного провайдера','the move to the reserve provider'],
  auth:['провайдер не пустил OpenVPN','the provider refused OpenVPN'],gl:['управление передано GL','control went to GL'],restart:['модуль перезапускался','the module was restarting'],
  kernel:['сбой сети роутера','a fault of the router network'],dns:['не отвечал DNS','DNS did not answer'],user:['ваше изменение настроек','your change of the settings'],
  power:['отключение питания','a power loss'],reboot:['перезагрузка роутера','a reboot of the router'],unknown:['не определена','not determined']};
/* the outcome words of single codes: VPN-OWN-290 (one OpenVPN server tried), 157, 631 */
var EV_TRY={auth:['провайдер отказал во входе','the provider refused the login'],silent:['сервер не ответил','the server did not answer'],down:['соединение не установилось вовремя','no connection in time'],
  probe:['подключился, но данные не идут','connected, but no data passes'],start:['OpenVPN не запустился','OpenVPN did not start'],cmd:['роутер не применил маршрут','the router did not apply the route']};
var EV_OK={'VPN-OWN-290':[['подключиться удалось','connected'],['подключиться не удалось','not connected']],'VPN-OWN-157':[['выключено снова','turned off again'],['выключить не удалось, повтор через минуту','could not be turned off, retried in a minute']],
  'VPN-OWN-631':[['флешка отключена, можно вынимать','the stick is disconnected, you can pull it out'],['флешка не отключена','the stick is not disconnected']]};
/* a13-149: the reason (why= / reason=) of a line in words, by its code - the text of the code says what happened, the line says why this time;
   a value that is not here stays in the developers' line */
var EV_WHY={
  'VPN-OWN-159':{tried:['испробован каждый сервер','every server was tried'],cap:['поиск шёл слишком долго','the search took too long'],probe_dead:['остальные не ответили на проверку','the others did not answer the check']},
  'VPN-OWN-541':{recovered:['VPN снова работает','VPN works again'],wan:['у роутера пропал интернет','the router lost its internet'],off:['выключена в настройках','off in the settings']},
  'VPN-OWN-560':{walk:['у основного не ответил ни один сервер','no server of the main provider answered'],test:['резервный ответил первым','the reserve one answered first'],'from-bridge':['мост стал полным переходом','the bridge became a full move'],loss:['через основной терялась большая часть пакетов','most packets were lost through the main one']},
  'VPN-OWN-562':{silent:['основной провайдер молчит','the main provider is silent'],login:['основному сначала нужен новый вход OpenVPN','the main one needs a new OpenVPN login first']},
  'VPN-OWN-563':{steady:['его сервер работает устойчиво','its server works steadily'],bridge:['нашёлся рабочий сервер','a working server was found'],reserve_dead:['резервный перестал отвечать','the reserve one stopped answering'],loss:['резервный теряет большую часть пакетов','the reserve one loses most of the packets'],dark:['основной ответил первым','the main one answered first'],owner:['ваш выбор','your choice']},
  'VPN-OWN-704':{off:['провайдер не выбран резервным','the provider is not chosen as the reserve'],noserv:['нет доступных серверов','no available servers']},
  'VPN-OWN-710':{'no-server':['ни один сервер не ответил','no server answered'],timeout:['вышло время','the time ran out']},
  'VPN-OWN-496':{'no-vpn':['нет работающего VPN','no working VPN'],net:['нет ответа через VPN','no answer through the VPN'],http:['GitHub ответил ошибкой','GitHub answered with an error'],size:['файл слишком большой','the file is too big'],format:['файл не прошёл проверку','the file did not pass the check']},
  'VPN-OWN-685':{'no-vpn':['нет работающего VPN','no working VPN'],dns:['адрес NordVPN не найден','the NordVPN address was not found'],net:['нет ответа','no answer'],answer:['ответ непонятен','the answer is unclear']},
  'VPN-OWN-193':{revision:['настройки изменились, пока страница была открыта','the settings changed while the page was open'],ops:['ошибка в самих изменениях','an error in the changes themselves'],mode:['управление сейчас переключается','control is being switched now'],no_copy:['настройки VPN ещё не взяты из GL','the VPN settings are not taken from GL yet'],write:['не удалось записать в память роутера','the router memory could not be written']},
  'VPN-OWN-189':{form:['есть неподходящие строки','some rows do not fit'],empty:['список пуст','the list is empty'],size:['список слишком большой','the list is too big'],revision:['список изменился, пока окно было открыто','the list changed while the window was open'],lane:['такой линии нет','there is no such line'],nogl:['списка GL нет','there is no GL list'],write:['не удалось записать в память роутера','the router memory could not be written']},
  'VPN-OWN-183':{size:['файл слишком большой','the file is too big'],type:['это не .conf, .ovpn или .zip','not a .conf, .ovpn or .zip file'],profile_other:['файл другого провайдера','a file of another provider'],client_cert:['нужен клиентский сертификат','a client certificate is needed']},
  'VPN-OWN-663':{list_form:['в списке сайтов есть неподходящие строки','the list of sites holds rows that do not fit'],list_empty:['в списке нет ни одного сайта','the list holds no site'],size:['список слишком большой','the list is too big'],no_tunnel:['не выбран туннель','no tunnel is chosen'],proto:['выбраны два туннеля одного протокола','two tunnels of one protocol are chosen']},
  'VPN-OWN-322':{mode:['«Свой VPN» не выключен','«Own VPN» is not off'],revision:['настройки изменились, пока страница была открыта','the settings changed while the page was open'],backup:['не удалось сохранить прежнюю копию','the former copy could not be saved']},
  'VPN-OWN-400':{unmounted:['роутер не понимает её разметку','the router does not understand its format'],fs:['файловая система не подходит','the file system does not fit'],many:['вставлено несколько флешек','several sticks are plugged in'],unsafe:['на ней посторонние файлы в папке журналов','foreign files in its log folder'],tool:['в прошивке нет нужной программы','the firmware lacks a needed program']},
  'VPN-OWN-461':{word:['не введено слово подтверждения','the confirmation word is missing'],dev:['такой флешки нет','there is no such stick'],system:['это накопитель системы роутера','this disk holds the router system'],small:['флешка меньше 3 ГБ','the stick is smaller than 3 GB'],big:['флешка больше 2 ТБ','the stick is bigger than 2 TB'],tool:['в прошивке нет нужной программы','the firmware lacks a needed program'],off:['журналы на флешку выключены','the logs on a stick are off'],stale:['запрос устарел','the request is outdated'],disk:['вставлена другая флешка','another stick is plugged in'],busy:['флешка занята','the stick is busy'],swap:['флешка занята системой','the system uses the stick'],bus:['это не USB-накопитель','not a USB disk'],writer:['запись на флешку не запущена','writing to the stick is not running']},
  'VPN-OWN-440':{model:['комплект от другой модели роутера','the kit is of another router model'],firmware:['другая прошивка','another firmware'],'kit-bad':['комплект повреждён','the kit is damaged'],stale:['комплект устарел','the kit is outdated'],missing:['в комплекте нет нужного файла','a needed file is missing in the kit'],key:['нет ключа восстановления','the recovery key is missing'],unsigned:['комплект не защищён фразой','the kit is not protected by a phrase'],'kit-auth':['фраза неверна или комплект изменён','the phrase is wrong or the kit was changed'],phrase:['фраза не указана или коротка','the phrase is missing or too short'],off:['флешка выключена','the stick is off'],'read-only':['память роутера только для чтения','the router memory can only be read'],transition:['роутер сейчас переключает VPN','the router is switching VPN now'],opkg:['пакет не установился','the package did not install']},
  'VPN-OWN-494':{gone:['флешка пропала','the stick is gone'],offline:['роутер отключил флешку','the router disconnected the stick'],io:['проверочная запись не удалась','the test write failed']}};
function evNum(v){var n=Number(v);return String(v)!==''&&isFinite(n)?n:null;}
function evSay(k,v){var n=evNum(v);  // the value of one field in words; null = nothing to say
  if(k==='channel'||k==='lane'||k==='line')return evLine(v);
  if(k==='tunnel')return evTunnel(v);
  if(k==='server')return t('сервер ','server ')+evSrvName(v);
  if(k==='country')return t('страна ','country ')+(infoCountry(v)||v);
  if(k==='cause'){var c=EV_CAUSE[v];return c?t('причина: ','reason: ')+t(c[0],c[1]):null;}
  if(k==='seconds'||k==='retry_in'||k==='hs_age'){if(n===null||n<0)return null;
    if(k==='hs_age')return n<1?t('сервер ответил только что','the server answered just now'):t('сервер отвечал ','the server answered ')+secs(Math.round(n*10))+t(' назад',' ago');
    return t(EV_WORDS[k][0],EV_WORDS[k][1])+' '+secs(Math.round(n*10));}
  if(k==='loss')return n===null?null:t('потери ','losses ')+n+' %';
  if(k==='rtt')return n===null?null:t('задержка ','delay ')+n+' '+t('мс','ms');
  return t(EV_WORDS[k][0],EV_WORDS[k][1])+' '+v;}
function evEnd(tid,sid){
  if(typeof tid!=='string'||!/^[tv][0-9]+$/.test(tid))return null;
  var s=(typeof ovSt==='function'&&ovSt())||{},ov=tid.charAt(0)==='v',prov=null;
  try{prov=infoProvider(s,{tunnel:tid,proto:ov?'OpenVPN':'WireGuard'});}catch(e){prov=null;}
  var x=sid&&INFO_SRV[sid]||null,parts=[];
  if(prov)parts.push(prov);parts.push(ov?'OpenVPN':'WireGuard');parts.push(t('туннель ','tunnel ')+tid);
  if(x){var ip=String(x.host||'').replace(/:\d+$/,'');if(ip)parts.push(ip);else if(x.name)parts.push(x.name);if(x.country)parts.push(infoCountry(x.country));}
  else if(sid)parts.push(sid);
  return parts.join(' · ');}
function evDetailHTML(raw,ev){  // ev = {time (wall clock), code} of the line, when the caller knows them
  var f=String(raw==null?'':raw).trim();if(!f)return '';
  if(!/(?:^|\s)[a-z_]+=/.test(f))return '<span class="small mute">'+esc(f)+'</span>';
  var kv={},words=[];f.split(/\s+/).forEach(function(p){var i=p.indexOf('=');if(i>0)kv[p.slice(0,i)]=p.slice(i+1);});
  if(kv.setting){var v=kv.value!==undefined?' = '+kv.value:'';words.push(t('настройка ','setting ')+kv.setting.replace(/^set:/,'')+v+(kv.applies==='now'?t(', действует сразу',', acts at once'):kv.applies==='next'?t(', со следующего включения',', from the next start'):''));}
  var evF=evEnd(kv.from,kv.from_server),evT=evEnd(kv.to,kv.to_server),evDone=false;
  Object.keys(EV_WORDS).forEach(function(k){var v=kv[k];if(v===undefined||v===''||v==='-'||((k==='tried'||k==='probed')&&v==='0'))return;
    if(k==='seconds'&&kv.kind&&TRANS_KIND[kv.kind]||k==='server'&&ev&&ev.code==='VPN-OWN-012')return;  // said in the title already
    if(k==='seconds'&&ev&&(ev.code==='VPN-OWN-670'||ev.code==='VPN-OWN-676')&&evNum(v)!==null){words.push(t('без интернета ','without internet ')+secs(Math.round(Number(v)*10)));return;}
    if((k==='from'||k==='to')&&!(evF&&evT)){words.push(t(EV_WORDS[k][0],EV_WORDS[k][1])+' '+(/^[tv]\d+$/.test(v)?evTunnel(v):v));return;}
    if((k==='from'||k==='to')&&evF&&evT){if(!evDone){words.push(t('с ','from ')+evF+' → '+t('на ','to ')+evT);evDone=true;}return;}  // a13-122: both ends in words
    /* 30.11 a12-110 (owner): tried = every real attempt of the episode, split by protocol: «9 (WG 5 · OpenVPN 4)» */
    if(k==='tried'&&(kv.tried_wg!==undefined||kv.tried_ovpn!==undefined))v+=' (WG '+(kv.tried_wg||'0')+' · OpenVPN '+(kv.tried_ovpn||'0')+')';
    var w=evSay(k,v);if(w)words.push(w);});
  /* a13-149: retry_at is the router's uptime - said as the clock time; only when it lies close after the line itself (a line of an earlier boot has another uptime) */
  if(evNum(kv.retry_at)!==null){var rw=typeof ovWall==='function'?ovWall(Number(kv.retry_at)):null,at=ev&&typeof ev.time==='number'?ev.time:null;
    words.push(rw!==null&&at!==null&&rw>=at-5&&rw<=at+10800?t('следующая попытка в ','next attempt at ')+fmtTime(rw):t('следующая попытка позже','next attempt later'));}
  var wm=ev&&EV_WHY[ev.code],wv=wm&&(wm[kv.why]||wm[kv.reason]);if(wv)words.push(t(wv[0],wv[1]));else if(ev&&ev.code==='VPN-OWN-159'&&/^VPN-OWN-/.test(kv.why||''))words.push(t('остальные серверы пока на паузе','the other servers are paused for now'));
  if(evNum(kv.asked)&&evNum(kv.answered)!==null)words.push(t('открылось сайтов: ','sites opened: ')+kv.answered+t(' из ',' of ')+kv.asked);
  if(ev&&ev.code==='VPN-OWN-040'&&kv.live)words.push(kv.live==='true'?t('сервер ответил','the server answered'):kv.live==='false'?t('сервер не ответил','the server did not answer'):t('ответ покажет следующая запись','the next record shows the answer'));
  var ok=ev&&EV_OK[ev.code],yes=/^(true|да|1)$/.test(kv.ok||'');
  if(ok&&kv.ok!==undefined)words.push(t(ok[yes?0:1][0],ok[yes?0:1][1])+(!yes&&ev.code==='VPN-OWN-290'&&EV_TRY[kv.why]?' ('+t(EV_TRY[kv.why][0],EV_TRY[kv.why][1])+')':''));
  /* round 4 / Nano X1 (the window between the command's check and the daemon taking the owner's pick): when the daemon drops or refuses the queued request
     the journal says why, in words - the owner is not left waiting for a server change that will not come */
  var PICK_WHY={'owner-pick-executor-not-ready':['выбранный вами сервер не включён: туннель остановился раньше','the server you chose is not used: the tunnel stopped before'],
    'stale-owner-pick':['ваш выбор сервера устарел: сервер или настройки изменились','your choice of a server is outdated: the server or the settings changed'],
    'owner-pick-not-started':['выбранный вами сервер не включён: он на паузе, у аккаунта нет свободного подключения или роутер занят. Выберите его ещё раз','the server you chose is not used: it is paused, the account has no free connection or the router is busy. Choose it again']};
  if(PICK_WHY[kv.why])words.push(t(PICK_WHY[kv.why][0],PICK_WHY[kv.why][1]));
  /* a12-111 probeguard: VPN-OWN-542 / 543 probe=alive - the OpenVPN host answered the check without a login (a real login follows) */
  if(kv.probe==='alive')words.push(t('сервер OpenVPN ответил на проверку','the OpenVPN server answered the check')+(kv.rtt_ms?' ('+kv.rtt_ms+' '+t('мс','ms')+')':''));
  return (words.length?'<span class="small mute" data-ev-words>'+esc(words.join(' · '))+'</span>':'')+
    '<details class="evdev small"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono tiny mute" data-ev-raw>'+esc(f)+'</span></details>';
}
var TRANS_KIND={'provider-failover':['Переход на резервного провайдера','To the reserve provider'],'provider-bridge':['Мост через резервного провайдера','Bridge through the reserve provider'],
  'provider-return':['Возврат на основного провайдера','Back to the main provider'],'provider-return-dark':['Возврат на основного провайдера (без трафика)','Back to the main provider (no traffic)'],
  'server-change':['Смена сервера','Server change'],'protocol-change':['Смена протокола','Protocol change'],'bridge-start':['Уход на мост','To the bridge'],
  'bridge-back':['Возврат с моста','Back from the bridge'],'bridge-end':['Мост: никто не ответил','Bridge: nobody answered'],'return-primary':['Возврат на основной','Back to the primary'],
  'walk-exhausted':['Ни один сервер не ответил','No server answered'],'recovered':['Тот же сервер ответил','The same server answered'],
  'power-cut':['Прервано отключением питания','Cut by a power loss']};  /* a12-103 flash: VPN-OWN-380, from the flash journal (ov_tlog.merge) */
/* a12-110 (data accuracy): a duration of a minute and more is said in minutes («43 мин 55 с», «1 ч 12 мин»), never «2635 с» */
function secs(ds){if(typeof ds!=='number'||!isFinite(ds))return '—';var v=ds/10;if(v<60)return (v<10?v.toFixed(1):String(Math.round(v))).replace('.',locale==='en'?'.':',')+' '+t('с','s');
  var r=Math.round(v),h=Math.floor(r/3600),m=Math.floor(r%3600/60),s=r%60;return h?h+' '+t('ч','h')+' '+m+' '+t('мин','min'):m+' '+t('мин','min')+(s?' '+s+' '+t('с','s'):'');}
var OWN_MINE={'VPN-OWN-051':1,'VPN-OWN-129':1,'VPN-OWN-163':1,'VPN-OWN-231':1,'VPN-OWN-225':1,'VPN-OWN-135':1,'VPN-OWN-177':1,'VPN-OWN-178':1,'VPN-OWN-184':1};
var OWN_SW={'VPN-OWN-034':1,'VPN-OWN-175':1,'VPN-OWN-712':1,'VPN-OWN-012':1,'VPN-OWN-063':1,'VPN-OWN-203':1,'VPN-OWN-195':1,'VPN-OWN-196':1};

/* ---------- the snapshot ---------- */
function infoLead(){return typeof ovLead==='function'?ovLead():'gl';}
function infoShown(){return typeof ovShown==='function'?ovShown():'gl';}
function infoAge(){return typeof OVS!=='undefined'&&OVS.rt?Math.max(0,Math.round((Date.now()-OVS.rt)/1000)):null;}
function infoNodata(src){
  if(src==='own'||src==='switching'){
    var s=typeof ovSt==='function'?ovSt():null,age=infoAge(),xs=typeof ovState==='function'?ovState():null;
    /* a13-137: the router says the state is not fresh (meta.fresh false: old, the service is not running, another boot) - ONE line with its reason */
    if(xs&&xs.meta.fresh===false)return {reason:'stale',why:xs.meta.stale_reason,at:xs.meta.made_at,text:t(String((xs.headline||{}).text||'Нет свежих данных'),String((xs.headline||{}).text_en||'No fresh data'))+infoAsOf(xs)};
    if(!s&&typeof OVS!=='undefined'&&OVS.fail)return {reason:'no-answer',text:t('Нет ответа роутера: модуль «Свой VPN» не прислал состояние; страница ничего не угадывает. Проверьте питание и сеть роутера; страница повторит запрос сама.',
      'No answer from the router: the «Own VPN» module sent no state; the page guesses nothing. Check the router power and network; the page asks again by itself.')};
    if(!s)return {reason:'loading',text:t('Состояние ещё не прочитано: страница ждёт первый ответ модуля «Свой VPN».','The state is not read yet: the page waits for the first answer of the «Own VPN» module.')};
    if(xs&&ovStale()||!xs&&age!=null&&age>INFO_STALE)return {reason:'stale',age:age,text:t('Данные устарели: последний ответ модуля был '+ageText(age)+' назад. Показано последнее известное состояние.','The data is old: the last answer of the module came '+ageText(age)+' ago. The last known state is shown.')};
    return null;
  }
  var st=HV.st||{};
  if(st.rpc_error||!uiRouterAnswered(st))return {reason:'no-answer',text:t('Нет ответа роутера: служба продукта не прислала состояние; страница ничего не угадывает.','No answer from the router: the product service sent no state; the page guesses nothing.')};
  if(V&&V.d&&V.d.dataUnavailable)return {reason:'stale',text:t('Данные устарели: роутер давно не присылал свежих проверок.','The data is old: the router has sent no fresh checks for a while.')};
  return null;
}
/* «по состоянию на ЧЧ:ММ» of a state that is not fresh (its made_at, the router's wall clock) */
function infoAsOf(x){var w=x&&x.meta?x.meta.made_at:null;return typeof w==='number'&&w>1e9&&typeof fmtTime==='function'?' · '+t('по состоянию на ','as of ')+fmtTime(w):'';}
function infoSnap(){
  if(!V)V=snap();
  var lead=infoLead(),shown=infoShown(),src=shown==='own'?'own':lead==='switching'?'switching':'gl';
  var out={src:src,lead:lead,nodata:infoNodata(src),version:infoVersion()};
  if(typeof ovLoading==='function'&&ovLoading()){infoNone(out);infoLoadingState(out);return out;}  // a12-98 U-07: not read yet = «Загрузка…», never the GL view
  var state=typeof ovState==='function'?ovState():null;
  if(state&&lead==='unknown'){
    infoNone(out);
    var h=state.headline||{};
    out.band.title=t(h.text||'Режим неизвестен',h.text_en||'Unknown mode');
    out.band.code=h.code||null;out.band.lamp=h.level==='bad'?'r':'n';
    out.nodata={reason:'unknown',text:out.band.title+(h.code?' · '+h.code:'')};
    return out;
  }
  if(infoNoAnswer())return infoNone(out);
  try{if(src==='gl')infoGl(out);else infoOwn(out);}catch(e){out.band={lamp:'n',title:t('Нет данных','No data'),sub:'',prot:''};out.err=String(e&&e.message||e);}
  if(out.nodata)infoQuiet(out);
  return out;
}
/* owner 26.11 (a12-82 residue): neither the product service nor the own VPN module answered - who leads VPN is UNKNOWN. One banner with
   the reason (snapshot.nodata), the band «Состояние неизвестно — нет ответа роутера», the mode switch disabled without a claim who leads,
   grey header lamps, channel cards «нет данных» (no advice to choose a pair), no Auto line, no «ещё не было» claims */
function infoNoAnswer(){
  var st=HV.st||{},prod=!!st.rpc_error||!uiRouterAnswered(st);
  var own=typeof ovSt==='function'&&!ovSt()&&typeof OVS!=='undefined'&&OVS.fail===true;
  return prod&&own||own&&!ovState()&&!OVS.last;  // a13-152: the module did not answer once - the page never says «GL runs VPN» by itself
}
/* a12-98 U-07: the state of the module is not read yet - neutral band «Загрузка…» with the code of «waiting for the router's VPN data» (VPN-PAIR-163) */
function infoLoadingState(o){
  o.nodata={reason:'loading',text:t('Состояние ещё не прочитано: страница ждёт первый ответ роутера. ','The state is not read yet: the page waits for the first answer of the router. ')+codeText('PAIR-WAITING-VENDOR')};
  o.band={lamp:'n',key:'loading',title:t('Загрузка…','Loading…'),sub:'',prot:'',code:'PAIR-WAITING-VENDOR'};
  return o;
}
function infoNone(o){
  o.src='none';o.lead='unknown';
  var alone=!(HV.st||{}).rpc_error&&uiRouterAnswered(HV.st||{});  /* a13-152: the product answered, the VPN module did not */
  o.nodata={reason:'no-answer',text:alone?t('Модуль «Свой VPN» не ответил, поэтому кто ведёт VPN — неизвестно; страница ничего не угадывает и повторяет запрос сама.','The «Own VPN» module did not answer, so who runs VPN is unknown; the page guesses nothing and asks again by itself.'):t('Нет ответа роутера: ни служба продукта, ни модуль «Свой VPN» не прислали состояние, поэтому кто ведёт VPN — неизвестно; страница ничего не угадывает. Проверьте питание и сеть роутера; страница повторяет запрос сама.',
    'No answer from the router: neither the product service nor the «Own VPN» module sent its state, so who runs VPN is unknown; the page guesses nothing. Check the router power and network; the page asks again by itself.')};
  o.band={lamp:'n',key:'no-answer',title:alone?t('Режим неизвестен — модуль VPN не ответил','Mode unknown - the VPN module did not answer'):t('Состояние неизвестно — нет ответа роутера','State unknown - no answer from the router'),sub:'',prot:'',code:null};
  o.primary={role:'primary',label:t('Основной канал','Primary channel'),none:true,rows:[]};
  o.reserve={role:'reserve',label:t('Резерв','Reserve'),none:true,rows:[]};
  o.events=[];o.trans={rows:[]};o.lines=[];o.lanes=null;o.servers=null;
  o.day={tiles:[['—',t('время с VPN','time with VPN')],['—',t('переходов','switches')],['—',t('среднее переключение','average switch')],['—',t('без интернета при переходах','without internet in transitions')]]};
  o.hdr={net:{lamp:'n',label:t('Интернет','Internet')},second:{id:'vpn',lamp:'n',label:'VPN'}};
  o.autoLine=null;o.holdGl=null;o.hold={waiting:[]};o.bridge=false;o.taken=null;
  return o;
}
/* owner 26.11 (2): «нет данных» is said ONCE (the banner of snapshot.nodata) - the cards, tiles and lists show «—» instead of repeating it */
var INFO_NODATA=/^(нет (свежих )?данных|no (fresh )?data)$/i;
function infoQuiet(o){
  var q=function(v){return typeof v==='string'&&INFO_NODATA.test(v.trim())?'—':v;};
  ['primary','reserve'].forEach(function(k){var c=o[k];if(!c)return;c.rows=(c.rows||[]).map(function(r){return [r[0],q(r[1])];});c.title=q(c.title);c.label=c.label.replace(/ · (нет данных|no data)$/i,'');});
  if(o.day)o.day.tiles=o.day.tiles.map(function(x){return [q(x[0]),x[1]];});
}
function infoVersion(){var v=VER();return {pkg:v.pkg,app:v.app,page:'ui'+String(HV_UI_MODULE).replace(/^dashboard/,''),view:HV.view==='f1'?'f1':'f5',design:designName(),model:v.model,detected:v.detected};}

/* «Свой VPN»: everything from ownvpn_status */
/* a12-107: the networks of the router and their paths, as the module applies them (status.nets) - «Через VPN: LAN, гостевая сеть …» */
function infoNetName(n){return n.lan||n.fixed||n.dev==='br-lan'?'LAN':n.name==='guest'?t('гостевая сеть','guest network'):String(n.name||n.dev);}
function infoNetsLine(nets){var by=function(m){return nets.filter(function(n){return n&&n.mode===m;}).map(infoNetName);},v=by('vpn'),d=by('direct'),k=by('block');
  return t('Через VPN: ','Through VPN: ')+(v.join(', ')||'—')+(d.length?' · '+t('напрямую (мимо VPN): ','direct (outside the VPN): ')+d.join(', '):'')+(k.length?' · '+t('заблокированы: ','blocked: ')+k.join(', '):'');}
/* a12-117 (owner 03.12 «в карточке: провайдер, IP, протокол»): the provider of a member from status.providers (account ids wg:iN / ovpn:vN), else by the
   server name (nordvpn.com) */
function infoProvider(s,m){
  var pv=infoObj(s.providers),tid=String(m&&m.tunnel||''),key=m&&m.proto==='OpenVPN'?'ovpn:'+tid:'wg:'+tid.replace(/^t/,'i'),out=null;
  infoArr(pv.list).forEach(function(p){if(!out&&p&&infoArr(p.accounts).some(function(a){return a&&a.id===key;}))out=p.title||p.name||null;});
  if(m&&m.proto!=='OpenVPN'){  // a13-119 (owner 03.12 «показывать Proton, когда он несёт»): the module names the provider of every WireGuard tunnel (status.tunnels[].provider)
    var tn=infoArr(s.tunnels).filter(function(z){return z&&z.tunnel===tid;})[0],pn=tn&&tn.provider;
    if(typeof pn==='string'&&pn!=='other')return {nordvpn:'NordVPN',proton:'Proton',mullvad:'Mullvad'}[pn]||pn;
  }
  if(out)return out;
  var nm=String(m&&(m.server||m.host)||'');return /nordvpn\./i.test(nm)?'NordVPN':/proton/i.test(nm)?'Proton':null;
}
function infoProtoName(m){return m&&m.proto==='OpenVPN'?'OpenVPN':'WireGuard';}
function infoOwn(o){
  var x=typeof ovState==='function'?ovState():null;
  infoOwnLayout(o,x);
  if(x)infoFromState(o,x);
}
/* a13-137: the snapshot of «Свой VPN» from the router's state - the band (headline), the header lamps (headline level, internet.lan), the pair cards
   (pair.carrier / reserve with their verdicts and facts), the lanes (lanes[].state), the servers (servers[].state), «За 24 часа» (stats24: the SAME
   vpn_pct as the page «Статистика»), the events (journal.tail), the OpenVPN hosts (ovpn_hosts). A state that is not fresh: every current lamp grey. */
var INFO_LV={ok:'g',warn:'y',bad:'r',nodata:'n'};
var INFO_SRVST={alive:'work',checking:'unchecked',wait_sites:'unchecked',unchecked:'unchecked',paused:'pause',dead:'dead',off:'off',empty:'off'};
var INFO_LNST={alive:'ok',checking:'sw',wait_sites:'sw',dead:'dead',off:'off'};
function infoPct(v){return typeof v==='number'?String(v).replace('.',locale==='en'?'.':',')+' %':'—';}
function infoFromState(o,x){
  var stale=typeof ovStale==='function'?ovStale():x.meta.fresh===false,h=infoObj(x.headline),pair=infoObj(x.pair);
  var c=typeof ovStateMember==='function'?ovStateMember(pair.carrier,stale):null,r=typeof ovStateMember==='function'?ovStateMember(pair.reserve,stale):null;
  var b=o.band||{};
  b.lamp=stale?'n':INFO_LV[h.level]||'n';b.key=stale?'stale':h.key;b.title=t(String(h.text||''),String(h.text_en||h.text||''));b.code=codeOk(h.code)?h.code:null;
  b.icons=stale?[]:infoArr(h.icons).slice();b.line=null;
  if(c&&!stale)b.sub=[infoCountry(c.country),c.proto,c.server,(function(){var ip=String(c.host||'').split(':')[0];return ip&&ip!==c.server?ip:'';})()].filter(Boolean).join(' · ');
  else if(stale)b.sub=infoAsOf(x).replace(/^ · /,'');
  var pr=infoObj(x.protection);
  if(!stale){
    if(pr.state==='ok'){
      b.prot=infoArr(pr.guests).length?infoNetsLine(pr.guests):t('Защита модуля подтверждена','Module protection confirmed');
      if(pr.ipv6==='blocked')b.prot+=' · '+t('IPv6 наружу закрыт','IPv6 out blocked');
    }else if(pr.lan_block===true&&pr.why==='hold')b.prot=t('Переключается: сеть держит блокировка возврата','Switching: the return block holds the network');
    else b.prot=pr.why==='nft'?t('Защита модуля не подтверждена: таблица межсетевого экрана не найдена','Module protection unconfirmed: firewall table missing'):
      t('Защита модуля не подтверждена','Module protection unconfirmed');
    if(typeof pr.bridge==='boolean')b.prot+=' · '+(pr.bridge?t('мост включён','bridge on'):t('мост выключен','bridge off'));
  }
  o.band=b;
  var cardRows=function(card,m){if(!card||!m)return;
    card.host=m.server||m.host;card.code=m.ok===false?m.code:null;
    if(m.authWait){card.pick=null;card.sw=null;}
    card.lamp=m.connecting?'y':m.ok===false?'r':m.ok===true?'g':'n';
    card.rows=card.rows.map(function(rw){var k=rw[0];
      if(k===t('Задержка','Latency'))return [k,m.ok===false?'—':m.rtt!=null?Math.round(m.rtt)+' '+t('мс','ms'):t('нет замера','not measured')];
      if(k===t('Потери','Loss'))return [k,m.loss!=null?m.loss+' %':t('нет замера','not measured')];
      if(k===t('Серверов','Servers'))return [k,m.count+' · '+t('рабочих ','working ')+m.working+(m.unchecked>0?' · '+t('не проверено ','not checked ')+m.unchecked:'')];
      if(k===t('Страна','Country'))return [k,infoCountry(m.country)||'—'];
      if(k===t('Провайдер','Provider'))return [k,m.provider||'—'];
      return rw;});};
  cardRows(o.primary,c);cardRows(o.reserve,r);
  if(!stale&&o.primary&&infoObj(x.internet).lan!=='up'){
    o.primary.active=false;
    o.primary.label=t('Основной канал','Primary channel');
    if(o.primary.lamp==='g')o.primary.lamp='n';
  }
  if(!stale&&o.reserve&&r&&r.proto==='OpenVPN'&&r.ok===false){
    if(r.code==='VPN-OWN-126'||r.authWait){
      var left=r.authWait;
      o.reserve.rows.forEach(function(row){if(row[0]===t('Состояние','State'))row[1]=left>0?
        t('Пауза после отказа входа, осталось ','Login refused, retry pause remaining ')+Math.ceil(left)+t(' с',' s'):
        t('Нет разрешённого сервера для входа','No eligible server for login');});
    }
  }
  if(stale){
    b.title=t('Нет свежих данных','No fresh data');
    b.prot=t('Защита не подтверждена','Protection unconfirmed');
    if(o.primary){o.primary.active=false;o.primary.label=t('Последний основной канал','Last primary channel');}
    [o.primary,o.reserve].forEach(function(k){if(k){k.pick=null;k.sw=null;}});
  }else if(o.reserve&&r&&r.awaiting){
      o.reserve.lamp='n';o.reserve.label=t('Резерв · ждём проверку','Reserve · awaiting check');
      o.reserve.rows.forEach(function(row){if(row[0]===t('Состояние','State'))row[1]=t('Нет свежей проверки сайтов','No fresh site check');});
  }
  /* the servers lists */
  var srv=infoArr(x.servers).filter(function(s){return s&&typeof s.id==='string';}).map(function(s){var f=infoObj(s.facts),ft=infoObj(f.tunnel),fi=infoObj(f.icmp);
    return {id:s.id,name:s.name||s.host||s.id,host:s.host||null,country:s.country||null,tunnel:s.tunnel||null,proto:s.proto==='ovpn'?'ovpn':'wg',
      state:stale&&(s.state==='alive'||s.state==='dead')?'unchecked':INFO_SRVST[s.state]||'unchecked',ping:typeof ft.ms==='number'?ft.ms:typeof fi.ms==='number'?fi.ms:null};});
  srv.forEach(function(s){INFO_SRV[s.id]={name:s.name,country:s.country,host:s.host};});
  o.servers={wg:srv.filter(function(s){return s.proto==='wg';}),ovpn:srv.filter(function(s){return s.proto==='ovpn';})};
  o.ovpn=infoObj(x.ovpn_hosts);o.stale=stale;o.asof=stale?infoAsOf(x):'';
  /* the lanes */
  /* the lanes: every row from state.lanes (the router's state per lane), the server counts from state.servers of the lane's tunnel */
  var at=typeof x.meta.made_at==='number'?x.meta.made_at:null,list=infoArr(x.lanes).filter(function(l){return l&&typeof l.id==='string';}).map(function(y){
    var v=infoObj(y.via),f=infoObj(infoObj(y.facts).tunnel),st=stale?'none':INFO_LNST[y.state]||'none',mem=infoObj(y.servers),cc=y.country||null;
    return {id:y.id,set:y.set||null,n:y.n,name:infoLaneName({name:y.name},y.n,infoCountry(cc)),cc:cc,country:infoCountry(cc),proto:v.proto==='ovpn'?'OpenVPN':v.proto==='wg'?'WireGuard':null,
      server:v.follow?t('через туннель пары','through the pair tunnel'):(v.name||v.server||null),follow:v.follow?{via:v.tunnel,dev:null}:null,st:st,state:y.state,rtt:typeof f.ms==='number'?f.ms:null,loss:typeof f.loss==='number'?f.loss:null,
      count:typeof mem.n==='number'?mem.n:0,working:stale||typeof mem.alive!=='number'?0:mem.alive,since:typeof y.since==='number'&&at!=null?Math.max(0,at-y.since):null,
      domains:infoObj(y.targets).domains,nets:infoObj(y.targets).nets,authWait:ovAuthLeft(x,y),
      code:stale?null:ovAuthLeft(x,y)?'VPN-OWN-113':codeOk(y.why)?y.why:LANE_CODE[st]||null,enabled:y.enabled!==false};});
  list.sort(function(a,b){return LANE_ORDER[a.st]-LANE_ORDER[b.st]||(a.st==='ok'?(a.rtt==null?1e9:a.rtt)-(b.rtt==null?1e9:b.rtt):0)||a.n-b.n;});
  var cnt={ok:0,sw:0,dead:0,none:0,off:0};list.forEach(function(l){cnt[l.st]++;});
  o.lanes={list:list,cnt:cnt,mode:(x.mode||{}).raw||null,pair:c?{proto:c.proto,server:c.server||c.host,cc:c.country,country:infoCountry(c.country),rtt:c.rtt,loss:c.loss,count:c.count,working:c.working,
    lamp:stale?'n':ovLanLamp(x),since:!stale&&c.ok===true&&typeof c.since==='number'&&at!=null?Math.max(0,at-c.since):null,
    reserve:r?{proto:r.proto,ok:r.awaiting?null:r.ok,connecting:r.connecting}:null}:null};
  /* «За 24 часа»: the same numbers as the page «Статистика» (stats24 of the state) */
  var s24=infoObj(x.stats24),tr=infoObj(s24.transitions);
  o.day={tiles:[[infoPct(s24.vpn_pct),t('время с VPN','time with VPN')],[typeof tr.n==='number'?(tr.complete===false?'≥ ':'')+tr.n:'—',t('переключений за 24 ч','switches in 24 h')],
    [typeof tr.avg_s==='number'?secs(Math.round(tr.avg_s*10)):'—',t('среднее переключение','average switch')],[typeof tr.gap_s==='number'?secs(Math.round(tr.gap_s*10)):'—',t('пауза при самих переключениях','the pause of the switches themselves')]],
    note:t('В длительность переключений не входит время, когда интернета не было у самого провайдера.','The length of a switch does not include the time without internet from the provider itself.')+(o.asof?' '+o.asof.replace(/^ · /,''):''),pct:typeof s24.vpn_pct==='number'?s24.vpn_pct:null};
  /* the events: the journal tail of the state (wall clock, newest first) */
  var jt=infoArr(infoObj(x.journal).tail).filter(function(e){return e&&typeof e.t==='number'&&typeof e.code==='string';});
  o.events=jt.map(function(e){var row=infoEvRow([e.t,e.code,e.fields||'',e.n||1],true);row.id=e.id;if(e.short&&row.problem){row.problem=false;row.lamp='n';row.title+=' · '+t('короткий провал, не потеря','a short drop, not a loss');}return row;});
  /* the header lamps */
  var net=infoObj(x.internet);
  if(o.hdr){o.hdr.net.lamp=stale?'n':ovLanLamp(x);o.hdr.net.code=!stale&&net.lan==='down'?b.code:null;o.hdr.net.icons=(b.icons||[]).filter(function(k){return k!=='wg'&&k!=='ovpn';});
    o.hdr.second.icons=stale?[]:b.icons.filter(function(k){return k==='wg'||k==='ovpn';}).concat(cnt.ok?[['lane',cnt.ok]]:[]);
    o.hdr.second.lamp=stale?'n':INFO_LV[h.level]||'n';}
}
function infoOwnLayout(o,core){
  var s=(typeof ovSt==='function'?ovSt():null)||{},p=core?{carrier:ovStateMember(infoObj(core.pair).carrier,ovStale()),reserve:ovStateMember(infoObj(core.pair).reserve,ovStale())}:s.channels?ovPair(s):{carrier:null,reserve:null},srv=core?[]:infoServers(s),set=infoObj(s.settings);
  if(core)infoArr(core.servers).forEach(function(x){if(x&&typeof x.id==='string')INFO_SRV[x.id]={name:x.name||x.host||x.id,country:x.country||null,host:x.host||null};});  // a13-149: before the transitions name their servers
  var byId={};srv.forEach(function(x){byId[x.id]=x;});
  var ctlLoss=infoObj(infoObj(s.ctl).loss);
  var hostSrv=function(h){var b=String(h||'').split(':')[0];return srv.filter(function(x){return x.host===b;})[0]||null;};
  var member=function(m){if(!m)return null;
    if(core){m.lamp=m.awaiting?'n':m.connecting?'y':m.ok===false?'r':m.ok===true?'g':'n';return m;}
    var sv=m.server?byId[m.server]:hostSrv(m.host);var ofTun=srv.filter(function(x){return x.tunnel===m.tunnel;});
    if(!ofTun.length&&m.proto==='OpenVPN')ofTun=srv.filter(function(x){return x.proto==='ovpn';});
    var hk='h:'+String(m.host||'').split(':')[0],lp=sv&&Array.isArray(ctlLoss[sv.id])?ctlLoss[sv.id]:Array.isArray(ctlLoss[hk])?ctlLoss[hk]:null;  // a12-116: OpenVPN hosts too  // a12-114: the background loss probe (ctl.loss) fills an empty latency / loss
    return {proto:m.proto,tunnel:m.tunnel,server:sv?sv.name:(m.server||null),host:m.host||(sv&&sv.host)||null,country:sv?sv.country:null,rtt:m.rtt!=null?m.rtt:(lp&&lp[1]>=0?lp[1]:null),loss:m.loss!=null?m.loss:(lp?lp[0]:null),down:!!m.down,
      ok:m.ok,connecting:!!m.connecting,code:m.code||null,lamp:m.connecting?'y':m.ok===false?'r':m.ok===true?'g':'n',
      count:ofTun.length,working:ofTun.filter(function(x){return x.state==='work';}).length,unchecked:ofTun.filter(function(x){return x.state==='unchecked';}).length};};
  var c=member(p.carrier),r=member(p.reserve),br=core?(infoObj(infoObj(core.pair).bridge).active?core.pair.bridge:null):s.bridge&&typeof s.bridge==='object'?s.bridge:null,ctl=infoObj(s.ctl),hold=infoObj(ctl.hold);
  var evs=core?[]:infoArr(s.events).filter(function(e){return Array.isArray(e)&&typeof e[1]==='string'&&codeOk(e[1]);});
  var lastCode=evs.length?evs[evs.length-1][1]:s.code;
  var waiting=Object.keys(hold).filter(function(k){return hold[k]&&typeof hold[k].since==='number';}).map(function(k){return {channel:k,country:hold[k].cc,out:typeof hold[k].out==='number'};});
  var gh=s.hold&&typeof s.hold==='object'?s.hold:null;
  o.holdGl={setting:set.hold_gl!==false,held:gh?{since:gh.since,miss:gh.miss,devs:infoArr(gh.devs)}:null};
  o.hold={waiting:waiting};
  o.bridge=!!br;
  /* the state band */
  var b;
  if(core)b={key:infoObj(core.headline).key};
  else{
  if(s.mode==='restoring'&&gh)b={lamp:'y',key:'gl-hold',title:t('Возврат к GL: ждём VPN GL','Back to GL: waiting for GL\'s VPN'),code:'VPN-OWN-232',
    sub:t('Блокировка сети держится, пока VPN GL не подтверждён','The network block holds until GL\'s VPN is confirmed')};
  else if(s.mode==='restoring')b={lamp:'y',key:'restoring',title:t('Управление возвращается к GL','Control is going back to GL'),code:'VPN-OWN-163',sub:''};
  else if(s.mode==='enabling')b={lamp:'y',key:'enabling',title:t('Модуль берёт VPN на себя','The module is taking VPN over'),code:'VPN-OWN-135',sub:''};
  else if(s.mode==='on'&&s.enable&&s.enable.code==='VPN-OWN-374')b={lamp:'y',key:'enable-ovpn',title:t('WireGuard молчит: пробуем OpenVPN','WireGuard is silent: trying OpenVPN'),code:'VPN-OWN-374',  // a12-102
    sub:t('Сеть ждёт без интернета, напрямую ничего не выходит; не подключится - управление вернётся GL','The network waits without internet, nothing goes out directly; if it does not connect, control goes back to GL')};
  else if(o.lead==='unknown'&&ovSt())b={lamp:'r',key:'mode-unknown',title:t('Режим модуля неизвестен','The module mode is unknown'),code:/^VPN-OWN-(147|227)$/.test(s.code||'')?s.code:'VPN-OWN-147',
    sub:t('Модуль сообщил: файл режима повреждён или пропал. Защита (Kill Switch) стоит, Auto не запускается.','The module reported: the mode file is damaged or missing. The kill switch stays, Auto does not start.')};
  else if(s.wan==='down')b={lamp:'r',key:'wan',title:t('Нет интернета у провайдера','No internet from the provider'),code:'VPN-OWN-060',sub:t('Проверки VPN не засчитываются, пока нет WAN','VPN checks do not count while there is no WAN')};
  else if(waiting.length)b={lamp:'r',key:'hold-wait',title:t('Держим страну: ждём сервер ','Holding the country: waiting for a server of ')+(infoCountry(waiting[0].country)||waiting[0].country),code:'VPN-OWN-194',
    sub:t('Без интернета, наружу ничего не выходит; модуль продолжает пробовать серверы страны','No internet, nothing leaves; the module keeps trying the servers of the country')};
  /* a12-112 (owner 02.12 13:50 «всё, что работает, — зелёное»): the bridge carries the LAN = the internet works = GREEN (the icon says «мост»);
     amber only while the bridge budget is spent (VPN-OWN-255: the line flaps, the way back waits longer - the owner should look soon);
     critic B4 U-1: green only when the bridge carrier really answers (c.ok===true), a silent / connecting bridge tunnel stays amber */
  else if(br)b={lamp:(infoBridgeBudget(evs,br)||!(c&&c.ok===true))?'y':'g',key:'bridge',title:t('Мост: трафик на ','Bridge: traffic on ')+(c?c.proto:'—'),code:infoBridgeBudget(evs,br)?'VPN-OWN-255':(br&&br.online===true?'VPN-OWN-712':'VPN-OWN-175'),sub:t('Пока перебираются серверы упавшего канала, интернет идёт через живой туннель другого протокола','While the servers of the failed channel are tried, the internet goes through the live tunnel of the other protocol')};
  else if(c&&c.ok===false&&(!r||r.ok!==true))b={lamp:'r',key:'all-dead',title:t('Все серверы не отвечают: защита держит','No server answers: the protection holds'),code:'VPN-OWN-055',
    sub:t('Интернета нет, наружу мимо VPN ничего не выходит; модуль продолжает перебор','No internet, nothing leaves outside the VPN; the module keeps walking')};
  else if(c&&c.connecting)b={lamp:'y',key:'connecting',title:t('VPN подключается','VPN is connecting'),code:null,sub:''};
  else if(c&&c.ok===false)b={lamp:'y',key:'carrier-down',title:t('Основной канал не отвечает','The carrying channel does not answer'),code:lastCode,sub:''};
  else if(c&&c.ok===true)b={lamp:'g',key:'ok',title:t('VPN работает','VPN works'),code:null,sub:''};
  else if(c)b={lamp:'n',key:'unknown',title:t('Нет данных о несущем канале','No data on the carrying channel'),code:null,sub:''};
  else{
    /* a13-119 (owner 03.12 «чтобы "Свой VPN" не стоял выключенным молча»): when the module is off after it went back to GL, the band says WHY - the last
       return / restore / off event of the journal (001 off, 058 restored, 139 rolled back, 144 given up, 145 no GL VPN, 163 restoring, 325 off pending) */
    var RET={'VPN-OWN-001':1,'VPN-OWN-058':1,'VPN-OWN-139':1,'VPN-OWN-144':1,'VPN-OWN-145':1,'VPN-OWN-163':1,'VPN-OWN-325':1},why=null;
    if(s.mode!=='on')evs.forEach(function(e){if(RET[e[1]])why=e;});
    b={lamp:'n',key:'none',title:s.mode==='on'?t('Канал ещё не поднят','No channel up yet'):t('VPN ведёт GL','GL runs VPN'),code:why?why[1]:null,
       sub:why?t('«Свой VPN» выключен: ','«Own VPN» is off: ')+(typeof fmtTime==='function'&&typeof why[0]==='number'&&why[0]>1e9?fmtTime(why[0]):''):''};
  }
  if(c&&!b.sub)b.sub=[infoCountry(c.country),c.proto,c.server,(function(){var ip=String(c.host||'').split(':')[0];return ip&&ip!==c.server?ip:'';})()].filter(Boolean).join(' · ')  /* a13-126 (owner 05.12 «IP-адрес должен быть везде»): + the server IP */;
  else if(c&&b.key!=='mode-unknown')b.line=[infoCountry(c.country),c.proto,c.server,(function(){var ip=String(c.host||'').split(':')[0];return ip&&ip!==c.server?ip:'';})()].filter(Boolean).join(' · ')  /* a13-126 (owner 05.12 «IP-адрес должен быть везде»): + the server IP */;
  var dir=infoArr(set.direct_ifaces);
  /* B-06 (review -93): «Защищены … IPv6 закрыт» only while the mode is on and the firewall holds the module's table (status.guard) */
  var gd=s.guard&&typeof s.guard==='object'?s.guard:null,guardOk=s.mode==='on'&&!!gd&&gd.ok===true;  // a95 F94-05: the module's own verdict
  if(!guardOk)b.prot=(s.mode==='on'&&gd?t('Защита модуля не подтверждена: таблица межсетевого экрана не найдена','The module protection is not confirmed: the firewall table is not found'):
    s.mode==='enabling'||s.mode==='restoring'?(gh?t('Переключается: сеть держит блокировка возврата','Switching: the return block holds the network'):t('Переключается: защита сейчас не подтверждена','Switching: the protection is not confirmed now')):
    t('Защита модуля: нет данных межсетевого экрана','The module protection: no firewall data'))+' · '+(set.bridge==='off'?t('мост выключен','bridge off'):t('мост включён','bridge on'));
  else b.prot=(Array.isArray(s.nets)&&s.nets.length?infoNetsLine(s.nets):t('Защищены: LAN, гостевая сеть, клиенты VPN-сервера','Protected: LAN, guest network, VPN server clients')+(dir.length?t(' (напрямую: ',' (direct: ')+dir.join(', ')+')':''))+
    ' · '+t('IPv6 наружу закрыт','IPv6 out blocked')+' · '+(set.bridge==='off'?t('мост выключен','bridge off'):t('мост включён','bridge on'));
  }
  o.band=b;
  /* a12-112: the icons of what carries (stIcons in ui/indicators.js) - the colour says «works / attention / no internet», the icons say how */
  var pv=infoObj(s.providers),pvc=pv.state==='carrying',pend=infoObj(s.pending),ic=[];
  if(!core){
  var trans=!!(c&&c.ok===true&&((c.tunnel&&Array.isArray(pend[c.tunnel]))||(r&&(r.connecting||(r.tunnel&&Array.isArray(pend[r.tunnel]))))));
  if(br)ic.push('bridge');else if(set.bridge==='off'||set.bridge===0||set.bridge==='0')ic.push('nobridge');
  if(pvc)ic.push('reserve');
  if(c&&c.proto&&/^(ok|bridge|connecting|carrier-down)$/.test(b.key))ic.push(c.proto==='OpenVPN'?'ovpn':'wg');
  if(trans||/^(connecting|carrier-down|enabling|restoring|enable-ovpn)$/.test(b.key))ic.push('switch');
  if(/^(all-dead|hold-wait|gl-hold|mode-unknown)$/.test(b.key))ic.push('lock');
  b.icons=ic;
  }else pvc=infoArr(infoObj(core.headline).icons).indexOf('reserve')>=0;
  /* the two channel cards */
  o.primary=c?{role:'carrier',label:br?t('Мост · несёт трафик','Bridge · carries traffic'):pvc?t('Резервный провайдер · несёт трафик','Reserve provider · carries traffic'):t('Основной · несёт трафик','Primary · carries traffic'),title:c.proto,icons:(br?['bridge']:[]).concat(pvc?['reserve']:[],[c.proto==='OpenVPN'?'ovpn':'wg']),host:c.server||c.host,lamp:c.lamp,active:true,
    rows:[[t('Провайдер','Provider'),infoProvider(s,c)||'—'],[t('Протокол','Protocol'),infoProtoName(c)],[t('IP-адрес','IP address'),String(c.host||'').replace(/^.*?(\d+\.\d+\.\d+\.\d+(:\d+)?).*$/,'$1')||'—'],[t('Страна','Country'),infoCountry(c.country)||'—'],[t('Задержка','Latency'),c.rtt!=null?Math.round(c.rtt)+' '+t('мс','ms'):t('нет замера','not measured')],[t('Потери','Loss'),c.loss!=null?c.loss+' %':t('нет замера','not measured')],
      [t('Серверов','Servers'),c.count+' · '+t('рабочих ','working ')+c.working+(c.unchecked>0?' · '+t('не проверено ','not checked ')+c.unchecked:'')]],code:c.ok===false?c.code:null,pick:{tunnel:c.tunnel,proto:c.proto}}:null;
  o.reserve=r?{role:'reserve',label:(pvc?t('Основной провайдер · возврат · ','Main provider · return · '):br&&br.from===r.tunnel?t('Основной · ','Primary · '):t('Резерв · ','Reserve · '))+(r.connecting?t('подключается','connecting'):r.ok===true?t('готов','ready'):r.down?t('поднимается','coming up'):r.ok===false?(br&&br.from===r.tunnel?t('не отвечает','not answering'):t('не готов','not ready')):t('нет данных','no data')),
    title:r.proto,host:r.server||r.host,lamp:r.lamp,active:false,
    rows:[[t('Провайдер','Provider'),infoProvider(s,r)||'—'],[t('Протокол','Protocol'),infoProtoName(r)],[t('IP-адрес','IP address'),r.host?String(r.host):'—'],[t('Страна','Country'),infoCountry(r.country)||'—'],[t('Состояние','State'),r.down?t('не поднят','not up'):r.ok===true?t('в горячем резерве','in hot reserve'):r.connecting?t('подключается','connecting'):r.ok===false?t('не работает','failed'):t('нет данных','no data')],
      [t('Задержка','Latency'),r.ok===false?'—':r.rtt!=null?Math.round(r.rtt)+' '+t('мс','ms'):t('нет замера','not measured')],[t('Потери','Loss'),r.loss!=null?r.loss+' %':t('нет замера','not measured')],
      [t('Серверов','Servers'),r.count+' · '+t('рабочих ','working ')+r.working+(r.unchecked>0?' · '+t('не проверено ','not checked ')+r.unchecked:'')]],code:r.ok===false?r.code:null,own:true,pick:{tunnel:r.tunnel,proto:r.proto},sw:{ok:false,why:codeText('VPN-OWN-328')}}:null;
  /* a13-119 (owner 03.12 «вариант = провайдер + протокол»): every variant the module can walk, in the order it walks them - the primary provider
     (the protocol of the carrier first), then the reserve provider, then the other providers; the two on the cards are marked, the rest is
     the list of spares under the cards (provider · protocol · state) */
  var cTitle=c?infoProvider(s,c):null,rTitle=r?infoProvider(s,r):null,vs=[],pvl=infoArr(pv.list);
  pvl.forEach(function(p){if(!p)return;var title=p.title||p.name,protos=[];
    if(p.wg>0)protos.push('WireGuard');if(p.ovpn>0)protos.push('OpenVPN');
    if(p.first==='ovpn'&&protos.indexOf('OpenVPN')>0)protos=['OpenVPN'].concat(protos.filter(function(x){return x!=='OpenVPN';}));  // a13-119: the protocol the provider starts with (op variant_first)
    else if(!p.first&&c&&cTitle===title&&protos.indexOf(c.proto)>0)protos=[c.proto].concat(protos.filter(function(x){return x!==c.proto;}));
    var nproto=protos.length;
    protos.forEach(function(pr,pi){var gid=p.go&&typeof p.go==='object'?p.go[pr==='OpenVPN'?'ovpn':'wg']:null,
        role=gid?(c&&c.tunnel===gid?'carry':r&&r.tunnel===gid?'reserve':'spare'):(pvl.some(function(z){return z&&z.go;})?'spare':(c&&cTitle===title&&c.proto===pr?'carry':r&&rTitle===title&&r.proto===pr?'reserve':'spare'));
      var st=p.role==='primary'?t('основной провайдер','main provider'):p.name===pv.reserve?(pv.state==='kept'||pv.state==='carrying'?t('в горячем резерве','in hot reserve'):pv.state==='down'?t('не отвечает','no answer'):pv.state==='off'?t('выключен настройкой','off by setting'):pv.state==='empty'?t('нечего запускать','nothing to run'):t('резервный провайдер','reserve provider')):t('не выбран резервным','not chosen as reserve');
      var v={provider:title,proto:pr,role:role,state:st,order:vs.length+1,pname:p.name,pkey:pr==='OpenVPN'?'ovpn':'wg',
        canfirst:(p.role==='primary'||p.role==='reserve')&&pi>0&&nproto>1,  // «Сделать первым»: op variant_first (the main and the reserve provider only)
        canprefer:p.role==='reserve'&&pi===0,prefer:p.prefer===true,pk:p.name};  // a13-120: «Предпочитать» (op provider_prefer): the reserve provider that takes the network and keeps it
      /* the reserve provider's WireGuard tunnel exists (kept up): «Переключиться сюда» works on this spare too (the same list + button as a card) */
      /* review A03 (Codex 04.12): the channel of this variant is the module's own answer (providers_view row.go: the pair's channels first, never a
         lane's, never a mixed tunnel) - the page never guesses «the first tunnel of the provider»; none = no button */
      v.go=p.go&&typeof p.go==='object'&&p.go[pr==='OpenVPN'?'ovpn':'wg']?{tunnel:String(p.go[pr==='OpenVPN'?'ovpn':'wg']),proto:pr,moves:!(p.go_lan&&p.go_lan[pr==='OpenVPN'?'ovpn':'wg']===false)}:null;  // moves = the LAN goes onto it (round 2 A03)
      /* round 4 (independent review): an OpenVPN channel the module runs no executor for (status.ovpn has no entry: the cold reserve) cannot take a
         chosen server - the daemon has nobody to hand the request to - so no button and no picker, the reason instead */
      v.cold=!!(v.go&&pr==='OpenVPN'&&!infoObj(s.ovpn)[v.go.tunnel]);
      if(v.go&&!v.cold&&(!c||c.tunnel!==v.go.tunnel)&&(!r||r.tunnel!==v.go.tunnel))v.pick={tunnel:v.go.tunnel,proto:pr,moves:v.go.moves};
      vs.push(v);});});
  /* review A01 (Codex 04.12): the list says the order the owner SAVED (status.providers.variants), numbered; a variant that exists but is not in the order
     follows, without a number. No saved order = the default scheme (the main provider's protocols, the reserve provider's, the others). */
  var pvo=infoArr(pv.variants);
  if(pvo.length){var byk={},used={},ord=[];vs.forEach(function(x){byk[x.pname+'|'+x.pkey]=x;});
    pvo.forEach(function(q){var k=q&&q.provider+'|'+q.proto,x=byk[k];if(x&&!used[k]){used[k]=1;x.order=ord.length+1;ord.push(x);}});
    vs.forEach(function(x){var k=x.pname+'|'+x.pkey;if(!used[k]){x.extra=true;ord.push(x);}});vs=ord;
    o.vmissing=pvo.filter(function(q){return q&&!byk[q.provider+'|'+q.proto];}).map(function(q){return String(q.provider)+' · '+(q.proto==='ovpn'?'OpenVPN':'WireGuard');});}
  o.variants=vs;o.spares=vs.filter(function(x){return x.role==='spare';});
  /* a13-122 (owner 04.12 «порядок каналов задаю я»): the choices of the order editor (every provider + protocol the copy can run) and the order now */
  o.vopts=[];pvl.forEach(function(p){if(!p)return;var title=p.title||p.name;if(p.wg>0)o.vopts.push({k:p.name+'|wg',label:title+' · WireGuard'});if(p.ovpn>0)o.vopts.push({k:p.name+'|ovpn',label:title+' · OpenVPN'});});
  /* a13-124: the rows of the table «provider x protocol» (every provider of the copy, its server counts and role) and whether the order is the module's own */
  o.vprov=pvl.filter(function(p){return p&&p.name;}).map(function(p){return {name:p.name,title:p.title||p.name,wg:p.wg>0?p.wg:0,ovpn:p.ovpn>0?p.ovpn:0,role:p.role||''};});
  o.vauto=!infoArr(pv.variants).length;
  o.vnow=infoArr(pv.variants).length?infoArr(pv.variants).map(function(x){return x&&x.provider+'|'+x.proto;}):vs.map(function(x){return x.pname+'|'+x.pkey;});
  /* the events (the module journal, newest first) */
  if(!core)o.events=infoBlipFix(evs.slice().reverse().slice(0,40).map(function(e){return infoEvRow(e,false);}));
  /* transitions VPN-OWN-203: the summary table and «За 24 часа» */
  var tr=infoObj(s.transitions),summary=core?infoObj(core.stats24):null,kinds=infoArr(core?summary.switch_kinds:tr.kinds),rec=infoArr(tr.recent),now=Date.now()/1000;
  o.trans={day:core?infoObj(summary.transitions):null,since:core&&typeof summary.switch_since==='number'?summary.switch_since:null,rows:kinds.filter(function(k){return k&&(core||TRANS_KIND[k.kind]);}).map(function(k){var lr=null;
    for(var li=0;li<rec.length;li++){var event=rec[li];if(event&&(event.kind||event.k)===k.kind){
      lr=event.kind?event:{from:event.f,to:event.t,from_server:event.fs,to_server:event.ts};break;}}
    var ld=lr&&evEnd(lr.from,lr.from_server)&&evEnd(lr.to,lr.to_server)?t('с ','from ')+evEnd(lr.from,lr.from_server)+' → '+t('на ','to ')+evEnd(lr.to,lr.to_server):'';
    return {kind:k.kind,lastdesc:ld,label:Array.isArray(TRANS_KIND[k.kind])?t(TRANS_KIND[k.kind][0],TRANS_KIND[k.kind][1]):String(k.kind),n:k.n,avg:secs(k.avg_ds),max:secs(k.max_ds),
    last:secs(k.last_ds)+(typeof k.last_wall==='number'&&k.last_wall>0&&typeof fmtTime==='function'?' · '+fmtTime(k.last_wall):'')};}),total:tr.total||0,code:'VPN-OWN-203'};  // a95 A-28: + the last one
  /* E82-08: the router counts the day over ALL its kept records (transitions.day); a router without it: the listed records (at most 10) */
  if(!core){
  var dd=infoObj(tr.day),dn=0,gap=0,sum=0,part=false;
  if(typeof dd.n==='number'){dn=dd.n;gap=Number(dd.gap_ds)||0;sum=Number(dd.sum_ds)||0;part=dd.partial===true;}
  else{var day=rec.filter(function(x){return x&&typeof x.w==='number'&&now-x.w<86400;});dn=day.length;part=rec.length>=10&&dn===rec.length;
    day.forEach(function(x){sum+=x.ds||0;if(x.b!==1&&x.k!=='bridge-back'&&x.k!=='return-primary')gap+=x.ds||0;});}
  o.day={tiles:[[dn?Math.max(0,Math.round(1000-gap/864)/10).toString().replace('.',locale==='en'?'.':',')+' %':'—',t('время с VPN (по переходам модуля)','time with VPN (from the module transitions)')],
    [(part?'≥ ':'')+String(dn),t('переходов за 24 ч','transitions in 24 h')],[dn?secs(Math.round(sum/dn)):'—',t('среднее переключение','average switch')],
    [dn?secs(gap):'0 '+t('с','s'),t('без интернета при переходах','without internet in transitions')]],
    note:t('Время без WAN не учитывается.','Time without WAN is not counted.')+(part?' '+t('Роутер хранит последние 50 переходов: за сутки их было больше.','The router keeps the last 50 transitions: there were more in the day.'):'')};
  }
  /* the lines (pair + lanes) */
  var holds={};infoArr(s.holds).forEach(function(h){if(h&&h.channel)holds[h.channel]=h;});
  var pairCh=core?infoObj(core.pair):infoArr(s.channels).filter(function(x){return x&&x.role==='pair';})[0];
  var lines=[];
  if(pairCh)lines.push({id:pairCh.channel,name:t('Основная пара','Main pair'),country:infoCountry(c&&c.country||((holds[pairCh.channel]||{}).country)||null),hold:infoHoldState(holds[pairCh.channel],hold[pairCh.channel]),now:c?c.proto:'—'});
  var laneN=0;
  if(core)infoArr(core.lanes).forEach(function(y){
    if(!y||!y.id)return;
    var via=infoObj(y.via),country=infoCountry(y.country);
    lines.push({id:y.id,name:infoLaneName(y,y.n,country),country:country,dev:{set:y.set||null,channel:y.id,tunnel:via.tunnel||null,name:y.name||null},
      hold:infoHoldState(holds[y.id],y.hold),now:y.enabled===false?t('выключена','off'):via.proto==='wg'?'WireGuard':via.proto==='ovpn'?'OpenVPN':'—'});
  });
  else infoArr(s.lanes).forEach(function(l){if(!l||!l.channel)return;var tun=infoArr(s.tunnels).filter(function(z){return z&&z.tunnel===l.tunnel;})[0];
    /* a12-98 U-03: «Полоса N · Страна» instead of the technical set (dst_net676) / id; the raw ids go to dev for the collapsed developer block */
    var ccode=l.country||(infoArr(l.home)[0])||null,cname=infoCountry(ccode);laneN++;
    lines.push({id:l.channel,name:infoLaneName(l,laneN,cname),country:cname,dev:{set:l.set||null,channel:l.channel,tunnel:l.tunnel||null,name:l.name||null},hold:infoHoldState(holds[l.channel],hold[l.channel]),now:l.enabled===false?t('выключена','off'):(tun?'WireGuard':(infoObj(s.ovpn)[l.tunnel]?'OpenVPN':'—'))});});
  o.lines=lines;
  /* a13-119 (owner 03.12): a card whose tunnel also carries a lane says so - «общий с полосой N» (the OpenVPN tunnel of the pair is the one of lane 1) */
  [['primary',c],['reserve',r]].forEach(function(z){var card=o[z[0]],m=z[1];if(!card||!m||!m.tunnel)return;var n=0,hit=0;
    if(core)hit=m.lane;else infoArr(s.lanes).forEach(function(l){if(!l||!l.channel)return;n++;if(!hit&&l.tunnel===m.tunnel)hit=n;});
    if(hit)card.rows.splice(Math.min(card.rows.length,3),0,[t('Общий с','Shared with'),t('линией ','lane ')+hit]);});
  if(!core){
  o.lanes=infoLanes(s,srv,c,r);  // a12-107 (owner 29.11 12:42): the lanes card of «Главная» (ui/lanes_home.js)
  o.servers={wg:srvSort(srv.filter(function(x){return x.proto==='wg';})),ovpn:srvSort(srv.filter(function(x){return x.proto==='ovpn';}))};
  /* the header lamps and the Auto line */
  /* A-04 (review -93): «Интернет» = the internet of the LAN through the module (not only the provider's WAN): green only while a tunnel of
     ours carries (also the bridge), red when all servers are dead / the country is held / the block of the return holds / no WAN / the mode
     is unknown (the kill switch holds, no internet), amber while connecting or switching */
  /* a12-113 (review 112 A MED-2): the bridge is green in «Интернет» only while its carrier answers (c.ok===true, the band's U-1 condition);
     a silent / connecting bridge tunnel = amber like the band (the spent budget alone keeps «Интернет» green: the internet works) */
  var NET={ok:'g',bridge:'g','all-dead':'r','hold-wait':'r','gl-hold':'r',wan:'r','mode-unknown':'r',connecting:'y','carrier-down':'y',restoring:'y',enabling:'y'};
  /* a12-112: «Интернет» carries the carrier icons (мост / зачёркнутый мост / резерв / переход / защита держит), «Свой VPN» the protocol and the
     working lanes; «Свой VPN» = the band's colour while the bridge carries (green; amber only with the bridge budget spent) */
  var lnOk=o.lanes&&o.lanes.cnt?o.lanes.cnt.ok:0;
  o.hdr={net:{lamp:b.key==='bridge'&&!(c&&c.ok===true)?'y':(NET[b.key]||'n'),label:t('Интернет','Internet'),code:NET[b.key]==='r'?b.code:null,icons:ic.filter(function(k){return k!=='wg'&&k!=='ovpn';})},
    second:{id:'own',lamp:b.key==='bridge'?b.lamp:LAMP.own(),label:t('Свой VPN','Own VPN'),icons:ic.filter(function(k){return k==='wg'||k==='ovpn';}).concat(lnOk?[['lane',lnOk]]:[])}};
  }else o.hdr={net:{label:t('Интернет','Internet')},second:{id:'own',label:t('Свой VPN','Own VPN')}};
  o.autoLine={lamp:'n',text:t('Auto не используется — ведёт свой VPN','Auto is not used - own VPN runs')};
  o.taken=s.gl_takeover||null;
}
/* a12-112: the bridge budget is spent for THIS bridge episode (VPN-OWN-255 at or after the bridge's start) - the one amber case of a working bridge */
function infoBridgeBudget(evs,br){var t0=typeof br.since==='number'?br.since:null;
  for(var i=evs.length-1;i>=0;i--){var e=evs[i];if(e[1]==='VPN-OWN-255')return t0==null||typeof e[0]!=='number'||e[0]>=t0-1;}return false;}
/* a12-107 (owner 29.11 12:42 + 12:55, mockups private/fix-a1270/lanes-home-design A + B + C): every lane of the module for the lanes card of
   «Главная». Only fields of ownvpn_status: lanes[] (channel, set, name, enabled, tunnel, server, country, home, domains, nets), tunnels[]
   (rtt, loss, fails, ok_since of a WireGuard tunnel), ovpn[tunnel] (verdict, connecting, host, code of an OpenVPN member), pending[tunnel]
   (the server attempt in flight: [kind, server, t0, ...]), the servers / hosts of the copy (infoServers: work / dead / pause per tunnel) and
   events[]. State: ok = carries · sw = switching (an attempt in flight, or failing while live servers remain) · dead = no live server, the
   lane's addresses are blocked (the kill switch) · off = switched off by the owner · none = no data (the mode is not on / no probe yet).
   Not in the status (shown «—»): the latency and loss of an OpenVPN lane; «time on the server» = the time without a failure (ok_since). */
var LANE_ORDER={ok:0,sw:1,dead:2,none:3,off:4};
var LANE_CODE={sw:'VPN-OWN-054',dead:'VPN-OWN-073',off:'VPN-OWN-191'};
function infoLaneEvent(evs,keys){
  var k=keys.map(function(x){return String(x==null?'':x).replace(/[^A-Za-z0-9_.-]/g,'');}).filter(Boolean);if(!k.length)return null;
  var re=new RegExp('(?:^|\\s)(?:tunnel|channel|lane|member|from|set)=('+k.join('|')+')(?:\\s|$)');
  for(var i=evs.length-1;i>=0;i--){var e=evs[i];if(Array.isArray(e)&&typeof e[1]==='string'&&/^VPN-OWN-\d{3}$/.test(e[1])&&re.test(String(e[2]||'')))return e;}
  return null;
}
function infoLanes(s,srv,c,r){
  var tun={},ov=infoObj(s.ovpn),pend=infoObj(s.pending),now=typeof s.clock==='number'?s.clock:null,evs=infoArr(s.events),byId={},n=0,on=s.mode==='on';
  infoArr(s.tunnels).forEach(function(x){if(x&&x.tunnel)tun[x.tunnel]=x;});
  srv.forEach(function(x){byId[x.id]=x;});
  var ago=function(t0){return now!=null&&typeof t0==='number'?Math.max(0,now-t0):null;};
  var list=infoArr(s.lanes).filter(function(l){return l&&typeof l.channel==='string';}).map(function(l){
    n++;var tid=typeof l.tunnel==='string'?l.tunnel:null,w=tid?tun[tid]||null:null,om=tid&&['held','soft','next','now'].indexOf(tid)<0&&ov[tid]&&typeof ov[tid]==='object'?ov[tid]:null,o=om||{},isOv=!w&&!!om;
    var mem=srv.filter(function(x){return tid&&x.tunnel===tid;}),work=mem.filter(function(x){return x.state==='work';}).length;
    var sv=l.server&&byId[l.server]?byId[l.server]:(o.host?srv.filter(function(x){return x.host===String(o.host).split(':')[0];})[0]:null);
    var cc=l.country||infoArr(l.home)[0]||null,p=tid&&Array.isArray(pend[tid])?pend[tid]:null,st;
    /* a13-128 (Nano a127full X1): status lanes[].follow = the lane rides the pair's carrier now (VPN-OWN-705): it works, not «dead» */
    var fo=l.follow&&typeof l.follow==='object'&&typeof l.follow.via==='string'?l.follow:null,fv=fo?tun[fo.via]||null:null,fdead=!!(fv&&fv.fails>0);  /* Nano a128 X1: the carrier it rides must be alive */
    if(l.enabled===false)st='off';
    else if(!on)st='none';
    else if(fo)st=fdead?'dead':'ok';
    else if(p||o.connecting===true)st='sw';
    else if(w)st=w.fails>0?(work?'sw':'dead'):(w.rtt!=null||w.ok_since!=null?'ok':'none');
    else if(isOv)st=o.verdict==='alive'?'ok':o.verdict==='dead'?(work?'sw':'dead'):'none';
    else st='none';
    var ev=infoLaneEvent(evs,[tid,l.channel,l.set]),code=null,since=null;
    if(st==='sw'||st==='dead'||st==='off')code=ev&&codeOk(ev[1])&&ev[1]!=='VPN-OWN-034'&&ev[1]!=='VPN-OWN-075'?ev[1]:(st!=='off'&&isOv&&codeOk(o.code)&&o.code!=='VPN-OWN-109'?o.code:LANE_CODE[st]);
    if(st==='ok'&&w)since=ago(w.ok_since);
    else if(st==='sw'&&p)since=ago(p[2]);
    else if(st==='dead'&&ev)since=ago(ev[0]);
    return {id:l.channel,set:l.set||null,n:n,name:infoLaneName(l,n,infoCountry(cc)),cc:cc,country:infoCountry(cc),proto:w?'WireGuard':isOv?'OpenVPN':null,
      server:fo?t('через туннель пары','through the pair tunnel'):sv?sv.name:(l.server||(o.host?String(o.host):null)),follow:fo?{via:fo.via,dev:fo.dev||null}:null,st:st,rtt:w&&typeof w.rtt==='number'?w.rtt:null,loss:w&&typeof w.loss==='number'?w.loss:null,
      count:mem.length,working:work,since:since,domains:typeof l.domains==='number'?l.domains:null,nets:typeof l.nets==='number'?l.nets:null,code:code,enabled:l.enabled!==false};});
  list.sort(function(a,b){return LANE_ORDER[a.st]-LANE_ORDER[b.st]||(a.st==='ok'?(a.rtt==null?1e9:a.rtt)-(b.rtt==null?1e9:b.rtt):0)||a.n-b.n;});
  var cnt={ok:0,sw:0,dead:0,none:0,off:0};list.forEach(function(x){cnt[x.st]++;});
  var pc=infoObj(infoArr(s.tunnels).filter(function(x){return x&&c&&x.tunnel===c.tunnel;})[0]);
  return {list:list,cnt:cnt,mode:s.mode||null,pair:c?{proto:c.proto,server:c.server||c.host,cc:c.country,country:infoCountry(c.country),rtt:c.rtt,loss:c.loss,count:c.count,working:c.working,lamp:c.lamp,
    since:c.ok===true?ago(pc.ok_since):null,reserve:r?{proto:r.proto,ok:r.ok,connecting:r.connecting}:null}:null};
}
function infoHoldState(h,rec){
  if(!h||h.on!==true)return {key:'off',text:t('нет','no')};
  if(rec&&typeof rec.since==='number'&&typeof rec.out!=='number')return {key:'wait',text:t('ждёт ','waits for ')+(infoCountry(h.country)||h.country)};
  if(rec&&typeof rec.out==='number')return {key:'left',text:t('ушла по списку','left by the list')};
  return {key:'on',text:t('да','yes')+' · '+(infoCountry(h.country)||h.country||'')};
}

/* a13-119 (owner 03.12): the IP address of a GL profile's server in the card of «GL + Авто» - the module's copy of the GL servers (status.servers,
   the router resolved the names) knows it by the server name; no copy / no such server = «—» (never a guess) */
function infoGlIp(name,p){
  var s=(typeof ovSt==='function'?ovSt():null)||{},nm=String(name||'').toLowerCase(),ep=String(p&&(p.host||p.endpoint||p.server)||'').split(':')[0].toLowerCase();
  var hit=infoArr(s.servers).filter(function(x){return x&&typeof x.host==='string'&&(String(x.name||'').toLowerCase()===nm||(ep&&x.host.toLowerCase()===ep));})[0];
  var ip=hit&&hit.host?String(hit.host):(/^\d+\.\d+\.\d+\.\d+$/.test(ep)?ep:'');
  return /^\d+\.\d+\.\d+\.\d+$/.test(ip)?ip:'—';
}
/* «GL + Авто»: everything from the product status (Auto's monitor) */
function infoGl(o){
  var ov=overall(),sr=selectedRole(),a;try{a=autoIndicator();}catch(e){a={lamp:'n',text:NODATA()};}
  o.band={lamp:ov.lamp,key:ov.key,title:ov.title,sub:ov.sub,code:null,prot:(function(){try{return autoDetail();}catch(e){return '';}})()};
  /* a13-119 (owner 03.12): the module went back to GL (or was turned off) - the band says WHY, so «Свой VPN» never stands off silently: the last
     return / restore / off event of the module journal (001 off, 058 restored, 139 rolled back, 144 given up, 145 no GL VPN, 163 restoring, 325 off pending) */
  try{var os0=typeof ovSt==='function'?ovSt():null,RET0={'VPN-OWN-001':1,'VPN-OWN-058':1,'VPN-OWN-139':1,'VPN-OWN-144':1,'VPN-OWN-145':1,'VPN-OWN-163':1,'VPN-OWN-325':1},why0=null;
    if(os0&&os0.mode&&os0.mode!=='on'&&Array.isArray(os0.events)){os0.events.forEach(function(e){if(Array.isArray(e)&&RET0[e[1]])why0=e;});
      if(why0){o.band.sub=(o.band.sub?o.band.sub+' · ':'')+t('«Свой VPN» выключен: ','«Own VPN» is off: ')+codeText(why0[1]);o.band.code=why0[1];}}}catch(e){}
  var card=function(role){var x=reading(role),act=sr===role&&!V.d.dataUnavailable;
    return {role:role,label:roleName(role)+(act?t(' · несёт трафик',' · carries traffic'):t(' · ждёт',' · standing by')),title:chName(role),host:null,lamp:x.lamp,active:act,
      rows:[[t('Провайдер','Provider'),(function(){var pr=roleProfile(role),nm=String(chName(role)||'');return /nordvpn/i.test(nm)?'NordVPN':/proton/i.test(nm)?'Proton':'—';})()],[t('Протокол','Protocol'),(function(){var pr=roleProfile(role);return pr&&/^open/i.test(String(pr.protocol||''))?'OpenVPN':pr&&/^wire/i.test(String(pr.protocol||''))?'WireGuard':'—';})()],[t('IP-адрес','IP address'),infoGlIp(chName(role),roleProfile(role))],[t('Задержка','Latency'),x.ms==null?'—':x.ms+' '+t('мс','ms')],[t('Состояние','State'),x.code?x.text.replace(' · '+x.code,''):x.text],[t('Проверено','Checked'),x.ageText]],code:x.code||null,
      sw:act||!roleProfile(role)?null:{ok:switchAllowed(role)&&!MANUAL_SWITCH_PENDING,why:''}};};
  o.primary=card('primary');o.reserve=card('reserve');
  if(sr==='reserve'){var tmp=o.primary;o.primary=o.reserve;o.reserve=tmp;}
  o.events=eventRows().slice(0,40).map(function(e){var k=evKind(e),code=codeOk(e.code)&&e.code!=='OK'?e.code:null;
    return {time:e.time,code:code,title:evText(e),why:evWhy(e),sw:k.sw,problem:k.problem,mine:k.mine,lamp:k.lamp};});
  var st=stats();
  o.day={tiles:[[st.avail24,t('время с VPN','time with VPN')],[st.sw24,t('переходов','switches')],[st.swAvg,t('среднее переключение','average switch')],[st.onRes,t('на резерве','on the reserve')]],note:''};
  var eps=infoArr(st.eps),det=eps.map(function(e){return e.detect;}).filter(function(x){return typeof x==='number'&&isFinite(x);});
  o.trans={rows:eps.length?[{kind:'auto',label:t('Переключение Auto','Auto switch'),n:eps.length,avg:det.length?fmtSpan(det.reduce(function(x,y){return x+y;},0)/det.length):'—',max:det.length?fmtSpan(Math.max.apply(null,det)):'—'}]:[],total:eps.length,code:null};
  var lanes=infoArr(((V.st||{}).lanes||{}).lanes);
  o.lines=lanes.map(function(l){  // a12-118 (owner 03.12: the card «Линии» of GL was empty): the fields of lanes.py view (lane_id, group, purpose, protocols[{protocol,state,current,servers[{location,endpoint,current}]}])
    var ps=infoArr(l.protocols),p0=ps.filter(function(p){return p&&p.state==='up';})[0]||ps[0]||{},sv=infoArr(p0.servers).filter(function(x){return x&&x.current;})[0]||infoArr(p0.servers)[0]||{},
        id=l.id!=null?l.id:l.lane_id!=null?l.lane_id:l.group,nm=l.name||l.purpose||(id!=null?t('Линия ','Line ')+id:'—'),
        stn={up:t('работает','up'),down:t('не работает','down'),idle:t('не используется','idle'),unknown:t('нет данных','no data')};
    return {id:id,name:nm,country:infoCountry(l.country||sv.country||sv.cc)||String(sv.location||'')||'—',hold:{key:'off',text:'—'},
      now:(l.state||stn[p0.state]||'—')+(p0.protocol?' · '+(/^open/i.test(String(p0.protocol))?'OpenVPN':'WireGuard'):'')+(sv.endpoint?' · '+String(sv.endpoint).replace(/:\d+$/,''):'')};});
  o.servers=null;o.lanes=null;  // a12-107: the lanes card is the own VPN module's (the GL lanes stay in «Линии»)
  o.hdr={net:{lamp:ov.lamp,label:t('Интернет','Internet')},second:{id:'auto',lamp:a.lamp,label:'Auto'}};
  o.autoLine={lamp:a.lamp,text:a.text};
  o.holdGl=null;o.hold={waiting:[]};o.bridge=false;o.taken=null;
}
