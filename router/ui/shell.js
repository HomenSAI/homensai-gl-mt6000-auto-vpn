/* The approved interface (owner 26.11.2026, decision 26): MAIN view Ф-5 «Один экран» (private/ui-design-20261126/v5.html: the menu at
   the right of the header, a wide state band with the mode switch, the pair 61.8 / 38.2, events + 24 h + transitions, lines), the view
   switch «Вид» offers Ф-1 «Золотая сетка 2» (v1.html: the menu on top, columns 38.2 / 61.8, the golden-rectangle state card). One menu of
   5 items: Главная · Серверы и линии · Настройки · Журнал · Помощь. Every reading comes from the ONE information module (ui/info.js
   infoSnap): the builders below only draw the snapshot. The settings are drawn from the ONE data table (ui/settings_table.js). */
/* the design revision: ONE place, bumped with every change of the interface (shown in the header, the footer and Settings -> System) */
var UI_DESIGN={rev:2,f5:['Ф-5 «Один экран»','F-5 «One screen»'],f1:['Ф-1 «Золотая сетка 2»','F-1 «Golden grid 2»']};
function designName(){var d=UI_DESIGN[HV.view==='f1'?'f1':'f5'];return t('дизайн ','design ')+t(d[0],d[1])+t(' ред. ',' rev. ')+UI_DESIGN.rev;}
var MENU=[['home','Главная','Home'],['panel','Панель состояния','Status panel'],['stats','Статистика','Statistics'],['servers','Серверы и линии','Servers and lines'],['settings','Настройки','Settings'],['log','Журнал','Log'],['help','Помощь','Help']];
var SNAP=null;  // the snapshot of the current paint (paintLive / render build it once)
function S0(){return SNAP||(SNAP=infoSnap());}
function lampI(l,big){var c=['g','y','r','n'].indexOf(l)>=0?l:'n';return '<i class="lamp '+c+(big?' xl':'')+'" role="img" aria-label="'+esc({g:t('зелёный','green'),y:t('жёлтый','yellow'),r:t('красный','red'),n:t('серый','grey')}[c])+'" data-lamp-state="'+c+'"></i>';}

/* ---------------- header, menu, tools, footer ---------------- */
function verLine(){var v=VER();return esc(v.model)+' · <span class="mono" data-pkg>'+esc(v.pkg)+'</span> · <span data-design>'+esc(designName())+'</span> · <span class="mono" data-pagebuild>'+esc('ui'+String(HV_UI_MODULE).replace(/^dashboard/,''))+'</span>';}
/* a95 A-29 (UI review -93): an unsaved draft of «Серверы и линии» is marked «•» on its menu item and sub-tab when the owner leaves the page */
function srvDirty(){try{return !!(OSM.m&&typeof OSM.m.dirty==='function'&&OSM.m.dirty()>0);}catch(e){return false;}}
function dirtyMark(){return srvDirty()?' <span class="warn" data-srv-dirty title="'+esc(t('Есть несохранённые изменения','There are unsaved changes'))+'" aria-label="'+esc(t('есть несохранённые изменения','unsaved changes'))+'">•</span>':'';}
function menuHTML(){var srvOn=HV.page==='settings'&&(HV.sset==='servers'||HV.sset==='rules');  // a12-83: «Серверы и линии» = Настройки › Свой VPN › Серверы и линии
  return '<nav class="shmenu" aria-label="'+t('Меню','Menu')+'">'+MENU.map(function(m){var cur=m[0]==='help'?!!HV.help:!HV.help&&(m[0]==='servers'?srvOn:m[0]==='settings'?HV.page==='settings'&&!srvOn:HV.page===m[0]);return '<button type="button" data-act="'+(m[0]==='help'?'helpall':'page')+'" data-p="'+m[0]+'"'+(cur?' aria-current="page"':'')+(m[0]==='panel'?' class="pmenu"':'')+'>'+(m[0]==='panel'?'<span data-b="sh.pmenu"></span>':'')+t(m[1],m[2])+(m[0]==='servers'?dirtyMark():'')+'</button>';}).join('')+'</nav>';}
function hdrLampsHTML(){return '<span data-b="sh.hlamps"></span>';}
function shHlamps(){var h=S0().hdr||{net:{lamp:'n',label:t('Интернет','Internet')},second:{lamp:'n',label:'—'}};
  return '<span class="shl" role="group" aria-label="'+t('Состояние','Status')+'"><span class="hlamp" data-hl="net">'+lampI(h.net.lamp)+' '+esc(h.net.label)+(h.net.icons&&h.net.icons.length?' '+stIcons(h.net.icons,'sm'):'')+(h.net.code?' <span class="tiny mono" data-hl-code title="'+esc(codeText(h.net.code))+'">'+esc(h.net.code)+'</span>':'')+'</span> <span class="hlamp" data-hl="'+esc(h.second.id||'second')+'">'+lampI(h.second.lamp)+' '+esc(h.second.label)+(h.second.icons&&h.second.icons.length?' '+stIcons(h.second.icons,'sm'):'')+'</span></span>';}
function viewSwitchHTML(){
  return '<span class="seg" role="group" aria-label="'+t('Вид','View')+'"><span class="seglbl">'+t('Вид','View')+'</span>'+[['f5','Ф-5','F-5'],['f1','Ф-1','F-1']].map(function(x){return '<button type="button" data-act="view" data-v="'+x[0]+'" aria-pressed="'+(HV.view===x[0])+'" title="'+esc(t(UI_DESIGN[x[0]][0],UI_DESIGN[x[0]][1]))+'">'+x[1+(locale==='en'?1:0)]+'</button>';}).join('')+'</span>';}
/* the header tools: Ф-1 carries the view switch in its header; Ф-5 keeps the mockup's header (language, theme) and the view is chosen in
   Settings -> 7 Система -> «Вид» (the same switch) */
function toolsHTML(){
  return (HV.wiz?'':nrButtonHTML())+(HV.view==='f1'||HV.wiz?viewSwitchHTML():'')+'<span class="seg" role="group" aria-label="'+t('Язык','Language')+'"><button type="button" data-act="setlang" data-v="ru" aria-pressed="'+(locale==='ru')+'">RU</button><button type="button" data-act="setlang" data-v="en" aria-pressed="'+(locale==='en')+'">EN</button></span>'+
    '<button class="iconbtn" data-act="theme" title="'+t('Тема','Theme')+'" aria-label="'+t('Переключить тему','Switch theme')+'">'+({system:'◐',light:'☀',dark:'☾'}[HV.theme])+'</button>';}
function brandHTML(){return '<a class="brand" href="https://homensai.com" target="_blank" rel="noopener noreferrer" title="homensai.com"><span class="logo">HS</span></a><div class="shb"><b>HomenS<span class="ai">.AI</span> Auto VPN</b><div class="tiny mute shver" data-ver>'+verLine()+'</div></div>';}
function shellHeader(){
  if(HV.view==='f1')return '<header class="hdr sh f1"><div class="wrap shtop">'+brandHTML()+'<span class="fx1"></span>'+hdrLampsHTML()+'<span data-b="sh.mode"></span><span class="shtools">'+toolsHTML()+'</span></div><div class="shnav"><div class="wrap">'+menuHTML()+'</div></div></header>';
  return '<header class="hdr sh f5"><div class="wrap shtop">'+brandHTML()+'<span class="fx1"></span>'+menuHTML()+'<span class="shtools">'+toolsHTML()+'</span></div></header>';
}
function footerHTML(){var v=VER();return '<footer class="attr hv-attribution" data-attribution="1"><div class="wrap"><strong>HomenS<span class="ai">.AI</span> Auto VPN</strong><span data-model>'+esc(v.model)+'</span><a href="https://homensai.com" target="_blank" rel="noopener noreferrer">'+t('Разработчик · Serhii Khomenko','Developer · Serhii Khomenko')+'</a>'+
  '<span data-b="buildline">'+buildLine()+'</span><span>'+t('пакет ','package ')+'<b class="mono" data-pkg>'+esc(v.pkg)+'</b> · <b data-design>'+esc(designName())+'</b> · '+t('страница ','page ')+'<span class="mono">ui'+esc(String(HV_UI_MODULE).replace(/^dashboard/,''))+'</span></span><span>'+esc(v.style)+'</span><span class="copy">© 2026 Serhii Khomenko · HomenS.AI · <a href="https://homensai.com" target="_blank" rel="noopener noreferrer">homensai.com</a></span></div></footer>';}
function screenTitle(ru,en){return '<div class="shtitle" role="heading" aria-level="2">'+t(ru,en)+'</div>';}

/* ---------------- the blocks of the main page (each reads S0() only) ---------------- */
function shNodata(){var n=S0().nodata;if(n&&HV.inv&&HV.inv.error&&HV.page==='home'&&!HV.help)return '';  // the banner's first-run notice says it (views.noticesHTML)
  return n?'<p class="note bad warnbar" data-nodata="'+esc(n.reason)+'" role="status">'+lampI('n')+' <b>'+(n.reason==='loading'?t('Загрузка…','Loading…'):t('Нет данных','No data'))+'</b> — '+esc(n.text)+'</p>':'';}
function shMode(){var l=typeof ovLead==='function'?ovLead():'gl';return typeof ovModeHTML==='function'?ovModeHTML(l):'';}
function shStateHTML(){var s=S0(),b=s.band||{},nd=s.nodata&&s.nodata.reason!=='stale';
  // owner 26.11 (a12-82 residue): no answer from the router = the mode is UNKNOWN - the band says so with the reason, no Auto switch, no claim
  if(s.src==='none')return '<div class="lbl">'+t('Состояние','State')+'</div><div class="shst">'+lampI('n',true)+'<h1 tabindex="-1" data-state="'+esc(b.key==='loading'?'loading':'no-answer')+'">'+esc(b.title)+'</h1></div>';
  return '<div class="lbl">'+t('Состояние','State')+'</div><div class="shst">'+lampI(nd?'n':b.lamp,true)+'<h1 tabindex="-1" data-state="'+esc(nd?'nodata':b.key||'')+'">'+esc(nd?t('Состояние неизвестно','State unknown'):b.title)+'</h1>'+(nd?'':stIcons(b.icons,'lg'))+'</div>'+
    (b.sub&&!nd?'<div class="shsub">'+esc(b.sub)+'</div>':'')+(b.line&&!nd?'<div class="small">'+esc(b.line)+'</div>':'')+
    (b.code&&!nd?'<div class="small mt5" data-band-code>'+codeFull(b.code)+'</div>':'')+
    (b.prot&&!nd?'<div class="small mute shprot">'+esc(b.prot)+'</div>':'')+
    shFlashRo()+shWearChip()+
    (s.holdGl&&s.holdGl.held?'<p class="small" data-holdgl="held">'+(b.code==='VPN-OWN-232'?'':codeFull('VPN-OWN-232')+'<br>')+'<span class="tiny" data-hold-own>'+codeFull('VPN-OWN-324')+'</span><br>'+'<button type="button" class="btn sm danger" data-act="holdrelease">'+t('Снять блокировку','Remove the block')+'</button></p>':'')+
    (s.src==='gl'?'<div class="shact">'+autoSwitchHTML(false)+hq('auto-two-channels','Auto')+' '+B['check.l']()+'</div>':
      (s.src==='own'?'<div class="shact"><button type="button" class="btn sm" data-act="owncheck">↻ '+t('Проверить сейчас','Check now')+'</button> <button type="button" class="btn sm" data-act="ownpick"'+(s.primary&&s.primary.pick?'':' disabled')+'>'+t('Переключить сервер','Switch server')+'</button></div>':
      '<div class="shact"><button type="button" class="btn sm" disabled data-pending-act="check">↻ '+t('Проверить сейчас','Check now')+'</button> <button type="button" class="btn sm" disabled data-pending-act="server">'+t('Переключить сервер','Switch server')+'</button><div class="tiny mute" data-pending-why>'+codeFull('VPN-OWN-328')+'</div></div>'));}
function shBandRight(){var s=S0();
  if(s.src==='none')return '<div class="shmodebox">'+shMode()+'<div class="mt8">'+shHlamps()+'</div></div>';  // the switch is disabled (mode unknown), no lead, no Auto line
  return '<div class="shmodebox">'+shMode()+'<div class="small mute" data-lead>'+(s.src==='own'?t('туннели ведёт модуль HomenS.AI, VPN в GL выключен','the HomenS.AI module runs the tunnels, GL\'s VPN is off'):s.src==='switching'?t('режим переключается…','the mode is switching…'):(AUTO_RETIRED&&!ovAutoRunning()?t('туннели ведёт GL','GL runs the tunnels'):t('туннели ведёт GL, переключает Auto','GL runs the tunnels, Auto switches')))+'</div>'+
    '<div class="mt8">'+shHlamps()+'</div><div class="small mt5" data-autoline>'+lampI(s.autoLine.lamp)+' '+esc(s.autoLine.text)+'</div>'+shAutoRetired()+'</div>';}
/* a12-97 (B-05): the former «Auto starts after the return» promise (a95 F94-10) is gone - Auto is off in this release; the band says so with
   the code while no old Auto runs (an Auto left running by an older version shows its own line and can be stopped) */
function shAutoRetired(){return AUTO_RETIRED&&!ovAutoRunning()?autoRetiredHTML('small mt5'):'';}
/* a12-118 (owner 03.12 «рамка должна быть красной, если нет интернета»): the carrying card's frame follows the state band - red while the band is red (no internet) */
function shNoNet(){var s=S0(),b=s&&s.band;return !!(b&&b.lamp==='r');}
function shCard(c,cls){
  if(c&&c.none)return '<section class="card shch'+(cls?' '+cls:'')+'" data-card="'+esc(c.role)+'" data-nodata-card><div class="shch-h"><span class="lbl">'+esc(c.label)+'</span>'+lampI('n')+'</div><h2>'+t('нет данных','no data')+'</h2></section>';
  if(!c)return '<section class="card shch'+(cls?' '+cls:'')+'"><div class="lbl">'+t('Канал','Channel')+'</div><p class="small mute">'+(S0().src==='switching'?t('Туннели модуля сняты: VPN возвращается к GL.','The module tunnels are down: VPN goes back to GL.'):t('Канала нет.','No channel.'))+'</p></section>';
  // E82-06: a card of «Свой VPN» (own) never gets the live Auto/GL switch button - its own switch is disabled with the visible reason
  var pk=c.pick&&typeof shPickHTML==='function'?shPickHTML(c):'';
  if(pk)c.sw=null;  // Nano a116 X2: an empty picker keeps the disabled switch with its visible reason
  var sw=c.sw?'<div class="mt13">'+((c.role==='primary'||c.role==='reserve')&&!c.own?'<button type="button" class="btn sm" data-act="switch" data-role="'+c.role+'"'+(c.sw.ok?'':' aria-disabled="true"')+'>'+t('Переключить сюда','Switch here')+'</button>':
    '<button type="button" class="btn sm" disabled title="'+esc(c.sw.why)+'" data-pending-switch>'+t('Переключить сюда','Switch here')+'</button><div class="tiny mute">'+esc(c.sw.why)+'</div>')+'</div>':'';
  return '<section class="card shch'+(c.active?(shNoNet()?' act actbad':' act'):'')+(cls?' '+cls:'')+'" data-card="'+esc(c.role)+'"><div class="shch-h"><span class="lbl">'+esc(c.label)+(c.active||c.role==='carrier'?'':' '+hq('reserve'))+(c.icons?' '+stIcons(c.icons):'')+'</span>'+lampI(c.lamp)+'</div>'+
    '<h2>'+esc(c.title||'—')+'</h2>'+(c.host?'<div class="mono small">'+esc(c.host)+'</div>':'')+
    '<dl class="kv small">'+c.rows.map(function(r){return '<dt>'+esc(r[0])+'</dt><dd>'+esc(r[1])+'</dd>';}).join('')+'</dl>'+(c.code?'<div class="small">'+codeFull(c.code)+'</div>':'')+sw+pk+'</section>';}
/* a12-114 (owner 03.12 09:50): «Переключиться сюда» on each card of «Свой VPN»: a list of the member's servers, the best first (the background
   loss probe: loss, then latency; not measured at the end), the choice, then the switch (RPC ownvpn server_now). OpenVPN: refused in -114
   (incident 03.12 09:23: the LAN lost the internet after an owner OpenVPN host change) - the list shows the servers, the button says why. */
var PICKSEL={},PICKAUTO={};
function shPickRemember(sel){if(!sel||!sel.getAttribute)return;var k=sel.getAttribute('data-pick-sel');
  if(k){PICKSEL[k]=sel.value;PICKAUTO[k]=false;var c0=document.querySelector('[data-pick-auto="'+k+'"]');if(c0)c0.checked=false;return;}  // a choice in the list = this server, not «the best»
  k=sel.getAttribute('data-pick-auto');if(k){PICKAUTO[k]=!!sel.checked;var s2=document.querySelector('[data-pick-sel="'+k+'"]');if(s2)s2.disabled=!!sel.checked;}}
/* a13-123: «Перейти сюда сейчас» on a variant of the order list: the best server of that channel (the picker's order: not paused, then loss, then latency;
   a switched-off server is never taken) and the same RPC as the card button (server_now). A refusal says WHY (the OpenVPN login pause: until when). */
function shPauseNote(){
  /* review A04: the pause of the OpenVPN logins is the ACCOUNT's (VPN-OWN-243 login gap / 244 unclean pause); of the events in the page the LONGEST one still
     running is told (not just the newest line), with its end - the module itself refuses again when the pause is not over, this is only the explanation */
  var o=S0()||{},ev=Array.isArray(o.events)?o.events:[],s=(typeof ovSt==='function'&&ovSt())||{},now=typeof s.clock==='number'?s.clock:null,best=null;
  for(var i=0;i<ev.length;i++){var e=ev[i];if(e&&(e.code==='VPN-OWN-243'||e.code==='VPN-OWN-244')){var m=String(e.why||'').match(/(?:^| )retry_at=([0-9.]+)/);
    if(m&&now!=null&&Number(m[1])>now&&(best==null||Number(m[1])>best))best=Number(m[1]);}}
  if(best==null)return '';
  // R3: journal entries are not scoped to the requested account; do not infer its retry time.
  return t('В журнале есть активная пауза OpenVPN; время для выбранного аккаунта не подтверждено','The log contains an active OpenVPN pause; the selected account retry time is not confirmed');}
/* review A02: the RPC answers accepted / phase / moves_lan next to done: «Запрос принят» (REQUESTED - the module does it itself) is no refusal and no
   «Переключено» before it happened; an older router (no phase) keeps the old words */
function shSwitchHead(r){
  if(r&&r.why==='ovpn-not-running')return t('Канал OpenVPN не запущен: ','The OpenVPN channel is not running: ');  // round 4: a cold reserve refuses, it does not «accept»
  if(r&&r.server_phase==='REQUESTED'&&r.lan_phase==='REFUSED')return t('Запрос смены сервера принят, перенос трафика отклонён: ','Server change requested, traffic move refused: ');
  if(r&&r.phase==='NOOP')return t('Уже выбрано: ','Already chosen: ');
  if(r&&r.phase==='REQUESTED'&&r.accepted)return t('Запрос принят: ','Request accepted: ');
  if(r&&r.accepted&&r.phase==='COMMITTED')return t('Переключено: ','Switched: ');
  if(r&&r.server_phase==='COMMITTED'&&r.lan_phase==='REFUSED')return t('Сервер канала сменён, трафик не переведён: ','The channel server was changed, the traffic was not moved: ');  // round 2 A02: the two stages
  return r&&r.done?t('Переключено: ','Switched: '):t('Не переключено: ','Not switched: ');}
function shSwitchTail(r){
  if(r&&r.why==='ovpn-not-running')return ' · '+t('холодный резерв: сервер для него можно выбрать только после перехода на этот вариант','cold reserve: a server can be chosen for it only after the move to this variant');
  if(r&&r.server_phase==='REQUESTED'&&r.lan_phase==='REFUSED')return ' · '+t('запрос смены сервера остаётся в обработке, результат не подтверждён','the server change request is still pending; the result is not confirmed');
  if(r&&r.server_phase==='REQUESTED'&&(r.lan_phase==='COMMITTED'||r.lan_phase==='CARRIER'))return ' · '+t('канал несёт трафик; смена сервера ещё не подтверждена','the channel carries traffic; the server change is not yet confirmed');
  if(r&&r.accepted&&r.phase==='REQUESTED')return ' · '+(r.moves_lan===false?t('запрошена смена сервера канала, перенос трафика не запрошен','the channel server change is requested, no traffic move was requested'):t('модуль выполнит переход сам, результат — в журнале','the module does the move itself, the result is in the log'));
  if(r&&r.accepted&&r.phase==='COMMITTED'&&r.moves_lan===false)return ' · '+t('сервер канала сменён; трафик на него не переведён (канал не в паре)','the channel server was changed; the traffic was not moved onto it (it is not a pair channel)');
  return '';}
function shGoNow(tun,proto,btn){
  var all=shPickList(tun,proto==='OpenVPN').filter(function(x){return !x.off;}),l=all.filter(function(x){return !x.bad;}),pick=l[0];
  if(!pick){  // review A04: never a paused server; the reason, not a silent pick
    toast(all.length?t('Все серверы этого варианта на паузе','All servers of this variant are paused')+(shPauseNote()?' · '+shPauseNote():''):t('У этого варианта нет сервера, на который можно перейти','This variant has no server to switch to'));return;}
  if(btn)btn.disabled=true;
  rpcCall('ownvpn',['action','tunnel','server'])('server_now',tun,pick.id).then(function(r){if(btn)btn.disabled=false;
    var note=r&&!r.accepted&&!r.done&&r.code==='VPN-OWN-131'?shPauseNote():'';
    toast(shSwitchHead(r)+codeText(r&&r.code||'')+shSwitchTail(r)+(note?' · '+note:''));
    if(typeof ovRefresh==='function'){ovRefresh();setTimeout(ovRefresh,5000);}},
    function(){if(btn)btn.disabled=false;toast(t('Нет ответа роутера: результат неизвестен','No answer from the router: the result is unknown'));});}
