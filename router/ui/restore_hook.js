/* Optional panels loaded on a button press (page size bound): restore<N>.js, vpnadd<N>.js (also the no-provider recommendation, router/vpn_reco.json). */
function lazyMod(o){if(!o.p)o.p=L.require(o.n).then(function(m){return m.create({t:t,esc:esc,rpcCall:rpcCall,ownStatus:infoOwnRead,lastCode:function(){var e=ovLastEvent();return e?e.code:null;},tunState:ovTunState,autoStatus:infoAutoRead,toast:toast,modal:modal,failModal:failModal,codeOk:codeOk,probeDecision:probeDecision,fmtTime:fmtTime,codeNotice:codeNotice,codeText:codeText,codeFull:codeFull,codeNum:codeNum,reloadInventory:reloadInventory,  // a12-108 UI audit
    returnGl:ovReturnAsk,enableOwn:ovEnableAsk,autoRunning:ovAutoRunning,returnBody:ovReturnBody,goSettings:ovGoSettings,bridgeEst:function(){return bridgeEstPart();},  // a12-111
    autoRetired:function(){return AUTO_RETIRED===true;},autoRetiredHTML:autoRetiredHTML,
    logsWhere:function(){return (typeof usbLampHTML==='function'?usbLampHTML():'')+setCodes(esc(logsWhere().replace(/^(Журналы|Logs): /,'')));}});});return o.p;}  // a12-110: the window's logs line = the page's single source
function lazyOpen(o,ti,code,a,b){lazyMod(o).then(function(m){m.open(a,b);},function(){o.p=0;failModal(ti,code);});}
var RST={n:'__LAZY_RESTORE_MODULE__',p:0};
function decisionsModal(){lazyMod(RST).then(function(m){m.decisions();},function(){RST.p=0;failModal(t('Журнал решений','Decision log'),'UI-HELP-LOAD-FAILED');});}
function restoreOpen(){lazyOpen(RST,t('Вернуть как было','Restore as it was'),'PREINSTALL-RESTORE-LOAD-FAILED');}
var VAD={n:'__LAZY_VPNADD_MODULE__',p:0};
function vpnAddOpen(a){lazyOpen(VAD,t('Добавить VPN-канал','Add a VPN channel'),'VPN-IMPORT-LOAD-FAILED',a);}
function recoFill(){var n=$('[data-reco]',HV.root);if(n)lazyMod(VAD).then(function(m){n.innerHTML=m.reco();},function(){VAD.p=0;});}
function recoIf(){var p=(HV.inv||{}).profiles;return (p&&!p.length?recoEmpty():'')+'<div data-lwi></div>';}
var LNM={n:'__LAZY_LANES_MODULE__',p:0};
/* own VPN module («Свой VPN», default OFF): ownvpn<N>.js, opened by the button in Settings -> System and diagnostics */
var OVM={n:'__LAZY_OWNVPN_MODULE__',p:0};
/* «Свой VPN → Серверы и линии» (owner 25.11.2026): ovservers<N>.js, one function for both designs (Settings -> «Режим VPN»). The lane address
   window belongs to ownvpn<N>.js (laneOpen): this is its one hook; a module without it answers in words. */
var OSM={n:'__LAZY_OVSERVERS_MODULE__',p:0};
function ovServersOpen(){
  var title=t('Серверы и линии','Servers and lines');
  lazyOpen(OSM,title,'UI-HELP-LOAD-FAILED',HV,{row:errorRow,title:codeTitle,num:codeNum,status:ovSt,core:function(){return ovStale()?null:ovState();},laneChar:typeof OV_LANE_CHAR!=='undefined'?OV_LANE_CHAR:null,laneAddr:function(set,done){lazyMod(OVM).then(function(m){if(m.laneOpen)m.laneOpen(set,done);else toast(t('Окна адресов линии в этой версии страницы нет.','This version of the page has no lane address window.'));},function(){OVM.p=0;failModal(title,'UI-HELP-LOAD-FAILED');});}});
}
function lwiFill(){var n=$('[data-lwi]',HV.root);if(n&&((HV.st||{}).lanes||{}).invite)lazyMod(LNM).then(function(m){m.invite(HV,n);},function(){LNM.p=0;});}
function recoEmpty(){return '<div class="mt10" data-reco></div>';}
/* «Свой VPN» / "Own VPN" card on the home page and the Channels tab (owner 23.11.2026 17:00, «мы забираем на себя всё»): the mode «Полное
   управление VPN» is one visible switch-card, not only a line deep in Settings. It SHOWS the state (off / on / switching) and WHO leads VPN
   now (GL or the HomenS.AI module) from the read RPC ownvpn_status (at most every 20 s, from the paint); the button only OPENS the existing
   window with its warning and the owner's own confirmation (nothing is switched here, the confirmation is never skipped). The module
   itself is the optional page module ownvpn<N>.js (OVM). Every value comes from the router and is escaped. */
/* OVS: st = the last answer, rt = when it came (the clock of ovWall), t = the poll pace only (moved back on purpose), fail = no usable answer */
/* a13-137 «единое ядро данных» (owner 12.12): the ONE store is fed by the ONE read ownvpn_state (info.js infoOwnRead): OVS.state = the state the
   router built (headline, pair, lanes, servers, ovpn_hosts, stats24, journal, meta.fresh), OVS.st = its `detail` (the module status, read by the
   settings / providers / variants widgets). The page decides no colour itself: every lamp, card and number of «Свой VPN» is a field of the state. */
var OVS={st:null,state:null,t:0,rt:0,busy:false,fail:false};
function ovIsState(r){return !!r&&typeof r==='object'&&!Array.isArray(r)&&!!r.meta&&typeof r.meta==='object'&&'headline' in r;}
/* a13-142 F4 (task 142 «не позволяй запоздалому ответу перезаписать новый»): a state of the SAME boot with a lower sequence number (or an older
   made_at) than the one the store holds is a late answer (a write's status, a poll that crossed a newer read) - it never replaces the newer one;
   another boot or another daemon process (meta.daemon.pid: the sequence starts anew after a restart or an install) is always taken */
function ovRun(m){var d=m&&m.daemon;return (m&&m.boot||'')+'|'+(d&&typeof d.pid==='number'?d.pid:'');}
function ovNewer(x){var c=ovState();if(!c)return true;var a=c.meta||{},b=x.meta||{};if(!a.boot||ovRun(a)!==ovRun(b))return true;
  if(typeof a.seq==='number'&&typeof b.seq==='number')return b.seq>=a.seq;
  return !(typeof a.made_at==='number'&&typeof b.made_at==='number'&&b.made_at<a.made_at);}
function ovTakeState(x){if(!ovIsState(x))return false;if(!ovNewer(x))return false;OVS.state=x;OVS.st=x.detail&&typeof x.detail==='object'&&!Array.isArray(x.detail)?x.detail:null;OVS.rt=Date.now();OVS.fail=false;return true;}
/* a write answer (its `status`) never feeds the store while the state is read: the next poll comes at once (OVS.t=0) and brings the new state */
function ovTake(r){if(ovIsState(r))return ovTakeState(r);var ok=!!r&&typeof r==='object'&&!Array.isArray(r);if(ok&&OVS.state){OVS.t=0;return true;}
  OVS.st=ok?r:null;OVS.rt=Date.now();OVS.fail=!ok;return ok;}
function ovSt(){var s=OVS.st;return s&&typeof s==='object'&&!Array.isArray(s)?s:null;}
function ovState(){var x=OVS.state;return ovIsState(x)?x:null;}
/* the state is not fresh (the router said so: meta.fresh false - old, the service not running, another boot) or the page has no answer for INFO_STALE s */
function ovStale(){var x=ovState();if(!x)return false;if(x.meta.fresh===false)return true;
  if(OVS.rt&&typeof x.meta.age_s==='number'&&typeof x.meta.stale_after_s==='number')
    return x.meta.age_s+Math.max(0,Date.now()-OVS.rt)/1000>x.meta.stale_after_s;
  return OVS.rt?Date.now()-OVS.rt>(typeof INFO_STALE==='number'?INFO_STALE:90)*1000:false;}
function ovRefresh(){
  if(OVS.busy||(OVS.t&&Date.now()-OVS.t<15000))return;
  OVS.busy=true;
  // E82-07: a failed poll keeps the last answer (OVS.st, its time OVS.rt) and only marks the failure: the page shows the last known state,
  // «данные устарели» after INFO_STALE s (infoNodata); «нет ответа» only when there was never an answer
  var done=function(ok,r){OVS.busy=false;OVS.t=Date.now()||1;if(ok&&ovState())OVS.fail=false;else if(ok&&r&&typeof r==='object'&&!Array.isArray(r))ovTake(r);else if(ovSt()||ovState())OVS.fail=true;else ovTake(null);ovLeadSeen();};
  try{infoOwnRead().then(function(r){done(true,r);},function(){done(false);});}catch(e){done(false);}
}
/* owner 25.11: the page layout follows the mode (our VPN / GL): a changed lead redraws the page, else only the live parts.
   Fable a1279 M6: an open window (the own VPN window, the terms) is never destroyed by a background redraw - it waits for the next answer;
   H2(d): no answer («unknown») keeps the last known layout (one lost answer never shows the Auto switch while our VPN runs) */
