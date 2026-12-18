/* a12-107 (owner 29.11 12:42 + 12:55): the lanes card of «Главная», under the pair cards. ONE card, its view switch in the top-right corner:
   «Таблица» (mockup A) / «Плитки» (mockup B, the default) / «Карта» (mockup C), private/fix-a1270/lanes-home-design. The choice is kept per
   browser (localStorage LH_KEY through core.js store: try/catch inside). The summary bar of mockup B («N полос: … несут · … переключается ·
   … блокировка · … выключена», the coloured share bar, the legend) stands above every view. Working lanes first, problems and the switched-off
   ones at the bottom (info.js infoLanes sorts). Codes in the one pattern «VPN-OWN-NNN (005-015-NNN) — decoding» (codeFull). Data: the ONE
   snapshot (S0().lanes, built by info.js infoLanes from ownvpn_status) - nothing read here. Buttons: «Выключить» / «Включить» = the
   existing write of «Серверы и линии» (RPC ownvpn {action:'edit', base, rid, ops:[{op:'lane', line, on}]}, the revision read by
   ownvpn_view servers_get), after a confirmation; «Переключить…» = there is no per-lane server switch RPC: it opens the lane on
   «Серверы и линии». 0-1 lanes: one short line instead of the views. The CSS is ui/lanes_home.css (its own file: easy merges). */
var LH_KEY='homensai-vpn-lanes-view',LH_VIEWS=[['table','Таблица','Table'],['tiles','Плитки','Tiles'],['map','Карта','Map']];
var LH={busy:false};
function lhView(){var v=store.get(LH_KEY,'tiles');return v==='table'||v==='map'?v:'tiles';}
function lhPl(n,a,b,d,e1,e2){if(locale==='en')return n+' '+(n===1?e1:e2);var m=n%10,h=n%100;return n+' '+(m===1&&h!==11?a:m>=2&&m<=4&&(h<10||h>=20)?b:d);}
var LH_ST={ok:['несёт','carries','ok','g'],sw:['переключается','switching','warn','y'],dead:['нет связи','no connection','bad','r'],
  none:['нет данных','no data','','n'],off:['выключена','off','','n']};
function lhStName(st){var x=LH_ST[st]||LH_ST.none;return t(x[0],x[1]);}
function lhChip(st){var x=LH_ST[st]||LH_ST.none;return '<span class="chip lhchip '+(x[2]||'')+'" data-lh-st="'+esc(st)+'">'+esc(t(x[0],x[1]))+'</span>';}
function lhMs(v){return v==null?'—':Math.round(v)+' '+t('мс','ms');}
function lhLoss(v){return v==null?'—':String(v)+' %';}
function lhDst(l){if(l.domains==null&&l.nets==null)return '—';return lhPl(l.domains||0,'домен','домена','доменов','domain','domains')+' · '+lhPl(l.nets||0,'сеть','сети','сетей','network','networks');}
function lhSrvN(l){return l.count?t('рабочих ','working ')+l.working+t(' из ',' of ')+l.count:t('серверов нет','no servers');}
function lhTime(l){
  if(l.since==null)return l.st==='off'?t('выключена','off'):'—';
  var a=ageText(l.since);return l.st==='ok'?t('без сбоев ','no failure for ')+a:l.st==='sw'?t('перебор ','trying for ')+a:l.st==='dead'?t('нет связи ','down for ')+a:a;}
function lhCode(l){
  if(l.code)return codeFull(l.code)+(l.authWait?' · '+esc(t('Повтор через ','Retry in ')+l.authWait+t(' с',' s')):'');
  if(l.st==='none')return t('модуль ещё не прислал проверку этой полосы','the module has not reported a check of this lane yet');
  return '';}