/* a13-137: with the state the list is state.servers of this tunnel (state = the router's verdict: paused = held; the latency / loss = the icmp fact with its time) */
function shPickSort(list){list.sort(function(a,b){if(!!a.bad!==!!b.bad)return a.bad?1:-1;var la=a.l==null?999:a.l,lb=b.l==null?999:b.l;if(la!==lb)return la-lb;var ra=a.r==null?99999:a.r,rb=b.r==null?99999:b.r;return ra-rb;});return list;}
function shPickList(tun,ov){var xs=typeof ovState==='function'?ovState():null;
  if(xs)return shPickSort((Array.isArray(xs.servers)?xs.servers:[]).filter(function(x){return x&&x.id&&x.tunnel===tun&&(ov?x.proto==='ovpn'&&x.state!=='off':x.proto==='wg');}).map(function(x){
    var ic=x.facts&&x.facts.icmp&&typeof x.facts.icmp==='object'?x.facts.icmp:{};
    return {id:x.id,name:x.name||x.host||x.id,ip:String(x.host||'').replace(/:\d+$/,''),cc:x.country,l:typeof ic.loss==='number'?ic.loss:null,r:typeof ic.ms==='number'?ic.ms:null,verdict:x.state,bad:x.state==='paused',off:x.state==='off'};}));
  var s=(typeof ovSt==='function'&&ovSt())||{},srv=(Array.isArray(s.servers)?s.servers:[]),loss=(s.ctl&&s.ctl.loss&&typeof s.ctl.loss==='object')?s.ctl.loss:{};
  if(ov&&typeof infoHosts==='function')srv=infoHosts(s).filter(function(h){return h.state!=='off';});  // a12-118: status.servers = WireGuard only; the OpenVPN hosts = status.hosts
  var bl=(s.blocked&&typeof s.blocked==='object')?s.blocked:{};
  var list=srv.filter(function(x){return x&&x.id&&(ov?(/^h/.test(x.id)&&x.tunnel===tun):x.tunnel===tun&&x.usable!==false);}).map(function(x){var ip=String(x.host||'').replace(/:\d+$/,''),l=Array.isArray(loss[x.id])?loss[x.id]:Array.isArray(loss['h:'+ip])?loss['h:'+ip]:null;
    /* review A04: a server is paused when the module blocked it (status.blocked) OR - an OpenVPN host - holds it (status.ovpn.held -> state 'pause'); one rule for the list and the buttons */
    var pause=x.state==='pause'||(typeof bl[x.id]==='number'&&(typeof s.clock!=='number'||bl[x.id]>s.clock));
    return {id:x.id,name:x.name||x.host||x.id,ip:ip,cc:x.country,l:l?l[0]:null,r:l&&l[1]>=0?l[1]:null,bad:pause,off:x.enabled===false};});
  list.sort(function(a,b){if(!!a.bad!==!!b.bad)return a.bad?1:-1;var la=a.l==null?999:a.l,lb=b.l==null?999:b.l;if(la!==lb)return la-lb;var ra=a.r==null?99999:a.r,rb=b.r==null?99999:b.r;return ra-rb;});
  return list;}
function shPickHTML(c){var tun=c.pick.tunnel,ov=c.pick.proto==='OpenVPN',list=shPickList(tun,ov);
  if(ov&&tun&&!list.length)return '<div class="mt13"><button type="button" class="btn sm" data-act="page" data-p="servers">'+t('Выбрать сервер OpenVPN →','Choose an OpenVPN server →')+'</button><div class="tiny mute">'+t('Серверы и линии: кнопка ⇢ у сервера — переход сразу, канал держится на OpenVPN','Servers and lines: the ⇢ button of a server switches at once, the channel holds OpenVPN')+'</div></div>';
  if(!list.length||!tun)return '';
  var want=PICKAUTO[tun]===true?null:PICKSEL[tun];if(!list.some(function(x){return x.id===want;}))want=null;  // Nano a118 X2: with «the best» ticked the list shows (and the button sends) the first = the best, never an older choice  // a12-118 (owner 03.12): the choice stays until the button, per card
  /* a13-122 (owner 04.12 «copy83 и всё: ни IP, ни имени»): a server whose name is only a technical id (copy83, t2, ...) or that repeats in the list is
     named by its ADDRESS; a real name keeps its address after it; a server that was not measured says so instead of two dashes */
  var nameCount={};list.forEach(function(x){nameCount[x.name]=(nameCount[x.name]||0)+1;});
  var opts=list.map(function(x){var tech=typeof infoTechName==='function'&&infoTechName(x.name)||nameCount[x.name]>1,lbl=tech&&x.ip?x.ip:x.name,tail=(!tech&&x.ip&&x.ip!==x.name?' · '+x.ip:'')+(tech&&x.ip&&x.name&&x.name!==x.ip?' · '+x.name:'');
    return '<option value="'+esc(x.id)+'"'+(x.id===want?' selected':'')+(x.bad||x.off?' disabled':'')+'>'+esc(lbl+tail)+(x.cc?' · '+esc(String(x.cc).toUpperCase()):'')+(x.off?' · '+esc(t('выключен','switched off')):'')+(x.bad?' · ⏸ '+esc(t('не отвечал, пауза','did not answer, paused')):'')+' · '+(x.verdict==='dead'?esc(t('не отвечает','not responding')):x.verdict==='checking'||x.verdict==='wait_sites'?esc(t('идёт проверка','checking')):x.l!=null?esc(String(x.l))+' %':x.verdict==='alive'?esc(t('отвечает','responding')):esc(t('не проверен','not checked')))+(x.r!=null?' · '+esc(String(Math.round(x.r)))+' '+t('мс','ms'):'')+'</option>';}).join('');
  var auto=PICKAUTO[tun]===true;  // a12-118 (owner 03.12): «автоматически лучший сервер» - the best of the list (loss, then latency); off by default, the list is always usable
  return '<div class="mt13 shpick" data-pick="'+esc(tun)+'"><label class="small shauto"><input type="checkbox" data-pick-auto="'+esc(tun)+'"'+(auto?' checked':'')+'> '+t('Автоматически лучший сервер','Automatically the best server')+'</label><br>'+
      '<select class="sm" data-pick-sel="'+esc(tun)+'"'+(auto?' disabled':'')+' aria-label="'+esc(t('Сервер','Server'))+'">'+opts+'</select> '+
      '<button type="button" class="btn sm pri" data-act="picknow" data-tun="'+esc(tun)+'">'+(c.pick.moves===false?t('Включить выбранный сервер канала','Activate selected channel server'):t('Переключиться сюда','Switch here'))+'</button>'+'</div>';}
/* a12-117 (owner 03.12): «Переключить сервер» of the state band - a list of the servers of the carrying member (IP, loss, latency; the best first),
   the choice, then «Переключить» (RPC server_now). «Проверить сейчас» = a loss / latency round of all servers now (RPC check_now). */
function shOwnCheck(btn){if(btn)btn.disabled=true;
  rpcCall('ownvpn',['action'])('check_now').then(function(r){if(btn)btn.disabled=false;toast(r&&r.done?t('Проверка запущена: результат через минуту','The check started: the result in a minute'):t('Проверка недоступна: ','The check is not available: ')+codeText(r&&r.code||''));
    if(typeof ovRefresh==='function')setTimeout(ovRefresh,15000);},function(){if(btn)btn.disabled=false;toast(t('Нет ответа роутера','No answer from the router'));});}
function shOwnPickDlg(){
  /* a12-118 (owner 03.12 «нажимаю - ничего не открывается»): in -117 this called dlg() - a function LOCAL to ovservers.js - so the click threw
     a ReferenceError and nothing opened. The page's global modal() (actions.js) is used now; no silent return: an empty list says so. */
  var o=S0()||{},pr=o.primary;
  if(!pr||!pr.pick||!pr.pick.tunnel){toast(t('Нет канала, который несёт трафик','There is no carrying channel'));return;}
  var tun=pr.pick.tunnel;  // round 2 A04: the page's one list (paused ones cannot be chosen, switched-off ones are not listed)
  var list=shPickList(tun,pr.pick.proto==='OpenVPN').filter(function(x){return !x.off;});
  if(!list.length){toast(t('Нет списка серверов этого канала','No server list for this channel'));return;}
  if(!list.some(function(x){return !x.bad;})){toast(t('Все серверы этого канала на паузе','All servers of this channel are paused')+(shPauseNote()?' · '+shPauseNote():''));return;}
  var opts=list.map(function(x){return '<option value="'+esc(x.id)+'"'+(x.bad?' disabled':'')+'>'+esc(x.name)+' · '+esc(x.ip)+(x.bad?' · ⏸ '+esc(t('на паузе','paused')):'')+' · '+(x.l!=null?esc(String(x.l))+' %':'—')+' · '+(x.r!=null?esc(String(Math.round(x.r)))+' '+t('мс','ms'):'—')+'</option>';}).join('');
  modal({title:esc(t('Переключить сервер','Switch the server')),
    body:'<p class="small">'+t('Канал «','The channel «')+esc(pr.title||'')+t('»: выберите сервер, лучшие сверху (потери, затем задержка).','»: choose a server, the best first (loss, then latency).')+'</p><p><select class="sm" id="shown-pick">'+opts+'</select></p><p class="small" id="shown-msg" role="status"></p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Переключить','Switch'),cls:'pri',keep:true,fn:function(bg){
      var sel=bg.querySelector('#shown-pick'),msg=bg.querySelector('#shown-msg'),btns=[].slice.call(bg.querySelectorAll('.acts .btn'));
      if(!sel||!sel.value)return;
      if(!shPickList(tun,pr.pick.proto==='OpenVPN').some(function(x){return x.id===sel.value&&!x.bad&&!x.off;})){msg.textContent=t('Сервер больше недоступен — выберите другой','Server is no longer eligible - choose another');return;}
      msg.textContent=t('Переключаю… (до 30 с)','Switching… (up to 30 s)');btns.forEach(function(b){b.disabled=true;});
      rpcCall('ownvpn',['action','tunnel','server'])('server_now',tun,sel.value).then(function(r){
        msg.innerHTML=esc(shSwitchHead(r).replace(/: $/,'. '))+(r&&r.code?codeFull(r.code):'')+esc(shSwitchTail(r));  // round 2 A02: the same words as the buttons
        btns.forEach(function(b){b.disabled=false;});if(typeof ovRefresh==='function')ovRefresh();},
        function(){msg.textContent=t('Нет ответа роутера: результат неизвестен.','No answer from the router: the result is unknown.');btns.forEach(function(b){b.disabled=false;});});}}]});
}
function shPickNow(tun){var sel=document.querySelector('[data-pick-sel="'+tun+'"]');if(!sel||!sel.value)return;var ach=document.querySelector('[data-pick-auto="'+tun+'"]');
  /* round 2 A04: the chosen server (or «the best») must be ELIGIBLE: not paused, not switched off - the same rule as the other buttons; no request otherwise */
  var el=shPickList(tun,/^v/.test(tun)).filter(function(x){return !x.bad&&!x.off;}),want=ach&&ach.checked?(el[0]&&el[0].id):sel.value;
  if(!want||!el.some(function(x){return x.id===want;})){toast(t('Этот сервер на паузе или выключен — выберите другой','This server is paused or switched off - choose another one')+(shPauseNote()?' · '+shPauseNote():''));return;}
  var b=document.querySelector('[data-act="picknow"][data-tun="'+tun+'"]');if(b)b.disabled=true;
  rpcCall('ownvpn',['action','tunnel','server'])('server_now',tun,want).then(function(r){if(b)b.disabled=false;toast(shSwitchHead(r)+codeText(r&&r.code||'')+shSwitchTail(r)+(r&&!r.done&&!r.accepted&&/VPN-OWN-02[34]/.test(r.code||'')?' · '+t('выбранный сервер не ответил на подключение WireGuard за 10 с, ничего не изменилось; он на паузе, выберите другой','the chosen server did not answer the WireGuard connection in 10 s, nothing changed; it is paused, choose another one'):'')+(r&&!r.done&&!r.accepted&&r.code==='VPN-OWN-131'&&shPauseNote()?' · '+shPauseNote():''));if(typeof ovRefresh==='function')ovRefresh();if(typeof paintLive==='function')paintLive();},
    function(){if(b)b.disabled=false;toast(t('Нет ответа роутера: результат неизвестен','No answer from the router: the result is unknown'));});}
/* a13-119 (owner 03.12 «произвольный порядок вариантов»): under the two cards the ORDER of the variants «provider · protocol» - the order the module
   walks them (the main provider's variants first, then the reserve provider's, then the others); the one on a card says so, the others are the spares.
   «Сделать первым» (op variant_first) puts a provider's other protocol first; the reserve provider's spare has the list and «Переключиться сюда». */
/* a13-124 (owner 05.12 «карточки выбора ничего не выбирают и не наполнены … Вариант C»): the order of the variants is a TABLE «provider x protocol» -
   every provider of the copy is a row, WireGuard and OpenVPN the columns, every cell is a card. A click on the number of a cell puts the variant on the
   next free place (1 main, 2 bridge, 3 and 4 reserve); a second click takes it off and the others move up. A provider without servers of a protocol is a
   greyed cell. The actions of a variant (switch here now, make first, prefer, choose a server) stay in its cell. With no saved order the table shows
   the order the module runs now (owner 05.12 «по умолчанию всегда основной и резервный … автоматически то, что живое и работает»). */
var VORD=null;
/* a13-125 (owner 05.12 «1 основной, 2 резерв, а 3, 4 и далее — сразу резервами, только приоритет ниже, чем 1 и 2»): the words of the places; the module's
   behaviour is the same (2 is the second channel of the pair, 3 and 4 the reserve tier) */
var VROLE=function(i){return i===0?t('основной','main'):i===1?t('резерв','reserve'):t('резерв, приоритет ','reserve, priority ')+(i+1);};
function shVcur(){var o=S0(),ks={};(o.vopts||[]).forEach(function(x){ks[x.k]=1;});
  var base=Array.isArray(VORD)?VORD:(o.vnow||[]);var out=[];base.forEach(function(k){if(k&&ks[k]&&out.indexOf(k)<0&&out.length<4)out.push(k);});return out;}
function shVlabel(k){var o=S0(),x=(o.vopts||[]).filter(function(z){return z.k===k;})[0];return x?x.label:String(k||'—');}
function shVariants(){var o=S0(),vs=Array.isArray(o.variants)?o.variants:[],provs=Array.isArray(o.vprov)?o.vprov:[];
  /* a13-125 (owner 05.12 «перебор — вынеси в рамку свою, карточки выбора одинаковые, как в принятом дизайне»): the order is its own framed section; every
     cell of the table is the same compact card (number, protocol · place, servers · state) exactly as the accepted mock-up C; the actions of a variant
     (switch here now, make first, prefer, choose a server, the cold-reserve note) moved under the table, one row per variant - none is lost */
  if(!provs.length&&!vs.length&&!(Array.isArray(o.vmissing)&&o.vmissing.length))return '';
  var ROLE={carry:t('несёт трафик','carries the traffic'),reserve:t('в резерве','in reserve')},cur=shVcur(),byk={};
  vs.forEach(function(x){byk[x.pname+'|'+x.pkey]=x;});
  /* a13-126 (owner 05.12 «закрась в красный те варианты, которые недоступны, добавь код, по нажатию — объяснение и возможность добавить»): a variant
     the module cannot start is a red card with VPN-OWN-704 (why: noserv - no servers of the protocol, off - the provider is not the main one and not
     the reserve); a click opens the explanation with «Сделать резервным» / «Добавить серверы…»; in the order it is struck out */
  var bads={};
  var cell=function(p,key,name){var k=p.name+'|'+key,n=key==='wg'?p.wg:p.ovpn,x=byk[k],at=cur.indexOf(k);
    var bad=!(n>0)?'noserv':(p.role!=='primary'&&p.role!=='reserve')?'off':null;
    if(bad){bads[k]=bad;return '<div class="vcell bad" data-v-k="'+esc(k)+'" data-v-bad="'+bad+'"'+(bad==='noserv'?' data-v-off="1"':'')+(x&&x.extra&&!Array.isArray(VORD)?' data-v-extra="1"':'')+'><button type="button" class="vpick" data-act="vbad" data-k="'+esc(k)+'"><span class="vbig">'+(at>=0?String(at+1):'!')+'</span><span class="vtx"><b>'+esc(name)+(at>=0?' · '+esc(VROLE(at)):'')+'</b><small><span class="vcode">VPN-OWN-704</span> '+
      (bad==='noserv'?t('недоступен: нет доступных серверов','unavailable: no available servers'):esc(String(n))+' '+t('серв.','serv.')+' · '+t('недоступен: не выбран резервным','unavailable: not chosen as reserve'))+'</small></span></button></div>';}
    var st=x?(x.extra&&!Array.isArray(VORD)?t('вне вашего порядка','not in your order'):String(ROLE[x.role]||x.state||'')):'';
    return '<div class="vcell'+(at>=0?' on':'')+'" data-v-k="'+esc(k)+'"'+(x?' data-v-role="'+esc(x.role)+'"':'')+(x&&x.extra&&!Array.isArray(VORD)?' data-v-extra="1"':'')+'>'+
      '<button type="button" class="vpick" data-act="vcell" data-k="'+esc(k)+'" aria-pressed="'+(at>=0?'true':'false')+'"><span class="vbig">'+(at>=0?String(at+1):'+')+'</span><span class="vtx"><b>'+esc(name)+(at>=0?' · '+esc(VROLE(at)):'')+'</b><small>'+esc(String(n))+' '+t('серв.','serv.')+(st?' · <i class="vdot'+(x&&x.role==='carry'?' ok':'')+'"></i>'+esc(st):'')+'</small></span></button></div>';};
  var rows=provs.map(function(p){return '<div class="vprov"><span class="vlogo">'+esc(String(p.title||p.name).charAt(0).toUpperCase())+'</span><span>'+esc(String(p.title||p.name))+'</span></div>'+
    cell(p,'wg','WireGuard')+cell(p,'ovpn','OpenVPN');}).join('');
  var acts=vs.map(function(x){
    var b=(x.go&&x.role!=='carry'&&!x.cold?'<button type="button" class="btn sm pri" data-act="vgo" data-tun="'+esc(String(x.go.tunnel))+'" data-proto="'+esc(String(x.go.proto))+'">'+(x.go.moves===false?t('Сменить сервер канала','Change the channel server'):t('Перейти сюда сейчас','Switch here now'))+'</button>':'')+
      (x.canfirst?'<button type="button" class="btn sm" data-act="vfirst" data-prov="'+esc(String(x.pname))+'" data-proto="'+esc(String(x.pkey))+'">'+t('Сделать первым','Make first')+'</button>':'')+
      (x.canprefer?(x.prefer?'<span class="chip on" data-v-prefer="1">'+t('предпочитаемый: берёт сеть и держит','preferred: takes the network and keeps it')+'</span><button type="button" class="btn sm" data-act="vprefer" data-prov="'+esc(String(x.pk))+'" data-on="0">'+t('Не предпочитать','Do not prefer')+'</button>':
        '<button type="button" class="btn sm" data-act="vprefer" data-prov="'+esc(String(x.pk))+'" data-on="1">'+t('Предпочитать (основной по порядку)','Prefer (main in the order)')+'</button>'):'');
    var pv=x.pick&&typeof shPickHTML==='function'?shPickHTML({pick:x.pick}):'';
    var cold=x.cold?'<div class="tiny mute" data-v-cold>'+esc(t('Канал OpenVPN сейчас не запущен (холодный резерв): выбрать для него сервер нельзя, пока модуль не перейдёт на этот вариант. Это ограничение, а не ошибка.','The OpenVPN channel is not running now (cold reserve): a server cannot be chosen for it until the module moves to this variant. This is a limitation, not an error.'))+'</div>':'';
    if(!b&&!pv&&!cold)return '';
    return '<div class="vrow" data-v-row="'+esc(x.pname+'|'+x.pkey)+'"><div class="vrn">'+esc(String(x.provider||'—'))+' · '+esc(String(x.proto))+'</div><div class="vact">'+b+'</div>'+cold+(pv?'<details class="vsrv"><summary>'+t('Выбрать сервер','Choose a server')+'</summary>'+pv+'</details>':'')+'</div>';}).join('');
  var chain=cur.length?cur.map(function(k,i){var s1='<b>'+(i+1)+'</b> '+esc(shVlabel(k));return bads[k]?'<s data-v-struck>'+s1+'</s>':s1;}).join(' → ')+(cur.some(function(k){return bads[k];})?' · <span class="mute">'+t('зачёркнутые модуль пропускает','the struck ones are skipped')+'</span>':''):t('порядок пуст','the order is empty');
  var auto=o.vauto===true&&!Array.isArray(VORD);
  return '<section class="card vframe shspares" data-sh="variants"><div class="row sb"><h2>'+t('Порядок перебора вариантов','The order the variants are tried')+'</h2></div>'+
    '<div class="lbl">'+t('Порядок вариантов (в таком порядке модуль их перебирает)','The order of the variants (the module tries them in this order)')+'</div>'+
    '<div class="tiny mute">'+t('Нажмите на номер в карточке: вариант встанет на следующее место. 1 — основной, 2 — резерв, 3 и 4 — тоже резерв, но с приоритетом ниже, чем 1 и 2. Повторное нажатие снимает вариант, остальные сдвигаются.','Click the number on a card: the variant takes the next place. 1 is the main one, 2 the reserve, 3 and 4 are reserves too with a lower priority than 1 and 2. A second click takes it off, the others move up.')+'</div>'+
    '<div class="vmatrix" data-sh="vord"><div class="vmh">'+t('Провайдер','Provider')+'</div><div class="vmh">WireGuard</div><div class="vmh">OpenVPN</div>'+rows+'</div>'+
    '<div class="vfoot"><button type="button" class="btn sm pri" data-act="vsave">'+t('Сохранить порядок','Save the order')+'</button>'+(Array.isArray(VORD)?'<button type="button" class="btn sm ghost" data-act="vundo">'+t('Отменить изменения','Discard the changes')+'</button>':'')+
    '<span class="vchain small" data-v-chain>'+chain+(auto?' · <span class="mute" data-v-auto>'+t('вы порядок не задавали — так модуль работает сейчас (автоматически)','you have not set the order - this is how the module runs now (automatic)')+'</span>':'')+'</span></div>'+
    (Array.isArray(o.vmissing)&&o.vmissing.length?'<div class="tiny mute" data-v-missing>'+esc(t('В вашем порядке есть вариант, которого больше нет: ','Your order holds a variant that is not there any more: ')+o.vmissing.join(', ')+t('. Он пропущен, остальные идут по порядку.','. It is skipped, the others follow the order.'))+'</div>':'')+
    (acts?'<div class="vacts"><div class="lbl">'+t('Действия с вариантами','Actions on the variants')+'</div>'+acts+'</div>':'')+'</section>';}
function shVbad(k){var o=S0(),q=String(k||'').split('|'),p=(o.vprov||[]).filter(function(z){return z.name===q[0];})[0];if(!p)return;
  var proto=q[1]==='ovpn'?'OpenVPN':'WireGuard',n=q[1]==='ovpn'?p.ovpn:p.wg,bad=!(n>0)?'noserv':(p.role!=='primary'&&p.role!=='reserve')?'off':null,nm=String(p.title||p.name);
  if(!bad)return;
  var why=bad==='off'?['<li>'+esc(t('Провайдер '+nm+' не выбран резервным: модуль его серверы не поднимает и пропускает этот вариант при переборе.','The provider '+nm+' is not chosen as the reserve: the module does not start its servers and skips this variant.'))+'</li>','<li>'+esc(t('Серверов у варианта: ','Servers of the variant: ')+n)+'</li>']:
    ['<li>'+esc(t('У провайдера '+nm+' нет доступных серверов протокола '+proto+': их нет, они выключены или на паузе.','The provider '+nm+' has no available '+proto+' servers: none, switched off or paused.'))+'</li>','<li>'+esc(t('Как только появится рабочий сервер, вариант снова станет обычным.','Once a working server is there the variant becomes normal again.'))+'</li>'];
  var go2=function(){if(typeof go==='function')go(function(){HV.page='settings';HV.sset='servers';});if(typeof setHash==='function')setHash();};
  var btns=[];
  if(bad==='off')btns.push({t:t('Сделать резервным','Make reserve'),cls:'pri',fn:function(){var s=(typeof ovSt==='function'&&ovSt())||{},base=s.edit_rev;if(typeof base!=='number'){toast(t('Нет данных о версии настроек: обновите страницу','No settings revision yet: reload the page'));return;}
    var a='abcdefghijklmnopqrstuvwxyz0123456789',rid='vr';for(var i=0;i<22;i++)rid+=a.charAt(Math.floor(Math.random()*36));
    rpcCall('ownvpn',['action','base','rid','ops'])('edit',base,rid,[{op:'provider_reserve',provider:p.name,on:true}]).then(function(r){r=r||{};toast(r.done===true?t('Сохранено: '+nm+' — резервный провайдер','Saved: '+nm+' is the reserve provider'):(r.why==='revision'?t('Настройки на роутере изменились: обновите страницу и повторите','The settings on the router changed: reload the page and try again'):t('Не сохранено: ','Not saved: ')+codeText(r.code||'')));
      if(typeof ovRefresh==='function'){setTimeout(ovRefresh,1500);setTimeout(ovRefresh,6000);}},function(){toast(t('Нет ответа роутера: результат неизвестен','No answer from the router: the result is unknown'));});}});
  btns.push({t:t('Добавить серверы…','Add servers…'),cls:bad==='off'?'':'pri',fn:go2});
  btns.push({t:t('Закрыть','Close'),cls:'ghost'});
  modal({title:esc(nm+' · '+proto+' — '+t('вариант недоступен','the variant is unavailable')),body:'<div class="vbadbox" data-v-badbox="'+bad+'">'+codeFull('VPN-OWN-704')+'</div><ul class="small">'+why.join('')+'</ul>',buttons:btns});}