function ovShown(){var l=ovLead();if(l!=='unknown')OVS.last=l;return l==='unknown'?(OVS.last||'gl'):l;}
function ovLeadSeen(){
  var lead=ovShown(),was=OVS.lead;
  if(was===lead||!(was==='own'||lead==='own')||HV.wiz||typeof render!=='function'){OVS.lead=lead;try{paintLive();}catch(e){}return;}
  if(HV.root&&typeof $==='function'&&$('.modal-bg',HV.root)){OVS.t=(Date.now()||1)-10000;try{paintLive();}catch(e){}return;}
  OVS.lead=lead;try{render();}catch(e){}
}
/* who leads VPN: 'own' (the module) | 'gl' | 'switching' | 'unknown' (no answer, or a mode the page does not know: Fable a1280 M1 - the
   module says `unknown` for a damaged mode.json and keeps its kill switch, so the page never calls it «GL leads») */
/* a12-98 U-07 (UI-WALK-96 U-07): before the FIRST answer of the module (nothing read, nothing failed yet) the mode is unknown - never the GL view
   («GL», «Свой VPN (выключен)»). ovLoading() lets the card, the band and the switch say «Загрузка…» with the code VPN-PAIR-163 (005-001-163, waiting for the router's VPN data) */
function ovLoading(){return !ovSt()&&!ovState()&&!OVS.fail&&!OVS.rt&&!OVS.last;}
function ovLead(){var x=ovState(),s=ovSt();if(!x&&!s)return OVS.fail||ovLoading()?'unknown':'gl';var m=x?(x.mode||{}).raw:s.mode;return m==='on'?'own':(m==='enabling'||m==='restoring')?'switching':m==='off'?'gl':'unknown';}
function ovConfirmed(){var f=(ovSt()||{}).full_control;return !!(f&&f.setting===true&&f.consent===f.warning_version);}
/* A-04 (review -93): the header lamp «Свой VPN» is green only when a tunnel of the module really carries the LAN (a12-112, owner 02.12: the bridge too - it carries the LAN, the icon «мост» says how; was amber), all
   servers dead / the held country / no WAN = red (the kill switch holds, no internet), the mode alone never makes it green */
/* a13-137: with the state the lamp is the router's headline level (ok green, warn amber, bad red, nodata grey); a state that is not fresh = grey */
var OV_LEVEL={ok:'g',warn:'y',bad:'r',nodata:'n'};
LAMP.own=function(){var x=ovState(),l=ovLead();if(x){if(ovStale()||l==='gl'||l==='unknown')return 'n';return OV_LEVEL[(x.headline||{}).level]||'n';}
  if(l==='switching')return 'y';if(l!=='own')return 'n';var s=ovSt()||{},p=s.channels?ovPair(s):{},c=p.carrier,r=p.reserve,hold=(s.ctl&&s.ctl.hold)||{};
  if(s.wan==='down'||Object.keys(hold).some(function(k){return hold[k]&&typeof hold[k].since==='number'&&typeof hold[k].out!=='number';}))return 'r';
  if(s.bridge&&typeof s.bridge==='object')return c&&c.ok===true?'g':'y';  /* critic B4 U-1: green only when the bridge carrier answers */
  if(c&&c.ok===true)return 'g';if(c&&c.ok===false&&(!r||r.ok!==true))return 'r';return c&&(c.connecting||c.ok===false)?'y':'n';};
function ownCardHTML(){
  ovRefresh();
  var s=ovSt(),lead=ovLead(),mode=s?s.mode:null,chip,line;
  if(lead==='own'){chip=t('Вкл','On');line=t('VPN ведёт модуль HomenS.AI («Свой VPN»). Встроенное управление VPN в GL выключено.','The HomenS.AI module («Own VPN») runs VPN. GL\'s own VPN control is off.');}
  else if(lead==='switching'){chip=mode==='restoring'?t('Возврат к GL','Back to GL'):t('Включается','Switching on');line=mode==='restoring'?t('Управление возвращается к GL…','Control is going back to GL…'):t('Модуль берёт VPN на себя…','The module is taking VPN over…');}
  else if(lead==='unknown'&&ovLoading()){chip=t('Загрузка…','Loading…');line=t('Состояние «Свой VPN» ещё не прочитано: страница ждёт первый ответ роутера. Переключатель пока выключен. ','The state of «Own VPN» is not read yet: the page waits for the first answer of the router. The switch is off for now. ')+codeText('PAIR-WAITING-VENDOR');}
  else if(lead==='unknown'){chip=t('Нет данных','No data');line=s?t('Модуль не знает свой режим (файл режима повреждён или записан не полностью): кто ведёт VPN, неизвестно. Переключатель выключен, Auto не запускается (VPN-OWN-176).','The module does not know its mode (the mode file is damaged or half-written): who runs VPN is unknown. The switch is off, Auto does not start (VPN-OWN-176).'):t('Нет ответа роутера: состояние «Свой VPN» неизвестно.','No answer from the router: the state of «Own VPN» is unknown.');}
  // a12-86: the owner's «enable» waits while GL still switches (VPN-OWN-310): the module enables by itself once GL is done (at most 10 min)
  // a12-102: the enable tries OpenVPN after the hand-off (VPN-OWN-374): the mode is on, the network waits without internet
  else if(lead==='own'&&s&&s.enable&&s.enable.code==='VPN-OWN-374'){chip=t('Пробует OpenVPN','Trying OpenVPN');line=t('Включение: WireGuard пары молчит, модуль взял VPN у GL и пробует OpenVPN. Пока он не подключится, сеть ждёт без интернета (напрямую ничего не выходит); не подключится - управление вернётся GL само (VPN-OWN-374).','Enabling: the pair\'s WireGuard is silent, the module took VPN over from GL and tries OpenVPN. Until it connects, the network waits without internet (nothing goes out directly); if it does not connect, control goes back to GL by itself (VPN-OWN-374).');}
  else if(lead==='gl'&&s&&s.enable&&s.enable.code==='VPN-OWN-310'){chip=t('Ждёт GL','Waiting for GL');line=t('Включение ждёт: GL ещё переключает свой VPN. Модуль включит «Свой VPN» сам, как только GL закончит (не дольше 10 минут); «GL» отменяет ожидание (VPN-OWN-310).','Enabling is waiting: GL is still switching its VPN. The module enables «Own VPN» by itself once GL is done (at most 10 minutes); «GL» cancels the wait (VPN-OWN-310).');}
  else{chip=t('Выкл','Off');line=ovConfirmed()?t('VPN ведёт GL, как всегда. Подтверждение есть: осталось нажать «Включить «Свой VPN»» в окне.','GL runs VPN as always. The confirmation is saved: only «Enable «Own VPN»» in the window is left.'):t('VPN ведёт GL, как всегда. «Свой VPN» выключен; включить его может только владелец, прочитав предупреждение.','GL runs VPN as always. «Own VPN» is off; only the owner can turn it on after reading the warning.');}
  var gf=s&&s.gl_failover&&typeof s.gl_failover==='object'?s.gl_failover:null,run=gf&&gf.running?(Array.isArray(gf.running)?gf.running:Object.keys(gf.running)):[];
  var warn=lead==='own'&&(run.length||(gf&&(gf.changed===true||gf.hotplug===true)))?'<p class="small" data-ov-glfail="1"><span class="chip warn">VPN-OWN-152</span> '+t('Работают скрипты GL по переключению VPN: у туннелей два хозяина.','GL\'s own VPN switching scripts are running: the tunnels have two owners.')+'</p>':'';
  return '<div class="hline"><i class="lamp l n" data-lamp="own"></i><h2>'+t('Свой VPN','Own VPN')+hq('own-vpn')+'</h2><span class="chip'+(lead==='own'?' ok':'')+'" data-ov-chip="'+lead+'">'+esc(chip)+'</span></div>'+
    '<p data-ov-lead="'+lead+'">'+t('Сейчас VPN ведёт: ','Who runs VPN now: ')+'<strong>'+(lead==='own'?t('модуль HomenS.AI','the HomenS.AI module'):lead==='gl'?'GL':lead==='switching'?t('переключается','switching'):'—')+'</strong></p>'+
    '<p class="small mute">'+esc(line)+'</p>'+warn+ovModeHTML(lead)+
    '<button type="button" class="btn sm acc" data-act="ownvpn" aria-label="'+t('Свой VPN: открыть окно','Own VPN: open the window')+'">'+t('Свой VPN: ','Own VPN: ')+esc(chip)+' · '+t('открыть','open')+'</button>';
}
/* owner 25.11.2026 08:30: ONE switch with two states - «Свой VPN» (the HomenS.AI module runs VPN, GL VPN off entirely) or «GL» (control
   back to GL, then the product Auto runs); on GL a separate «Стоп Авто» button. A press is the owner's own command: going to our VPN stops a
   running Auto first, then enables the mode; going to GL returns control to GL, then starts Auto. Nothing is ever confirmed for the owner: a
   missing own-VPN confirmation opens the window with the warning, missing Auto terms open the terms (toggleAuto). Each step shows its code. */
/* a12-97 (review CRITIC-96 B-05, owner 27.11 «отключи заглушкой»): Auto is off in this release (core.js AUTO_RETIRED). The switch is
   «Свой VPN» / «GL»; «GL» while GL already leads only says so (no «Запустить Auto?»); the return to GL never starts Auto afterwards - the
   former box «После возврата запустить Auto», its 15-minute promise in the band (a95 F94-10) and its «Отменить» are removed; the return
   question says Auto is off with its code instead. «Стоп Авто» stays for an Auto left running by an older version. */