function lhPct(l){return l.count?Math.round(100*l.working/l.count):0;}
function lhMeter(l){if(!l.count||l.st==='off')return '';var p=lhPct(l);return '<span class="lhmeter '+(p>=50?'ok':p>0?'warn':'bad')+'" role="img" aria-label="'+esc(lhSrvN(l))+'"><i data-pct="'+p+'"></i></span>';}
/* the table and the map show the short server name (de1553), the full one is its tooltip; the tiles show the full name */
function lhShort(v){var s=String(v||'');return /^[0-9.:]+$/.test(s)||s.indexOf('.')<0?s:s.split('.')[0];}
function lhSrvShort(v){return v?'<span title="'+esc(v)+'">'+esc(lhShort(v))+'</span>':'—';}
function lhCC(l){return l.cc?'<span class="lhcc mono">'+esc(String(l.cc).toUpperCase())+'</span> ':'';}
function lhProto(l,short){return l.proto?(short?(l.proto==='WireGuard'?'WG':'OVPN'):l.proto):'—';}
/* the buttons of one lane: «Переключить…» opens the lane on «Серверы и линии»; «Выключить» / «Включить» write through the existing edit */
function lhBtns(l){
  var go='<button type="button" class="btn sm" data-act="lhgo" data-l="'+esc(l.id)+'" title="'+esc(t('Смена сервера полосы — на странице «Серверы и линии»','The lane\'s server is changed on «Servers and lines»'))+'">'+t('Переключить…','Switch…')+'</button>';
  if(!l.enabled)return '<button type="button" class="btn sm pri" data-act="lhonoff" data-l="'+esc(l.id)+'" data-on="1">'+t('Включить','Switch on')+'</button>';
  return go+' <button type="button" class="btn sm ghost" data-act="lhonoff" data-l="'+esc(l.id)+'" data-on="0">'+t('Выключить','Switch off')+'</button>';}

/* ---------- the summary bar (mockup B), above every view ---------- */
function lhSummary(x){
  var c=x.cnt,n=x.list.length,parts=[[c.ok,'ok',t('несут','carry')],[c.sw,'sw',t('переключается','switching')],[c.dead,'dead',t('блокировка','blocked')],[c.none,'none',t('нет данных','no data')],[c.off,'off',t('выключена','off')]];
  var line=parts.filter(function(p,i){return p[0]||i<3||p[1]==='off';}).map(function(p){return '<b class="lhs-'+p[1]+'">'+p[0]+' '+esc(p[2])+'</b>';}).join(' · ');
  var bar=parts.filter(function(p){return p[0];}).map(function(p){return '<i class="lhs-'+p[1]+'" data-pct="'+(100*p[0]/n).toFixed(2)+'" title="'+esc(p[2]+' '+p[0])+'"></i>';}).join('');
  var leg=parts.filter(function(p){return p[0]||p[1]!=='none';}).map(function(p){return '<span>'+lampI(LH_ST[p[1]][3])+' '+esc(lhStName(p[1]))+' '+p[0]+'</span>';}).join('');
  return '<div class="lhsum"><div class="lhsum-t" data-lh-sum>'+lhPl(n,'полоса','полосы','полос','lane','lanes')+': '+line+'</div>'+
    '<div class="lhsum-r"><span class="lhbar" role="img" aria-label="'+esc(t('доли состояний полос','shares of the lane states'))+'">'+bar+'</span><span class="lhleg">'+leg+'</span></div></div>';}
function lhSwitch(v){
  return '<span class="seg lhsw" role="group" aria-label="'+esc(t('Вид полос','Lanes view'))+'" data-lh-switch>'+LH_VIEWS.map(function(x){return '<button type="button" data-act="lhview" data-v="'+x[0]+'" aria-pressed="'+(v===x[0])+'">'+esc(t(x[1],x[2]))+'</button>';}).join('')+'</span>';}

/* ---------- A: the table ---------- */
function lhRow(l){
  var cl=lhCode(l),tr='lhr st-'+l.st+(l.st==='ok'?'':' lhp');
  return '<tr class="'+tr+'" data-lh-lane="'+esc(l.id)+'" data-lh-st="'+esc(l.st)+'"><td class="lhc-n">'+lampI(LH_ST[l.st][3])+' <b>'+esc(l.name)+'</b><div class="tiny mute">'+esc(lhDst(l))+'</div></td>'+
    '<td data-l="'+esc(t('Страна · протокол','Country · protocol'))+'">'+lhCC(l)+esc(lhProto(l,true))+'</td>'+
    '<td class="mono lhsrv" data-l="'+esc(t('Сервер','Server'))+'">'+lhSrvShort(l.server)+'</td>'+
    '<td data-l="'+esc(t('Задержка · потери','Latency · loss'))+'">'+esc(lhMs(l.rtt))+' · '+esc(lhLoss(l.loss))+'</td>'+
    '<td data-l="'+esc(t('Серверов','Servers'))+'">'+esc(l.count?l.working+t(' из ',' of ')+l.count:'—')+'</td>'+
    '<td data-l="'+esc(t('На сервере','On the server'))+'">'+esc(lhTime(l))+'</td>'+
    '<td data-l="'+esc(t('Состояние','State'))+'">'+lhChip(l.st)+'</td><td class="lhc-b">'+lhBtns(l)+'</td></tr>'+
    (cl?'<tr class="lhcl st-'+l.st+'" data-lh-code-of="'+esc(l.id)+'"><td colspan="8" class="small">↳ '+cl+'</td></tr>':'');}