function shVpaint(){var el=document.querySelector('[data-sh="variants"]');if(el)el.outerHTML=shVariants();}
function shVcell(k){var cur=shVcur(),at=cur.indexOf(k);if(at>=0)cur.splice(at,1);else if(cur.length<4)cur.push(k);else{toast(t('Мест всего четыре: сначала снимите один из вариантов','There are four places only: take one variant off first'));return;}VORD=cur;shVpaint();}
function shVundo(){VORD=null;shVpaint();}
function shVordChange(sel){}  // a13-124: the selects are gone (the table); kept for the page's change listener
function shVordSave(btn){
  var cur=shVcur(),order=cur.map(function(v){var q=v.split('|');return {provider:q[0],proto:q[1]};});  // a13-124: the table keeps the order dense (no gaps, no repeats)
  if(order.length<2){toast(t('Порядок: нужны минимум два варианта — 1 основной и 2 мост','Order: at least two variants are needed - 1 main and 2 bridge'));return;}
  var s=(typeof ovSt==='function'&&ovSt())||{},base=s.edit_rev;
  if(typeof base!=='number'){toast(t('Нет данных о версии настроек: обновите страницу','No settings revision yet: reload the page'));return;}
  if(btn)btn.disabled=true;
  var a='abcdefghijklmnopqrstuvwxyz0123456789',rid='vo';for(var i=0;i<22;i++)rid+=a.charAt(Math.floor(Math.random()*36));
  rpcCall('ownvpn',['action','base','rid','ops'])('edit',base,rid,[{op:'variants',order:order}]).then(function(r){
    if(btn)btn.disabled=false;r=r||{};
    if(r.done===true){VORD=null;toast(t('Порядок сохранён; фактический переход и готовность канала — по состоянию модуля','Order saved; check module status for the actual move and channel readiness'));}
    else toast(r.why==='revision'?t('Настройки на роутере изменились: обновите страницу и повторите','The settings on the router changed: reload the page and try again'):t('Не сохранено: ','Not saved: ')+codeText(r.code||''));
    if(typeof ovRefresh==='function'){setTimeout(ovRefresh,1500);setTimeout(ovRefresh,6000);}},
    function(){if(btn)btn.disabled=false;toast(t('Нет ответа роутера: результат неизвестен','No answer from the router: the result is unknown'));});
}
function shVariantFirst(prov,proto,btn){
  var s=(typeof ovSt==='function'&&ovSt())||{},base=s.edit_rev;
  if(typeof base!=='number'){toast(t('Нет данных о версии настроек: обновите страницу','No settings revision yet: reload the page'));return;}
  if(btn)btn.disabled=true;
  var a='abcdefghijklmnopqrstuvwxyz0123456789',rid='vf';for(var i=0;i<22;i++)rid+=a.charAt(Math.floor(Math.random()*36));
  rpcCall('ownvpn',['action','base','rid','ops'])('edit',base,rid,[{op:'variant_first',provider:prov,proto:proto}]).then(function(r){
    if(btn)btn.disabled=false;r=r||{};
    toast(r.done===true?t('Порядок сохранён: этот протокол провайдера теперь первый','Saved: this protocol is now the first of the provider'):
      (r.why==='revision'?t('Настройки на роутере изменились: обновите страницу и повторите','The settings on the router changed: reload the page and try again'):t('Не сохранено: ','Not saved: ')+codeText(r.code||'')));
    if(typeof ovRefresh==='function'){setTimeout(ovRefresh,1500);setTimeout(ovRefresh,6000);}},
    function(){if(btn)btn.disabled=false;toast(t('Нет ответа роутера: результат неизвестен','No answer from the router: the result is unknown'));});
}
/* a13-120 (owner 04.12 «Proton основной, Nord резерв — постоянно»): the reserve provider the module PREFERS (op provider_prefer): it takes the network after
   2 minutes of steady answers and keeps it; the main provider is the way back when the preferred one dies */
function shVariantPrefer(prov,on,btn){
  var s=(typeof ovSt==='function'&&ovSt())||{},base=s.edit_rev;
  if(typeof base!=='number'){toast(t('Нет данных о версии настроек: обновите страницу','No settings revision yet: reload the page'));return;}
  if(btn)btn.disabled=true;
  var a='abcdefghijklmnopqrstuvwxyz0123456789',rid='vp';for(var i=0;i<22;i++)rid+=a.charAt(Math.floor(Math.random()*36));
  rpcCall('ownvpn',['action','base','rid','ops'])('edit',base,rid,[{op:'provider_prefer',provider:prov,on:on===true}]).then(function(r){
    if(btn)btn.disabled=false;r=r||{};
    toast(r.done===true?(on===true?t('Сохранено: этот провайдер станет основным, когда ответит устойчиво','Saved: this provider becomes the main one once it answers steadily'):t('Сохранено: порядок как был','Saved: the order is as before')):
      (r.why==='revision'?t('Настройки на роутере изменились: обновите страницу и повторите','The settings on the router changed: reload the page and try again'):t('Не сохранено: ','Not saved: ')+codeText(r.code||'')));
    if(typeof ovRefresh==='function'){setTimeout(ovRefresh,1500);setTimeout(ovRefresh,6000);}},
    function(){if(btn)btn.disabled=false;toast(t('Нет ответа роутера: результат неизвестен','No answer from the router: the result is unknown'));});
}
function shPair(){var s=S0();return '<div class="shpair">'+shCard(s.primary,'a')+shCard(s.reserve,'b')+'</div>'+shVariants();}
/* a13-125 (owner 05.12 «Переходы — тут должны отображаться последние за 24 часа; как и проблемы и действия»): the filters other than «Все» read the
   product journal of the last 24 hours (journal_get 1d, read only, refreshed at most once a minute) instead of the 40 last lines - the probes no
   longer push the transitions out */
var EV24={rows:null,t:0,loading:false,err:null};
function ev24Load(){if(EV24.loading)return;EV24.loading=true;
  rpcCall('ownvpn_state',['part','period','limit'])('journal','1d',1000).then(function(r){EV24.loading=false;EV24.t=Date.now();
    if(!r||r.done!==true){EV24.err=(r&&r.why==='clock')?t('Часы роутера ещё не синхронизированы','The router clock is not synchronised yet'):t('Журнал недоступен','The journal is not available');EV24.rows=EV24.rows||[];}
    else{EV24.err=null;EV24.rows=(Array.isArray(r.rows)?r.rows:[]).filter(function(x){return Array.isArray(x)&&typeof x[0]==='number'&&typeof x[1]==='string';}).map(function(x){return infoEvRow([x[0],x[1],x[2]||'',x[3]||1],true);});infoBlipFix(EV24.rows);
      EV24.from=EV24.rows.length>=1000?EV24.rows.reduce(function(a,e){return typeof e.time==='number'&&(a==null||e.time<a)?e.time:a;},null):null;}
    if(typeof paintLive==='function')paintLive();},function(){EV24.loading=false;EV24.t=Date.now();EV24.err=t('Нет ответа роутера','No answer from the router');EV24.rows=EV24.rows||[];});}
function shEvents(id){var s=S0(),f=(id==='d'?HV.filters.d:HV.filters.a)||'all',n=id==='d'?40:8;
  var pick=function(e){return f==='all'||(f==='switch'&&e.sw)||(f==='problem'&&e.problem)||(f==='mine'&&e.mine);};
  if(f!=='all'&&s.src==='own'){if(!EV24.rows||Date.now()-EV24.t>60000)ev24Load();
    var day=(EV24.rows||[]).filter(pick).slice(0,200),note='<div class="tiny mute" data-ev24>'+(EV24.from!=null?t('Последние 1000 записей, с ','The last 1000 lines, since ')+esc(fmtTime(EV24.from)):t('За последние 24 часа','The last 24 hours'))+(EV24.err?' · '+esc(EV24.err):'')+'</div>';
    if(!EV24.rows)return '<p class="small mute" data-ev24-wait>'+t('Загружаю журнал за 24 часа…','Loading the journal of the last 24 hours…')+'</p>';
    /* Nano a125 X1: the journal is not available (the clock is not synchronised after a power cut, no answer): the last lines of the status as before,
       the reason said - never an empty «no such events» */
    if(EV24.err){var fb=(s.events||[]).filter(pick).slice(0,n);
      return '<div class="tiny mute" data-ev24-fallback>'+esc(EV24.err)+' · '+t('показаны последние события','the last events are shown')+'</div>'+(fb.length?'<ul class="shev">'+evGroup(fb).map(function(e){return evLi(e,false);}).join('')+'</ul>':'<p class="small mute" data-noevents>'+(s.nodata?'—':t('Событий нет','No events'))+'</p>');}
    return note+(day.length?'<ul class="shev">'+evGroup(day).map(function(e){return evLi(e,true);}).join('')+'</ul>':'<p class="small mute" data-noevents>'+(EV24.from!=null?t('В этих записях таких событий нет. Весь день — в разделе «Журнал».','No such events in these lines. The whole day is in «Journal».'):t('За 24 часа таких событий нет','No such events in the last 24 hours'))+'</p>');}
  var list=(s.events||[]).filter(pick).slice(0,n);
  return list.length?'<ul class="shev">'+evGroup(list).map(function(e){return evLi(e,false);}).join('')+'</ul>':
    '<p class="small mute" data-noevents>'+(s.nodata?'—':t('Событий нет','No events'))+'</p>';}
function shEventsCard(id){return '<section class="card shevc"><div class="row sb"><h2>'+t('События и причины','Events and reasons')+hq('report')+'</h2><span class="tiny mute">'+t('коды — с цифровым кодом и расшифровкой','codes with the numeric code and the decoding')+'</span></div>'+filtersHTML(id==='d'?HV.filters.d:HV.filters.a,id||'a')+'<div data-b="sh.events'+(id==='d'?'.d':'')+'"></div></section>';}
function shDay(){var d=S0().day;return '<div class="lbl">'+t('За 24 часа','Last 24 hours')+'</div><div class="shday">'+(d?d.tiles.map(function(x,i){return '<div><div class="'+(i===0?'big':'mid')+'">'+esc(x[0])+'</div><div class="small mute">'+esc(x[1])+'</div></div>';}).join(''):'')+'</div>'+(d&&d.note?'<div class="tiny mute">'+esc(d.note)+'</div>':'');}
/* a12-119 (owner 03.12): «Сбросить» - clears the statistics of the transitions and starts the recording anew (the router archives the old summary) */
function shTransReset(){
  modal({title:esc(t('Сбросить статистику переключений?','Reset the switch statistics?')),
    body:'<p>'+t('Таблица «Переключения» очистится, запись пойдёт заново. Старая сводка сохранится в архив во флеш-памяти роутера. Журнал событий и долгая история на флешке не затрагиваются.','The table «Switches» is cleared and the recording starts anew. The old summary is archived in the router flash. The event journal and the long history on the stick are not touched.')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Сбросить','Reset'),cls:'pri',fn:function(){
      rpcCall('ownvpn',['action'])('trans_reset').then(function(r){toast(r&&r.done?t('Сброс принят: таблица обнулится через несколько секунд','The reset is accepted: the table is cleared in a few seconds'):t('Не удалось: ','Failed: ')+codeText(r&&r.code||''));
        if(typeof ovRefresh==='function'){setTimeout(ovRefresh,4000);setTimeout(ovRefresh,12000);}},function(){toast(t('Нет ответа роутера','No answer from the router'));});}}]});
}
function shTrans(){var tr=S0().trans||{rows:[]};
  return '<div class="row sb"><div class="lbl">'+t('Переключения','Switches')+'</div>'+(S0().src==='own'?'<button type="button" class="btn sm" data-act="transreset">'+t('Сбросить','Reset')+'</button>':'')+'</div>'+(tr.rows.length?'<table class="shtab shcards"><thead><tr><th>'+t('Вид','Kind')+'</th><th>'+t('Число','Count')+'</th><th>'+t('Среднее','Average')+'</th><th>'+t('Худшее','Worst')+'</th><th>'+t('Последний','Last')+'</th></tr></thead><tbody>'+
    tr.rows.map(function(r){return '<tr data-kind="'+esc(r.kind)+'"><td data-l="'+t('Вид','Kind')+'">'+esc(r.label)+'</td><td data-l="'+t('Число','Count')+'">'+esc(String(r.n))+'</td><td data-l="'+t('Среднее','Average')+'">'+esc(r.avg)+'</td><td data-l="'+t('Худшее','Worst')+'">'+esc(r.max)+'</td><td data-l="'+t('Последний','Last')+'">'+esc(r.last||'—')+(r.lastdesc?'<div class="tiny mute" data-lastdesc>'+esc(r.lastdesc)+'</div>':'')+'</td></tr>';}).join('')+'</tbody></table>':'<p class="small mute">'+(S0().src==='none'?'—':tr.day?(typeof tr.day.n==='number'?t('За 24 часа: ','In 24 h: ')+(tr.day.complete===false?'≥ ':'')+esc(String(tr.day.n)):t('Нет данных о переключениях.','No switch data.')):t('Переключений ещё не было.','No switches yet.'))+'</p>')+
    (tr.code?'<div class="tiny mute">'+(tr.since?t('Всего с последнего сброса ','Totals since the last reset ')+esc(new Date(tr.since*1000).toLocaleDateString(locale==='en'?'en-GB':'ru-RU'))+' · ':t('Всего с последнего сброса · ','Totals since the last reset · '))+codeFull(tr.code)+'</div>':'');}
function shLines(){var l=S0().lines||[];
  return '<div class="lbl">'+t('Линии','Lines')+'</div>'+(l.length?'<table class="shtab shcards" data-lines-tab><thead><tr><th>'+t('Линия','Line')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Держать','Hold')+'</th><th>'+t('Сейчас','Now')+'</th></tr></thead><tbody>'+
    l.map(function(x){var d=x.dev?[x.dev.set,x.dev.channel,x.dev.tunnel].filter(Boolean):[];return '<tr data-line="'+esc(x.id)+'"><td data-l="'+t('Линия','Line')+'">'+esc(x.name)+(d.length?'<details class="evdev small"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono tiny mute" data-dev-raw>'+esc(d.join(' · '))+'</span></details>':'')+'</td><td data-l="'+t('Страна','Country')+'">'+esc(x.country||'—')+'</td><td data-l="'+t('Держать','Hold')+'"><span class="chip'+(x.hold.key==='on'?' ok':x.hold.key==='wait'?' warn':'')+'" data-hold="'+esc(x.hold.key)+'">'+esc(x.hold.text)+'</span></td><td data-l="'+t('Сейчас','Now')+'">'+esc(x.now)+'</td></tr>';}).join('')+'</tbody></table>':'<p class="small mute">'+(S0().src==='none'?'—':t('Линий нет.','No lines.'))+'</p>');}
/* a12-108 fw (owner 29.11 20:13 «if not compatible - an error is shown and we cannot work on it»): the firmware the module is not verified
   for - a red bar on top of EVERY page (all of them carry sh.nodata first): status.fwcompat of the module (banner = an incompatible firmware on a
   module board or a router the module was used on), the facts, what to do and «Проверить снова» (RPC ownvpn fwcheck: the module checks
   again; a compatible firmware - a new package or the previous firmware back - ends the bar). Nothing here bypasses the check. */
var FW_WHY={board:['плата роутера не в списке','the router board is not in the list'],firmware:['эта версия прошивки GL не в списке','this GL firmware version is not in the list'],
  vpn_client:['скрипт VPN-клиента GL другой','the GL VPN client script differs'],tools:['нет wg, nft или протокола WireGuard','wg, nft or the WireGuard protocol is missing'],
  unread:['данные прошивки не прочитаны','a firmware fact could not be read']};
function fwBanner(){var s=(typeof ovSt==='function'&&ovSt())||{},f=s.fwcompat&&typeof s.fwcompat==='object'&&!Array.isArray(s.fwcompat)?s.fwcompat:null;
  if(!f||f.banner!==true)return '';
  var fp=f.facts&&typeof f.facts==='object'?f.facts:{},pv=f.prev&&typeof f.prev==='object'?f.prev:null,why=Array.isArray(f.why)?f.why.filter(function(w){return FW_WHY[w];}):[];
  var fact=function(v){return typeof v==='string'&&v?v:'—';};
  return '<div class="note bad warnbar" role="alert" data-fw-banner="'+esc(why.join(','))+'"><p><b>'+t('«Свой VPN» не работает на этой прошивке роутера','«Own VPN» does not work on this router firmware')+'</b> '+codeFull('VPN-OWN-466')+'</p>'+
    '<p class="small">'+esc(t('Плата ','Board ')+fact(fp.board)+' · '+t('прошивка GL ','GL firmware ')+fact(fp.firmware)+(pv&&pv.firmware&&pv.firmware!==fp.firmware?' ('+t('была ','was ')+pv.firmware+')':'')+(why.length?' · '+why.map(function(w){return t(FW_WHY[w][0],FW_WHY[w][1]);}).join('; '):''))+'</p>'+
    '<p class="small">'+t('Модуль остаётся выключенным, VPN ведёт GL своими настройками и своим Kill Switch; включение «Своего VPN» отклоняется. Что делать: установить версию HomenS.AI, в списке совместимости которой есть эта прошивка, или вернуть прежнюю прошивку GL с сохранением настроек; затем нажать «Проверить снова».',
      'The module stays off, GL runs VPN with its own settings and its own Kill Switch; the enable of «Own VPN» is refused. What to do: install a HomenS.AI version whose compatibility list has this firmware, or go back to the previous GL firmware keeping the settings; then press «Check again».')+'</p>'+
    '<p><button type="button" class="btn sm" data-act="fwcheck"'+(OVS.fwBusy?' disabled':'')+'>'+t('Проверить снова','Check again')+'</button> <a href="#" data-act="hq" data-h="own-firmware-upgrade">'+t('Помощь: обновление прошивки роутера','Help: the router firmware upgrade')+'</a></p></div>';}
function fwRecheck(){
  if(OVS.fwBusy)return;OVS.fwBusy=true;
  var no=function(c){OVS.fwBusy=false;failModal(t('Прошивка не подходит','The firmware does not fit'),c);paintLive();};
  rpcCall('ownvpn',['action','version'])('fwcheck',0).then(function(r){if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
    if(r&&r.done===true){OVS.fwBusy=false;toast(codeText(r.code));paintLive();}else no((r&&codeOk(r.code)&&r.code)||'VPN-OWN-466');},function(){no('AUTO-CONTROL-UNVERIFIED');});
}
/* live parts: the bindings of views.paintLive (one snapshot per paint) */
B['sh.nodata']=function(){return fwBanner()+shNodata();};B['sh.state']=shStateHTML;B['sh.bandr']=shBandRight;B['sh.pair']=shPair;B['sh.events']=function(){return shEvents('a');};B['sh.events.d']=function(){return shEvents('d');};
B['sh.lastcode']=ovLastCode;B['sh.core']=function(){return esc(ovCoreLine());};B['sh.day']=shDay;B['sh.trans']=shTrans;B['sh.lines']=shLines;B['sh.hlamps']=shHlamps;B['sh.mode']=shMode;B['sh.srv']=function(){return shServerLists();};

/* a12-111 rc2 indicators (owner 01.12 ~17:15): «Режимы и настройки» (ui/indicators.js) right under the state band (Ф-5) / the state card (Ф-1) */
function pageHome(){
  var top='<div data-b="sh.nodata"></div><div data-b="banner"></div>'+screenTitle('Главная','Home');
  if(HV.view==='f1')return top+'<div class="shgrid"><div class="shcol"><section class="card shgold" data-g="status" aria-live="polite"><div data-b="sh.state"></div></section><section class="card shind" data-g="ind"><div data-b="sh.ind"></div></section><section class="card"><div data-b="sh.day"></div></section><section class="card"><div data-b="sh.trans"></div></section></div>'+
    '<div class="shcol"><div data-b="sh.pair"></div>'+(S0().src==='gl'?'<div data-b="manual"></div>':'')+'<div data-b="sh.work"></div><div data-b="sh.lanes"></div><section class="card"><div data-b="sh.lines"></div></section>'+shEventsCard('a')+'</div></div>';
  return top+'<section class="card shband" data-g="status" aria-live="polite"><div data-b="sh.state"></div><div data-b="sh.bandr"></div></section><div data-b="sh.pair"></div>'+(S0().src==='gl'?'<div data-b="manual"></div>':'')+'<section class="card shind" data-g="ind"><div data-b="sh.ind"></div></section><div data-b="sh.work"></div><div data-b="sh.lanes"></div>'+
    '<div class="shtwo">'+shEventsCard('a')+'<div class="shcol"><section class="card"><div data-b="sh.day"></div></section><section class="card"><div data-b="sh.trans"></div></section></div></div>'+
    '<section class="card mt13"><div data-b="sh.lines"></div></section>';
}

/* ---------------- Серверы и линии ---------------- */
var SRV_STATE={work:['работает','working'],unchecked:['не проверен','not checked'],pause:['пауза','paused'],dead:['не отвечает','no answer'],off:['выключен','off']};
function shServerLists(){var s=S0();
  if(!s.servers)return '';
  var one=function(p,name){var l=s.servers[p]||[];return '<section class="card"><h2>'+name+' <span class="small mute">('+l.length+')</span></h2>'+(l.length?'<table class="shtab"><thead><tr><th>'+t('Сервер','Server')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Состояние','State')+'</th><th>'+t('Пинг','Ping')+'</th></tr></thead><tbody>'+
    l.map(function(x){return '<tr data-srv="'+esc(x.id)+'" data-tier="'+esc(x.state)+'"><td class="mono">'+esc(x.name)+'</td><td>'+esc(infoCountry(x.country)||'—')+'</td><td>'+lampI({work:'g',unchecked:'n',pause:'y',dead:'r',off:'n'}[x.state])+' '+esc(t(SRV_STATE[x.state][0],SRV_STATE[x.state][1]))+'</td><td>'+(x.ping!=null?Math.round(x.ping)+' '+t('мс','ms'):'—')+'</td></tr>';}).join('')+'</tbody></table>':'<p class="small mute">'+t('Серверов нет.','No servers.')+'</p>')+'</section>';};
  return '<div class="shtwo">'+one('wg','WireGuard')+one('ovpn','OpenVPN')+'</div>';}