var OVT={busy:false};
function ovAutoRunning(){try{return !!autoOn();}catch(e){return false;}}
function ovModeHTML(lead){
  var own=lead==='own',gl=lead==='gl',dis=lead==='switching'||lead==='unknown'||OVT.busy;
  function b(v,on,ru,en){return '<button type="button" class="btn sm'+(on?' pri':'')+'" data-act="ovmode" data-v="'+v+'" aria-pressed="'+(on?'true':'false')+'"'+(dis?' disabled':'')+'>'+t(ru,en)+'</button>';}
  return '<div class="ov-mode" role="group" data-ov-mode="'+lead+'" aria-label="'+t('Режим VPN','VPN mode')+'">'+b('own',own,'Свой VPN','Own VPN')+' '+(AUTO_RETIRED?b('gl',gl,'GL','GL'):b('gl',gl,'GL','GL'))+
    (gl&&ovAutoRunning()?' <button type="button" class="btn sm danger" data-act="ovautostop">'+t('Стоп Авто','Stop Auto')+'</button>':'')+
    (OVT.busy?' <span class="small mute" data-ov-busy="1">'+(OVT.retry?esc(ovRetryText(OVT.retry)):t('Переключается…','Switching…'))+'</span>':'')+'</div>';
}
/* A-15 (review -93): every notice = code + numeric code + plain decoding (codeText), never the code with half a decoding */
function ovCodeToast(code){toast(codeOk(code)?codeText(code):String(code||''));}
function ovPoll(want,max,done){
  var n=0;
  (function go(){infoOwnRead().then(function(r){
    var ok=r&&typeof r==='object'&&!Array.isArray(r);if(ok){ovTake(r);OVS.t=Date.now()||1;}ovLeadSeen();
    var m=ok?r.mode:null;if(want(m,ok?r:null)||++n>=max)return done(m,ok?r:null);setTimeout(go,3000);
  },function(){if(++n>=max)return done(null,null);setTimeout(go,3000);});})();
}
function ovAutoOffThen(fn){
  if(!ovAutoRunning())return fn();
  OVT.autoStopped=true;autoCommand(true);
  var n=0;(function go(){Promise.resolve(refreshNow()).then(function(){if(!ovAutoRunning()||++n>=20)return fn();setTimeout(go,3000);});})();
}
function ovAutoNote(){var x=OVT.autoStopped;OVT.autoStopped=false;return x?t('Auto остановлен и сам не запустится.','Auto was stopped and does not start by itself.'):'';}
/* after: the window (ownvpn<N>.js, A-08) follows the same press - it gets the router's answer and polls its own view */
function ovEnable(after){
  var title=t('«Свой VPN» не включился','«Own VPN» did not switch on');
  // Nano n94 X1: every exit before the RPC tells the waiting window why (after(null, {code}) / {cancelled}); it never stays «Выполняется…»
  if(ovAutoRunning()){OVT.busy=false;paintLive();ovAfter(after,{code:'VPN-OWN-047'});return failModal(t('Auto не остановлен','Auto not stopped'),'VPN-OWN-047');}
  if(!ovConfirmed()){OVT.busy=false;paintLive();if(typeof after==='function')return ovAfter(after,{code:'VPN-OWN-130'});return lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV,{fromToggle:true});}  // the owner confirms the warning himself
  rpcCall('ownvpn',['action','version'])('enable',0).then(function(r){
    if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
    if(typeof after==='function')try{after(r);}catch(e){}
    // Fable a1279 H1: a refusal answers at once (its own code); VPN-OWN-135 = the start runs in the background: wait while the mode is
    // still off/enabling and the start record says 135 - only «on» is success, only a final start code is a failure
    // a12-86: VPN-OWN-310 = the press is waiting for GL (a second press during the wait): no failure, the card shows the wait
    if(r&&r.code==='VPN-OWN-310'){OVT.busy=false;OVS.t=0;paintLive();return ovCodeToast(r.code);}
    if(!r||r.done!==true){OVT.busy=false;OVS.t=0;paintLive();return failModal(title,(r&&r.code)||'AUTO-CONTROL-UNVERIFIED',ovAutoNote());}
    if(r.code)ovCodeToast(r.code);
    // a12-102: VPN-OWN-374 = mode on, the enable still tries OpenVPN (up to ~5 min, then on or back to GL): not done yet (200 reads = 10 min)
    ovPoll(function(m,s){var e=s&&s.enable&&s.enable.code;return e!=='VPN-OWN-374'&&(m==='on'||(m!=='enabling'&&m!=='restoring'&&typeof e==='string'&&e!=='VPN-OWN-135'));},200,function(m,s){
      OVT.busy=false;OVS.t=0;paintLive();
      var e=s&&s.enable&&s.enable.code;
      if(e==='VPN-OWN-374')return ovCodeToast(e);  // a12-102: still trying OpenVPN - the card shows it
      if(m==='on'){OVT.autoStopped=false;return ovCodeToast('VPN-OWN-051');}
      if(e==='VPN-OWN-310')return ovCodeToast(e);  // a12-86: waiting for GL - not a failure, the card shows it until on / VPN-OWN-311
      failModal(title,typeof e==='string'&&e!=='VPN-OWN-135'?e:'VPN-OWN-135',(typeof e==='string'&&e!=='VPN-OWN-135'?'':t('Включение ещё идёт в фоне — состояние видно в полосе состояния. ','The start still runs in the background - the state band shows it. '))+ovAutoNote());});
  },function(){OVT.busy=false;OVS.t=0;paintLive();if(typeof after==='function')try{after(null);}catch(e){}failModal(title,'AUTO-CONTROL-UNVERIFIED',ovAutoNote());});
}
/* A-08 (review -93): the window's «Включить «Свой VPN»» takes the switch's path - a running Auto is stopped first (after a question), then
   the enable; st = the window's fresh status (its confirmation may be newer than the page's last poll) */
/* the window's callback: (r) = the router's answer, (null) = no answer, (null, why) = nothing was sent: {cancelled} | {busy} | {code} */
function ovAfter(after,why){if(typeof after==='function')try{after(null,why);}catch(e){}}
/* a question whose «Отмена», Escape or a click beside it closes it without its action: cancel() runs once (modal calls onClose before fn) */
function ovAsk(o,cancel){var done=false;o.buttons.forEach(function(b){if(b.fn&&b.cls!=='ghost'){var f=b.fn;b.fn=function(x){done=true;f(x);};}});
  o.onClose=function(){setTimeout(function(){if(!done){done=true;cancel();}},0);};return modal(o);}