function lhTable(x){
  var ok=x.list.filter(function(l){return l.st==='ok';}),bad=x.list.filter(function(l){return l.st!=='ok';}),p=x.pair;
  var pin=p?'<tr class="lhr lhpin" data-lh-pair><td class="lhc-n">'+lampI(p.lamp)+' <b>'+t('Основная пара','Main pair')+'</b><div class="tiny mute">'+t('всё остальное','everything else')+'</div></td>'+
    '<td data-l="'+esc(t('Страна · протокол','Country · protocol'))+'">'+lhCC(p)+esc(p.proto||'—')+'</td><td class="mono lhsrv" data-l="'+esc(t('Сервер','Server'))+'">'+lhSrvShort(p.server)+'</td>'+
    '<td data-l="'+esc(t('Задержка · потери','Latency · loss'))+'">'+esc(lhMs(p.rtt))+' · '+esc(lhLoss(p.loss))+'</td><td data-l="'+esc(t('Серверов','Servers'))+'">'+esc(p.count?p.working+t(' из ',' of ')+p.count:'—')+'</td>'+
    '<td data-l="'+esc(t('На сервере','On the server'))+'">'+esc(p.since!=null?t('без сбоев ','no failure for ')+ageText(p.since):'—')+'</td><td data-l="'+esc(t('Состояние','State'))+'">'+lhChip(p.lamp==='g'?'ok':p.lamp==='y'?'sw':p.lamp==='r'?'dead':'none')+'</td><td class="lhc-b tiny mute">'+t('карточки выше','the cards above')+'</td></tr>':'';
  var th=[t('Полоса · адреса','Lane · addresses'),t('Страна','Country'),t('Сервер','Server'),t('Задержка · потери','Latency · loss'),t('Рабочих','Working'),t('На сервере','On the server'),t('Состояние','State'),''];
  return '<table class="lhtab" data-lh-view-body="table"><thead><tr>'+th.map(function(h){return '<th>'+esc(h)+'</th>';}).join('')+'</tr></thead><tbody>'+pin+
    '<tr class="lhsep"><td colspan="8">'+t('Работают','Working')+' · '+ok.length+'</td></tr>'+ok.map(lhRow).join('')+
    (bad.length?'<tr class="lhsep"><td colspan="8">'+t('Проблемы и выключенные','Problems and switched off')+' · '+bad.length+' — '+t('всегда внизу','always at the bottom')+'</td></tr>'+bad.map(lhRow).join(''):'')+'</tbody></table>';}

/* ---------- B: the tiles ---------- */
function lhTile(l){
  var cl=lhCode(l);
  return '<div class="lhtile st-'+l.st+'" data-lh-lane="'+esc(l.id)+'" data-lh-st="'+esc(l.st)+'"><div class="lhth"><span class="lhtn">'+lampI(LH_ST[l.st][3])+' '+esc(l.name)+'</span>'+lhChip(l.st)+'</div>'+
    '<div class="tiny mute">'+esc(lhDst(l))+'</div><div class="small">'+lhCC(l)+esc(l.country||'—')+' · '+esc(lhProto(l))+'</div><div class="mono lhsrv small">'+esc(l.server||'—')+'</div>'+
    '<div class="lhmet"><span>'+t('задержка','latency')+'<br><b>'+esc(lhMs(l.rtt))+'</b></span><span>'+t('потери','loss')+'<br><b>'+esc(lhLoss(l.loss))+'</b></span></div>'+
    '<div class="tiny mute">'+esc(lhSrvN(l))+' · '+esc(lhTime(l))+'</div>'+lhMeter(l)+(cl?'<div class="lhcl small">'+cl+'</div>':'')+'<div class="lhbt">'+lhBtns(l)+'</div></div>';}