/* ---------------- Настройки: 7 sections from SETTINGS_TABLE + three collapsed blocks ---------------- */
var SET_STATE={};  // id -> {v: the edited value, saving, saved, err}
function setRead(row){
  var r=row.read||'',s=(typeof ovSt==='function'&&ovSt())||{},os=s.settings||{},inv=(HV.inv||{}).settings||{};
  if(r==='lead')return typeof ovLead==='function'?ovLead():'gl';
  if(r.indexOf('own.')===0){var k=r.slice(4),v=os[k];if(v===undefined)return row.def;return row.ctl==='toggle'?(v!==false&&v!=='off'&&v!==0):v;}
  if(r.indexOf('inv.')===0){var v2=inv[r.slice(4)];return v2===undefined||v2===null||v2===''?row.def:v2;}
  if(r.indexOf('net.')===0){var nn=netOf(row);if(nn)return nn.mode;var dir=Array.isArray(os.direct_ifaces)?os.direct_ifaces:[],dev=row.net&&row.net.dev||r.slice(4);return dir.indexOf(dev)>=0?'direct':row.def;}  // a12-107: the module's own path of the network (status.nets)
  if(r==='ui.lang')return locale;if(r==='ui.theme')return HV.theme;if(r==='ui.view')return HV.view==='f1'?'f1':'f5';
  if(r==='fixed.ipv6'||r==='fixed.lan')return true;  // E82-10: the LAN is always through VPN (the module never leaves br-lan «direct»)
  if(r.indexOf('stop.')===0){var cf=os.stops&&typeof os.stops==='object'?os.stops:{},k2=r.slice(5),m=cf.master!=='off';  // a12-83 «Остановки»
    if(k2==='master')return m;return cf.rules&&typeof cf.rules[k2]==='boolean'?cf.rules[k2]:m;}
  return row.def;
}
/* a12-107: the LAN-side networks of GL (status.nets of the module: {name, dev, zone, off, mode, fixed}) and their rows */
var NET_ROWS={};
function netList(){var s=(typeof ovSt==='function'&&ovSt())||{};return Array.isArray(s.nets)?s.nets.filter(function(n){return n&&typeof n.dev==='string';}):[];}
function netOf(row){if(!row||!row.net)return null;var q=row.net,l=netList().filter(function(n){return !n.fixed;});
  return l.filter(function(n){return q.dev?n.dev===q.dev:q.name?n.name===q.name:Array.isArray(q.zone)&&q.zone.indexOf(n.zone)>=0;})[0]||null;}
function netAbsent(row){return !!(row&&row.net)&&!netOf(row);}
function netExtraRows(){var fixed=SETTINGS_TABLE.filter(function(r){return r.net;}).map(netOf).filter(Boolean).map(function(n){return n.dev;});
  return netList().filter(function(n){return !n.fixed&&fixed.indexOf(n.dev)<0;}).map(function(n){var id='net_x_'+n.dev.replace(/[^A-Za-z0-9_]/g,'_');
    return NET_ROWS[id]=NET_ROWS[id]||{id:id,sec:1,label:['Сеть GL «'+n.name+'»: путь','GL network «'+n.name+'»: path'],ctl:'select',opts:NET_OPTS,def:'vpn',read:'net.'+n.dev,net:{dev:n.dev},save:{kind:'ownvpn',action:'net:'},
      help:['Сеть роутера, которую модуль нашёл в настройках GL (зона «'+n.zone+'» с выходом в интернет). По умолчанию идёт через VPN модуля, как LAN (тот же Kill Switch, DNS модуля, IPv6 наружу закрыт); «Напрямую» — мимо VPN (с подтверждением); «Блокировать» — наружу ничего не выходит (VPN-OWN-410).',
        'A network of the router the module found in the GL settings (zone «'+n.zone+'» with a way to the internet). By default it goes through the module VPN like the LAN (the same Kill Switch, the module DNS, IPv6 out blocked); «Direct» - outside the VPN (with a confirmation); «Block» - nothing leaves (VPN-OWN-410).']};});}
function setRowsOf(sec){var rows=SETTINGS_TABLE.filter(function(r){return r.sec===sec;});if(sec!==1)return rows;
  var ex=netExtraRows(),i=rows.map(function(r){return r.id;}).indexOf('net_vpns');return ex.length?rows.slice(0,i+1).concat(ex,rows.slice(i+1)):rows;}
var LOGS_WHY={'VPN-OWN-397':['флешка пропала','the stick is gone'],'VPN-OWN-398':['на флешке мало места','too little room on the stick'],
  'VPN-OWN-400':['флешка не смонтирована или файловая система не подходит','the stick is not mounted or its file system does not fit'],
  'VPN-OWN-401':['флешка только для чтения','the stick is read-only'],'VPN-OWN-402':['ошибки файловой системы флешки','file-system errors on the stick'],
  'VPN-OWN-403':['флешка неисправна (ошибки ввода-вывода)','the stick is failing (I/O errors)'],'VPN-OWN-404':['USB-порт сбрасывает флешку','the USB port resets the stick'],
  'VPN-OWN-405':['флешка пишет слишком медленно','the stick writes too slowly'],
  'VPN-OWN-494':['сторож: флешка перестала отвечать','watchdog: the stick stopped answering'],  // a12-109
  'VPN-OWN-431':['проверка флешки после неправильного отключения (fsck)','the stick check after an improper unmount (fsck)'],  // 30.11 a12-110
  'VPN-OWN-413':['неизвестная флешка ждёт вашего решения','an unknown stick waits for your choice']};  // 30.11 a12-110
/* a12-107 usb: where the module's logs go now (status.logs of the module: the stick + its free MB / the internal memory / RAM only) */
function logsWhere(){
  var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:null;
  if(!l)return t('Журналы: внутренняя память','Logs: internal memory');
  if(l.target==='usb')return t('Журналы: USB-флешка','Logs: USB stick')+(typeof l.free_mb==='number'?t(' (свободно ',' (free ')+l.free_mb+t(' МБ)',' MB)'):'');
  if(l.target==='ram')return t('Журналы: только RAM — флешки нет (VPN-OWN-399)','Logs: RAM only - no stick (VPN-OWN-399)');
  var why=LOGS_WHY[l.code];
  return t('Журналы: внутренняя память','Logs: internal memory')+(why?t(' — ',' - ')+t(why[0],why[1])+' ('+l.code+')':'');
}
/* a12-109 the stick watchdog (owner 29.11 21:40 «флешка не должна пропадать молча»): the lamp of the logs line - green: the last verified
   write <= 90 s ago; yellow: the watchdog switched the USB autosuspend of the stick off within 10 minutes (or could not); red: the chosen
   stick is lost / failing (its code) or silent > 90 s; grey: the stick is off or none is plugged in. -> [lamp class, text] */