function ovEnableAsk(st,after){
  if(st&&typeof st==='object'&&!Array.isArray(st))ovTake(st);
  if(OVT.busy){ovAfter(after,{busy:true});return toast(t('Переключение уже идёт: подождите.','A switch is running already: wait.'));}
  if(!ovAutoRunning()){OVT.busy=true;paintLive();return ovEnable(after);}
  ovAsk({title:t('Остановить Auto и включить «Свой VPN»?','Stop Auto and enable «Own VPN»?'),body:'<p>'+t('Auto сейчас работает. Сначала Auto будет остановлен (сам он не запустится), затем модуль HomenS.AI возьмёт VPN на себя, VPN GL выключится целиком.','Auto runs now. Auto is stopped first (it does not start by itself), then the HomenS.AI module takes VPN over and GL VPN goes off entirely.')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Остановить Auto и включить','Stop Auto and enable'),cls:'pri',fn:function(){OVT.busy=true;paintLive();ovAutoOffThen(function(){ovEnable(after);});}}]},function(){ovAfter(after,{cancelled:true});});
}
/* owner 27.11 decision 3 (review -93 A-01 / A-02 / B-02 / B-03): ONE rule for every return to GL - the switch «GL», the window's
   «Вернуть управление GL» and its unticked «Разрешить «Свой VPN»»: the same question says plainly whether Auto will be started and that with
   «Держать блокировку до VPN GL» (hold_gl, default on) the LAN has no internet until GL's VPN is proven; the return runs in the BACKGROUND
   (RPC restore / off -> VPN-OWN-163, FIX Н4), the page follows status.restore. A paused / held return (VPN-OWN-144 / 229 / 232, 015 busy) is
   said as such, never as a failure. a12-97 (B-05): Auto is never started after the return (Auto is off in this release). */
var OV_RET_WAIT={'VPN-OWN-144':1,'VPN-OWN-229':1,'VPN-OWN-232':1,'VPN-OWN-015':1,'VPN-OWN-163':1};
/* a12-110 H (owner 30.11): the question names what happens to all three - Auto, the module's kill switch during the return and the hold
   after it (hold_gl) - in one short list before the details */
function ovReturnList(holdGl){
  return '<ul class="small retlist" data-ret-list="1"><li data-retlist-a="1"><b>Auto:</b> '+(AUTO_RETIRED?t('не включится — в этой версии Auto выключен; после возврата VPN ведут клиенты GL так, как они настроены в GL.','will not start - Auto is off in this version; after the return GL\'s clients run VPN as they are set up in GL.'):t('не включится сам; включить его можно кнопкой Auto после возврата.','will not start by itself; it can be turned on with the Auto button after the return.'))+'</li>'+
    '<li data-ret-ks="1"><b>'+t('Kill switch модуля','The module kill switch')+':</b> '+t('держит сеть всё время возврата: пока GL поднимает свои клиенты (до ~2 минут), напрямую, мимо VPN, ничего не выходит.','holds the network for the whole return: while GL brings up its clients (up to ~2 minutes) nothing leaves directly, outside the VPN.')+'</li>'+
    '<li data-ret-holdgl="'+(holdGl?'on':'off')+'"><b>'+t('Блокировка после возврата («Держать блокировку до VPN GL»)','The block after the return («Keep the block until GL\'s VPN»)')+':</b> '+(holdGl?t('включена — блокировка остаётся, пока VPN GL не подтверждён (подробно ниже).','on - the block stays until GL\'s VPN is confirmed (details below).'):t('выключена — блокировка снимается сразу после возврата (подробно ниже).','off - the block goes right after the return (details below).'))+'</li></ul>';}
function ovReturnBody(holdGl,auto,off){
  return '<p>'+t('Модуль вернёт VPN под управление GL ровно как было. Это идёт в фоне до нескольких минут; страница следит за состоянием.','The module gives VPN back to GL exactly as it was. It runs in the background for up to a few minutes; the page follows the state.')+'</p>'+ovReturnList(holdGl)+
    (holdGl?'<p class="warn" data-ret-hold="on"><b>'+t('Пока VPN GL не подтверждён, интернета у сети не будет','The network has no internet until GL\'s VPN is confirmed')+'</b> — '+t('так задано настройкой «Держать блокировку до VPN GL при возврате» (Настройки › Свой VPN › Режим и мост). Если клиент GL не поднимется (истёк вход, мёртвый сервер), сеть останется без интернета, пока вы не нажмёте «Снять блокировку» (тогда сеть пойдёт так, как настроен GL — возможно, мимо VPN).','set by «Keep the block until GL\'s VPN on the return» (Settings › Own VPN › Mode and bridge). If the GL client does not come up (login expired, dead server) the network stays without internet until you press «Remove the block» (the network then goes as GL is set up - possibly outside the VPN).')+'</p>':
      '<p class="warn" data-ret-hold="off">'+t('Настройка «Держать блокировку до VPN GL» выключена: сразу после возврата сеть пойдёт так, как настроен GL — если VPN GL не поднимется, возможно, мимо VPN.','The setting «Keep the block until GL\'s VPN» is off: right after the return the network goes as GL is set up - if GL\'s VPN does not come up, possibly outside the VPN.')+'</p>')+
    (off?'<p data-ret-off="1">'+t('Разрешение «Свой VPN» будет снято только после удачного возврата; если возврат не удастся, разрешение останется (VPN-OWN-325).','The «Own VPN» permission is withdrawn only after a successful return; if the return fails the permission stays (VPN-OWN-325).')+'</p>':'')+
    (AUTO_RETIRED?autoRetiredHTML('small mute'):'');  // a12-97 B-05: no «start Auto after the return» - Auto is off in this release
}
/* o: {action: 'restore' | 'off', answered(r, cancelled): the window follows, progress(text): the window shows the busy repeats (B-08)}; o.auto is
   ignored since a12-97 (Auto is never started after the return) */
function ovReturnAsk(o){
  o=o||{};if(OVT.busy){if(o.answered)try{o.answered(null,{busy:true});}catch(e){}return toast(t('Переключение уже идёт: подождите.','A switch is running already: wait.'));}
  var s=(ovSt()||{}).settings||{},off=o.action==='off';
  ovAsk({title:off?t('Снять разрешение и вернуть управление GL?','Withdraw the permission and give control back to GL?'):t('Вернуть управление GL?','Give control back to GL?'),body:ovReturnBody(s.hold_gl!==false,false,off),
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Вернуть управление GL','Give control back to GL'),cls:'pri',fn:function(){
      OVT.busy=true;paintLive();ovToGl({action:off?'off':'restore',answered:o.answered,progress:o.progress});}}]},function(){if(o.answered)try{o.answered(null,{cancelled:true});}catch(e){}});
}
function ovRetPaused(code,s){
  modal({title:t('Возврат к GL ещё не закончен','The return to GL is not finished yet'),body:codeNotice(code)+'<p class="small">'+
    (s&&s.hold?t('GL снова ведёт VPN, блокировка сети держится, пока VPN GL не подтверждён: состояние видно в полосе на «Главной».','GL runs VPN again, the network block holds until GL\'s VPN is confirmed: the band on «Главная» shows the state.'):
      t('Возврат приостановлен или ещё идёт; модуль повторит сам. Состояние видно в полосе на «Главной».','The return is paused or still running; the module repeats by itself. The band on «Главная» shows the state.'))+'</p>'});
}
function ovToGl(o){
  o=o||{};var act=o.action==='off'?'off':'restore',title=t('Управление GL не вернулось','Control did not go back to GL');
  /* a12-96 (review O2-11): «module busy» (VPN-OWN-048: the lock is held by «Update from GL» or a long tick) - nothing began: asked again
     up to 5 times every 2 s (like «Servers and lines»), then said as «busy, repeat», never as «control did not go back».
     a12-97 (review CRITIC-96 B-08): each answer may itself wait up to 15 s for the module lock, so the repeats can take ~100 s: every repeat
     is SAID - «модуль занят, повтор n/5» with the code in the switch, a toast and the window (o.progress) - never a silent «Выполняется…» */
  function send(n){return rpcCall('ownvpn',['action','version'])(act,0).then(function(r){
    if(r&&r.done!==true&&r.code==='VPN-OWN-048'&&n<OV_RET_BUSY_MAX){
      OVT.retry=n+1;var line=ovRetryText(n+1);try{paintLive();}catch(e){}toast(line);if(typeof o.progress==='function')try{o.progress(line,n+1);}catch(e){}
      return new Promise(function(ok){(typeof setTimeout==='function'?setTimeout:function(f){f();})(function(){ok(send(n+1));},2000);});}
    return r;});}
  send(0).then(function(r){
    OVT.retry=0;
    if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
    if(o.answered)try{o.answered(r);}catch(e){}
    var c=r&&r.code;
    if(r&&r.done!==true&&c==='VPN-OWN-048'){OVT.busy=false;OVS.t=0;paintLive();
      return modal({title:t('Модуль занят: повторите','The module is busy: repeat'),body:codeNotice(c)+'<p class="small" data-ret-busy="1">'+t('Модуль занят другой операцией, возврат к GL не начинался. Повторите «Вернуть управление GL» через минуту.','The module is busy with another operation; the return to GL did not begin. Press «Give control back to GL» again in a minute.')+'</p>'});}
    if(!r||(r.done!==true&&!OV_RET_WAIT[c])){OVT.busy=false;OVS.t=0;paintLive();return failModal(title,(r&&codeOk(c)&&c)||'AUTO-CONTROL-UNVERIFIED');}
    if(c)ovCodeToast(c);
    ovPoll(function(m,s){var rc=s&&s.restore&&s.restore.code;return m==='off'||(typeof rc==='string'&&rc!=='VPN-OWN-163');},100,function(m,s){
      OVT.busy=false;OVS.t=0;ovLeadSeen();
      if(m==='off')return;  // a12-97 B-05: GL leads again; Auto is not started (off in this release)
      var rc=(s&&s.restore&&s.restore.code)||((OVS.st||{}).restore||{}).code;
      if(OV_RET_WAIT[rc]||(s&&s.hold))return ovRetPaused(rc||'VPN-OWN-229',s);
      failModal(title,rc||'VPN-OWN-139');
    });
  },function(){OVT.busy=false;OVT.retry=0;OVS.t=0;paintLive();if(o.answered)try{o.answered(null);}catch(e){}failModal(title,'AUTO-CONTROL-UNVERIFIED');});
}
/* a12-108 UI audit: cancel the owner's waiting enable (VPN-OWN-310, the mode is still off, GL runs VPN). The router answers VPN-OWN-312
   (py/lua ov_main rpc 'restore' with the mode off -> enable_cancel); a refusal or a lost answer is said with its code, the state is read again */