function lhTiles(x){return '<div class="lhtiles" data-lh-view-body="tiles">'+x.list.map(lhTile).join('')+'</div>';}

/* ---------- C: the network map (desktop: the router in the middle, a line per lane; phone: a vertical tree) ---------- */
function lhNode(l){
  var cl=lhCode(l);
  return '<div class="lhnd st-'+l.st+'" data-lh-lane="'+esc(l.id)+'" data-lh-st="'+esc(l.st)+'"><span class="lhnn">'+esc(l.name)+'</span><span class="lhr">'+lhCC(l)+lhChip(l.st)+'</span>'+
    '<span class="mono lhsrv">'+esc(lhProto(l,true))+' · '+lhSrvShort(l.server)+'</span><span class="lhr">'+(l.st==='ok'?esc(lhMs(l.rtt))+' · '+esc(lhLoss(l.loss)):'')+'</span>'+
    '<span class="mute lhfull">'+esc(lhDst(l))+' · '+esc(lhSrvN(l))+' · '+esc(lhTime(l))+'</span>'+(cl?'<span class="lhfull">'+cl+'</span>':'')+'<span class="lhfull lhnb">'+lhBtns(l)+'</span></div>';}
function lhMap(x){
  var p=x.pair,ok=x.list.filter(function(l){return l.st==='ok';}),bad=x.list.filter(function(l){return l.st!=='ok';});
  var pn=p?'<div class="lhnd st-pair" data-lh-pair><span class="lhnn">'+t('Основная пара','Main pair')+'</span><span class="lhr">'+lhCC(p)+lhChip(p.lamp==='g'?'ok':p.lamp==='y'?'sw':p.lamp==='r'?'dead':'none')+'</span>'+
    '<span class="mono lhsrv">'+esc(p.proto||'—')+' · '+lhSrvShort(p.server)+'</span><span class="lhr">'+esc(lhMs(p.rtt))+' · '+esc(lhLoss(p.loss))+'</span>'+
    '<span class="mute">'+t('всё остальное','everything else')+(p.count?' · '+t('рабочих ','working ')+p.working+t(' из ',' of ')+p.count:'')+(p.reserve?' · '+t('резерв ','reserve ')+esc(p.reserve.proto||'')+' '+(p.reserve.ok===true?t('готов','ready'):p.reserve.connecting?t('подключается','connecting'):t('не готов','not ready')):'')+'</span><span class="lhr tiny mute">'+t('карточки выше','the cards above')+'</span></div>':'';
  var left=[pn].concat(ok.slice(0,Math.ceil((ok.length+bad.length+1)/2)-1).map(lhNode)).filter(Boolean),right=ok.slice(Math.max(0,Math.ceil((ok.length+bad.length+1)/2)-1)).map(lhNode).concat(bad.map(lhNode));
  var v=VER();
  return '<div class="lhleg2 small"><span><i class="lhln pair"></i>'+t('основная пара','main pair')+'</span><span><i class="lhln ok"></i>'+t('несёт','carries')+'</span><span><i class="lhln sw"></i>'+t('переключается','switching')+'</span>'+
    '<span><i class="lhln dead"></i>✕ '+t('все мертвы — блокировка','all dead — blocked')+'</span><span><i class="lhln off"></i>'+t('выключена / нет данных','off / no data')+'</span></div>'+
    '<div class="lhmap" data-lh-view-body="map">'+'<div class="lhrt"><div class="lhrti">⌂ '+t('Роутер','Router')+'</div><div class="tiny">'+esc(v.model||'')+'</div><div class="tiny">'+t('трафик LAN','LAN traffic')+'</div></div>'+
    '<div class="lhcol lhl"><div class="lhgrp">'+t('Пара и работающие','The pair and working')+'</div>'+left.join('')+'</div>'+
    '<div class="lhcol lhrr"><div class="lhgrp">'+t('Работающие, затем проблемы','Working, then problems')+'</div>'+right.join('')+'</div></div>'+
    '<div class="tiny mute mt8">'+t('Линия от роутера — путь трафика полосы: цвет и штрих — состояние; проблемные полосы всегда внизу справа.','The line from the router is the lane\'s traffic path: colour and dash = the state; problem lanes always at the bottom right.')+'</div>';}