function usbLamp(){
  var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:null;
  if(!l||!(l.setting>0))return ['n',t('флешка не выбрана','no stick chosen')];
  if(l.target==='usb'){
    if(typeof l.seen==='number'&&l.seen>90)return ['r',t('флешка не отвечает ','the stick does not answer for ')+l.seen+t(' с',' s')];
    if(l.pwr==='fail')return ['y',t('автосон флешки отключить не удалось — сторож проверяет её каждые 60 с (VPN-OWN-493)','the stick autosuspend could not be switched off - the watchdog checks it every 60 s (VPN-OWN-493)')];
    var chk=typeof l.seen==='number'?t('проверена ','checked ')+l.seen+t(' с назад',' s ago'):t('проверена','checked');
    if(typeof l.fixed==='number')return ['y',chk+t(', сторож отключил автосон флешки (VPN-OWN-493)',', the watchdog switched the stick autosuspend off (VPN-OWN-493)')];
    return ['g',chk+(l.pwr==='on'||l.pwr==='set'?t(', автосон отключён',', autosuspend off'):'')];
  }
  if(LOGS_WHY[l.code])return ['r',t('флешка не работает','the stick does not work')+' ('+l.code+')'];
  return ['n',t('флешки нет','no stick')];
}
function usbLampHTML(){var x=usbLamp();return '<i class="lamp '+x[0]+'" data-usb-lamp="'+x[0]+'"></i> ';}
/* a12-108 (e): «Запись состояния: идёт (N МБ, с HH:MM)» - status.logs.rec {mb, since} of the writer (the core snapshot) + settings.usb_state */
function recWhere(){
  var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:null,on=(s.settings||{}).usb_state;
  if(!l||!(l.setting>0))return t('Запись состояния: не идёт — журналы на флешку выключены','State recording: not running - the logs on a stick are off');
  if(on===0||on===false)return t('Запись состояния: выключена','State recording: off');
  if(l.target!=='usb')return t('Запись состояния: не идёт — флешки нет','State recording: not running - no stick');
  var r=l.rec&&typeof l.rec==='object'?l.rec:null;
  if(!r||typeof r.mb!=='number')return t('Запись состояния: начинается…','State recording: starting…');
  var d=typeof r.since==='number'&&r.since>0?new Date(r.since*1000):null,hm=d?('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2):'';
  return t('Запись состояния: идёт (','State recording: running (')+r.mb+t(' МБ',' MB')+(hm?t(', с ',', since ')+hm:'')+')';
}
/* a12-108 (owner 29.11 14:24): «Подготовить флешку» - two partitions HSKIT (exFAT, the kit) + HSDATA (ext4, the logs); only while the stick
   is chosen and a USB disk is seen (status.logs.disks from the core snapshot); the owner types the word (a PIN gate comes in -109) */
/* 30.11 (a12-110; owner 30.11 ~13:00): the unknown stick (status.logs.unk {token, dev, new, was, refused}) - the two sticks side by side
   (vendor, model, size, label, the LAST 4 characters of a serial only) and «Использовать эту флешку» / «Не использовать»; «Забыть флешку»
   clears the saved identity. RPC ownvpn usb_stick (text = accept | refuse | forget, name = the token of the stick shown). */
/* a12-111 UI walk: the size with the decimal comma in Russian («14,5 ГБ», as «~1,2 %» on the page) */
function usbGb(mb){var v=String(Math.round(mb/102.4)/10);return t(v.replace('.',','),v);}
function usbStickDesc(x){if(!x||typeof x!=='object')return t('нет данных','unknown');
  var gb=typeof x.size_mb==='number'&&x.size_mb>0?usbGb(x.size_mb)+t(' ГБ',' GB'):'';
  return [x.vendor,x.model,gb,x.label?t('метка ','label ')+x.label:'',x.sn?t('серийный …','serial …')+x.sn:t('без серийного номера','no serial number')]
    .filter(function(v){return v;}).map(function(v){return esc(String(v));}).join(' · ')+(x.seen?' · '+esc(t('последний раз ','last used ')+x.seen):'');}
function usbUnknownHTML(){var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:{},u=l.unk;
  if(!(l.setting>0)||!u||typeof u!=='object'||typeof u.token!=='string')return '';
  return '<div class="note warn" data-usb-unknown="'+esc(u.token)+'"><b>'+t('Флешка неизвестна','The stick is unknown')+'</b> · '+codeFull('VPN-OWN-413')+'<br>'+
    t('Была: ','Was: ')+usbStickDesc(u.was)+'<br>'+t('Поставлена: ','Plugged in: ')+usbStickDesc(u.new)+'<br>'+
    (u.refused?t('Вы выбрали «Не использовать» — до извлечения флешки журналы пишутся в роутер.','You chose «Do not use» - the logs go to the router until the stick is removed.'):
     t('Пока вы не решите, журналы пишутся в роутер. Использовать эту флешку?','Until you decide the logs go to the router. Use this stick?')+
     ' <button type="button" class="btn sm" data-act="usbstick" data-do="accept" data-token="'+esc(u.token)+'">'+t('Использовать эту флешку','Use this stick')+'</button>'+
     ' <button type="button" class="btn sm ghost" data-act="usbstick" data-do="refuse" data-token="'+esc(u.token)+'">'+t('Не использовать','Do not use')+'</button>')+'</div>';}
function usbStick(what,token,pin){  // a12-111: + the PIN (token) when one is set (ui/stick.js stkGate)
  rpcCall('ownvpn',['action','version','text','name','token'])('usb_stick',0,what,token||'',pin||'').then(function(r){
    if(r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
    if(!r||r.done!==true)failModal(t('Выбор не сохранён','The choice was not saved'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else toast(codeText(r.code));},
    function(){failModal(t('Выбор не сохранён','The choice was not saved'),'AUTO-CONTROL-UNVERIFIED');});
}
function usbForget(){
  modal({title:t('Забыть флешку?','Forget the stick?'),body:'<p class="small">'+t('Паспорт флешки будет стёрт из памяти роутера; следующая вставленная флешка будет взята сама (об этом будет одно сообщение, VPN-OWN-414).','The identity of the stick is cleared from the router memory; the next stick plugged in is taken by itself (one message says so, VPN-OWN-414).')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Забыть флешку','Forget the stick'),fn:function(){stkGate(function(pin){usbStick('forget','',pin);},t('Забыть флешку','Forget the stick'));}}]});
}
function usbDisks(){var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:{};return l.setting>0&&Array.isArray(l.disks)?l.disks.filter(function(d){return d&&typeof d.name==='string';}):[];}
function usbPrepButton(){var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:{};
  return (usbDisks().length?' <button type="button" class="btn sm" data-act="usbprep">'+t('Подготовить флешку…','Prepare the stick…')+'</button>':'')+
    (l.setting>0?' <button type="button" class="btn sm ghost" data-act="usbforget">'+t('Забыть флешку…','Forget the stick…')+'</button>':'')+  // 30.11 a12-110
    (l.setting>0&&typeof l.kit==='string'?' <button type="button" class="btn sm" data-act="usbkit">'+t('Проверить аварийный комплект','Check the recovery kit')+'</button>'+' <button type="button" class="btn sm" data-act="usbkey">'+t('Ключ восстановления…','Recovery key…')+'</button>'+(typeof l.kitgen==='number'?' <span class="tiny" data-kitgen>'+t('комплект: поколение ','kit: generation ')+l.kitgen+'</span>':''):'');}
/* a12-108: «Проверить аварийный комплект» - RPC ownvpn usb_recover_check: the INSTALLED hs-recover.sh --check (never a script from the stick) */
function usbKitCheck(){
  rpcCall('ownvpn',['action','version'])('usb_recover_check',0).then(function(r){
    var lines=r&&Array.isArray(r.lines)?r.lines:[];
    modal({title:t('Аварийный комплект на флешке','The recovery kit on the stick'),wide:true,body:(r&&codeOk(r.code)?'<p>'+codeFull(r.code)+'</p>':'')+
      '<pre class="small mono" data-kitcheck>'+esc(lines.join('\n'))+'</pre><p class="tiny mute">'+t('Проверка ничего не меняет. Восстановление — по ssh: hs-recover.sh --mode package|config|full --passfile ФАЙЛ — только с вашей фразой восстановления; без ключа восстановления комплект не защищён фразой и изменения отклоняются (подробности — в помощи).','The check changes nothing. Recovery - over ssh: hs-recover.sh --mode package|config|full --passfile FILE - only with your recovery phrase; without the recovery key the kit is not protected by the phrase and changes are refused (details in Help).')+'</p>'});
  },function(){failModal(t('Комплект не проверен','The kit was not checked'),'AUTO-CONTROL-UNVERIFIED');});
}
/* a12-108: «Ключ восстановления» - RPC ownvpn usb_keygen (text = the phrase, typed twice, at least 16 characters, never stored): the router keeps
   the public key (it encrypts the kit copies of the settings and module state), the private key comes back only under the phrase - saved to the
   owner's computer as homensai-recovery-key.pem and put into the kit (key.pem); without the phrase the encrypted copies cannot be opened */
function usbKeygen(){
  modal({title:t('Ключ восстановления комплекта','The recovery key of the kit'),body:'<p class="small" data-usbkey-note>'+t('Придумайте фразу восстановления (не короче 16 знаков) и запишите её на бумаге. Фраза нигде не сохраняется: ею защищён закрытый ключ, без неё зашифрованные копии настроек в комплекте не открыть. Новый ключ заменяет старый: старые копии открываются только старым ключом.','Choose a recovery phrase (at least 16 characters) and write it down on paper. The phrase is stored nowhere: it protects the private key, without it the encrypted settings copies of the kit cannot be opened. A new key replaces the old one: old copies open only with the old key.')+'</p>'+
    '<input type="password" class="shtxt" data-usbkey-p1 autocomplete="new-password" placeholder="'+esc(t('Фраза','Phrase'))+'"> <input type="password" class="shtxt" data-usbkey-p2 autocomplete="new-password" placeholder="'+esc(t('Ещё раз','Again'))+'">',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Создать ключ','Create the key'),keep:true,fn:function(bg){
      var p1=bg&&bg.querySelector('[data-usbkey-p1]'),p2=bg&&bg.querySelector('[data-usbkey-p2]'),a=p1?String(p1.value||''):'',b=p2?String(p2.value||''):'';
      if(a!==b){toast(t('Фразы не совпадают','The phrases differ'));return;}
      if(a.length<16){toast(t('Фраза короче 16 знаков','The phrase is shorter than 16 characters'));return;}if(bg&&typeof bg._drop==='function')bg._drop();  // a12-111 UI walk: stays open on a wrong phrase
      
      rpcCall('ownvpn',['action','version','text'])('usb_keygen',0,a).then(function(r){
        if(!r||r.done!==true||typeof r.key!=='string'){failModal(t('Ключ не создан','The key was not created'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');return;}
        var url=URL.createObjectURL(new Blob([r.key],{type:'application/x-pem-file'})),l=document.createElement('a');
        l.href=url;l.download='homensai-recovery-key.pem';document.body.appendChild(l);l.click();setTimeout(function(){URL.revokeObjectURL(url);if(l.parentNode)l.parentNode.removeChild(l);},1000);
        toast(codeText(r.code));},
        function(){failModal(t('Ключ не создан','The key was not created'),'AUTO-CONTROL-UNVERIFIED');});}}]});
}
function usbPrepare(){
  var ds=usbDisks();
  if(!ds.length){toast(t('USB-флешка не найдена','No USB stick found'));return;}
  var opts=ds.map(function(d,i){var gb=typeof d.size_mb==='number'?usbGb(d.size_mb):null,lb=Array.isArray(d.labels)?d.labels:[];
    return '<label class="row"><input type="radio" name="usbprepdev" value="'+esc(d.name)+'" data-size="'+(typeof d.size_mb==='number'?d.size_mb:0)+'" data-disk="'+esc(typeof d.id==='string'?d.id:'')+'"'+(i===0?' checked':'')+'> <span class="mono">'+esc(d.name)+'</span> <span class="small">'+(gb!==null?gb+t(' ГБ',' GB'):'')+(d.id?' · '+esc(d.id):'')+(lb.length?' · '+esc(lb.join(', ')):'')+'</span></label>';}).join('');
  modal({title:t('Подготовить флешку?','Prepare the stick?'),body:'<p class="note warn" data-usbprep-warn>'+t('Всё, что есть на выбранной флешке, будет стёрто. На ней появятся два раздела: HSKIT (exFAT, 2–4 ГБ — аварийный комплект, читается на любом компьютере) и HSDATA (ext4, остальное место — журналы и запись состояния, устойчивее к обрыву питания). VPN при этом работает как обычно.','Everything on the chosen stick will be erased. It gets two partitions: HSKIT (exFAT, 2–4 GB - the recovery kit, readable on any computer) and HSDATA (ext4, the rest - the logs and the state recording, more robust against a power cut). VPN keeps working meanwhile.')+'</p>'+opts+
    '<p class="small">'+t('Для подтверждения введите слово СТЕРЕТЬ (или ERASE):','To confirm type the word ERASE:')+'</p><input type="text" class="shtxt" data-usbprep-word autocomplete="off">',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Стереть и подготовить','Erase and prepare'),cls:'danger',fn:function(bg){
      var dev=bg&&bg.querySelector('input[name=usbprepdev]:checked'),w=bg&&bg.querySelector('[data-usbprep-word]');
      var dv=dev?dev.value:'',wd=w?String(w.value||'').trim():'',sz=dev?(parseInt(dev.getAttribute('data-size'),10)||0):0,dk=dev?(dev.getAttribute('data-disk')||''):'';
      stkGate(function(pin){  // a12-111: the PIN when one is set
      rpcCall('ownvpn',['action','version','name','text','size','disk','token'])('usb_prepare',0,dv,wd,sz,dk,pin||'').then(function(r){
        if(r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
        if(!r||r.done!==true)failModal(t('Флешка не подготовлена','The stick was not prepared'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else toast(codeText(r.code));},
        function(){failModal(t('Флешка не подготовлена','The stick was not prepared'),'AUTO-CONTROL-UNVERIFIED');});},t('Подготовить флешку','Prepare the stick'));}}]});
}
function setVal(row){var x=SET_STATE[row.id];return x&&x.v!==undefined?x.v:setRead(row);}
function setPending(row){return row.save&&row.save.kind==='pending';}
/* B-04 / A-12 (owner 27.11 decision 5): ONE range per setting - a row saved to the module takes the module's own bounds (OV_BOUNDS, generated by
   router/ownvpn/ui_build.py from py/ov_main MIN_SETTING / MAX_SETTING and ov_ovpn.PAGE); the table's min/max are the same numbers as a fallback */
function setBounds(row){var b=row.save&&row.save.kind==='ownvpn'&&typeof OV_BOUNDS!=='undefined'?OV_BOUNDS[String(row.save.action||'').replace(/^set:/,'')]:null;
  return Array.isArray(b)&&b.length===2?b:[row.min,row.max];}
function setCtl(row){
  var id='st-'+row.id,v=setVal(row),pend=setPending(row)||netAbsent(row),dis=pend?' disabled aria-disabled="true"':'',x=SET_STATE[row.id]||{};
  if(row.ctl==='mode')return '<span data-b="sh.mode"></span>';
  if(row.ctl==='link')return '<button type="button" class="btn sm" data-act="page" data-p="'+esc(row.save.page)+'" id="'+id+'">'+t('Серверы и линии','Servers and lines')+' →</button>';
  if(row.ctl==='info')return setGuardChip(id);
  if(row.ctl==='toggle')return '<input class="tg" type="checkbox" role="switch" id="'+id+'" data-setrow="'+row.id+'"'+(v?' checked':'')+dis+'>'+(row.where==='rec'?'<div class="tiny" data-rec-where="1">'+esc(recWhere())+'</div>':'');
  if(row.ctl==='number')return '<input type="number" class="shnum" id="'+id+'" data-setrow="'+row.id+'" min="'+setBounds(row)[0]+'" max="'+setBounds(row)[1]+'" step="'+(row.step||1)+'" value="'+esc(String(v))+'"'+dis+'>'+(row.unit&&row.unit[0]?' <span class="small mute">'+esc(t(row.unit[0],row.unit[1]))+'</span>':'');
  if(row.ctl==='select')return '<select id="'+id+'" data-setrow="'+row.id+'"'+dis+'>'+row.opts.map(function(o){return '<option value="'+esc(o[0])+'"'+(String(v)===o[0]?' selected':'')+'>'+esc(t(o[1],o[2]))+'</option>';}).join('')+'</select>'+(row.where==='logs'?'<div class="tiny" data-logs-where="1">'+usbLampHTML()+setCodes(esc(logsWhere()))+' · <span data-usb-watch="1">'+setCodes(esc(usbLamp()[1]))+'</span></div>'+usbUnknownHTML()+usbPrepButton():'');
  return '';
}
/* B-06 (review -93): «LAN всегда через VPN» / «IPv6 закрыт» is claimed only while the mode is on AND the kernel read finds the module's
   firewall guard whole - a95 F94-05: status.guard.ok, the SAME rule the module's safety check repairs by (nft table AND, under iptables, its
   hooked part) - never during switching, unknown or with GL leading */
function setGuardChip(id){
  var s=(typeof ovSt==='function'&&ovSt())||{},m=s.mode,g=s.guard&&typeof s.guard==='object'?s.guard:null,a=' id="'+id+'"';
  /* a13-149 (Codex 149 #5): an old state confirms nothing - the same words as the other stale readings, never the green chip */
  if(m&&typeof ovStale==='function'&&ovStale())return '<span class="chip"'+a+' data-fixed="stale">'+t('нет свежих данных: защита сейчас не подтверждена','no fresh data: the protection is not confirmed now')+(typeof infoAsOf==='function'?esc(infoAsOf(ovState())):'')+'</span>';
  if(m==='on'&&g&&g.ok===true)return '<span class="chip ok"'+a+' data-fixed="on">'+t('всегда · подтверждено межсетевым экраном','always · confirmed by the firewall')+'</span>';
  if(m==='on'&&g)return '<span class="chip warn"'+a+' data-fixed="missing">'+t('не подтверждено: таблица защиты модуля не найдена','not confirmed: the module guard table is not found')+'</span>';
  if(m==='enabling'||m==='restoring')return '<span class="chip"'+a+' data-fixed="switching">'+(s.hold?t('переключается: сеть держит блокировка возврата','switching: the return block holds the network'):t('переключается: защита сейчас не подтверждена','switching: the protection is not confirmed now'))+'</span>';
  if(m==='off')return '<span class="chip"'+a+' data-fixed="gl">'+t('VPN ведёт GL: защита по настройкам GL','GL runs VPN: protection as set in GL')+'</span>';
  return '<span class="chip"'+a+' data-fixed="unknown">'+t('неизвестно: нет данных межсетевого экрана','unknown: no firewall data')+'</span>';
}
/* A-15 (review -93): «VPN-OWN-NNN» in a help text -> code + numeric code + decoding (codeFull) */
function setCodes(h){return String(h).replace(/VPN-OWN-\d{3}/g,function(k){return codeFull(k)||k;});}
function setHelpId(row){return 'sh-'+row.id;}
/* E82-01: the state line of a data row (saved / saving / not saved + Save/Undo / the error code); a row is never re-created while the owner
   types - setRepaintRow repaints only this box and the control's flags, so the keyboard focus and the caret stay in the field */
/* a13-149 (Codex 149 #6): a failed save keeps the edit - the error stands beside «Save» / «Undo» (a value out of range has none: it cannot be saved) */
function setStateHTML(row,x){
  var btn=' <button type="button" class="btn sm pri" data-act="setsave" data-id="'+row.id+'">'+t('Сохранить','Save')+'</button> <button type="button" class="btn sm ghost" data-act="setundo" data-id="'+row.id+'">'+t('Отменить','Undo')+'</button>';
  return x.err?'<span class="tiny bad" data-setstate="err">'+codeFull(x.err)+(x.dirty&&x.err!=='SETUP-RANGE'?btn:'')+'</span>':x.saving?'<span class="tiny mute" data-setstate="saving">'+t('сохраняется…','saving…')+'</span>':
    x.dirty?'<span class="tiny warn" data-setstate="dirty">'+t('не сохранено','not saved')+btn+'</span>':
    x.saved?'<span class="tiny ok" data-setstate="saved">'+t('сохранено','saved')+(x.later?' — '+t('заработает при следующем включении режима','applies at the next start of the mode'):'')+'</span>'+(x.note?'<br><span class="tiny warn" data-setnote>'+codeFull(x.note)+'</span>':''):'';
}
/* E82-16: a label / help that names a time window says the window the module runs with (status settings.<win[0]>), not a fixed «10 мин» */
function setWinDur(sec,per){var ru=locale!=='en',u=sec%3600===0?[sec/3600,'ч','h']:sec%60===0?[sec/60,'мин','min']:[sec,'с','s'];
  return (per?(ru?'за ':'per '):(ru?'за ':'in '))+u[0]+' '+(ru?u[1]:u[2]);}
function setWinText(row,text,part){var w=row.win;if(!w)return text;var os=(((typeof ovSt==='function'&&ovSt())||{}).settings)||{},v=os[w[0]];
  if(typeof v!=='number'||!isFinite(v)||v<=0||v===w[1])return text;var from=t(w[part][0],w[part][1]);
  return text.split(from).join(setWinDur(v,locale==='en'&&/^per /.test(w[part][1])));}
function setRowHTML(row){
  var x=SET_STATE[row.id]||{},pend=setPending(row),lab=setWinText(row,t(row.label[0],row.label[1]),2),hlp=setWinText(row,t(row.help[0],row.help[1]),3);
  var state=pend?'<span class="tiny mute" data-pending="'+row.id+'">'+t('пока не поддерживается — защищено блокировкой модуля','not supported yet - protected by the module block')+' · '+codeFull('VPN-OWN-328')+'</span>':
    row.net?netStateHTML(row)+setStateHTML(row,x):setStateHTML(row,x);
  return '<div class="shset'+(pend?' pend':'')+'" data-row="'+row.id+'"><div class="shset-l"><label for="st-'+row.id+'">'+esc(lab)+'</label> <button type="button" class="hq" data-act="sethelp" data-id="'+row.id+'" aria-expanded="'+(HV.open[setHelpId(row)]?'true':'false')+'" aria-label="'+t('Помощь','Help')+': '+esc(lab)+'">?</button>'+
    '<div class="small mute shhelp"'+(HV.open[setHelpId(row)]?'':' hidden')+' data-help-of="'+row.id+'">'+setCodes(esc(hlp))+(row.topic?' <a href="#" data-act="help" data-h="'+esc(row.topic)+'" data-row-topic="'+esc(row.topic)+'">'+t('Подробнее в помощи','More in Help')+' ›</a>':'')+'</div><div data-stbox="'+row.id+'" data-sh="'+(pend||row.net?'':shSig(state))+'">'+state+'</div>'+(row.est==='bridge'?bridgeEstPart():'')+'</div><div class="shset-r">'+setCtl(row)+'</div></div>';
}
/* a12-107: the device and the state of a network row (absent in GL = the control is disabled; nothing leaves such a network) */
function netStateHTML(row){var n=netOf(row);
  if(!n)return '<span class="tiny mute" data-net-absent="'+row.id+'">'+t('В GL такой сети сейчас нет (или модуль ещё не ответил): если она появится, модуль сам пустит её через VPN','GL has no such network now (or the module has not answered yet): when it appears, the module sends it through the VPN by itself')+'</span>';
  var path={vpn:t('идёт через VPN','goes through the VPN'),direct:t('идёт напрямую, мимо VPN','goes direct, outside the VPN'),block:t('заблокирована','blocked')}[n.mode]||n.mode;
  return '<span class="tiny '+(n.mode==='direct'?'warn':'mute')+'" data-net-dev="'+esc(n.dev)+'" data-net-mode="'+esc(n.mode)+'">'+esc(n.dev)+' · '+esc(path)+(n.off?' · '+t('выключена в GL','switched off in GL'):'')+'</span><br>';}
function setSectionHTML(sec){
  var rows=setRowsOf(sec[0]),extra='';
  if(sec[0]===2&&S0().src==='gl')extra='<h3 class="mt13">Auto ('+t('GL','GL')+')</h3>'+secHTML('pair',{tag:false})+secHTML('rules',{tag:false})+secHTML('load',{tag:false});
  if(sec[0]===6)extra=secHTML('tg',{tag:false});
  if(sec[0]===7)extra=setVersionRow()+secHTML('history',{tag:false})+secHTML('system',{tag:false})+secHTML('about',{tag:false});
  return '<div class="shsec" data-sec="'+sec[0]+'"><h3>'+sec[0]+'. '+esc(t(sec[1],sec[2]))+'</h3>'+rows.map(setRowHTML).join('')+extra+'</div>';
}
/* a12-111 wear (owner 30.11): the router flash wear (status.flash_wear: the UBI erase counters; an ESTIMATE against flash_rated_cycles) -
   a row with a gauge on «Настройки › Система», a chip on «Главная» only from WEAR_HOME % of the most worn block */
var WEAR_HOME=50;
function wearOf(){var w=((typeof ovSt==='function'&&ovSt())||{}).flash_wear;return w&&typeof w==='object'&&typeof w.pct_max==='number'?w:null;}
function wearNum(x){var v=x>=10?String(Math.round(x)):String(Math.round(x*10)/10);return t(v.replace('.',','),v);}
function wearTip(w){return t('Источник: счётчики стираний блоков UBI в ядре роутера (читаются раз в час, только чтение). Это оценка: ресурс принят '+w.rated+
  ' циклов стирания на блок (настройка «Ресурс флеш-памяти роутера»). UBI распределяет износ по всем блокам, поэтому главное число — самый изношенный блок.',
  'Source: the UBI erase counters of the router kernel (read once an hour, read only). This is an estimate: the endurance is taken as '+w.rated+
  ' erase cycles per block (the setting «Router flash endurance»). UBI spreads the wear over all blocks, so the main number is the most worn block.');}
function wearText(w){return '~'+wearNum(w.pct_max)+' % '+t('(самый изношенный блок)','(the most worn block)')+(typeof w.pct_mean==='number'?' · '+t('в среднем ','on average ')+wearNum(w.pct_mean)+' %':'')+
  (typeof w.day_max==='number'?' · +'+w.day_max+' '+t('стираний за сутки','erases a day'):'');}
function setWearRow(){var w=wearOf();if(!w)return '';var cls=w.pct_max>=90?' bad':w.pct_max>=70?' warn':' ok';
  return '<div class="shset" data-row="flash_wear" title="'+esc(wearTip(w))+'"><div class="shset-l"><label>'+t('Износ флеш-памяти роутера (оценка)','Router flash wear (estimate)')+'</label></div>'+
    '<div class="shset-r"><meter min="0" max="100" low="70" high="90" optimum="0" value="'+esc(String(Math.min(100,w.pct_max)))+'" data-wear-meter></meter> <span class="chip'+cls+'" data-wear="'+esc(String(w.pct_max))+'">'+esc(wearText(w))+'</span>'+
    '<div class="tiny mute">'+esc(t('стираний: самый изношенный блок ','erases: the most worn block ')+w.max_ec+(typeof w.mean_ec==='number'?t(', в среднем ',', on average ')+wearNum(w.mean_ec):'')+
      (typeof w.bad==='number'?t(' · плохих блоков ',' · bad blocks ')+w.bad:''))+' · '+hq('own-flash-wear','?')+'</div></div></div>';}
function shWearChip(){var w=wearOf();if(!w||w.pct_max<WEAR_HOME)return '';
  return '<p class="small" data-wear-home title="'+esc(wearTip(w))+'"><span class="chip'+(w.pct_max>=90?' bad':' warn')+'">'+t('Износ флеш-памяти роутера: ','Router flash wear: ')+esc(wearText(w))+'</span></p>';}
/* a12-111 (owner 30.11 ~19:05, BACKLOG-110 item 27): the time without internet per bridge position, RIGHT AT every bridge switch (the row
   «Мост через резерв другого протокола» of «Настройки › Свой VPN › Режим и мост», «Режим VPN», the window «Свой VPN», the first-run wizard).
   ONE source: the router's estimate status.bridge_est (py/ov_estim + its Lua twin: the pair's OpenVPN hosts × the account's login rules +
   the WireGuard servers × one server step; a step from the router's own statistics VPN-OWN-203 once 5 records exist, else the measured
   default «оценка по замерам 26–30.11»). It sits in a live part (data-b="bridgeest"): a saved pace / host count shows at the next status.
   «Как считается» (data-act="bridgeest") = the formula, the numbers now and the sources. */
var BEST_KIND={br:['Уход на мост (от отказа до моста)','Move to the bridge (from the failure to the bridge)'],wg:['Один сервер WireGuard в переборе','One WireGuard server of a walk'],
  ov:['Один вход OpenVPN (хост)','One OpenVPN login (host)']};
function bestOf(){var e=((typeof ovSt==='function'&&ovSt())||{}).bridge_est;return e&&typeof e==='object'&&typeof e.off_s==='number'&&typeof e.on_s==='number'&&e.step&&typeof e.step==='object'?e:null;}
function bestDur(s){s=Math.max(0,Math.round(Number(s)||0));return s<120?s+t(' с',' s'):'~'+Math.ceil(s/60)+t(' мин',' min');}
function bestNum(ds){var v=String(Math.round(Number(ds)||0)/10);return locale==='en'?v:v.replace('.',',');}
function bestPl(n,ru,en){if(locale==='en')return n+' '+(n===1?en[0]:en[1]);var a=n%10,b=n%100;return n+' '+(a===1&&b!==11?ru[0]:a>=2&&a<=4&&(b<12||b>14)?ru[1]:ru[2]);}
function bestHosts(n){return bestPl(n,['хост','хоста','хостов'],['host','hosts']);}
function bestSrv(n){return bestPl(n,['сервер','сервера','серверов'],['server','servers']);}
function bestSrc(e){var ks=['br','wg','ov'].filter(function(k){return e.step[k]&&e.step[k].src==='live';});
  return ks.length?t('оценка: статистика роутера (VPN-OWN-203) для «','estimate: the router statistics (VPN-OWN-203) for «')+ks.map(function(k){return t(BEST_KIND[k][0],BEST_KIND[k][1]);}).join('», «')+t('», остальное — замеры 26–30.11','», the rest - measurements 26–30.11'):
    t('оценка по замерам 26–30.11','estimate by the measurements 26–30.11');}
function bestOnText(e){
  if(!e.possible)return t('мосту некуда переключиться — в паре нет второго протокола; как без моста: до ','the bridge has nowhere to go - the pair has no second protocol; as without the bridge: up to ')+bestDur(e.on_s)+t(' без интернета',' without internet');
  return t('интернет почти всегда; переход ≤ ','internet almost always; a switch ≤ ')+e.on_s+t(' с',' s')+(typeof e.outage!=='number'?'':'; '+(e.outage>0?t('страж простоя: не больше ','outage guard: at most ')+bestDur(e.outage)+(e.outage>=120?' ('+e.outage+t(' с)',' s)'):'')+t(' без интернета, пока есть живой сервер',' without internet while a live server exists'):t('страж простоя выключен','the outage guard is off')));
}
function bestOffText(e){
  var p=[];if(e.hosts>0)p.push('OpenVPN: '+bestHosts(e.hosts)+' × ~'+Math.ceil(e.ov_s/e.hosts)+t(' с',' s')+' ≈ '+bestDur(e.ov_s));
  if(e.wg>0)p.push('WireGuard: '+bestSrv(e.wg)+' × '+e.step.wg.s+t(' с',' s')+' ≈ '+bestDur(e.wg_s));
  return t('до ','up to ')+bestDur(e.off_s)+t(' без интернета на переборе',' without internet during a walk')+(p.length?' ('+p.join('; ')+')':'');
}
function bestOnlineText(e){  // a13-137 F12 (owner 13.12, review N-4): the bridge off + online_strict off (the default) = the move onto a fresh site «yes»
  return t('сразу на член пары со свежим «да» сайтов: переход ≤ ','at once onto the pair member with a fresh site «yes»: a switch ≤ ')+e.on_s+t(' с (VPN-OWN-712); свои серверы перебираются за ним. Строгий перебор (настройка «Строгое ожидание перебора своего протокола»): до ',
    ' s (VPN-OWN-712); its own servers are walked behind it. The strict walk (the setting «Strict wait for the walk of the own protocol»): up to ')+bestDur(e.off_s);
}
function bridgeEstHTML(cur){var e=bestOf();if(!e)return '';var on=typeof cur==='boolean'?cur:e.bridge!=='off';  // cur: the wizard's own box
  function line(k,cur,head,txt){return '<li data-best="'+k+'"'+(cur?' data-best-cur="1"':'')+'>'+(cur?'<b>':'')+esc(head)+(cur?'</b>':'')+t(' — ',' - ')+esc(txt)+(cur?' <span class="chip">'+t('сейчас','now')+'</span>':'')+'</li>';}
  return '<div class="small" data-best-box="1"><span data-best-title>'+t('Ожидаемое время без интернета при отказе сервера:','Expected time without internet when a server fails:')+'</span><ul class="mt4">'+
    line('on',on,t('Мост вкл.','Bridge on'),bestOnText(e))+(e.online===true?line('off',!on,t('Мост выкл.','Bridge off'),bestOnlineText(e)):line('off',!on,t('Мост выкл. — режим максимальной защиты (строгий перебор)','Bridge off - the maximum protection mode (strict walk)'),bestOffText(e)))+'</ul>'+
    '<span class="tiny mute" data-best-src>'+esc(bestSrc(e))+'</span> <button type="button" class="btn sm ghost" data-act="bridgeest">'+t('Как считается','How it is computed')+'</button></div>';}
function bestStepRow(k,e){var x=e.step[k]||{};return '<tr data-best-step="'+k+'"><td>'+esc(t(BEST_KIND[k][0],BEST_KIND[k][1]))+'</td><td class="mono">'+esc(String(x.s))+t(' с',' s')+'</td><td>'+
  esc(x.src==='live'?t('статистика роутера (VPN-OWN-203): ','router statistics (VPN-OWN-203): ')+x.n+t(' перех., медиана ',' transitions, median ')+bestNum(x.med_ds)+t(' с, p95 ',' s, p95 ')+bestNum(x.p95_ds)+t(' с',' s'):
    t('замер (своих записей роутера ','measurement (router records ')+(x.n||0)+t(' из ',' of ')+e.min_n+t(' нужных)',' needed)'))+'</td></tr>';}
function bridgeEstHowHTML(){var e=bestOf();if(!e)return '<p class="small">'+t('Модуль ещё не прислал оценку.','The module has not sent the estimate yet.')+'</p>';
  var pace=e.pace>0?e.pace+t(' входов за ',' logins per ')+e.window+t(' с',' s'):t('не ограничен (правило выключено)','not limited (the rule is off)');
  var gap=e.gap>0?e.gap+t(' с',' s'):t('нет (0 или правило выключено)','none (0 or the rule is off)');
  return '<div data-best-how="1"><h3>'+t('Формула','Formula')+'</h3><ul class="small">'+
    (e.online===true?'<li data-best-online="1">'+t('Мост выкл. при выключенном строгом ожидании (умолчание): LAN сразу уходит на член пары со свежим «да» сайтов, как мост — ','Bridge off with the strict wait off (the default): the LAN moves at once onto the pair member with a fresh site «yes», like the bridge - ')+e.step.br.s+t(' с (VPN-OWN-712). Строгий перебор ниже — только при включённой настройке «Строгое ожидание перебора своего протокола».',' s (VPN-OWN-712). The strict walk below holds only with the setting «Strict wait for the walk of the own protocol» on.')+'</li>':'')+
    '<li>'+t('Мост выкл. (строгий перебор): M = T(OpenVPN) + T(WireGuard) = ','Bridge off (strict walk): M = T(OpenVPN) + T(WireGuard) = ')+esc(bestDur(e.ov_s))+' + '+esc(bestDur(e.wg_s))+' = <b>'+esc(bestDur(e.off_s))+'</b> ('+e.off_s+t(' с',' s')+').</li>'+
    '<li>T(OpenVPN): '+esc(bestHosts(e.hosts))+t(' пары по одному входу подряд. Следующий вход — не раньше, чем через max(промежуток между входами, шаг входа) после предыдущего, и не больше разрешённого числа входов за окно; плюс шаг последнего входа. Сейчас: промежуток ',
      ' of the pair, one login after the other. The next login comes no sooner than max(the gap between logins, one login step) after the previous one, and never more logins than allowed per window; plus the step of the last login. Now: gap ')+esc(gap)+(e.sgap>0?t(', пауза после закрытия сеанса ',', pause after a session close ')+e.sgap+t(' с перед каждым входом',' s before every login'):'')+t(', темп ',', pace ')+esc(pace)+t(', шаг входа ',', login step ')+e.step.ov.s+t(' с → ',' s → ')+esc(bestDur(e.ov_s))+'.</li>'+
    '<li>T(WireGuard) = '+esc(bestSrv(e.wg))+' × '+e.step.wg.s+t(' с = ',' s = ')+esc(bestDur(e.wg_s))+t(' (у WireGuard нет темпа входов).',' (WireGuard has no login pace).')+'</li>'+
    '<li>'+t('Мост вкл.: переход = время от отказа до моста, ','Bridge on: the switch = the time from the failure to the bridge, ')+e.step.br.s+t(' с; дальше серверы упавшего канала перебираются за мостом, а сеть идёт через живой туннель другого протокола (VPN-OWN-175).',
      ' s; then the servers of the failed channel are tried behind the bridge while the network goes through the live tunnel of the other protocol (VPN-OWN-175).')+(typeof e.outage!=='number'?'':' '+t('Страж простоя: ','Outage guard: ')+(e.outage>0?t('не больше ','at most ')+e.outage+t(' с без интернета, пока есть живой сервер (настройка).',' s without internet while a live server exists (the setting).'):t('выключен.','off.')))+'</li>'+(typeof e.hold==='number'?'<li>'+t('Пауза отказавшего хоста OpenVPN (сейчас ','The hold of a failed OpenVPN host (now ')+e.hold+t(' с) задерживает только повторную проверку ТОГО ЖЕ хоста; один перебор пробует каждый хост по разу, поэтому она его не удлиняет.',' s) delays only the next try of the SAME host; one walk tries each host once, so it does not make the walk longer.')+'</li>':'')+'<li>'+t('Промежуток, темп входов и пауза — ваши настройки (раздел «OpenVPN»); оценка всегда берёт значения, сохранённые сейчас.','The gap, the pace of logins and the hold are your settings (section «OpenVPN»); the estimate always takes the values saved now.')+'</li></ul>'+
    '<h3>'+t('Откуда числа','Where the numbers come from')+'</h3><table class="table"><tr><th>'+t('Шаг','Step')+'</th><th>'+t('Сейчас','Now')+'</th><th>'+t('Источник','Source')+'</th></tr>'+bestStepRow('br',e)+bestStepRow('wg',e)+bestStepRow('ov',e)+'</table>'+
    '<ul class="small"><li>'+t('Стенд 26.11 (GL-MT3000, сборка -80): уход на мост ×11 — интернет снова через 3,1–10,0 с (медиана 6,6 с) → 10 с; смена сервера WireGuard — интернет снова через 3,1–12,9 с, молчащий сервер ~12 с → 13 с; смена хоста OpenVPN ×9 — 9,7–25,2 с (медиана 18,5 с) → 26 с.',
      'Stand 26.11 (GL-MT3000, build -80): move to the bridge ×11 - the internet again after 3.1–10.0 s (median 6.6 s) → 10 s; a WireGuard server change - the internet again after 3.1–12.9 s, a silent server ~12 s → 13 s; an OpenVPN host change ×9 - 9.7–25.2 s (median 18.5 s) → 26 s.')+'</li>'+
    '<li>'+t('Опыт NordVPN 30.11 (GL-MT3000, 45 входов OpenVPN): сам вход занимает 0,2–2 с; входы раз в 60, 100 и 180 с — без отказов (6 из 6, 6 из 6, 20 из 20); раз в 30 с — отказ на 6-м входе за 2,5 мин. Поэтому промежуток и темп входов не ускоряются — они и задают время перебора OpenVPN.',
      'NordVPN experiment 30.11 (GL-MT3000, 45 OpenVPN logins): a login itself takes 0.2–2 s; logins every 60, 100 and 180 s - no refusal (6 of 6, 6 of 6, 20 of 20); every 30 s - the 6th login within 2.5 min refused. So the gap and the pace of logins are never made faster - they set the time of an OpenVPN walk.')+'</li>'+
    '<li>'+t('Статистика роутера заменяет замер, когда в ней не меньше ','The router statistics replace a measurement once it holds at least ')+e.min_n+t(' переходов этого вида (берётся p95: 95 % переходов были не дольше).',' transitions of that kind (p95 is taken: 95 % of the transitions were not longer).')+'</li></ul>'+
    '<p class="small">'+t('Это худший случай одного отказа пары: каждый сервер упавшего протокола пробуется по разу, затем другой протокол. Найдётся живой сервер раньше — интернет вернётся раньше. Если не отвечает ни один сервер, интернета нет, пока какой-нибудь не оживёт (VPN-OWN-055) — это уже не переход. Линии перебирают свои списки. Роутер пересчитывает оценку при каждом чтении состояния: изменили темп входов или число хостов — числа меняются.',
      'This is the worst case of one failure of the pair: every server of the failed protocol is tried once, then the other protocol. A live server found sooner = the internet is back sooner. When no server answers there is no internet until one comes alive (VPN-OWN-055) - that is no transition any more. Lanes walk their own lists. The router computes the estimate again at every status read: a changed login pace or host count changes the numbers.')+'</p></div>';}
function bridgeEstHow(){modal({title:t('Время без интернета: как считается','Time without internet: how it is computed'),wide:true,body:setCodes(bridgeEstHowHTML())});}
B.bridgeest=function(){return setCodes(bridgeEstHTML());};
function bridgeEstPart(){return '<div data-b="bridgeest">'+B.bridgeest()+'</div>';}
function setVersionRow(){var v=VER();return '<div class="shset" data-row="version"><div class="shset-l"><label>'+t('Версия','Version')+'</label></div><div class="shset-r"><span class="chip"><span class="mono" data-pkg>'+esc(v.pkg)+'</span> · '+esc(designName())+' · <span class="mono">ui'+esc(String(HV_UI_MODULE).replace(/^dashboard/,''))+'</span></span></div></div>';}
/* ---------------- a12-83 (owner 26.11 decision 30, «Используй его и внедри его в наш код»): «Настройки» organised like the approved
   mockup private/ownvpn/ui-servers-mockup (DESIGN.ru.md «Где страница»): Настройки › Свой VPN › «Режим и мост» | «Серверы и линии» |
   «Линии и правила» | «Остановки» | «Журнал», then the product parts «Система» and «Уведомления в Telegram». The menu item «Серверы и линии»
   opens Настройки › Свой VPN › Серверы и линии (ONE implementation: ovservers<N>.js mounted into the page). With «GL» Auto's own
   settings (pair, rules, load) take the place of the own-VPN parts and «Серверы и линии» says «Серверы ведёт GL». Desktop first (≥ 1280 px). */
var SSET_OWN=[['mode','Режим и мост','Mode and bridge'],['servers','Серверы и линии','Servers and lines'],['rules','Линии и правила','Lines and rules'],['stops','Остановки','Stops'],['journal','Журнал','Journal']];
/* a95 F94-02 (Fable -94): with «GL» the «Свой VPN» sub-pages stay reachable AND editable (the module saves with the mode off and
   answers «applies at the next start»): «Режим и мост» and «Остановки» were lost in -94 - the window's «Изменить в Настройках →» led nowhere */
var SSET_GL=[['auto','Режим и Auto','Mode and Auto'],['mode','Режим и мост','Mode and bridge'],['servers','Серверы и линии','Servers and lines'],['rules','Линии и правила','Lines and rules'],['stops','Остановки','Stops'],['journal','Журнал','Journal']];
var SSET_PROD=[['system','Система','System'],['stick','Флешка','USB stick'],['tg','Уведомления в Telegram','Telegram notifications']];  // a12-111: + «Флешка» (ui/stick.js)
function ssetGl(){return S0().src==='gl';}
function ssetList(){return (ssetGl()?SSET_GL:SSET_OWN).concat(SSET_PROD);}
function ssetCur(){var gl=ssetGl(),s=HV.sset||(gl?'auto':'mode');if(!gl&&s==='auto')s='mode';
  var ok=ssetList().map(function(x){return x[0];});return ok.indexOf(s)>=0?s:ok[0];}
function ssetName(k){var r=SSET_OWN.concat(SSET_GL,SSET_PROD).filter(function(x){return x[0]===k;})[0];return r?t(r[1],r[2]):k;}
function ssetProd(k){return SSET_PROD.some(function(x){return x[0]===k;});}
function ssetBar(cur){
  var gl=ssetGl(),grp=gl&&cur==='auto'?t('GL','GL'):t('Свой VPN','Own VPN');
  var b=function(x){return '<button type="button" role="tab" data-act="sset" data-v="'+x[0]+'" aria-selected="'+(x[0]===cur)+'"'+(x[0]===cur?' aria-current="page"':'')+'>'+t(x[1],x[2])+(x[0]==='servers'||x[0]==='rules'?dirtyMark():'')+'</button>';};
  // a95 F94-02: with «GL» two groups - Auto's own page, then the «Свой VPN» pages (the mode is off: the values act after it is on)
  var tabs=gl?'<span class="sublbl">'+t('GL','GL')+'</span>'+SSET_GL.slice(0,1).map(b).join('')+'<span class="subsep"></span><span class="sublbl" data-own-off>'+t('Свой VPN (выключен)','Own VPN (off)')+'</span>'+SSET_GL.slice(1).map(b).join(''):
    '<span class="sublbl">'+esc(grp)+'</span>'+SSET_OWN.map(b).join('');
  return '<p class="crumb shcrumb" data-crumb>'+t('Настройки','Settings')+' › '+(ssetProd(cur)?'':esc(grp)+' › ')+'<b>'+esc(ssetName(cur))+'</b></p>'+
    '<div class="subtabs shsubtabs" role="tablist" aria-label="'+t('Разделы настроек','Settings sections')+'">'+tabs+
    '<span class="subsep"></span><span class="sublbl">'+t('Продукт','Product')+'</span>'+SSET_PROD.map(b).join('')+'</div>';
}
/* a95 F94-02: the note on a «Свой VPN» page while GL leads - the values are saved now and act when «Свой VPN» is on */
/* a12-108 UI audit: the read-only flash (status.flash_ro, VPN-OWN-388) was said only inside the «Own VPN» window. The band on «Главная» and
   every own-VPN settings page say it too: a save there lands in memory only (lost at the reboot), the enable and the return are refused (VPN-OWN-389) */
function shFlashRo(){var f=((typeof ovSt==='function'&&ovSt())||{}).flash_ro;if(!f||typeof f!=='object')return '';
  return '<p class="note bad small" role="alert" data-flash-ro="'+esc(String(f.why||''))+'">'+codeFull('VPN-OWN-388')+'<br><span class="tiny">'+
    /* a12-110 (final emulation report): ONE true statement with the codes - a save here is REFUSED (VPN-OWN-389 action=setting / edit), it
       never «lasts until the reboot»; the module itself runs from memory */
    t('Флеш роутера только для чтения: сохранение настроек и правок серверов на этих страницах отклоняется (иначе оно молча пропало бы после перезагрузки); включение «Свой VPN» и возврат управления GL тоже отклоняются, пока флеш не исправлен. Модуль работает из памяти: Kill Switch и текущие туннели остаются.',
      'The router flash is read-only: saving settings and server edits on these pages is refused (it would silently vanish at the reboot); enabling «Own VPN» and giving control back to GL are refused too until the flash is repaired. The module runs from memory: the Kill Switch and the current tunnels stay.')+'<br>'+codeFull('VPN-OWN-389')+'</span></p>';}
function ssetOffNote(){return shFlashRo()+(ssetGl()?'<p class="note small" data-own-off-note>'+t('«Свой VPN» сейчас выключен, VPN ведёт GL. Значения на этой странице можно менять и сохранять сейчас: модуль запишет их и возьмёт при следующем включении «Свой VPN» (после сохранения строка скажет «заработает при следующем включении режима»).',
  '«Own VPN» is off now, GL runs VPN. The values on this page can be changed and saved now: the module stores them and takes them at the next start of «Own VPN» (after saving the row says «applies at the next start of the mode»).')+'</p>':'');}
function ssetIntro(){return '<p class="small mute">'+t('Сохраняются только по кнопке «Сохранить» у настройки. Сохранение никогда не включает Auto и не принимает условия.','A setting is saved only by its «Save» button. Saving never starts Auto and never accepts the terms.')+'</p>';}
function ssetRows(sec){return setRowsOf(sec).map(setRowHTML).join('');}
function ssetSec(sec,extra){var s=SETTINGS_SECTIONS.filter(function(x){return x[0]===sec;})[0];
  return '<section class="card shsets" data-sec="'+sec+'"><h2>'+esc(t(s[1],s[2]))+'</h2>'+ssetRows(sec)+(extra||'')+'</section>';}
/* «Режим и мост»: the mode, the protection, the server switching, the bridge and the return - every row live from the data table, the module
   state, what the mode took from GL (collapsed) and the full module window */
function ssetMode(){
  var s=S0(),b=s.band||{},st=(typeof ovSt==='function'&&ovSt())||{};
  var state='<section class="card" data-sv-state><h2>'+t('Состояние модуля','Module state')+'</h2><div class="shst">'+lampI(s.src==='none'?'n':b.lamp)+' <b>'+esc(b.title||'—')+'</b></div>'+
    (b.code?'<div class="small mt5">'+codeFull(b.code)+'</div>':'')+(b.prot?'<div class="small mute mt5">'+esc(b.prot)+'</div>':'')+
    '<dl class="kv small mt8"><dt>'+t('Режим','Mode')+'</dt><dd>'+esc(({on:t('включён: ведёт модуль','on: the module runs VPN'),off:t('выключен: ведёт GL','off: GL runs VPN'),enabling:t('включается','switching on'),restoring:t('возврат к GL','back to GL')})[st.mode]||st.mode||'—')+'</dd><dt>'+t('Последний код','Last code')+'</dt><dd data-b="sh.lastcode">'+ovLastCode()+'</dd><dt>'+t('Ядро данных','Data core')+'</dt><dd data-core-line data-b="sh.core">'+esc(ovCoreLine())+'</dd></dl>'+
        (st.mode?'<details class="evdev small"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono tiny mute" data-mode-raw>mode='+esc(st.mode)+'</span></details>':'')+
    '<p class="mt8"><button type="button" class="btn sm" data-act="ownvpn">'+t('Окно «Свой VPN»: все значения модуля','The «Own VPN» window: all module values')+'</button> <button type="button" class="btn sm danger" data-act="restore">'+t('Вернуть как было…','Restore as it was…')+'</button></p>'+
    '<p class="tiny mute" data-restore-note>'+t('«Вернуть как было» восстанавливает настройки GL до установки и перезагружает роутер; пока «Свой VPN» включён, он отказывает (PREINSTALL-RESTORE-OWN-MODE-ON): сначала «GL».','«Restore as it was» brings back the GL settings from before the installation and reboots the router; while «Own VPN» is on it refuses (PREINSTALL-RESTORE-OWN-MODE-ON): first «GL».')+'</p>'+
    '<details class="shfold" data-open="fold-gl"'+(HV.open['fold-gl']?' open':'')+'><summary><b>'+t('Что свой VPN забрал у GL?','What did own VPN take from GL?')+'</b></summary><div data-b="ovgl"></div></details></section>';
  var shared='<section class="card" data-shared-auto><h2>'+t('Общие с Auto настройки','Settings shared with Auto')+'</h2><p class="small">'+
    t('Эти настройки продукта действуют и в режиме «Свой VPN»; они есть в строках выше и на «Остановки» › «Входы OpenVPN и сессии аккаунта» (с пометкой «общая с Auto») и в «Система › Настройки Auto»: значение одно. «Перезагрузка при зависании роутера» включает сторож сети модуля; «Сессий аккаунта» — сколько подключений поставщика модуль занимает; политика возврата и её защитное время — когда модуль возвращается на основной протокол.',
      'These product settings act in «Own VPN» mode too; they are in the rows above and on «Stops» › «OpenVPN logins and account sessions» (marked «shared with Auto») and in «System › Auto settings»: one value. «Reboot on a router hang» turns on the module\'s network watchdog; «Account sessions» - how many provider connections the module takes; the return policy and its guard time - when the module goes back to the primary protocol.')+
    '</p><p><a href="#" class="small" data-act="sset" data-v="system">'+t('Система › Настройки Auto →','System › Auto settings →')+'</a></p></section>';
  return ssetOffNote()+'<div class="shmodegrid"><div>'+ssetSec(1)+ssetSec(2)+ssetSec(3)+ssetSec(5)+'</div><div>'+state+shared+'</div></div>';
}
/* «Режим и Auto» (GL): the mode switch and Auto's own settings as -81 had them (pair, switching rules incl. the return, load) */
function ssetAuto(){
  return '<section class="card shsets" data-sec="auto"><h2>'+t('Режим','Mode')+'</h2>'+SETTINGS_TABLE.filter(function(r){return r.id==='mode';}).map(setRowHTML).join('')+
    '<p class="small mute">'+t('Туннели ведёт GL, Auto переключает пару. Настройки «Своего VPN» (мост, остановки, серверы модуля) можно менять и сейчас; действуют они после переключения на «Свой VPN»: ','GL runs the tunnels, Auto switches the pair. The «Own VPN» settings (bridge, stops, module servers) can be changed now too; they act after switching to «Own VPN»: ')+
      '<a href="#" data-act="sset" data-v="mode">'+t('Режим и мост','Mode and bridge')+'</a> · <a href="#" data-act="sset" data-v="stops">'+t('Остановки','Stops')+'</a> · <a href="#" data-act="sset" data-v="servers">'+t('Серверы и линии','Servers and lines')+'</a>.</p></section>'+
    '<section class="card" data-auto-now><h2>Auto</h2><p class="small"><span class="chip" data-b="autochip"></span> <span data-b="autoplain"></span></p>'+(AUTO_RETIRED?autoRetiredHTML():'')+'</section>'+
    '<section class="card" data-g="advisor"><div data-b="adv.card"></div></section>'+
    '<section class="card shsets">'+secHTML('pair',{tag:false})+secHTML('rules',{tag:false})+secHTML('load',{tag:false})+'</section>';
}
/* «Серверы и линии» / «Линии и правила»: the approved mockup page (ovservers<N>.js) inside this page */
function ssetSrv(view){
  var host=shFlashRo()+'<div class="svhost" data-svhost="'+(view==='rules'?'rules':'srv')+'"><p class="small mute">'+t('Загружается…','Loading…')+'</p></div>';
  if(!ssetGl())return host;
  var gl='<section class="card"><h2>'+t('Серверы ведёт GL','GL runs the servers')+'</h2><p class="small mute">'+t('В режиме «GL» туннели и их серверы — это клиенты VPN в GL; Auto переключает пару. Ниже — копия «Своего VPN»: её можно готовить заранее, модуль возьмёт её при переключении на «Свой VPN».',
    'In «GL» the tunnels and their servers are GL\'s VPN clients; Auto switches the pair. Below is the «Own VPN» copy: it can be prepared in advance, the module takes it when switched to «Own VPN».')+'</p></section>';
  if(view==='rules')return gl+host;
  return gl+tabSrv()+'<section class="card"><h2>'+t('Тест сбоя','Failure test')+hq('controlled-fault')+'</h2><div data-b="fault" class="tbox"></div><button class="btn sm" data-act="fault">'+t('Запустить тест сбоя','Run failure test')+'</button></section>'+
    '<h2 class="mt21">'+t('Копия «Своего VPN»','The «Own VPN» copy')+'</h2>'+host;
}
/* «Остановки»: EVERY rule of ov_stops (stops_data.js, generated from py/ov_stops.py) - its plain explanation, the default, the current value,
   on/off for a switchable rule (RPC ownvpn stop:<id> / stop:master, settings.json stops), the value where the module takes it from the page
   (the data-table rows), its code with the numeric code and the decoding; the OpenVPN login rows are live since -82 (set:ovpn_*) */
var STOP_ROWS={};
function stopUnit(kind,unit){return unit==='s'||(unit===undefined&&['time','handshake','wan'].indexOf(kind)>=0)?t(' с',' s'):'';}
function stopVal(v,kind,unit){return Array.isArray(v)?v.join(' · ')+stopUnit(kind,unit):v&&typeof v==='object'?Object.keys(v).map(function(k){return k+' '+v[k];}).join(' · ')+stopUnit(kind,unit):v==null?'—':(typeof v==='boolean'?(v?t('да','yes'):t('нет','no')):String(v)+stopUnit(kind,unit));}
function stopGuard(id){return typeof OV_STOPS!=='undefined'&&OV_STOPS.some(function(r){return r[0]===id&&r[11]===true;});}
function stopRow(r){
  var id=r[0],own=(((typeof ovSt==='function'&&ovSt())||{}).settings)||{},now=own.stops_now&&typeof own.stops_now==='object'?own.stops_now:{},
    cur=Object.prototype.hasOwnProperty.call(now,id)?now[id]:own[id],live=SETTINGS_TABLE.filter(function(x){return x.read==='own.'+id&&x.save.kind==='ownvpn';})[0];
  var key='stop_'+id,on=r[8]&&!r[9],row=STOP_ROWS[key]||{id:key,sec:'stops',label:[id,id],help:[r[6],r[7]],ctl:'toggle',def:true,read:'stop.'+id,save:{kind:'ownvpn',action:'stop:'+id},stop:id};
  if(on)STOP_ROWS[key]=row;  // only a switchable rule takes an input (a safety / fixed rule never does)
  var x=SET_STATE[key]||{},guard=r[11]===true;
  var sw=r[9]?stopLock('safety',t('Всегда действует: правило защиты сети, не выключается никогда','Always in force: a network protection rule, never switched off'),'ok'):!r[8]?stopLock('always',t('Всегда действует: это правило не выключается','Always in force: this rule is not switched off')):
    '<input class="tg" type="checkbox" role="switch" id="st-'+key+'" data-setrow="'+key+'" aria-label="'+esc(t(r[6],r[7]))+'"'+(setVal(row)?' checked':'')+'>'+(guard?'<div class="tiny warn" data-stop-guard>'+t('защита аккаунта','account protection')+'</div>':'');
  var state=setStateHTML(row,x);
  // A-14: the OpenVPN login rows live on this page (section «Входы OpenVPN»), the others on «Режим и мост»
  var chg=live?(live.sec===4?' <a href="#" class="small" data-act="setgo" data-sec="4" data-stop-live="'+esc(live.id)+'">'+t('изменить','change')+'</a>':' <a href="#" class="small" data-act="sset" data-v="mode" data-stop-live="'+esc(live.id)+'">'+t('изменить','change')+'</a>'):'';
  var how=on||live?'<div class="small stophow" data-stop-how="'+esc(id)+'">'+esc(stopHow(r,on,live))+'</div>':'';
  return '<tr data-row="'+key+'" data-stop="'+esc(id)+'"'+(on?'':' class="fixed"')+'><td data-l="'+esc(t('Правило: что делает','Rule: what it does'))+'">'+setCodes(esc(t(r[6],r[7])))+how+'<details class="evdev tiny"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono mute" data-stop-key>'+esc(id)+'</span></details><div data-stbox="'+key+'" data-sh="'+shSig(state)+'">'+state+'</div></td><td class="mono" data-l="'+esc(t('По умолчанию','Default'))+'">'+esc(stopVal(r[3],r[2],r[10]))+'</td>'+
    '<td class="mono" data-l="'+esc(t('Сейчас','Now'))+'" data-stop-now="'+(cur===undefined?'default':'set')+'">'+esc(cur===undefined?t('по умолчанию','default'):stopVal(cur,r[2],r[10]))+chg+'</td><td data-l="'+esc(t('Вкл','On'))+'">'+sw+'</td><td class="small" data-l="'+esc(t('Код','Code'))+'">'+codeFull(r[4])+'</td></tr>';
}
/* a12-110 (owner 30.11 backlog 10/11): «всегда действует» is a lock icon with a tooltip (screen readers read the words); an editable rule
   (on/off here, or its value on another page) gets a plain «what it does / bigger-smaller / when to change» line; the rules nobody can change
   are folded under ONE row «Неизменяемые правила (N) ▸» per page - the full former list inside, grouped as before (nothing is lost) */
var LOCK_SVG='<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path fill="currentColor" d="M5 7V5a3 3 0 0 1 6 0v2h1a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h1zm1.5 0h3V5a1.5 1.5 0 0 0-3 0v2z"/></svg>';
function stopLock(kind,tip,cls){return '<span class="chip lock'+(cls?' '+cls:'')+'" data-stop-fixed="'+kind+'" title="'+esc(tip)+'" role="img" aria-label="'+esc(tip)+'">'+LOCK_SVG+'<span class="vh">'+esc(tip)+'</span></span>';}
var STOP_HOW={
  account:['Бережёт аккаунт поставщика VPN от блокировки за частые входы и смены серверов. Выключать не советуем: поставщик может принять поток входов за атаку.','Keeps the VPN provider account from being blocked for frequent logins and server changes. We do not advise switching it off: the provider may take a stream of logins for an attack.',
    'Больше — входы реже и безопаснее для аккаунта, но перебор серверов медленнее; меньше — перебор быстрее, но риск блокировки аккаунта выше.','Bigger - fewer logins, safer for the account, but a slower server walk; smaller - a faster walk, but a higher risk of an account block.'],
  cooldown:['Пауза, прежде чем снова пробовать сервер, который только что не ответил. Выключено — модуль пробует его сразу: быстрее, но больше пустых попыток. Менять — только если сервер часто «оживает» через секунды.','A pause before trying again a server that has just failed. Off - the module tries it at once: faster, but more empty attempts. Change it only if a server often «comes back» within seconds.',
    'Больше — меньше пустых попыток; меньше — сервер возвращается в перебор быстрее.','Bigger - fewer empty attempts; smaller - the server is back in the walk sooner.'],
  clock:['Защищает от ложных выводов, когда часы роутера неверны или роутер был занят. Выключать — только для проверки.','Protects from false conclusions while the router clock is wrong or the router was busy. Switch it off only for a test.','',''],
  storm:['Не даёт модулю переключаться штормом (много переключений подряд). Выключено — переключений может стать слишком много.','Keeps the module from a storm of switches (many switches in a row). Off - there may be too many switches.','',''],
  count:['Ограничивает число попыток или переключений за отведённое время. Выключено — предела нет: модуль может пробовать без конца.','Limits the number of attempts or switches in a time window. Off - no limit: the module may try endlessly.',
    'Больше — больше попыток до паузы; меньше — пауза наступает раньше.','Bigger - more attempts before the pause; smaller - the pause comes sooner.'],
  time:['Время ожидания перед шагом. Выключено — без ожидания: реакция быстрее, но больше лишних переключений при коротких сбоях.','A wait before a step. Off - no wait: a faster reaction but more needless switches on short outages.',
    'Больше — модуль ждёт дольше (меньше лишних переключений, но дольше без интернета при настоящем сбое); меньше — реагирует быстрее (но чаще ошибается на медленной сети).','Bigger - the module waits longer (fewer needless switches, but longer without internet on a real outage); smaller - it reacts faster (but errs more often on a slow network).'],
  ping:['Сколько промахов проверки подряд нужно для вывода. Выключено — хватает одного промаха: быстрее, но чаще ложные уходы.','How many failed checks in a row make a conclusion. Off - one miss is enough: faster, but more false switches.',
    'Больше — увереннее, но медленнее; меньше — быстрее, но чаще ложные уходы.','Bigger - surer but slower; smaller - faster but more false switches.'],
  heal:['Пауза между попытками модуля «вылечить» GL или сеть. Выключено — попытки без паузы.','A pause between the module\'s attempts to «heal» GL or the network. Off - attempts without a pause.','','']};
function stopHow(r,on,live){var h=STOP_HOW[r[2]]||STOP_HOW.time,a=[];
  if(on)a.push(t(h[0],h[1]));
  if(live)a.push(t('Значение меняется по ссылке «изменить». ','The value is changed by the link «change». ')+(h[2]?t(h[2],h[3]):t(STOP_HOW.time[2],STOP_HOW.time[3])));
  return a.join(' ');}
function stopEditable(r){return (r[8]&&!r[9])||SETTINGS_TABLE.some(function(x){return x.read==='own.'+r[0]&&x.save.kind==='ownvpn';});}
function ssetStops(){
  if(typeof OV_STOPS==='undefined')return '<section class="card"><p class="small bad">'+t('Таблица остановок не загружена.','The table of stops is not loaded.')+'</p></section>';
  var own=(((typeof ovSt==='function'&&ovSt())||{}).settings)||{},cf=own.stops&&typeof own.stops==='object'?own.stops:{master:'on',rules:{}};
  STOP_ROWS.stop_master=STOP_ROWS.stop_master||{id:'stop_master',sec:'stops',label:['Все переключаемые остановки','Every switchable stop'],
    help:['Главный выключатель: выключено — все переключаемые остановки модуля выключены сразу, и защита аккаунта тоже (страница спросит подтверждение и назовёт риск); правило, выключенное или включённое отдельно, остаётся как задано. Правила защиты сети не выключаются никогда.',
      'The master switch: off - every switchable stop of the module is off at once, the account protection too (the page asks and names the risk); a rule switched on or off by itself stays as set. The network protection rules are never switched off.'],
    ctl:'toggle',def:true,read:'stop.master',save:{kind:'ownvpn',action:'stop:master'}};
  var n=OV_STOPS.length,sw=OV_STOPS.filter(function(r){return r[8]&&!r[9];}).length,off=Object.keys(cf.rules||{}).filter(function(k){return cf.rules[k]===false;}).length;
  var head='<thead><tr><th>'+t('Правило: что делает','Rule: what it does')+'</th><th>'+t('По умолчанию','Default')+'</th><th>'+t('Сейчас','Now')+'</th><th>'+t('Вкл','On')+'</th><th>'+t('Код','Code')+'</th></tr></thead>';
  var fixedN=OV_STOPS.filter(function(r){return !stopEditable(r);}).length;
  var tbl=function(rows){return '<table class="shtab stoptab">'+head+'<tbody>'+rows.map(stopRow).join('')+'</tbody></table>';};
  return ssetOffNote()+'<section class="card shsets" data-stops><h2>'+t('Остановки модуля','The stops of the module')+'</h2><p class="small mute">'+
    t('Каждое правило, которое может остановить или задержать переход: '+n+' правил, из них переключаемых '+sw+', выключено отдельно '+off+'. Работающий модуль берёт новое значение сразу; при выключенном режиме — со следующего включения.',
      'Every rule that may stop or delay a transition: '+n+' rules, '+sw+' switchable, '+off+' switched off by itself. The running module takes a new value at once; with the mode off - at the next start.')+'</p>'+
    '<p class="small" data-stops-intro>'+t('Простыми словами: «остановка» — это пауза или предел, который не даёт модулю переключать серверы слишком часто, слишком быстро или в опасный момент. Сверху — правила, которые можно выключить или изменить (у каждого сказано, что будет при больше / меньше и когда менять). Правила, которые изменить нельзя (они всегда действуют, значок замка), свёрнуты в конце страницы — «Неизменяемые правила». Если не уверены, оставьте значения по умолчанию.',
      'In plain words: a «stop» is a pause or a limit that keeps the module from switching servers too often, too fast or at a dangerous moment. On top - the rules you can switch off or change (each one says what bigger / smaller does and when to change it). The rules nobody can change (always in force, the lock icon) are folded at the end of the page - «Rules that cannot be changed». If unsure, keep the defaults.')+'</p>'+
    setRowHTML(STOP_ROWS.stop_master)+'</section>'+
    '<section class="card shsets" data-stop-group="ovpn" data-sec="4"><h2>'+t('Входы OpenVPN и сессии аккаунта','OpenVPN logins and account sessions')+'</h2>'+ssetRows(4)+'</section>'+
    OV_STOP_GROUPS.map(function(g,i){var rows=OV_STOPS.filter(function(r){return r[1]===i&&stopEditable(r);}),all=OV_STOPS.filter(function(r){return r[1]===i;}).length;if(!rows.length)return '';
      return '<section class="card" data-stop-group="'+i+'"><h2>'+esc(t(g[0],g[1]))+' <span class="small mute">('+rows.length+(all>rows.length?t(' изменяемых из ',' changeable of ')+all:'')+')</span></h2>'+tbl(rows)+'</section>';}).join('')+
    '<section class="card" data-stop-fixed-all><details class="shfold" data-open="fold-stopfix"'+(HV.open['fold-stopfix']?' open':'')+'><summary><b>'+t('Неизменяемые правила','Rules that cannot be changed')+' ('+fixedN+')</b> — '+t('всегда действуют, значок замка; полный список по группам','always in force, the lock icon; the full list by group')+'</summary>'+
    OV_STOP_GROUPS.map(function(g,i){var rows=OV_STOPS.filter(function(r){return r[1]===i&&!stopEditable(r);});if(!rows.length)return '';
      return '<div data-stop-fixgroup="'+i+'"><h3 class="mt13">'+esc(t(g[0],g[1]))+' <span class="small mute">('+rows.length+')</span></h3>'+tbl(rows)+'</div>';}).join('')+'</details></section>';
}
/* «Журнал»: the decision journal of the module (its events, newest first), the transitions, the decision log of the levels */
function ssetJournal(){
  return shEventsCard('d')+'<section class="card"><div data-b="sh.trans"></div></section>'+
    '<section class="card" data-shadow-sec><div data-b="sh.shadow"></div></section>'+  // a12-111 shadow: the comparison of the detection methods (ui/shadow.js)
    '<section class="card">'+(S0().src==='own'?'':more('dDec','<b>'+t('Журнал решений: уровни и ускорение','Decision log: levels and boost')+'</b>','<p class="small"><a href="#" data-act="decisions">'+t('Открыть','Open')+'</a></p>'))+  // a12-119: Auto's decision log - not shown with «Свой VPN»
    '<p class="small"><button type="button" class="btn sm" data-act="page" data-p="log">'+t('Весь журнал продукта →','The whole product log →')+'</button></p></section>';
}
/* «Система»: language, theme, view, version and design, history, router readiness, about; the expert parts and the experimental settings
   (not in use) collapsed */
var EXPERT_SECS=['adv','xdet','speed'];
function ssetSystem(){
  return '<section class="card shsets" data-sec="7"><h2>'+t('Язык, тема, вид, версия','Language, theme, view, version')+'</h2>'+ssetRows(7)+setVersionRow()+setWearRow()+'</section>'+
    '<section class="card shsets">'+secHTML('history',{tag:false})+secHTML('system',{tag:false})+secHTML('about',{tag:false})+'</section>'+
    '<section class="card shsets"><details class="shfold" data-open="fold-expert"'+(HV.open['fold-expert']?' open':'')+'><summary><b>'+t('Экспертные настройки продукта','Expert settings of the product')+' ('+EXPERT_SECS.length+')</b> — '+t('автоподстройка, детектор и датчики, тест скорости','auto-adaptation, detector and sensors, speed test')+'</summary>'+
      /* a12-110 (data accuracy): with «Свой VPN» the auto-adaptation, the detector and the speed test belong to Auto (the «GL» mode) - their
         «нет данных» is said as such, not as a fault */
      (ssetGl()?'':'<p class="note small" data-expert-own>'+t('Эти разделы относятся к Auto (режим «GL»): автоподстройка, детектор и датчики, тест скорости. Сейчас VPN ведёт «Свой VPN», поэтому их данные пустые («нет данных») — это не ошибка. Правила «Своего VPN» — «Настройки › Свой VPN › Остановки».',
        'These sections belong to Auto (the «GL» mode): auto-adaptation, detector and sensors, speed test. «Own VPN» runs the VPN now, so their data are empty («no data») - this is not a fault. The rules of «Own VPN» are in Settings › Own VPN › Stops.')+'</p>')+
      EXPERT_SECS.map(function(id){return secHTML(id,{tag:false});}).join('')+'<p>'+vpnAddBtn()+' <button type="button" class="btn sm" data-act="restore">'+t('Вернуть как было','Restore as it was')+'</button></p></details>'+
    (ssetGl()?'':'<details class="shfold" data-open="fold-auto"'+(HV.open['fold-auto']?' open':'')+'><summary><b>'+t('Настройки Auto (режим «GL»)','Auto settings (the «GL» mode)')+' (3)</b> — '+t('пара, правила переключения, нагрузка; действуют после переключения на «GL», кроме общих: перезагрузка при зависании роутера, лимит сессий аккаунта, политика возврата и её защитное время действуют и в «Свой VPN»','the pair, the switching rules, the load; they act after switching to «GL», except the shared ones: the reboot on a router hang, the account session limit, the return policy and its guard time act in «Own VPN» too')+'</summary>'+
      '<div data-g="advisor"><div data-b="adv.card"></div></div>'+secHTML('pair',{tag:false})+secHTML('rules',{tag:false})+secHTML('load',{tag:false})+'</details>')+
    '<details class="shfold" data-open="fold-exp"'+(HV.open['fold-exp']?' open':'')+'><summary><b>'+t('Экспериментальные настройки','Experimental settings')+' ('+XS_FOLDED+')</b> — '+t('не используются','not in use')+'</summary>'+(HV.open['fold-exp']?expHost():'<div data-exp-later></div>')+'</details></section>';
}
/* a95 A-20 (UI review -93): with «Свой VPN» a VPN file is added on «Серверы и линии» (the module's own copy); «Добавить VPN-канал» of the
   product (GL's VPN clients: on GL firmware it sends to GL's panel) stays for «GL» */
function vpnAddBtn(){return ssetGl()?'<button type="button" class="btn sm" data-act="vpnadd">'+t('Добавить VPN-канал','Add a VPN channel')+'</button>':
  '<button type="button" class="btn sm" data-act="sset" data-v="servers" data-vpnadd-own>'+t('Добавить VPN: файлы на «Серверы и линии» →','Add VPN: files on «Servers and lines» →')+'</button>';}
// a12-110 integ: the data rows of section 6 (the analogs' «Уведомлений Telegram «Свой VPN» в час», tg_max_hour) are drawn here - the
// sub-page had only the product's tg block, so the row was in the data table but on no page
function ssetTg(){return '<section class="card shsets" data-sec="6">'+ssetRows(6)+secHTML('tg',{tag:false})+'</section>';}
function pageSettings(){
  var cur=ssetCur(),body={mode:ssetMode,auto:ssetAuto,servers:function(){return ssetSrv('srv');},rules:function(){return ssetSrv('rules');},stops:ssetStops,journal:ssetJournal,system:ssetSystem,stick:ssetStick,tg:ssetTg}[cur]();
  return '<div data-b="sh.nodata"></div>'+screenTitle('Настройки','Settings')+'<h1 tabindex="-1" class="vh">'+t('Настройки','Settings')+' — '+esc(ssetName(cur))+'</h1>'+ssetBar(cur)+
    (cur==='servers'||cur==='rules'||cur==='journal'?'':ssetIntro())+'<div class="ssetbody" data-sset="'+cur+'">'+body+'</div>';
}
function pageServers(){HV.page='settings';if(HV.sset!=='rules')HV.sset='servers';return pageSettings();}
/* the servers page inside the settings: mounted after every render (the module keeps its draft between mounts) */
/* A-11 (review -93): the lane character for «Свой VPN» - the product setting lanes_character ('<id>:stable|fast …', absent = normal) of the
   lane set dst_net<id>, saved by setup_response {metric (the saved one, unchanged), lanes_character} like the other product switches */
var OV_LANE_CHAR={get:function(set){var m=/^dst_net(\d{1,9})$/.exec(set||'');if(!m)return null;var w=String(((HV.inv||{}).settings||{}).lanes_character||'').split(/\s+/).filter(Boolean),f=w.filter(function(x){return x.split(':')[0]===m[1];})[0];return f?f.split(':')[1]:'normal';},
  save:function(set,ch){var m=/^dst_net(\d{1,9})$/.exec(set||''),s=(HV.inv||{}).settings||{};if(!m||['stable','normal','fast'].indexOf(ch)<0)return Promise.resolve({done:false,code:'SETUP-RANGE'});
    var w=String(s.lanes_character||'').split(/\s+/).filter(function(x){return x&&x.split(':')[0]!==m[1];});if(ch!=='normal')w.push(m[1]+':'+ch);if(w.length>8)return Promise.resolve({done:false,code:'SETUP-RANGE'});
    var v=w.join(' ');return rpcCall('setup_response',['metric','lanes_character'])(s.response_metric||'icmp-1.1.1.1',v).then(function(r){if(r&&r.saved===true){s.lanes_character=v;return {done:true};}return {done:false,code:(r&&codeOk(r.code)&&r.code)||'SETUP-SAVE-UNCONFIRMED'};});}};
function svHooks(){var title=t('Серверы и линии','Servers and lines');
  return {row:errorRow,title:codeTitle,num:codeNum,status:ovSt,laneChar:OV_LANE_CHAR,onView:function(v){HV.sset=v==='rules'?'rules':'servers';setHash();render();},
    core:function(){return typeof ovStale==='function'&&ovStale()?null:ovState();},
    laneAddr:function(set,done){lazyMod(OVM).then(function(m){if(m.laneOpen)m.laneOpen(set,done);else toast(t('Окна адресов линии в этой версии страницы нет.','This version of the page has no lane address window.'));},function(){OVM.p=0;failModal(title,'UI-HELP-LOAD-FAILED');});}};}
function svMount(){var el=HV.root&&$('[data-svhost]',HV.root);if(!el)return;var v=el.getAttribute('data-svhost');
  lazyMod(OSM).then(function(m){OSM.m=m;if(!el.isConnected)return;if(typeof m.mount==='function'){var pr=m.mount(el,HV,svHooks(),v);
      // the loopback preview only (qa/ui-preview fixture-own.js ?svdlg=…): open one window of the page for its screenshot
      var dl=typeof window!=='undefined'&&window.HV_SVDLG;if(dl&&m._t)Promise.resolve(pr).then(function(){setTimeout(function(){try{m._t.run(dl.a,dl.d);}catch(e){}},300);});}
    else el.innerHTML='<p class="small bad">'+t('Страница серверов этой версии не встраивается.','The servers page of this version cannot be embedded.')+'</p>';},
    function(){OSM.p=0;el.innerHTML='<p class="small bad">'+codeFull('UI-HELP-LOAD-FAILED')+'</p>';});}
/* the actions of the data rows */
function setRow(id){return SETTINGS_TABLE.filter(function(r){return r.id===id;})[0]||STOP_ROWS[id]||NET_ROWS[id]||null;}
function setValid(row,v){
  if(row.ctl==='number'){var n=Number(v),b=setBounds(row);return v!==''&&isFinite(n)&&Math.floor(n)===n&&((n>=b[0]&&n<=b[1])||(row.zero===true&&n===0));}
  if(row.ctl==='select')return row.opts.some(function(o){return o[0]===v;});
  if(row.ctl==='toggle')return v===true||v===false;
  return false;
}
function setInput(el){var row=setRow(el.dataset.setrow);if(!row||setPending(row)||netAbsent(row))return false;
  var v=row.ctl==='toggle'?!!el.checked:row.ctl==='number'?el.value:el.value;
  if(row.save.kind==='ui'){setApplyUi(row,v);return true;}
  var cur=setRead(row),x=SET_STATE[row.id]=SET_STATE[row.id]||{};x.v=row.ctl==='number'?(v===''?'':Number(v)):v;x.err=null;x.saved=false;
  x.dirty=String(x.v)!==String(cur);x.bad=row.ctl==='number'&&!setValid(row,Number(v)===Number(v)&&v!==''?Number(v):v);
  if(x.bad){x.err='SETUP-RANGE';x.dirty=false;}  // a12-97 (review ERRDB-96 E-20): the catalogue code SETUP-RANGE (VPN-SET-074), never the bare UI-SETTING-RANGE
  setRepaintRow(row);return true;}
/* E82-01: repaint a data row IN PLACE - its state box and the control's flags (never the <input>, so typing «600» keeps the focus and the
   caret); ctl = also put the control back to the value shown (Undo) */
/* a12-110 A (owner 30.11, confirmed by private/ui-walk-95/emu110_numsave_repro.py): typing a number and then ONE mouse click on «Сохранить»
   did not save - the mouse press blurs the field, «change» repainted this box with the SAME html and so replaced the pressed button
   between mousedown and mouseup: the click went nowhere. The box is now rewritten only when its html really changes (signature data-sh,
   also written by the full render - the button under a pending click stays the same node), and setSave() reads the field itself first
   (a value the input events missed is never lost). */
function shSig(h){var x=5381,i;h=String(h);for(i=0;i<h.length;i++)x=(x*33+h.charCodeAt(i))|0;return String(x>>>0);}
function setRepaintRow(row,ctl){var n=HV.root&&$('[data-row="'+row.id+'"]',HV.root);if(!n)return;
  var x=SET_STATE[row.id]||{},b=$('[data-stbox="'+row.id+'"]',n),c=$('#st-'+row.id,n);
  if(b){var h=setStateHTML(row,x),sg=shSig(h),old=b.getAttribute?b.getAttribute('data-sh'):b._hvsh;if(old!==sg){b.innerHTML=h;if(b.setAttribute)b.setAttribute('data-sh',sg);b._hvsh=sg;}}
  if(!c||!c.setAttribute)return;
  if(x.err==='SETUP-RANGE')c.setAttribute('aria-invalid','true');else c.removeAttribute('aria-invalid');
  if(ctl){var v=setVal(row);if(row.ctl==='toggle')c.checked=!!v;else c.value=String(v==null?'':v);}}
function setApplyUi(row,v){
  if(row.save.key==='lang'&&(v==='ru'||v==='en')){locale=v;store.set(LANG_KEY,locale);appearanceLanguage(locale);render();}
  else if(row.save.key==='theme'&&['system','light','dark'].indexOf(v)>=0){HV.theme=v;store.set(THEME_KEY,v);D().theme=v;render();}
  else if(row.save.key==='view'&&(v==='f5'||v==='f1')){HV.view=v;store.set(VIEW_KEY,v);render();}
}
/* -> the RPC call of the row: [method, params, args] (tests read it); null = nothing to send */
function setCall(row,v){
  var k=row.save.kind;
  // a95 F94-06: a save the page asked the risk for carries ack:'risk' (the module refuses an account guard off without it, VPN-OWN-332)
  if(k==='ownvpn'&&row.net){var nn=netOf(row),nv={vpn:0,direct:1,block:2}[v];if(!nn||nv===undefined)return null;  // a12-107: net:<device>, «direct» with the risk ack
    return v==='direct'?['ownvpn',['action','version','ack'],['net:'+nn.dev,nv,'risk']]:['ownvpn',['action','version'],['net:'+nn.dev,nv]];}
  if(k==='ownvpn')return setRisk(row,v)?['ownvpn',['action','version','ack'],[row.save.action,row.ctl==='toggle'?(v?1:0):Number(v),'risk']]:
    ['ownvpn',['action','version'],[row.save.action,row.ctl==='toggle'?(v?1:0):Number(v)]];
  if(k==='detector'){var o={};o[row.save.key]=row.ctl==='toggle'?!!v:v;return ['setup_detector',[row.save.key],[o[row.save.key]]];}
  if(k==='response'){var ps=(HV.inv||{}).settings||{};return ['setup_response',['metric',row.save.key],[ps.response_metric||'icmp-1.1.1.1',row.ctl==='toggle'?!!v:Number(v)]];}
  if(k==='recovery'){var d=Object.assign({},draftFromInventory());d[row.save.field]=v;var a=recoveryArgs(d);var ks=Object.keys(a);return ['setup_recovery',ks,ks.map(function(x){return a[x];})];}
  return null;
}
/* A-03 (review -93, owner 27.11 decision 1): the account protections stay switchable, but switching one off asks and names the risk */
function setRisk(row,v){
  var a=row.save&&row.save.action||'';
  if(row.stop&&v===false&&stopGuard(row.stop))return 'rule';
  if(row.id==='stop_master'&&v===false)return 'master';
  if(row.net&&v==='direct')return 'direct';  // a12-107: a network outside the VPN
  if(a==='set:ovpn_login_pace'&&Number(v)>6)return 'pace';
  if((a==='set:ovpn_login_gap'||a==='set:ovpn_unclean_pause')&&Number(v)===0)return 'gap';
  return null;
}
function setRiskAsk(row,kind,go){
  if(kind==='direct'){var n=netOf(row);  // a12-107: «direct» lets the network out past the VPN - the owner's explicit choice only
    modal({title:t('Выпустить сеть мимо VPN?','Let the network out past the VPN?'),body:'<p><b>'+esc(t(row.label[0],row.label[1]))+(n?' ('+esc(n.dev)+')':'')+'</b></p><p>'+t('«Напрямую» — эта сеть идёт в интернет мимо VPN, по правилам GL: без Kill Switch, её адрес и DNS видны провайдеру. LAN и остальные сети остаются через VPN. Вернуть «через VPN» можно здесь же.','«Direct» - this network goes to the internet outside the VPN, by GL\'s rules: no Kill Switch, its address and DNS are visible to the provider. The LAN and the other networks stay through the VPN. «Through VPN» can be chosen again right here.')+'</p>'+codeNotice('VPN-OWN-411'),
      buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Напрямую, я понимаю риск','Direct, I understand the risk'),cls:'danger',fn:go}]});
    return;}
  var why={rule:t('Вы выключаете правило защиты аккаунта.','You switch off an account protection rule.'),master:t('Вы выключаете все переключаемые остановки сразу, вместе с защитой аккаунта (темп входов OpenVPN, паузы после отказа, бюджет сессий, защита от шторма).','You switch off every switchable stop at once, the account protection with them (the OpenVPN login pace, the pauses after a refusal, the session budget, the storm guard).'),
    pace:t('Больше 6 входов OpenVPN за 10 минут — больше, чем решил владелец продукта (не больше 6).','More than 6 OpenVPN logins in 10 minutes - more than the owner decision (at most 6).'),gap:t('Без промежутка / паузы входы OpenVPN могут идти подряд.','Without the gap / pause the OpenVPN logins may follow one another at once.')}[kind];
  modal({title:t('Выключить защиту аккаунта?','Switch the account protection off?'),body:'<p><b>'+esc(why)+'</b></p><p>'+t('Модуль перестанет сдерживать частые входы и смены серверов. Поставщик VPN может принять такой поток за атаку и заблокировать аккаунт — тогда VPN не будет вовсе. Включить правило снова можно здесь же.','The module stops holding back frequent logins and server changes. The VPN provider may take that stream for an attack and block the account - then there is no VPN at all. The rule can be switched on again right here.')+'</p>'+codeNotice('VPN-OWN-326'),
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Выключить, я понимаю риск','Switch off, I understand the risk'),cls:'danger',fn:go}]});
}
function setSync(id){var row=setRow(id),c=row&&row.ctl!=='toggle'&&HV.root&&$('#st-'+id,HV.root),x=SET_STATE[id];
  if(!c||c.value===undefined||c.dataset&&c.dataset.setrow!==id)return;var v=row.ctl==='number'?(c.value===''?'':Number(c.value)):c.value;
  if(!x||String(x.v)!==String(v))setInput(c);}
function setSave(id){try{setSync(id);}catch(e){}var row=setRow(id),x=SET_STATE[id];if(!row||!x||setPending(row)||netAbsent(row)||x.saving||!x.dirty)return Promise.resolve(false);
  var risk=setRisk(row,x.v);if(risk&&!x.risked){setRiskAsk(row,risk,function(){x.risked=true;setSave(id);});return Promise.resolve(false);}x.risked=false;
  if(row.ctl==='number'&&!setValid(row,Number(x.v))){x.err='SETUP-RANGE';setRepaintRow(row);return Promise.resolve(false);}
  var c=setCall(row,x.v);if(!c)return Promise.resolve(false);
  x.saving=true;x.later=false;x.err=null;var sent=x.v;setRepaintRow(row);
  return rpcCall(c[0],c[1]).apply(null,c[2]).then(function(r){x.saving=false;
    var ok=r&&(r.saved===true||r.done===true);
    if(c[0]==='ownvpn'&&r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
    if(!ok){x.err=(r&&codeOk(r.code)&&r.code)||'SETUP-SAVE-UNCONFIRMED';}
    else{x.saved=true;x.dirty=false;x.err=null;x.later=c[0]==='ownvpn'&&r.applies==='next';x.note=r&&codeOk(r.note)?r.note:null;  // E82-03: the router says when it applies
      if(row.save.kind!=='ownvpn'){var s=(HV.inv||{}).settings;if(s&&(row.save.kind==='detector'||row.save.kind==='response'))s[row.save.key]=x.v;if(row.save.kind==='recovery'){D()[row.save.field]=x.v;var rk={returnPolicy:'recovery_return_policy',stab:'recovery_primary_stable',priorityMember:'recovery_priority_member'}[row.save.field];if(s&&rk)s[rk]=x.v;}
        // a detector value the module shows (status settings.<own>) reads the saved value at once (the module takes it within a minute)
        var so=row.save.own&&typeof ovSt==='function'&&ovSt();if(so){so.settings=Object.assign({},so.settings||{});so.settings[row.save.own]=row.ctl==='toggle'?(x.v?'on':'off'):x.v;}}
      if(row.save.kind==='ownvpn'&&typeof ovSt==='function'){var st=ovSt();if(st){st.settings=Object.assign({},st.settings||{});
        if(row.net){var nn2=netOf(row);if(nn2){var nm=Object.assign({},st.settings.net_mode||{});nm[nn2.dev]=x.v;st.settings.net_mode=nm;nn2.mode=x.v;}}  // a12-107
        else if(row.save.action.indexOf('stop:')===0){var cf=Object.assign({master:'on',rules:{}},st.settings.stops||{});cf.rules=Object.assign({},cf.rules||{});var k3=row.save.action.slice(5);
          if(k3==='master')cf.master=x.v?'on':'off';else cf.rules[k3]=!!x.v;st.settings.stops=cf;}
        else st.settings[row.save.action.slice(4)]=row.ctl==='toggle'?(row.id==='bridge'?(x.v?'on':'off'):!!x.v):x.v;}}
      // E82-12: a value typed while the save ran stays (not saved yet) instead of being dropped
      if(String(x.v)===String(sent))delete x.v;else{x.saved=false;x.dirty=true;}}
    setRepaintRow(row);return ok;},function(){x.saving=false;x.err='SETUP-SAVE-UNCONFIRMED';setRepaintRow(row);return false;});}
function setUndo(id){delete SET_STATE[id];var row=setRow(id);if(row)setRepaintRow(row,true);}

/* ---------------- Журнал, Помощь ---------------- */
/* a12-119 (owner 03.12 «ссылка на полный журнал, который пишется и хранится на флешке»): the FULL journal of «Свой VPN» by time - the period (6 hours ..
   10 days), the filters, «Показать ещё» (the router's journal_get, ov_jview), a download as a text file. State JF; the router answers newest first, probe runs
   collapsed (n). */
var JF_SEC={'6h':21600,'1d':86400,'3d':259200,'7d':604800,'10d':864000};
function jfSavedPeriod(){try{var p=localStorage.getItem('hs.jfperiod');return JF_SEC[p]?p:'6h';}catch(e){return '6h';}}  // a13-119: the chosen period is remembered in this browser
var JF={period:jfSavedPeriod(),filter:'all',rows:[],more:null,cursor:null,ids:{},tok:0,source:null,oldest:null,now:null,loading:false,err:null,opened:false};
var JF_PERIODS=[['6h','6 часов','6 hours'],['1d','Сутки','1 day'],['3d','3 дня','3 days'],['7d','Неделя','7 days'],['10d','10 дней','10 days']];
var JF_FILTERS=[['all','Все','All'],['switch','Переходы','Transitions'],['problem','Проблемы','Problems'],['mine','Мои действия','My actions'],['probe','Пробы','Probes']];
var JF_PROBE={'VPN-OWN-664':1,'VPN-OWN-673':1,'VPN-OWN-665':1,'VPN-OWN-290':1,'VPN-OWN-109':1,'VPN-OWN-114':1,'VPN-OWN-124':1};
/* a13-122 (owner 04.12 «часто повторяемые сообщения сворачивать стрелочкой»): the routine lines (probes, host attempts, in-channel server changes, own DNS) are folded:
   the line shows time + title, a click opens the code and the details. Consecutive server changes of ONE tunnel are one line «× N · с A на B (страна)». */
var EV_FOLD={'VPN-OWN-664':1,'VPN-OWN-673':1,'VPN-OWN-665':1,'VPN-OWN-290':1,'VPN-OWN-109':1,'VPN-OWN-114':1,'VPN-OWN-124':1,'VPN-OWN-071':1,'VPN-OWN-012':1};
function evKV(why,k){var m=String(why||'').match(new RegExp('(?:^| )'+k+'=([^ ]+)'));return m?m[1]:null;}
function evGroup(rows){var out=[];rows.forEach(function(e){var p=out[out.length-1];
  if(e.code==='VPN-OWN-012'&&p&&p.code==='VPN-OWN-012'&&evKV(e.why,'tunnel')===evKV(p.why,'tunnel')){p.n+=e.n;p.from=evKV(e.why,'server')||p.from;return;}  // newest first: the next row is an OLDER change
  /* a13-125 (owner 05.12 «все одинаковые по коду события, которые идут подряд — сверни, разворот по треугольнику»): a run of one code is one line «× N»;
     the triangle opens every line of the run with its own time and details */
  if(e.code&&p&&p.code===e.code&&e.code!=='VPN-OWN-012'){p.n+=(e.n||1);(p.sub=p.sub||[Object.assign({},p,{sub:null,n:p.n0})]).push(e);return;}
  var c=Object.assign({},e);c.n0=c.n||1;if(c.code==='VPN-OWN-012'){c.to=evKV(c.why,'server');c.from=null;}out.push(c);});
  return out;}
function evLi(e,real){var ct=e.code?codeTitle(e.code):'',same=e.code&&e.title===ct,more=!same&&ct&&String(e.title||'').indexOf(ct)===0,tm='<span class="mono mute tm">'+(e.time!=null?esc(fmtTime(e.time,real)):'—')+'</span>',
  title=e.title+(e.code==='VPN-OWN-012'&&e.to?' · '+(e.from&&e.from!==e.to?t('с ','from ')+evSrvName(e.from)+' ':'')+t('на ','to ')+evSrvName(e.to):''),
  nn=e.n>1?' <span class="chip" data-jf-n="'+e.n+'">× '+e.n+'</span>':'',
  body=(same?codeFull(e.code,true):(e.code?codeFull(e.code):''))+(e.why?'<br>'+evDetailHTML(e.why,e):'');
  if(Array.isArray(e.sub)&&e.sub.length>1)return '<li data-ev="'+esc(e.code)+'" data-evrun="'+e.sub.length+'">'+tm+lampI(e.lamp)+'<span><details class="evrt"><summary><b>'+esc(title)+'</b>'+nn+'</summary>'+
    (e.code?codeFull(e.code):'')+'<ul class="shev evsub">'+e.sub.map(function(x){return '<li><span class="mono mute tm">'+(x.time!=null?esc(fmtTime(x.time,real)):'—')+'</span><span>'+(x.title&&x.title!==e.title?'<b>'+esc(x.title)+'</b> ':'')+(x.why?evDetailHTML(x.why,x):'')+'</span></li>';}).join('')+'</ul></details></span></li>';
  if(EV_FOLD[e.code])return '<li data-ev="'+esc(e.code)+'" data-evfold>'+tm+lampI(e.lamp)+'<span><details class="evrt"><summary><b>'+esc(title)+'</b>'+nn+'</summary>'+body+'</details></span></li>';
  return '<li data-ev="'+esc(e.code||'')+'">'+tm+lampI(e.lamp)+'<span>'+(same?codeFull(e.code,true):more?codeFull(e.code,true)+esc(title.slice(ct.length)):'<b>'+esc(title)+'</b>'+(e.code?' '+codeFull(e.code):''))+nn+(e.why?'<br>'+evDetailHTML(e.why,e):'')+'</span></li>';}
function jfPaint(){var el=HV.root&&HV.root.querySelector?HV.root.querySelector('[data-jfull]'):null;if(el)el.innerHTML=jfInner();}
function jfLoad(reset){
  /* a13-137 C16: a reset (another period) never waits for the answer of the old one - that answer is dropped by its token;
     O7/C15: the next page starts at the router's stable cursor (the id of the oldest line shown), a row already shown (same id) is never added twice */
  if(JF.loading&&!reset)return;JF.loading=true;JF.err=null;if(reset){JF.rows=[];JF.more=null;JF.cursor=null;JF.ids={};}
  var tok=++JF.tok;
  jfPaint();
  rpcCall('ownvpn_state',['part','period','before','limit'])('journal',JF.period,reset?null:JF.cursor,300).then(function(r){
    if(tok!==JF.tok)return;
    JF.loading=false;
    if(!r||r.done!==true){JF.err=(r&&r.why==='clock')?t('Часы роутера ещё не синхронизированы','The router clock is not synchronised yet'):t('Журнал недоступен','The journal is not available');jfPaint();return;}
    JF.source=r.source;JF.oldest=typeof r.oldest==='number'?r.oldest:null;JF.now=r.now;JF.cursor=typeof r.cursor==='string'&&r.cursor?r.cursor:null;
    JF.more=JF.cursor?(typeof r.more_before==='number'?r.more_before:JF.cursor):null;
    jfAdd(r.rows);
    jfPaint();
  },function(){if(tok!==JF.tok)return;JF.loading=false;JF.err=t('Нет ответа роутера','No answer from the router');jfPaint();});
}
/* the rows of one journal page into JF (newest first); x[4] = the stable id of the line (ov_jview): a row already shown is skipped */
function jfAdd(rows){(Array.isArray(rows)?rows:[]).forEach(function(x){if(!Array.isArray(x)||typeof x[0]!=='number'||typeof x[1]!=='string')return;
  var id=typeof x[4]==='string'?x[4]:null;if(id&&JF.ids[id])return;if(id)JF.ids[id]=1;var e=infoEvRow([x[0],x[1],x[2]||'',x[3]||1],true);e.id=id;JF.rows.push(e);});}
function jfSpan(s){if(typeof s!=='number'||!isFinite(s)||s<0)return '—';if(s<3600)return Math.round(s/60)+' '+t('мин','min');if(s<86400)return (s/3600).toFixed(1)+' '+t('ч','h');return (s/86400).toFixed(1)+' '+t('сут','d');}
function jfShown(){infoBlipFix(JF.rows);return JF.rows.filter(function(e){var probe=!!JF_PROBE[e.code];return JF.filter==='all'?true:JF.filter==='switch'?e.sw:JF.filter==='problem'?e.problem:JF.filter==='mine'?e.mine:probe;});}
function jfInner(){
  var rows=jfShown();
  var ctl='<div class="row nwtop"><label class="small">'+t('Период','Period')+' <select class="sm" data-jf="period">'+JF_PERIODS.map(function(p){return '<option value="'+p[0]+'"'+(p[0]===JF.period?' selected':'')+'>'+esc(t(p[1],p[2]))+'</option>';}).join('')+'</select></label> '+
    JF_FILTERS.map(function(f){return '<button type="button" class="chip'+(JF.filter===f[0]?' on':'')+'" data-act="jfull-filter" data-f="'+f[0]+'">'+esc(t(f[1],f[2]))+'</button>';}).join(' ')+
    ' <button type="button" class="btn sm" data-act="jfull-dl"'+(JF.rows.length?'':' disabled')+'>'+t('Скачать .txt','Download .txt')+'</button></div>';
  var src='<p class="small mute" data-jf-src>'+(JF.source?t('Источник: ','Source: ')+(JF.source==='usb'?t('флешка (полный журнал)','the USB stick (the full journal)'):t('память роутера (флешки нет: журнал короче)','the router memory (no stick: a shorter journal)'))+
    (JF.oldest!=null&&JF.now!=null?' · '+t('хранится за ','kept for ')+jfSpan(JF.now-JF.oldest):''):'')+'</p>'+
    /* a13-119 (owner 03.12 «предупреждение, если период не помещается»): the whole journal is read (nothing older is left) and it is shorter than the period */
    (JF.source&&JF.oldest!=null&&JF.now!=null&&JF.more==null&&!JF.loading&&JF_SEC[JF.period]&&JF.now-JF.oldest<JF_SEC[JF.period]*0.9?'<p class="small" data-jf-short>'+t('Журнал хранится не за весь выбранный период: старее ','The journal does not cover the whole period: nothing older than ')+jfSpan(JF.now-JF.oldest)+t(' событий нет (', ' is kept (')+(JF.source==='usb'?t('старые части журнала на флешке перезаписаны по размеру','the old parts of the journal on the stick were overwritten by size'):t('без флешки журнал короче — вставьте флешку для полной истории','without a stick the journal is shorter - insert the stick for the full history'))+').</p>':'');
  var list=rows.length?'<ul class="shev">'+evGroup(rows).map(function(e){return evLi(e,true);}).join('')+'</ul>':'<p class="small mute">'+(JF.loading?t('Загрузка…','Loading…'):JF.err?esc(JF.err):t('Событий за период нет.','No events in the period.'))+'</p>';
  var more=JF.more!=null?'<p><button type="button" class="btn sm" data-act="jfull-more"'+(JF.loading?' disabled':'')+'>'+t('Показать ещё','Show more')+' ↓</button></p>':'';
  return ctl+src+list+more;
}
function jfDownload(){
  var lines=jfShown().map(function(e){return fmtTime(e.time,true)+' '+(e.code||'')+'  '+e.title+(e.n>1?' x'+e.n:'')+(e.why?'  ['+e.why+']':'');}).join('\n');
  try{var a=document.createElement('a');a.href=URL.createObjectURL(new Blob([lines+'\n'],{type:'text/plain;charset=utf-8'}));a.download='homensai-journal-'+JF.period+'.txt';document.body.appendChild(a);a.click();setTimeout(function(){a.remove();},300);}catch(e){toast(t('Не удалось сохранить файл','The file could not be saved'));}
}
function pageLogFull(){
  return '<div data-b="sh.nodata"></div>'+screenTitle('Журнал','Log')+'<div class="row sb"><h1 tabindex="-1">'+t('Полный журнал','The full log')+'</h1><button class="btn sm" data-act="jfull-back">← '+t('Краткий журнал','The short log')+'</button></div>'+
    '<section class="card" data-jfull>'+jfInner()+'</section>';
}
function jfAct(act,a){
  if(act==='jfull-open'){HV.jfull=true;JF.opened=true;render();jfLoad(true);return true;}
  if(act==='jfull-back'){HV.jfull=false;render();return true;}
  if(act==='jfull-more'){jfLoad(false);return true;}
  if(act==='jfull-filter'){JF.filter=a.dataset.f||'all';jfPaint();return true;}
  if(act==='jfull-dl'){jfDownload();return true;}
  return false;
}
function jfChange(el){if(el&&el.getAttribute&&el.getAttribute('data-jf')==='period'){JF.period=JF_SEC[el.value]?el.value:'6h';try{localStorage.setItem('hs.jfperiod',JF.period);}catch(e){}jfLoad(true);return true;}return false;}
function pageLog(){
  if(HV.jfull&&S0().src==='own')return pageLogFull();
  return '<div data-b="sh.nodata"></div>'+screenTitle('Журнал','Log')+'<div class="row sb"><h1 tabindex="-1">'+t('Журнал','Log')+'</h1><button class="btn sm" data-act="incident">'+t('Отчёт для печати','Printable report')+'</button></div>'+
    shEventsCard('d')+(S0().src==='own'?'<p class="small"><button type="button" class="btn sm" data-act="jfull-open">'+t('Открыть полный журнал →','Open the full log →')+'</button> <span class="mute">'+t('за период до 10 дней, с фильтрами и скачиванием','up to 10 days, with filters and a download')+'</span></p>':'')+(S0().src==='gl'?'<section class="card">'+
      /* Auto's own analytics (GL): the charts and the recovery table of the former home page, opened on demand */
      more('aLat','<b>'+t('График отклика за 6 часов','Response chart, 6 hours')+'</b>','<div data-lazy="lat">'+(HV.open.aLat?latencyChart():'')+'</div>')+
      more('aSw','<b>'+t('Время каждого переключения','Timing of each switch')+'</b>','<div data-lazy="sw">'+(HV.open.aSw?switchTimesTable():'')+'</div>')+
      more('aRec','<b>'+t('Время восстановления: медиана, P95, максимум','Recovery time: median, P95, maximum')+'</b>','<div data-lazy="rec">'+(HV.open.aRec?recStatsHTML():'')+'</div>')+
      more('aTr','<b>'+t('Трафик за месяц','Monthly traffic')+'</b>','<div data-lazy="tr">'+(HV.open.aTr?trafficChart():'')+'</div>')+
      '<p><button class="btn sm" data-act="lanes" data-v="s">'+t('Многополосный режим','Multi-lane mode')+'</button></p>'+more('dLive','<b>'+t('Живой журнал (эксперт)','Live log (expert)')+'</b>','<div data-b="live"></div>')+'</section>':'<section class="card"><div data-b="sh.trans"></div></section>'+
      /* a13-125 (owner 05.12 «раньше был журнал в стиле Linux, чёрный экран, посекундно — восстанови на этой странице»): the live log of the module, every
         event of the status with its time to the second, its code and its raw fields, refreshed with the status */
      '<section class="card" data-live-card><div class="row sb"><h2>'+t('Живой журнал','Live log')+'</h2><span class="tiny mute">'+t('как консоль Linux: по секундам, с кодами и полями; обновляется сам','like a Linux console: to the second, with codes and fields; refreshes by itself')+'</span></div><div data-b="live">'+liveLogHTML()+'</div></section>')+
    /* both modes: the router's own boot by seconds and the decision log */
    /* a12-119 (owner 03.12 «загрузка по секундам - непонятно, что это; убери»): these two cards are diagnostics of the retired Auto / GL product
       (the GL firewall rebuilt, hardware NAT off, the Auto decision log); with «Свой VPN» they say nothing about the module - not shown */
    (S0().src==='own'?'':'<section class="card">'+more('dBoot','<b>'+t('Загрузка по секундам','Boot by seconds')+'</b>'+hq('boot-timeline'),'<div data-lazy="boot">'+(HV.open.dBoot?bootTL():'')+'</div>')+more('dDec','<b>'+t('Журнал решений: уровни и ускорение','Decision log: levels and boost')+'</b>','<p class="small"><a href="#" data-act="decisions">'+t('Открыть','Open')+'</a></p>')+'</section>');
}
function pageHelp(){
  return '<div data-b="sh.nodata"></div>'+screenTitle('Помощь','Help')+'<section class="card"><h1 tabindex="-1">'+t('Помощь','Help')+'</h1><p class="small">'+t('Темы помощи, коды ошибок с цифровым кодом и расшифровкой, промпты для ИИ и обучение на 5 минут.','Help topics, error codes with the numeric code and the decoding, AI prompts and a 5-minute training.')+'</p>'+
    '<p><button type="button" class="btn pri" data-act="helpall">'+t('Открыть помощь и поиск','Open help and search')+'</button> <button type="button" class="btn sm" data-act="learn">🎓 '+t('Пройти обучение (5 минут)','Take the training (5 minutes)')+'</button> <button type="button" class="btn sm" data-act="rewiz">'+t('Мастер первого запуска','First-run wizard')+'</button></p></section>'+
    '<section class="card">'+helpSecHTML([t('Помощь, коды и обучение','Help, codes and training'),t('промпты для ИИ · коды · обучение 5 минут','AI prompts · codes · 5-minute training')],codesPanelHTML()+'<div class="row mt8">'+lanHelperHTML()+' <button class="btn sm" data-act="advtour" data-i="0">🎓 '+t('Как работает автоподстройка (5 шагов)','How auto-adaptation works (5 steps)')+'</button></div>')+'</section>';
}
function pageMain(){return ({home:pageHome,panel:pagePanel,stats:pageStats,servers:pageServers,settings:pageSettings,log:pageLog,help:pageHelp,exp:pageSettings}[HV.page]||pageHome)();}
/* (14) «Снять блокировку»: the owner's explicit removal of the held block of the return to GL (RPC ownvpn hold_release, VPN-OWN-231) */
function ovHoldRelease(){
  if(OVS.holdBusy)return;  // E82-13: one request at a time (a second press never shows «не снята» for a block the first one removed)
  modal({title:t('Снять блокировку?','Remove the block?'),body:'<p>'+t('VPN GL ещё не подтверждён. Если снять блокировку, сеть пойдёт в интернет так, как настроен GL — возможно, мимо VPN.','GL\'s VPN is not confirmed yet. Without the block the network goes to the internet as GL is set up - possibly outside the VPN.')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Снять блокировку','Remove the block'),cls:'danger',fn:function(){
      if(OVS.holdBusy)return;OVS.holdBusy=true;
      rpcCall('ownvpn',['action','version'])('hold_release',0).then(function(r){OVS.holdBusy=false;if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
        var gone=r&&r.code==='VPN-OWN-015'&&r.status&&typeof r.status==='object'&&r.status.mode==='off';  // E82-13: removed already
        if(!r||(r.done!==true&&!gone))failModal(t('Блокировка не снята','The block was not removed'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else toast(codeText('VPN-OWN-231'));paintLive();},
        function(){OVS.holdBusy=false;failModal(t('Блокировка не снята','The block was not removed'),'AUTO-CONTROL-UNVERIFIED');});}}]});
}
/* a12-83: every settings sub-page in one string (the tests and the inventory check read the whole settings area at once) */
function settingsAllHTML(){var keep=HV.sset,out=ssetList().map(function(x){HV.sset=x[0];return pageSettings();}).join('');HV.sset=keep;return out;}
/* a12-83: a section opened from elsewhere (the help search, «Ключи», the readiness link, the advisor) -> the settings sub-page that holds it */
var SSET_OF_SEC={'own-mode':'mode','own-servers':'servers','own-rules':'rules','own-stops':'stops','own-journal':'journal','sec-tg':'tg','sec-history':'system','sec-system':'system','sec-about':'system','sec-adv':'system','sec-xdet':'system','sec-speed':'system'};
function ssetOpen(key){
  if(key==='sec-pair'||key==='sec-rules'||key==='sec-load'){if(S0().src==='gl')HV.sset='auto';else{HV.sset='system';HV.open['fold-auto']=true;}return;}
  if(SSET_OF_SEC[key]){HV.sset=SSET_OF_SEC[key];if(['sec-adv','sec-xdet','sec-speed'].indexOf(key)>=0)HV.open['fold-expert']=true;}
}