function ovEnableCancel(){
  var title=t('Ожидание включения не отменено','The waiting enable was not cancelled');
  modal({title:t('Отменить ожидание включения?','Cancel the waiting enable?'),body:'<p data-ov-wait-cancel="1">'+t('Модуль не включит «Свой VPN» сам, когда GL закончит переключение; VPN продолжит вести GL. Включить можно снова кнопкой «Включить «Свой VPN»».','The module will not enable «Own VPN» by itself when GL finishes switching; GL keeps running VPN. You can enable it again with «Enable «Own VPN»».')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Отменить ожидание','Cancel the wait'),cls:'pri',fn:function(){
      OVT.busy=true;paintLive();
      // Nano uiaudit X2: read the state first - restore goes ONLY while the mode is still off and the enable still waits (else it is a real return)
      infoOwnRead().then(function(s){
        if(!s||typeof s!=='object'||s.mode!=='off'||!s.enable||s.enable.code!=='VPN-OWN-310'){OVT.busy=false;OVS.t=0;paintLive();
          return toast(t('Ожидание уже закончилось: ничего не отправлено.','The wait has already ended: nothing was sent.'));}
        return rpcCall('ownvpn',['action','version'])('restore',0).then(function(r){
        OVT.busy=false;if(r&&r.status&&typeof r.status==='object')ovTake(r.status);OVS.t=0;paintLive();
        if(r&&r.done===true)return ovCodeToast(r.code||'VPN-OWN-312');
        failModal(title,(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');
      });},function(){OVT.busy=false;OVS.t=0;paintLive();failModal(title,'AUTO-CONTROL-UNVERIFIED');});}}]});
}
/* B-08: the busy repeats of the return - «модуль занят, повтор n/5» + code, numeric code and decoding */
var OV_RET_BUSY_MAX=5;
function ovRetryText(n){return t('Модуль занят, повтор '+n+'/'+OV_RET_BUSY_MAX+' — ','The module is busy, repeat '+n+'/'+OV_RET_BUSY_MAX+' - ')+codeText('VPN-OWN-048');}
/* the window's «изменить в Настройках» (A-12): one place of every module setting - Настройки › Свой VPN › Режим и мост */
function ovGoSettings(sub){$$('.modal-bg',HV.root).forEach(function(n){if(typeof n._drop==='function')n._drop();else n.remove();});HV.page='settings';HV.help=false;HV.sset=sub||'mode';if(typeof setHash==='function')setHash();render();}  // a95 F94-11: _drop
function ovModeSwitch(v){
  if(OVT.busy)return;
  var lead=ovLead();
  // A-17 (review -93): while the return holds the block the switch says plainly why «Свой VPN» cannot come back now (VPN-OWN-324)
  if(lead==='switching'&&v==='own'&&(ovSt()||{}).hold)return failModal(t('Вернуться на «Свой VPN» сейчас нельзя','Going back to «Own VPN» is not possible now'),'VPN-OWN-324');
  if(lead==='switching'||lead==='unknown')return toast(t('Состояние «Свой VPN» сейчас меняется или неизвестно: подождите.','The «Own VPN» state is changing or unknown: wait.'));
  if(v==='own'){
    if(lead==='own')return;
    if(!V.terms)return termsModal(function(){refreshNow().then(function(){ovModeSwitch('own');});},t('Принять условия','Accept the terms'));  // Fable a1279 L1
    var fc=(ovSt()||{}).full_control;
    /* a12-97 (review HELP-WIZ-96 W-01): on a fresh router (or after VPN-OWN-325) allowed is false only because the owner's permission (129)
       or the confirmed warning (130) is missing - that is exactly what the window asks for: it opens (fromToggle), never «не включается».
       «Здесь не включается» stays for the real refusals (another code, or 129 for unreadable module settings: settings_bad). */
    var askOwner=fc&&fc.allowed===false&&(fc.code==='VPN-OWN-129'||fc.code==='VPN-OWN-130')&&(ovSt()||{}).settings_bad!==true;
    if(askOwner)return lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV,{fromToggle:true});
    if(fc&&fc.allowed===false)return failModal(t('«Свой VPN» здесь не включается','«Own VPN» cannot run here'),fc.code||'VPN-OWN-044');
    if(!ovConfirmed())return lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV,{fromToggle:true});  // Fable a1279 M5: Auto untouched; A-08: the window continues the path
    return modal({title:t('Перейти на «Свой VPN»?','Switch to «Own VPN»?'),body:'<p>'+(ovAutoRunning()?t('Auto будет остановлен, затем ','Auto will be stopped, then '):'')+
      (AUTO_RETIRED?t('модуль HomenS.AI возьмёт VPN на себя, VPN GL выключится целиком. Вернуться можно этим же переключателем («GL»).','the HomenS.AI module takes VPN over and GL VPN goes off entirely. The same switch brings it back («GL»).'):
        t('модуль HomenS.AI возьмёт VPN на себя, VPN GL выключится целиком. Вернуться можно этим же переключателем («GL»).','the HomenS.AI module takes VPN over and GL VPN goes off entirely. The same switch brings it back («GL»).'))+'</p>',
      buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Перейти на «Свой VPN»','Switch to «Own VPN»'),cls:'pri',fn:function(){OVT.busy=true;paintLive();ovAutoOffThen(function(){ovEnable();});}}]});
  }
  if(lead==='gl'){  // Fable a1279 L2: the pressed «GL» starts Auto only after a question
    // a12-108 UI audit: the card promises «GL» cancels a waiting enable (VPN-OWN-310) - it does (RPC ownvpn restore with the mode off -> VPN-OWN-312)
    if(((ovSt()||{}).enable||{}).code==='VPN-OWN-310')return ovEnableCancel();
    if(ovAutoRunning())return;
    // a12-97 B-05: Auto is off in this release - «GL» while GL leads only says so, with the code; nothing is started
    if(AUTO_RETIRED)return modal({title:t('VPN ведёт GL','GL runs VPN'),body:'<p>'+t('VPN уже ведёт GL с его собственными настройками.','GL already runs VPN with its own settings.')+'</p>'+autoRetiredHTML()});
    return modal({title:t('Запустить Auto?','Start Auto?'),body:'<p>'+t('VPN уже ведёт GL. Auto продукта будет переключать каналы при сбое.','GL already runs VPN. The product Auto switches the channels on a failure.')+'</p>',
      buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Запустить Auto','Start Auto'),cls:'pri',fn:function(){toggleAuto();}}]});
  }
  return ovReturnAsk({action:'restore'});
}
B.ovcard=function(){return ownCardHTML();};
/* Settings → «Режим VPN» (live: the switch follows the router) + the bridge (Fable a1279 M8: the only other place was the wizard) */
B.ovset=function(){
  ovRefresh();
  var s=ovSt(),lead=ovLead(),st=(s&&s.settings)||{},br=st.bridge!=='off';
  return ovModeHTML(lead)+(s?'<label class="row rowtop10"><input type="checkbox" class="mt4" data-act="ovbridge"'+(br?' checked=""':'')+(OVT.busy?' disabled=""':'')+'> <span class="small"><b>'+
    t('Мост через резерв другого протокола','Bridge through the reserve of the other protocol')+'</b> — '+t('пока перебираются серверы упавшего канала, интернет идёт через живой туннель другого протокола. Работающий модуль берёт значение сразу; при выключенном режиме — со следующего включения.','while the servers of a failed channel are tried, the internet goes through the live tunnel of the other protocol. The running module takes the value at once; with the mode off - at the next start.')+'</span></label>'+bridgeEstPart():'');  // a12-111: the time without internet per position
};
/* owner 25.11 13:16 («данные из единого источника и отображались на страницах»): with «Свой VPN» the console tabs Channels / Servers /
   Journal and the header «Интернет» lamp read the SAME ownvpn_status as the home page (channels, tunnels, ovpn, servers, warm, ctl.rank,
   blocked, events) - never the Auto data, which is empty while the module runs VPN. Lists from the router may come as {} (Lua cjson). */
function ovArr(v){return Array.isArray(v)?v:[];}
function ovObj(v){return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}
function ovWall(t){var s=ovSt();if(!s||typeof s.clock!=='number'||typeof t!=='number')return null;return Math.round((OVS.rt-(s.clock-t)*1000)/1000);}
var OV_SWITCH={'VPN-OWN-034':1,'VPN-OWN-175':1,'VPN-OWN-712':1,'VPN-OWN-012':1,'VPN-OWN-063':1};  // L5: real moves only (051 / 055 / 059 / 159 move nothing)
/* a13-152: the newest event (state.last_event; it was the constant code of the status answer) and the state of the core itself: its number, its
   age and the self-check (meta.check: two fields that contradict each other are named, VPN-OWN-716) */
function ovLastEvent(){var x=ovState(),e=x?ovObj(x.last_event):{};return codeOk(e.code)?e:null;}
function ovLastCode(){var e=ovLastEvent();return e?(typeof e.t==='number'&&e.t>1e9?esc(fmtTime(e.t))+' · ':'')+codeFull(e.code):'—';}
function ovTunState(tid){var x=ovState();if(!x||ovStale())return null;var p=ovObj(x.pair),a=[ovObj(p.carrier),ovObj(p.reserve)].filter(function(m){return m.tunnel===tid;})[0],
  l=a?null:ovArr(x.lanes).filter(function(y){return ovObj(ovObj(y).via).tunnel===tid;})[0],s=a?a.state:l?l.state:null;return s==='alive'||s==='dead'?s:s==='checking'||s==='wait_sites'?'connecting':null;}
function ovCoreBad(){var x=ovState();return x?ovArr(ovObj(ovObj(x.meta).check).bad).filter(function(b){return typeof b==='string';}):[];}
function ovCoreLine(){var x=ovState();if(!x)return t('нет ответа модуля','no answer of the module');var m=x.meta,b=ovCoreBad(),a=typeof m.age_s==='number'?Math.round(m.age_s+(OVS.rt?Math.max(0,Date.now()-OVS.rt)/1000:0)):null;
  return (ovStale()?t('данные старые','old data'):t('данные свежие','fresh data'))+(a!=null?' · '+a+t(' с назад',' s ago'):'')+(typeof m.seq==='number'?' · № '+m.seq:'')+' · '+
    (b.length?t('сверка: расхождение (','check: contradiction (')+b.join(', ')+')':t('сверка сходится','check passed'));}
function ovEvents(only){var x=ovState(),rows=x?ovArr(ovObj(x.journal).tail).filter(function(e){return e&&typeof e.t==='number';}).map(function(e){return [e.t,e.code,e.fields,e.n];}).reverse():ovArr((ovSt()||{}).events);
  return rows.filter(function(e){return Array.isArray(e)&&typeof e[1]==='string'&&(!only||OV_SWITCH[e[1]]);});}
function ovEvRow(e){var w=ovState()?e[0]:ovWall(e[0]);return '<li class="row nwtop"><span class="tm mono">'+(w!=null?esc(fmtTime(w)):'—')+'</span> <span>'+ovCodeLine(e[1])+(e[2]?'<div>'+evDetailHTML(e[2],{time:w,code:e[1]})+'</div>':'')+'</span></li>';}
var OV_ST_LAMP={alive:'g',checking:'y',wait_sites:'y',dead:'r'};
LAMP.ov=(function(base){return function(){if(ovShown()!=='own')return base();var x=ovState();if(x)return ovStale()?'n':ovLanLamp(x);var s=ovSt();if(!s)return 'n';var c=ovPair(s).carrier;return c&&c.ok===true?'g':c&&c.connecting?'y':c&&c.ok===false?'r':'n';};})(LAMP.ov);
/* -81: the lanes of the module with the button of the address window (the same block on the home page and the console tab Channels; the window
   itself is ui/ownvpn.js laneOpen). Nothing is shown without lanes. */
function ovLanesHTML(s){
  var l=ovArr(s.lanes).filter(function(x){return x&&typeof x.set==='string'&&/^[A-Za-z0-9_]{1,31}$/.test(x.set);});
  return l.length?'<h3>'+t('Линии','Lanes')+'</h3><ul class="evl" data-ov-lanes="1">'+l.map(function(x,i){return '<li class="row"><b title="'+esc(x.set)+'">'+esc(typeof infoLaneName==='function'?infoLaneName(x,i+1,infoCountry(x.country||(x.hold&&x.hold.country))):x.set)+'</b> <span class="small">'+t('доменов ','domains ')+Number(x.domains||0)+t(', IP / подсетей ',', IPs / subnets ')+Number(x.nets||0)+'</span> <button type="button" class="btn sm" data-act="ownlane" data-v="'+esc(x.set)+'">'+t('Адреса линии…','Lane addresses…')+'</button></li>';}).join('')+'</ul>':'';
}
B.ovch=function(){
  ovRefresh();var s=ovSt();if(!s)return '<p class="small mute">'+t('Нет ответа от модуля.','No answer from the module.')+'</p>';
  var p=ovPair(s),sw=ovEvents(true),last=sw.length?sw[sw.length-1]:null,lw=last?(ovState()?last[0]:ovWall(last[0])):null;
  var head='<section class="card hero" data-g="ovlast"><h2>'+t('Последний переход','Last switch')+'</h2>'+(last?'<div class="big">'+(lw!=null?esc(fmtTime(lw)):'—')+'</div><p>'+ovCodeLine(last[1])+'</p>'+(last[2]?'<p class="tiny mute mono">'+esc(String(last[2]))+'</p>':''):'<p class="small mute">'+t('В последних событиях модуля переходов нет.','No switches among the last events of the module.')+'</p>')+'</section>';
  return '<div class="gold"><div class="gcol gl">'+head+'</div><div class="gcol gr"><div class="chpair">'+ovMemberCard(p.carrier,'c')+ovMemberCard(p.reserve,'r')+'</div>'+
    (sw.length>1?'<section class="card"><h2>'+t('Переходы модуля','Module switches')+'</h2><ul class="evl">'+sw.slice(-10).reverse().map(ovEvRow).join('')+'</ul></section>':'')+(ovLanesHTML(s)?'<section class="card">'+ovLanesHTML(s)+'</section>':'')+'</div></div>';
};
/* owner 25.11 («сначала рабочие, самые быстрые сверху, проблемные внизу»): the order of the server lists is 0 working, 1 not checked,
   2 paused, 3 no answer, 4 off; inside a group by the module's own estimate (ctl.rank, seconds to the first answer, a failure counts as
   30 s - not a ping), then the module's order. Own keys only: an id like «constructor» is a plain id. */
function ovKey(o,k){return Object.prototype.hasOwnProperty.call(o,k)?o[k]:undefined;}
function ovMin(x){return Math.max(1,Math.ceil(x/60))+' '+t('мин','min');}
function ovPause(until,s){return t('пауза после отказа','paused after a failure')+(typeof until==='number'&&typeof s.clock==='number'&&until>s.clock?t(', ещё ',', ')+ovMin(until-s.clock)+t('',' left'):'');}
function ovByGroup(a,b){return a.g-b.g||a.v-b.v||a.i-b.i;}
function ovServerRows(s){
  var warm=ovObj(s.warm),ctl=ovObj(s.ctl),rank=ovObj(ctl.rank),fa=ovObj(ctl.failed_at),bl=ovObj(s.blocked),car=Object.create(null);
  ovArr(s.channels).forEach(function(c){
    if(!c||typeof c.server!=='string'||(car[c.server]&&c.role==='lane'))return;
    var x=ovArr(s.tunnels).filter(function(z){return z&&z.tunnel===c.tunnel;})[0];
    car[c.server]={w:c.role==='lane'?t('линия','lane'):t('несёт трафик','carrying'),ok:x?!(x.fails>0):null,rtt:x&&typeof x.rtt==='number'?x.rtt:null};
  });
  return ovArr(s.servers).filter(function(x){return x&&typeof x.id==='string';}).map(function(x,i){
    var c=car[x.id],w=ovObj(ovKey(warm,x.id)),r=ovArr(ovKey(rank,x.id)),b=ovKey(bl,x.id),ago=typeof w.ago==='number'?w.ago:null,age=ago!=null?' ('+ovMin(ago)+t(' назад',' ago')+')':'',bad=null,g,st,lamp;
    Object.keys(fa).forEach(function(k){var v=ovKey(ovObj(fa[k]),x.id);if(typeof v==='number'&&(bad===null||v>bad))bad=v;});
    var okAt=w.state==='alive'&&ago!=null&&typeof s.clock==='number'?s.clock-ago:null;
    if(c&&c.ok===true){g=0;st=c.w+(c.rtt!=null?' · RTT '+Math.round(c.rtt)+' '+t('мс','ms'):'');}
    else if(x.usable===false){g=4;st=t('выключен: модуль его не использует','off: the module does not use it');}
    else if(c&&c.ok===false){g=3;st=c.w+t(': назначен, не отвечает',': assigned, no answer');}
    else if(b!=null){g=2;st=ovPause(b,s);}
    else if(w.state==='dead'){g=3;st=t('проверен: не отвечает','checked: no answer')+age;}
    else if(bad!==null&&(okAt===null||bad>okAt)){g=3;st=t('не ответил при последней попытке','no answer at the last attempt');}
    else if(c){g=1;st=c.w+t(': нет данных о туннеле',': no data on the tunnel');}
    else if(w.state==='alive'&&w.fresh!==false){g=0;st=t('проверен: отвечает','checked: answers')+age;}
    else if(w.state==='alive'){g=1;st=t('проверка устарела: отвечал','stale check: it answered')+age;}
    else{g=1;st=t('не проверялся','not checked');}
    lamp=g===0?'g':g===2||g===3?'r':'n';
    return {x:x,g:g,v:typeof r[2]==='number'?r[2]:99,i:i,r:r,st:st,lamp:lamp};
  }).sort(ovByGroup);
}
/* the OpenVPN list: the members with their current host, and the hosts on pause (the module measures no speed there). 110/111/113/127/174 =
   the module waits (login refused or paced, host pause); 112/118/119/123/128/167 = it does not run this entry at all */
var OV_PAUSED={'VPN-OWN-110':1,'VPN-OWN-111':1,'VPN-OWN-113':1,'VPN-OWN-127':1,'VPN-OWN-174':1},OV_UNUSABLE={'VPN-OWN-112':1,'VPN-OWN-118':1,'VPN-OWN-119':1,'VPN-OWN-123':1,'VPN-OWN-128':1,'VPN-OWN-167':1};
function ovOvpnRows(s){
  var ov=ovObj(s.ovpn),out=[];
  Object.keys(ov).sort().forEach(function(k){
    var m=ovObj(ov[k]),held=ovObj(m.held),hu=typeof m.host==='string'?ovKey(held,m.host):undefined;
    function on(u){return typeof u==='number'&&!(typeof s.clock==='number'&&u<=s.clock);}
    var g=m.verdict==='alive'?0:ovKey(OV_UNUSABLE,m.code)?4:m.connecting===true?1:on(hu)||ovKey(OV_PAUSED,m.code)?2:m.verdict==='dead'?3:1;
    out.push({k:k,host:m.host,code:m.code,g:g,v:0,i:out.length,lamp:g===0?'g':m.connecting===true&&g===1?'y':g===2||g===3?'r':'n',
      st:g===0?t('работает','working'):g===4?t('выключен: на этом роутере не запускается','off: it does not run on this router'):m.connecting===true&&g===1?t('подключается','connecting'):g===2?(on(hu)?ovPause(hu,s):t('пауза','paused')):g===3?t('не отвечает','no answer'):t('не проверялся','not checked')});
    Object.keys(held).sort().forEach(function(h){if(h!==m.host&&on(held[h]))out.push({k:k,host:h,g:2,v:held[h],i:out.length,lamp:'r',st:ovPause(held[h],s)});});
  });
  return out.sort(ovByGroup);
}
B.ovsrv=function(){
  ovRefresh();var s=ovSt();if(!s)return '<p class="small mute">'+t('Нет ответа от модуля.','No answer from the module.')+'</p>';
  var list=ovServerRows(s),ov=ovOvpnRows(s),order=t('Сначала рабочие (самые быстрые выше), затем непроверенные, затем проблемные (на паузе, без ответа), в конце выключенные.','Working first (the fastest on top), then not checked, then the problem ones (paused, no answer), the switched-off ones last.');
  var rows=list.map(function(o){var x=o.x,r=o.r;
    return '<tr data-ov-g="'+o.g+'"><td><i class="lamp '+o.lamp+'"></i></td><td class="mono">'+esc(x.id)+'</td><td class="mono">'+esc(String(x.host||'—'))+'</td><td>'+esc(String(x.country||'—'))+'</td><td class="mono">'+esc(String(x.tunnel||'—'))+'</td><td class="num">'+(typeof r[2]==='number'?esc(String(Math.round(r[2]*10)/10))+' '+t('с','s'):'—')+'</td><td class="num">'+(typeof r[0]==='number'?esc(String(r[0]))+' / '+esc(String(r[1]||0)):'—')+'</td><td>'+esc(o.st)+'</td></tr>';}).join('');
  var oh=ov.map(function(o){return '<li class="row" data-ov-g="'+o.g+'"><i class="lamp '+o.lamp+'"></i> <b>OpenVPN '+esc(o.k)+'</b> <span class="mono">'+esc(String(o.host||'—'))+'</span> <span>'+esc(o.st)+'</span> '+(o.code?ovCodeLine(o.code):'')+'</li>';}).join('');
  return '<section class="card"><h2>'+t('Серверы WireGuard (копия модуля)','WireGuard servers (module copy)')+'</h2>'+(rows?'<p class="tiny mute">'+order+' '+t('«Оценка скорости» — скользящее среднее времени до первого ответа сервера (рукопожатия), отказ считается за 30 с; это не пинг. «Ответы / отказы» — счёт попыток.','«Speed estimate» is a moving average of the time to the first answer of the server (the handshake), a failure counts as 30 s; it is not a ping. «Answers / failures» counts the attempts.')+'</p>'+
    '<div class="tbl-wrap"><table class="tbl"><tbody><tr><th></th><th>'+t('Сервер','Server')+'</th><th>'+t('Адрес','Address')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Туннель','Tunnel')+'</th><th>'+t('Оценка скорости','Speed estimate')+'</th><th>'+t('Ответы / отказы','Answers / failures')+'</th><th>'+t('Состояние','State')+'</th></tr>'+rows+'</tbody></table></div>':'<p class="small mute">'+t('В копии модуля серверов нет.','The module copy has no servers.')+'</p>')+'</section>'+
    (oh?'<section class="card"><h2>OpenVPN</h2><p class="tiny mute">'+order+' '+t('Скорость серверов OpenVPN модуль не измеряет.','The module measures no speed of OpenVPN servers.')+'</p><ul class="evl">'+oh+'</ul></section>':'');
};
/* Nano a1280: with «Свой VPN» the Auto tab offers no Start and no failure test; an Auto that runs anyway can be stopped */
B.ovautostop=function(){return ovAutoRunning()?'<button type="button" class="btn sm danger" data-act="ovautostop">'+t('Стоп Авто','Stop Auto')+'</button>':'';};
function ovAutoWhy(){return AUTO_RETIRED?t('Выключено: VPN ведёт «Свой VPN»; Auto отключён в этой версии (','Disabled: «Own VPN» runs VPN; Auto is off in this version (')+AUTO_RETIRED_DB+' · '+AUTO_RETIRED_NUM+').':t('Выключено: VPN ведёт «Свой VPN». Сначала переключатель «GL».','Disabled: «Own VPN» runs VPN. First the «GL» switch.');}
function ovAutoOff(){if(ovShown()!=='own')return false;failModal(t('Auto сейчас не используется','Auto is not used now'),'VPN-OWN-176');return true;}
B.ovlog=function(){
  ovRefresh();var s=ovSt();if(!s)return '<p class="small mute">'+t('Нет ответа от модуля.','No answer from the module.')+'</p>';
  var ev=ovEvents(HV.ovlogAll?false:true);
  return '<div class="row mb10"><button type="button" class="btn sm'+(HV.ovlogAll?'':' pri')+'" data-act="ovlog" data-v="sw">'+t('Переходы','Switches')+'</button><button type="button" class="btn sm'+(HV.ovlogAll?' pri':'')+'" data-act="ovlog" data-v="all">'+t('Все события','All events')+'</button></div>'+
    (ev.length?'<ul class="evl">'+ev.slice().reverse().map(ovEvRow).join('')+'</ul>':'<p class="small mute">'+(HV.ovlogAll?t('Событий пока нет (показаны последние 40).','No events yet (the last 40 are shown).'):t('В последних событиях модуля переходов нет.','No switches among the last events of the module.'))+'</p>');
};
/* Fable a1280 M3: paintLive writes a part only when its text changes; a refused press left the box ticked against the router's own value */
function ovRedraw(k){if(HV.root)$$('[data-b="'+k+'"]',HV.root).forEach(function(el){el.__hv=null;});paintLive();}
function ovBridgeSet(on){
  rpcCall('ownvpn',['action','version'])('set:bridge',on?1:0).then(function(r){
    if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
    if(!r||r.done!==true)failModal(t('Настройка моста не сохранена','The bridge setting was not saved'),(r&&r.code)||'AUTO-CONTROL-UNVERIFIED');
    else toast(t('Мост: ','Bridge: ')+(on?t('вкл.','on'):t('выкл.','off'))+' · '+(r.applies==='now'?t('действует сразу','acts at once'):t('со следующего включения режима','from the next start of the mode')));  // a95 A-25: the router says when
    ovRedraw('ovset');
  },function(){failModal(t('Настройка моста не сохранена','The bridge setting was not saved'),'AUTO-CONTROL-UNVERIFIED');ovRedraw('ovset');});
}
/* owner 25.11.2026 («проработай полностью весь интерфейс»): with «Свой VPN» the page shows the module's own state instead of the Auto parts -
   the carrying tunnel and the reserve (from ownvpn_status: channels / tunnels / ovpn), the bridge, the last event with its code, what was
   taken from GL and the module's copy of the GL data. Everything from the router is escaped; no answer = no claim. */
/* a12-97 (review ERRDB-96 E-21): every own VPN code the page shows = code + numeric code + decoding from the ONE table (OV_TITLES, generated
   from the module codes = the error database) through codeFull - the former hand table OVC (20 codes with texts that differed from the
   database) and the group name printed as a «numeric code» are gone */
function ovCodeLine(code){return codeOk(code)?codeFull(code):'';}
/* a13-137: the pair member of the state -> the card member (proto, tunnel, server, host, latency/loss facts with their time, ok = the router's verdict) */
function ovLanLamp(x){var lan=ovObj(x.internet).lan;return lan==='up'?'g':lan==='down'?'r':ovObj(x.headline).level==='warn'?'y':'n';}
function ovElapsed(x){return (x.meta.age_s||0)+Math.max(0,Date.now()-OVS.rt)/1000;}
function ovAuthLeft(x,row){return row&&typeof row.auth_wait_s==='number'&&!ovStale()?Math.max(0,Math.ceil(row.auth_wait_s-ovElapsed(x))):0;}
function ovReady(x,r){
  if('ready_for_s' in r)return typeof r.ready_for_s==='number'&&ovElapsed(x)<=r.ready_for_s;
  // Cached state from 140 during an upgrade.
  var ready=ovObj(x.ready);
  return ovArr(ready.items).some(function(v){return v&&v.key===r.tunnel&&(r.proto==='ovpn'||(v.server&&v.server===r.server))&&
    v.fresh===true&&v.state==='yes'&&typeof v.age==='number'&&v.age+ovElapsed(x)<=ready.fresh_s;});
}
function ovStateMember(r,stale){if(!r||(r.state==='empty'&&!r.tunnel))return null;var f=ovObj(ovObj(r.facts).tunnel),ic=ovObj(ovObj(r.facts).icmp);
  var x=ovState(),standby=x&&ovObj(x.pair).reserve===r,wait=x?ovAuthLeft(x,r):0;
  return {awaiting:!!(standby&&!stale&&r.state==='alive'&&!ovReady(x,r)),authWait:wait,proto:r.proto==='ovpn'?'OpenVPN':'WireGuard',tunnel:r.tunnel||null,dev:null,server:r.name||r.server||null,host:r.host?String(r.host)+(r.port?':'+r.port:''):null,
    rtt:typeof f.ms==='number'?f.ms:typeof ic.ms==='number'&&ic.old!==true?ic.ms:null,loss:typeof f.loss==='number'?f.loss:typeof ic.loss==='number'&&ic.old!==true?ic.loss:null,
    ok:stale?null:r.state==='alive'?true:r.state==='dead'?false:null,connecting:!stale&&(r.state==='checking'||r.state==='wait_sites'),code:stale?null:wait?'VPN-OWN-113':codeOk(r.why)?r.why:null,
    down:r.state==='empty'||r.state==='unchecked',state:stale?'unknown':r.state,country:r.country||null,provider:r.provider||null,since:r.since,
    count:ovObj(r.servers).n||0,working:ovObj(r.servers).alive||0,unchecked:ovObj(r.servers).unchecked||0,lane:r.lane||null};}
function ovPair(s){
  var x=ovState();if(x&&x.pair&&(!s||s===OVS.st)){var st=ovStale();return {carrier:ovStateMember(x.pair.carrier,st),reserve:ovStateMember(x.pair.reserve,st)};}
  var ch=(Array.isArray(s.channels)?s.channels:[]).filter(function(c){return c&&c.role!=='lane';})[0]||null,tun=Array.isArray(s.tunnels)?s.tunnels:[],ov=s.ovpn&&typeof s.ovpn==='object'?s.ovpn:{};
  /* a12-82: the members of ovpn.json only (it also holds the maps held / soft / next / now), never a lane's member */
  var lane={};(Array.isArray(s.lanes)?s.lanes:[]).forEach(function(l){if(l&&l.tunnel)lane[l.tunnel]=1;});
  var carrier=null,reserve=null,ocand=Object.keys(ov).filter(function(k){var x=ov[k];return ['held','soft','next','now'].indexOf(k)<0&&x&&typeof x==='object'&&!Array.isArray(x);}).sort(),
      oid=ocand.filter(function(k){return !lane[k];})[0]||ocand[0];  // a12-117 (owner 03.12 «резерв должен быть всегда»): a lane may share the pair's OpenVPN tunnel
  function wg(tid){var x=tun.filter(function(z){return z&&z.tunnel===tid;})[0];return x?{proto:'WireGuard',tunnel:x.tunnel,dev:x.dev,server:x.server,host:null,rtt:x.rtt,loss:x.loss,ok:!(x.fails>0)}:null;}
  function op(tid){var x=ov[tid];return x?{proto:'OpenVPN',tunnel:tid,dev:x.dev,server:null,host:x.host+(Array.isArray(x.now)&&x.now[1]?':'+x.now[1]:''),rtt:null,loss:null,ok:x.verdict==='alive',connecting:x.connecting===true,code:x.code}:null;}
  if(ch){
    if(ch.kind==='ovpn'){carrier=op(ch.tunnel)||{proto:'OpenVPN',tunnel:ch.tunnel,dev:ch.dev,host:ch.host};var w=tun.filter(function(z){return z&&z.tunnel!==ch.tunnel;})[0];reserve=w?wg(w.tunnel):null;}
    else{carrier=wg(ch.tunnel)||{proto:'WireGuard',tunnel:ch.tunnel,dev:ch.dev};carrier.server=ch.server||carrier.server;carrier.host=ch.host?ch.host+(ch.port?':'+ch.port:''):null;reserve=oid?op(oid):null;}
  }
  /* a12-114 (owner 03.12 09:47 «должен быть по-любому один канал основной и второй резервный»): the other member of the pair is always
     shown - without a report of the module it is «not up» (never «no channel») */
  if(ch&&!reserve)reserve=ch.kind==='ovpn'?{proto:'WireGuard',tunnel:null,dev:null,server:null,host:null,rtt:null,loss:null,ok:false,code:null,down:true}:
    {proto:'OpenVPN',tunnel:oid||null,dev:null,server:null,host:null,rtt:null,loss:null,ok:false,code:null,down:true};
  return {carrier:carrier,reserve:reserve};
}
/* a13-137: the loss of an OpenVPN member is a fact of the state (pair.*.facts.tunnel.loss, made by the router) - the page counts no probe ring */
function ovMemberCard(m,role){
  var head=role==='c'?t('Несущий канал','Carrying channel'):t('Горячий резерв','Hot reserve');
  if(!m)return '<section class="card chcard" data-ov-member="'+role+'"><div class="ch-h"><b>'+head+'</b></div><p class="small mute">'+t('Нет данных от модуля.','No data from the module.')+'</p></section>';
  var lamp=m.awaiting?'n':m.connecting?'y':m.ok===false?'r':m.ok===true?'g':'n';  // Nano a1279ui X1: no report = grey, never «working»
  return '<section class="card chcard" data-ov-member="'+role+'"><div class="ch-h"><i class="lamp l '+lamp+'"></i><div><div class="tiny mute">'+head+'</div><b>'+esc(m.proto)+'</b>'+(m.server?' · <span class="mono">'+esc(String(m.server))+'</span>':'')+'</div></div>'+
    '<dl class="kv small"><dt>'+t('Сервер','Server')+'</dt><dd class="mono">'+esc(m.host||'—')+'</dd><dt>'+t('Интерфейс','Interface')+'</dt><dd class="mono">'+esc(m.dev||'—')+'</dd>'+
    (m.rtt!=null?'<dt>'+t('Задержка','Latency')+'</dt><dd>'+esc(String(Math.round(m.rtt)))+' '+t('мс','ms')+'</dd>':'')+
    (m.loss!=null?'<dt>'+t('Потери','Loss')+'</dt><dd>'+esc(String(m.loss))+' %</dd>':'')+
    '<dt>'+t('Состояние','State')+'</dt><dd>'+(m.awaiting?t('ждём проверку сайтов','awaiting site check'):m.connecting?t('подключается','connecting'):m.ok===false?t('не работает','failed'):m.ok===true?t('работает','working'):t('нет данных от модуля','no data from the module'))+'</dd></dl>'+
    (m.code&&m.ok===false?'<p class="small">'+ovCodeLine(m.code)+'</p>':'')+'</section>';
}
function ownHomeHTML(){
  ovRefresh();
  var s=ovSt();
  if(!s)return '<p class="small mute">'+t('Нет ответа модуля «Свой VPN».','No answer from the «Own VPN» module.')+'</p>';
  var p=ovPair(s),br=s.bridge&&typeof s.bridge==='object'?s.bridge:null;
  var h='<div class="chpair" data-g="ownpair">'+ovMemberCard(p.carrier,'c')+ovMemberCard(p.reserve,'r')+'</div>';
  if(br)h+='<p class="note" data-ov-bridge="1">'+ovCodeLine('VPN-OWN-175')+'<br>'+t('Сейчас работает мост: пока перебираются серверы упавшего канала, трафик идёт через живой туннель другого протокола.','The bridge is active: while the servers of the failed channel are tried, the traffic goes through the live tunnel of the other protocol.')+'</p>';
  if(s.code)h+='<p class="small">'+t('Последнее событие: ','Last event: ')+ovCodeLine(s.code)+'</p>';
  return h+ovLanesHTML(s);
}
function ownGlHTML(){
  var s=ovSt();if(!s)return '';
  var g=s.gl_takeover&&typeof s.gl_takeover==='object'?s.gl_takeover:null,sto=s.store&&typeof s.store==='object'?s.store:null;
  var NAMES={hotplug:['хотплаг переключения GL','GL switching hotplug'],auto:['автозапуск клиентов GL','GL client autostart'],links:['автозапуск vpn-client','vpn-client autostart'],clients:['клиенты VPN GL','GL VPN clients'],rules:['правила VPN GL','GL VPN rules'],rtp:['маршрутизация VPN GL','GL VPN routing'],marker:['метка загрузки VPN GL','GL VPN boot marker'],netrules:['правила сети VPN GL (800/6000/9910/9920)','GL network VPN rules (800/6000/9910/9920)']};
  var items=g&&Array.isArray(g.taken)?g.taken:[],state=g&&g.state&&typeof g.state==='object'?g.state:{};
  var h='<h2>'+t('Что забрано у GL','What was taken from GL')+'</h2>';
  h+=items.length?'<ul class="small">'+items.map(function(k){var n=NAMES[k]||[k,k],st=state[k];return '<li>'+esc(t(n[0],n[1]))+' — '+(st==='gl'?'<b>'+t('GL вернул, модуль заберёт снова','GL brought it back, the module takes it again')+'</b>':t('выключено','off'))+'</li>';}).join('')+'</ul>':'<p class="small mute">'+t('Нет данных.','No data.')+'</p>';
  h+='<p class="small mute">'+t('Защита GL (родительский контроль, блокировка по MAC, межсетевой экран), WAN, LAN, DHCP и Wi-Fi не трогаются.','GL protection (parental control, MAC block, firewall), WAN, LAN, DHCP and Wi-Fi are not touched.')+'</p>';
  if(sto&&sto.servers)h+='<h3>'+t('Копия модуля','Copy of the module')+'</h3><p class="small">'+t('Серверов ','Servers ')+esc(String(sto.servers))+t(', туннелей ',', tunnels ')+esc(String(sto.tunnels||0))+'. '+t('Модуль работает по этой копии даже без VPN в GL.','The module runs from this copy even without VPN in GL.')+'</p>';
  return h+'<p><button type="button" class="btn sm" data-act="ownvpn">'+t('Подробно: окно «Свой VPN»','Details: the «Own VPN» window')+'</button></p>';
}
B.ovhome=function(){return ownHomeHTML();};

/* the console strip with «Свой VPN»: what carries the traffic now (not the Auto sentence) */
B.ovstrip=function(){return esc(ovStripText());};
function ovStripText(){var x=ovState();
  if(x)return ovStale()?t('Нет свежих данных','No fresh data'):t(x.headline.text||'',x.headline.text_en||x.headline.text||'');
  var s=ovSt();if(!s)return t('Нет ответа от модуля.','No answer from the module.');var p=ovPair(s),c=p.carrier;  // plain text: also the words of the header lamp (L1)
  if(s.bridge&&typeof s.bridge==='object')return t('Мост: трафик идёт через резерв другого протокола, пока перебираются серверы.','Bridge: traffic goes through the reserve of the other protocol while servers are tried.');
  return c?(c.connecting?t('Несущий канал подключается: ','The carrying channel is connecting: '):c.ok===false?t('Несущий канал не отвечает: ','The carrying channel does not answer: '):c.ok===true?t('Трафик идёт через ','Traffic goes through '):t('Нет данных о несущем канале: ','No data on the carrying channel: '))+c.proto+(c.server?' · '+c.server:'')+(p.reserve?t(', резерв — ',', reserve: ')+p.reserve.proto:''):t('Канал ещё не поднят.','No channel up yet.');}
B.ovgl=function(){return ownGlHTML();};
function ownLayout(){  // the home page / the console tab with «Свой VPN»
  return '<div class="gold"><div class="gcol gl">'+ownCardSlot()+'<section class="card" data-g="owngl"><div data-b="ovgl"></div></section></div>'+
    '<div class="gcol gr"><section class="card" data-g="ownhome" aria-live="polite"><h2>'+t('Туннели «Своего VPN»','«Own VPN» tunnels')+hq('own-vpn')+'</h2><div data-b="ovhome"></div></section></div></div>';
}
function ownCardSlot(o){return '<section class="card ovcard"'+(o?' data-o="'+o+'"':'')+' data-g="own" aria-live="polite"><div data-b="ovcard"></div></section>';}