/* ---------- the card ---------- */
function shLanes(){
  var s=S0(),x=s.lanes;if(s.src!=='own'||!x)return '';
  var add='<button type="button" class="btn sm" data-act="lhgo" data-l="">'+t('Серверы и линии →','Servers and lines →')+'</button>';
  if(x.list.length<2){
    var one=x.list[0],txt=one?t('Одна полоса — ','One lane — ')+'«'+esc(one.name)+'» ('+esc(lhStName(one.st))+(one.code?'; '+codeFull(one.code):'')+'); '+t('весь остальной трафик идёт по основной паре.','all other traffic goes through the main pair.'):
      t('Полос нет — весь трафик идёт по основной паре.','No lanes — all traffic goes through the main pair.');
    return '<section class="card lhcard mt13" data-lh-card data-lh-few="'+x.list.length+'"><div class="lhhead"><div class="lbl">'+t('Полосы','Lanes')+'</div></div><p class="small" data-lh-none>'+txt+'</p>'+
      '<p class="tiny mute">'+t('Полосы приходят из GL («Обновить из GL»); их серверы и адреса — на странице «Серверы и линии».','Lanes come from GL («Update from GL»); their servers and addresses are on «Servers and lines».')+' '+add+'</p></section>';}
  var v=lhView(),body=v==='table'?lhTable(x):v==='map'?lhMap(x):lhTiles(x);
  return '<section class="card lhcard mt13" data-lh-card data-lh-view="'+v+'"><div class="lhhead"><div class="lbl">'+t('Полосы','Lanes')+'</div>'+lhSwitch(v)+'</div>'+lhSummary(x)+body+
    '<div class="tiny mute mt8">'+t('Порядок: рабочие сверху (по задержке), проблемные и выключенные внизу. ','Order: working on top (by latency), problem and switched-off lanes at the bottom. ')+add+'</div></section>';}
B['sh.lanes']=shLanes;
/* a13-137 (owner 12.12, mockup private/design-lanes-main-20261212): «Работающие линии · N» - green tiles of the lanes the ROUTER says are alive
   (state.lanes[].state 'alive'): name, server, WG/OVPN, ms · loss (the tunnel facts), N сайтов (the lane's domains), «Все линии →». And the OpenVPN card
   «N · отвечают A · не отвечают B» with the names of the silent hosts and the red «ни один сервер не ответил» (state.ovpn_hosts). A state that is not
   fresh shows no green tile (nothing is claimed alive). */
function lhSites(n){return lhPl(n,'сайт','сайта','сайтов','site','sites');}
function shWork(){
  var x=typeof ovState==='function'?ovState():null;if(!x||S0().src!=='own')return '';
  var stale=typeof ovStale==='function'&&ovStale(),out='';
  var al=stale?[]:(Array.isArray(x.lanes)?x.lanes:[]).filter(function(l){return l&&l.state==='alive'&&l.enabled!==false;});
  if(al.length)out+='<section class="card lhwork mt13" data-lh-work="'+al.length+'"><div class="lhwhead"><b>'+t('Работающие линии','Working lanes')+' <i>· '+al.length+'</i></b>'+
    '<button type="button" class="btn sm ghost" data-act="lhgo" data-l="">'+t('Все линии →','All lanes →')+'</button></div><div class="lhwgrid">'+al.map(function(l){
      var v=l.via&&typeof l.via==='object'?l.via:{},f=l.facts&&l.facts.tunnel&&typeof l.facts.tunnel==='object'?l.facts.tunnel:{},d=l.targets&&typeof l.targets.domains==='number'?l.targets.domains:0;
      var nm=l.name&&!infoTechName(l.name)?l.name:t('Полоса ','Lane ')+l.n+(l.country?' · '+(infoCountry(l.country)||l.country):'');
      return '<div class="lhwtile" data-lh-w="'+esc(String(l.id))+'"><div class="lhw1"><i class="lamp g"></i><span>'+esc(nm)+'</span></div><div class="lhw2 mono">'+esc(String(v.name||v.server||'—'))+'</div>'+
        '<div class="lhw3"><span><span class="lhwp">'+(v.proto==='ovpn'?'OVPN':'WG')+'</span> '+(typeof f.ms==='number'?Math.round(f.ms)+' '+t('мс','ms'):'—')+' · '+(typeof f.loss==='number'?f.loss+' %':'—')+'</span><span>'+esc(lhSites(d))+'</span></div></div>';}).join('')+'</div></section>';
  var oh=x.ovpn_hosts&&typeof x.ovpn_hosts==='object'?x.ovpn_hosts:null;
  if(oh&&oh.total>0){var names=Array.isArray(oh.silent_names)?oh.silent_names:[];
    out+='<section class="card lhovpn mt13" data-ov-hosts="'+oh.total+'"><div class="lbl">OpenVPN</div><p data-ov-hosts-sum><b>'+oh.total+'</b> · '+t('отвечают ','answer ')+'<b>'+(stale?'—':oh.answer)+'</b> · '+t('не отвечают ','do not answer ')+'<b>'+(stale?'—':oh.silent)+'</b>'+
      (oh.unchecked?' · '+t('не проверены ','not checked ')+oh.unchecked:'')+(stale&&typeof infoAsOf==='function'?'<span class="tiny mute">'+esc(infoAsOf(x))+'</span>':'')+'</p>'+
      (!stale&&oh.none_answered?'<p class="bad" data-ov-none><b>'+t('Ни один сервер OpenVPN не ответил','No OpenVPN server answered')+'</b></p>':'')+
      (!stale&&names.length?'<p class="small" data-ov-silent>'+t('Не отвечают: ','Do not answer: ')+names.map(function(n){return '<span class="mono">'+esc(String(n))+'</span>';}).join(', ')+(oh.silent>names.length?' …':'')+'</p>':'')+
      (typeof oh.checked_at==='number'&&typeof fmtTime==='function'?'<p class="tiny mute">'+t('Проверка без входа: ','The check without a login: ')+esc(fmtTime(oh.checked_at))+'</p>':'')+'</section>';}
  return out;}
B['sh.work']=shWork;

/* ---------- actions ---------- */
function lhSetView(v){if(!LH_VIEWS.some(function(x){return x[0]===v;}))return;store.set(LH_KEY,v);paintLive();}
/* «Переключить…» / «Серверы и линии →»: the page of the lanes; the lane card is scrolled to when the page has drawn it */
function lhGo(id){
  go(function(){HV.page='settings';HV.sset='servers';});setHash();
  if(!id||typeof document==='undefined')return;var n=0;
  (function look(){var el=HV.root&&HV.root.querySelector?HV.root.querySelector('[data-l="'+String(id).replace(/["\\]/g,'')+'"]'):null;
    if(el&&el.scrollIntoView){el.scrollIntoView({block:'center'});return;}if(++n<12)setTimeout(look,400);})();}
/* «Выключить» / «Включить»: the same write as «Серверы и линии» (op lane), after the owner's confirmation; nothing else changes */
function lhOnOff(id,on){
  var x=(S0().lanes||{list:[]}).list.filter(function(l){return l.id===id;})[0];if(!x||LH.busy)return;
  var body='<p>'+(on?t('Полоса «','The lane «')+esc(x.name)+t('» снова повезёт свои адреса через свой туннель.','» carries its addresses through its own tunnel again.'):
    t('Полоса «','The lane «')+esc(x.name)+t('» выключится: её адреса пойдут через основную пару.','» is switched off: its addresses go through the main pair.'))+'</p><p class="small mute">'+t('То же, что выключатель полосы на странице «Серверы и линии». Записывается сразу.','The same as the lane switch on «Servers and lines». Written at once.')+'</p>';
  modal({title:on?t('Включить полосу?','Switch the lane on?'):t('Выключить полосу?','Switch the lane off?'),body:body,
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:on?t('Включить','Switch on'):t('Выключить','Switch off'),cls:on?'pri':'danger',fn:function(){lhWrite(x,on);}}]});}
function lhRid(){var a='abcdefghijklmnopqrstuvwxyz0123456789',s='lh';for(var i=0;i<22;i++)s+=a.charAt(Math.floor(Math.random()*36));return s;}
/* a12-108 UI audit: a refusal says its reason (why of ov_main cmd_edit: revision / mode / busy / no_copy / ops + the first error), the module lock
   busy (VPN-OWN-048: nothing began) is asked again up to 3 times every 2 s like «Серверы и линии», and the state is read again after ANY outcome */
var LH_WHY={revision:['копия на роутере изменилась, пока страница была открыта: состояние прочитано заново, повторите','the copy on the router changed while the page was open: the state was read again, repeat'],
  mode:['режим «Свой VPN» сейчас переключается','«Own VPN» is switching now'],busy:['модуль занят другой операцией: ничего не начиналось, повторите через минуту','the module is busy with another operation: nothing began, repeat in a minute'],
  no_copy:['копии модуля ещё нет: нажмите «Обновить из GL»','there is no module copy yet: press «Update from GL»'],form:['страница отправила неполный запрос','the page sent an incomplete request'],
  ops:['роутер не принял изменение','the router did not accept the change'],lane:['у полосы порядок ухода — её «другая страна»','the lane leaves by its «other country»']};
function lhWhy(r){var w=r&&typeof r.why==='string'?r.why:'',e=r&&Array.isArray(r.errors)&&r.errors[0]&&typeof r.errors[0]==='object'?r.errors[0]:null,
  k=e&&typeof e.why==='string'&&LH_WHY[e.why]?e.why:w;return LH_WHY[k]?t(LH_WHY[k][0],LH_WHY[k][1]):k;}
function lhWrite(x,on){
  if(LH.busy)return;LH.busy=true;
  var again=function(){if(typeof OVS!=='undefined')OVS.t=0;paintLive();};
  var fail=function(code,r){LH.busy=false;again();failModal(on?t('Полоса не включена','The lane was not switched on'):t('Полоса не выключена','The lane was not switched off'),codeOk(code)?code:'AUTO-CONTROL-UNVERIFIED',
    r?lhWhy(r):(code?'':t('нет ответа роутера: результат неизвестен, состояние прочитано заново','no answer from the router: the result is unknown, the state was read again')));};
  var rid=lhRid(),later=typeof setTimeout==='function'?setTimeout:function(f){f();};
  /* a13-126 (walk -125 on MT3000: «Полоса не выключена — VPN-PAIR-012 … нет ответа роутера»): switching a lane restarts its tunnel and the
     answer of the edit can come after the LuCI call gave up. A lost answer is no longer a failure: the state is read again after 2 s - the lane
     already as wanted = done; otherwise the SAME request (same rid, applied at most once by the router) is sent once more, then read again */
  var wait=function(ms){return new Promise(function(ok){later(ok,ms);});};
  var done=function(code){LH.busy=false;toast(codeText(code||'VPN-OWN-191'));again();};
  var asWanted=function(){return Promise.resolve(rpcCall('ownvpn_state',['part'])('servers')).then(function(v){
    var l=v&&Array.isArray(v.lines)?v.lines.filter(function(y){return y&&y.line===x.id;})[0]:null;return !!l&&(l.enabled!==false)===!!on;  /* a13-127 (Nano a126 note): a lane without the field is on (as ovservers normLine) */});};
  function edit(rev,n,lost){return Promise.resolve(rpcCall('ownvpn',['action','base','rid','ops'])('edit',rev,rid,[{op:'lane',line:x.id,on:!!on}])).then(function(r){
      if(r&&r.done!==true&&r.code==='VPN-OWN-048'&&n<3){toast(t('Модуль занят, повтор ','The module is busy, repeat ')+(n+1)+'/3');return wait(2000).then(function(){return send(n+1);});}
      if(!r||r.done!==true)return fail(r&&r.code||'VPN-OWN-193',r);
      done(r.code);},
    function(){return wait(LH.lostMs||2000).then(asWanted).then(function(y){if(y)return done();if(lost)return fail(null);return edit(rev,n,true);},function(){fail(null);});});}
  function send(n){return Promise.resolve(rpcCall('ownvpn_state',['part'])('servers')).then(function(v){
    var rev=v&&typeof v==='object'?v.rev:null;if(typeof rev!=='number')return fail(v&&v.code,v);
    return edit(rev,n,false);});}
  return send(0).catch(function(){fail(null);});}
