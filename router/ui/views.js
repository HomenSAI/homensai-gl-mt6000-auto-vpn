/* Views: «Простой» (mockup A), «Пульт» (mockup D) and the first-run wizard (mockup C). Header and footer carry the
   owner attributes on every view; the view switch sits next to the language button. */

/* ---------------- Shared chrome ---------------- */
function viewName(){var d=UI_DESIGN[HV.view==='f1'?'f1':'f5'];return t(d[0],d[1]);}
/* Header Internet/Auto lamps (not controls; the label is in the lamp name). */
function headLampsHTML(){var own=typeof ovShown==='function'&&ovShown()==='own';  // owner 25.11: with «Свой VPN» the second lamp is the module, not Auto
  return '<div class="hlamps" role="group" aria-label="'+t('Состояние','Status')+'">'+[['ov',t('Интернет','Internet')],own?['own',t('Свой VPN','Own VPN')]:['auto','Auto']].map(function(x){return '<span class="hlamp"><i class="lamp" data-lamp="'+x[0]+'" data-hl="'+esc(x[1])+'"></i><span class="hll" aria-hidden="true">'+esc(x[1])+'</span></span>';}).join('')+'</div>';}
function buildLine(){var v=VER();return esc(t('Программа','Program')+' '+v.app);}
function noticesHTML(){
  var v=VER(),out='';
  if(v.mismatch)out+='<p class="note warn warnbar">'+t('Версии страницы и роутера различаются: нажмите Ctrl+F5.','The page and router versions differ: press Ctrl+F5.')+' ('+esc(HV_AGENT)+' / '+esc(v.app)+')</p>';
  /* G12: service not answering yet (fresh install): the boot poll retries */
  /* a12-96 (review O2-01): no RPC path answers JSON (the GL nginx closed /ubus/, admin/ubus too) - the real code, never «first run» */
  if(HV.inv.error&&RPC_PATH.state==='closed')out+='<p class="note bad warnbar" data-rpc-path>'+esc(codeText('RPC-PATH-CLOSED'))+'. '+t('Страница пробовала путь RPC роутера /ubus/ и путь LuCI admin/ubus: оба вернули не ответ службы, а другую страницу (обычно вход в панель GL). Войдите в панель GL (или в LuCI заново) и обновите страницу.','The page tried the router RPC path /ubus/ and the LuCI path admin/ubus: both returned another page (usually the GL panel login) instead of the service answer. Sign in to the GL panel (or to LuCI again) and reload the page.')+'</p>';
  else if(HV.inv.error)out+='<p class="note bad warnbar" data-first-run-wait>'+t('Служба роутера пока не отвечает, поэтому настройки не прочитаны. Сразу после установки первый запуск может занять минуту-две: страница повторяет запрос сама и откроет мастер первой настройки, как только роутер ответит. Если ничего не меняется несколько минут — ','The router service is not answering yet, so the settings were not read. Right after an installation the first start can take a minute or two: the page asks again by itself and opens the first-run wizard as soon as the router answers. If nothing changes for a few minutes, see ')+'<a href="#" data-act="help" data-h="install-guide">'+t('Помощь → Установка','Help → Install')+'</a>'+t(' (раздел «Страница без данных или без мастера»).',' (section «The page shows no data or no wizard»).')+' '+codeFull('RPC-INVENTORY-UNAVAILABLE')+'</p>';
  return out;
}
/* Install reasons (owner 07.11.2026), red, with the catalogue name: status.upgrade_result (rolled back / refused update), status.integrity no-auto|stopped. */
function integrityBanner(){
  var st=V.st||{},u=st.upgrade_result,g=st.integrity,out=[],ok=function(v){return typeof v==='string'&&/^[0-9A-Za-z.+~_-]{1,48}$/.test(v);};
  if(u&&/^UPGRADE-ROLL(ED-BACK|BACK-UNAVAILABLE|BACK-FAILED)$/.test(u.code))out.push([u.code,ok(u.from)&&ok(u.to)?' ('+u.from+' → '+u.to+')':'']);
  /* plan item 54: a package operation runs (Auto and the switching buttons wait) or one was interrupted (power cut) */
  var m=st.maintenance;
  if(m&&m.state==='active'&&m.code==='MAINTENANCE-IN-PROGRESS')out.push([m.code,'']);
  else if(m&&m.state==='stale'&&m.code==='MAINTENANCE-INTERRUPTED'||u&&u.code==='MAINTENANCE-INTERRUPTED')out.push(['MAINTENANCE-INTERRUPTED','']);
  if(g&&(g.mode==='no-auto'||g.mode==='stopped')&&codeOk(g.code))out.push([g.code,'']);
  /* a12-33 N3 (owner decision 15.11.2026): no checksum list and no pristine copy = «not verified», a GREY lamp with the code and
     the advice to reinstall the package; Auto is NOT blocked (mode normal, the Start gate stays open) */
  else if(g&&g.code==='INTEGRITY-UNVERIFIED')out.push([g.code,'','grey']);
  /* G4: Lua module missing, Python monitor runs */
  var ld=st.lua_dependency;
  if(ld&&ld.code==='LUA-MODULE-MISSING')out.push([ld.code,/^[a-z0-9.+-]{1,40}$/.test(ld.package||'')?' (opkg install '+ld.package+')':'','warn']);
  return out.map(function(x){var r=(typeof ERROR_ROWS!=='undefined'?ERROR_ROWS:[]).filter(function(r){return r[0]===x[0];})[0];
    if(x[2]==='grey')return '<p class="note row warnbar" data-install-reason="'+x[0]+'" data-lamp-state="n"><i class="lamp n" role="img" aria-label="'+t('серый','grey')+'"></i><span>'+esc((r?t(r[3],r[2]):x[0])+' — '+t('Переустановите пакет, чтобы включить самопроверку; Auto работает как обычно.','Reinstall the package to switch the self-check on; Auto works as usual.'))+' <a class="code" href="#" data-act="code" data-code="'+x[0]+'">'+x[0]+'</a></span></p>';
    return '<p class="note '+(x[2]||'bad')+' warnbar" data-install-reason="'+x[0]+'">'+esc((r?t(r[3],r[2]):x[0])+x[1])+' '+codeFull(x[0])+'</p>';}).join('');
}
/* R3: a long WRITER-UNRESOLVED (status.writer_alarm) - red bar and the owner's manual clear (confirmation, RPC writer_clear) */
function writerBanner(){var w=(V.st||{}).writer_alarm;if(!w||w.code!=='WRITER-UNRESOLVED-ALARM')return '';
  var c=/^[A-Za-z0-9_.-]{1,32}$/.test(w.command||'')?' ('+w.command+')':'',s=typeof w.age==='number'?w.age:'?';
  return '<p class="note bad warnbar" data-writer-alarm>'+esc(t('Программа записи политики'+c+' не подтвердила завершение уже '+s+' с. Восстановление ждёт. Перезагрузите роутер или снимите запись.','A policy writer'+c+' has not confirmed its end for '+s+' s. Recovery waits. Reboot the router or clear the record.'))+' <a class="code" href="#" data-act="code" data-code="WRITER-UNRESOLVED-ALARM">WRITER-UNRESOLVED-ALARM</a> <button class="btn sm danger" data-act="writerclear">'+t('Снять зависшую запись','Clear the stuck writer record')+'</button></p>';}
function writerClear(){var no=function(c){failModal(t('Запись не снята','Record not cleared'),codeOk(c)?c:'WRITER-CLEAR-FAILED');};
  modal({title:t('Снять зависшую запись?','Clear the stuck writer record?'),body:'<p>'+t('Только если на роутере не идёт команда uci или rtp2; перезагрузка тоже снимает запись. Роутер откажет, пока записанный процесс жив. Затем восстановление продолжится само.','Only if no uci or rtp2 command runs on the router; a reboot also clears it. The router refuses while the recorded process is alive. Recovery then resumes by itself.')+'</p>',
    buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Снять','Clear'),cls:'danger',fn:function(){rpcCall('writer_clear',['confirm'])(true).then(function(r){if(r&&r.cleared===true){toast(t('Запись снята','Record cleared'));refreshNow();}else no(r&&r.code);}).catch(function(){no();});}}]});}
function readinessBanner(){
  var m=readinessModel(V.st,V.now),bad=(m.checks||[]).filter(function(c){return c.state==='fail';});
  return bad.length?'<p class="note bad warnbar">'+t('Готовность роутера: есть проблемы — ','Router readiness: problems — ')+bad.map(function(c){return codeFull(c.code);}).join(' ')+' · <a href="#" data-act="goready">'+t('подробнее','details')+'</a></p>':'';
}
function chCard(role,opt){opt=opt||{};var k=role==='primary'?'p':'r';
  return '<div class="ch" data-ch="'+role+'" data-b-class="'+k+'.active"><div class="top"><i class="lamp l" data-lamp="'+role+'"></i><div class="fx1m0"><div class="role" data-b="'+k+'.role"></div><div class="nm" data-b="'+k+'.name"></div></div><span data-b="'+k+'.tag"></span></div>'+
  '<div class="row mt6sb"><div class="ms" data-b="'+k+'.ms"></div><div class="small tar"><div data-b="'+k+'.text"></div><div class="mute tiny" data-b="'+k+'.age"></div></div></div>'+
  (opt.meta===false?'':'<div class="tiny mute" data-b="'+k+'.meta"></div>')+
  '<div class="foot"><span class="tiny mute" data-b="'+k+'.pick"></span><span data-b="'+k+'.sw"></span></div></div>';}
function autoSwitchHTML(sub){return '<button class="aswitch" role="switch" data-act="auto" data-auto-switch aria-label="Auto"><span class="trk"></span>'+(sub===false?'<b data-b="auto.text"></b>':'<span><b data-b="auto.text"></b><br><span class="small mute" data-b="auto.sub"></span></span>')+'</button>';}
function helpSecHTML(sub,extra){return '<details class="sec" data-open="sec-help"'+(HV.open['sec-help']?' open':'')+' data-help-sec><summary><span class="t"><b>'+sub[0]+'</b><span data-help-count data-sub="'+esc(sub[1])+'">'+(helpCount()?helpCount()+' '+t('тем','topics')+' · ':'')+sub[1]+'</span></span></summary><div class="body hlp">'+(extra||'')+'<h3>'+t('Темы помощи','Help topics')+'</h3>'+helpListHTML()+'</div></details>';}

/* ---------------- Live bindings: every view reads the same snapshot ---------------- */
var LAMP={ov:function(){return overall().lamp;},auto:function(){return autoIndicator().lamp;},last:function(){var e=lastSwitch();return e?evKind(e).lamp:'n';},primary:function(){return reading('primary').lamp;},reserve:function(){return reading('reserve').lamp;},mon:monLamp};
var B={
  'ov.title':function(){var o=overall();return (o.icon?'<span class="ovi" aria-hidden="true">'+esc(o.icon)+'</span> ':'')+esc(o.title);},'ov.sub':function(){return esc(overall().sub);},
  'auto.text':function(){var a=autoIndicator();return (a.icon?'<span class="ovi" aria-hidden="true">'+esc(a.icon)+'</span> ':'')+esc(a.text);},'auto.sub':function(){return esc(autoDetail());},
  'last.short':function(){var e=lastSwitch();return e?esc(fmtTime(e.time)+' · '+evText(e)):t('переходов в сохранённой истории нет','no switches in the retained history');},
  'last.why':function(){var e=lastSwitch();return e?esc(evWhy(e)):'';},
  'last.time':function(){var e=lastSwitch();return e?esc(fmtTime(e.time)):'—';},'last.what':function(){var e=lastSwitch();return e?esc(evText(e)):t('переходов в сохранённой истории нет','no switches in the retained history');},
  'speed':function(){return speedHTML();},'fault':function(){return faultHTML();},'mon.text':function(){return esc(monText());},
  'manual':function(){return manualFeedback();},'check':function(){return checkBtnHTML();},'check.l':function(){return checkBtnHTML().replace('class="btn sm"','class="btn"');},
  'events':function(){return eventsHTML(HV.all?20:5,HV.filters.a,{openFirst:true});},'events20':function(){return eventsHTML(20,HV.filters.d,{openSwitch:true});},
  'tiles':function(){return statsTiles();},'live':function(){return liveLogHTML();},'monrestore':function(){return V.monitor.maintenance?'':V.monitor.key==='problem'?'<button class="btn sm" data-act="monrestore">'+t('Восстановить мониторинг','Restore monitoring')+'</button>':V.monitor.serviceOff?'<span class="small">'+esc(monitorServiceOffText())+'</span> <button class="btn sm" data-act="monrestore">'+t('Включить службу Auto','Switch the Auto service on')+'</button>':V.monitor.key!=='ok'?'<button class="btn sm" data-act="monrestore">'+t('Восстановить мониторинг','Restore monitoring')+'</button>':'';},'ready':function(){return readinessHTML(!!HV.wiz&&HV.wmode==='own');},'banner':function(){return noticesHTML()+integrityBanner()+writerBanner()+readinessBanner()+sensorBanner();},'adv.card':function(){return advCardHTML();},'sensors':function(){return sensorsHTML();},
  'badge':function(){return 'v'+esc(VER().app);},'model':function(){return esc(VER().model);},'buildline':function(){return buildLine();},
  'autochip':function(){return esc(presetName())+' · '+t('уровень','level')+' '+D().level;},
  'autoplain':function(){var d=draftFromInventory(),iv=Number(((V.st.probe_policy||{}).effective_interval))||d.interval;return t('Сейчас Auto проверяет каналы каждые '+iv+' с. Переключит '+detectorPhrase(true)+', если резерв прошёл '+d.resOk+' проверок. Не больше '+d.attempts+' переключений за '+d.window+' мин.','Auto checks both channels every '+iv+' s. It switches '+detectorPhrase(false)+' if the reserve passed '+d.resOk+' checks. No more than '+d.attempts+' switches per '+d.window+' min.');}
};
['primary','reserve'].forEach(function(r){var k=r==='primary'?'p':'r';
  B[k+'.name']=function(){return esc(chName(r));};B[k+'.role']=function(){return esc(roleName(r));};
  B[k+'.meta']=function(){var m=srvMod();return m?m.meta(r):'';};B[k+'.srvs']=function(){return serversHTML(r);};
  /* a12-66: the dead servers of every channel (srv module, read only) */
  B.deadsrv=function(){var m=srvMod();return m?m.dead():'<p class="small mute">'+t('Загрузка…','Loading…')+'</p>';};
  B.ext=function(){return extCausesHTML();};  // a12-70: «Внешние причины: проверка провайдера» (ui/ext_causes.js)
  B.acct=function(){return accountSessionsHTML();};  // a12-70: «Подключения аккаунта: занято N из M» (ui/settings.js)
  B[k+'.ms']=function(){var x=reading(r);return x.ms==null?'—':x.ms+' <small>'+t('мс','ms')+'</small>';};
  B[k+'.text']=function(){var x=reading(r);return '<span title="'+esc(x.why||'')+'">'+esc(x.code?x.text.replace(' · '+x.code,''):x.text)+'</span>'+(x.code?' <a class="code" href="#" data-act="code" data-code="'+esc(x.code)+'">'+esc(x.code)+'</a>':'');};B[k+'.age']=function(){return esc(reading(r).ageText);};
  B[k+'.tag']=function(){var s=selectedRole();if(V.d.dataUnavailable||!roleProfile(r))return '';return s===r?'<span class="chip ok">'+t('Трафик здесь','Traffic here')+'</span>':s?'<span class="chip">'+t('Ждёт в резерве','Standing by')+'</span>':'<span class="chip warn">'+t('уточняется','being confirmed')+'</span>';};
  B[k+'.pick']=function(){return V.s.server_pick===true?t('Подбор лучшего сервера: вкл.','Best server pick: on'):'';};
  B[k+'.sw']=function(){var s=selectedRole();if(s===r||!roleProfile(r))return '';var ok=switchAllowed(r)&&!MANUAL_SWITCH_PENDING,sp=speedPauseNow();return '<button class="btn sm" data-act="switch" data-role="'+r+'"'+(ok?'':' aria-disabled="true"')+(sp?' title="'+esc(t('Идёт тест скорости: переключение после его окончания','A speed test is running: switching after it ends'))+'"':'')+'>'+t('Переключить сюда','Switch here')+'</button>';};
  B[k+'.active']=function(){return selectedRole()===r&&!V.d.dataUnavailable?'ch active':'ch';};
  B[k+'.srv']=function(){return selectedRole()===r&&!V.d.dataUnavailable?'card srv active':'card srv';};
});
function paintLive(){
  if(!HV.root)return;if(typeof ovRefresh==='function')ovRefresh();  // the module status, at most every 20 s (ovRefresh paces itself)
 V=snap();if(typeof infoSnap==='function'){SNAP=null;SNAP=infoSnap();}  // the ONE snapshot of this paint (ui/info.js)
  $$('[data-b]',HV.root).forEach(function(el){var f=B[el.dataset.b];if(f){var v;try{v=f();}catch(e){v=esc(NODATA());}if(el.__hv!==v){el.__hv=v;el.innerHTML=v;}}});  // Fable a1280 M3: compared with the text written last, not with innerHTML - the browser normalises the markup, so such a part was rebuilt every second
  $$('[data-b-class]',HV.root).forEach(function(el){var f=B[el.dataset.bClass];if(f){var v=f();if(el.className!==v)el.className=v;}});
  $$('[data-lamp]',HV.root).forEach(function(el){var f=LAMP[el.dataset.lamp];if(!f)return;var c;try{c=f();}catch(e){c='n';}['g','y','r','n'].forEach(function(k){el.classList.toggle(k,k===c);});el.setAttribute('role','img');var word={g:t('зелёный','green'),y:t('жёлтый','yellow'),r:t('красный','red'),n:t('серый','grey')}[c];var tip='';if(el.dataset.lamp==='ov'){try{var o=ovLeads()?{title:ovStripText(),sub:''}:overall();word+=' — '+o.title;tip=o.title+(o.sub?' · '+o.sub:'');}catch(e){}}if(el.dataset.lamp==='auto'){try{var ai=autoIndicator(),dt=autoDetail();word+=' — '+ai.text;tip=ai.text+(dt?' · '+dt:'');}catch(e){}}if(el.dataset.hl){word=el.dataset.hl+': '+word;if(tip)el.setAttribute('title',tip);}el.setAttribute('aria-label',word);});
  var on=autoEnabled(V.light),busy=V.op==='starting'||V.op==='stopping'||V.op==='unconfirmed'||V.control.paused;
  var sig;try{sig=autoIndicator().lamp;}catch(e){sig='n';}  // owner rule 07.11.2026 (two indicators): the Auto track is the AUTO INDICATOR, not the internet light
  $$('[data-auto-switch]',HV.root).forEach(function(el){el.setAttribute('aria-checked',String(!!on));el.setAttribute('data-sig',sig);el.classList.toggle('busy',!!busy);el.setAttribute('aria-busy',busy?'true':'false');});
  var spBusy=!!(HV.speedRun||HV.busy.speed||speedPauseNow());
  $$('[data-act="speed"]',HV.root).forEach(function(el){if(spBusy){el.setAttribute('aria-disabled','true');el.setAttribute('title',t('Тест скорости уже идёт','A speed test is already running'));}else{el.removeAttribute('aria-disabled');el.removeAttribute('title');}});
  $$('.prog i[data-pct],.lhcard i[data-pct]',HV.root).forEach(function(i){if(i.style)i.style.width=Math.max(0,Math.min(100,Number(i.getAttribute('data-pct'))||0))+'%';});  // width through the CSSOM: an inline style attribute would need 'unsafe-inline'
  var probs=eventRows().filter(function(e){return evKind(e).problem&&V.now-e.time<86400;}).length;$$('[data-cnt]',HV.root).forEach(function(n){n.textContent=probs?String(probs):'';n.hidden=!probs;});
  scanFollow();
}

/* ---------------- View «Простой» (mockup A) ---------------- */
/* F1 golden grid: columns 38.2/61.8 %; status card is a golden rectangle; the traffic channel gets 61.8 %. */
/* owner 25.11: the mode in Settings - the same switch as on the card, the window of the mode and the wizard again */

/* ---------------- View «Пульт» (mockup D in F1) ---------------- */
function more(id,title,html){return '<details class="more" data-open="'+id+'"'+(HV.open[id]?' open':'')+'><summary>'+title+'</summary>'+html+'</details>';}
/* Golden grid of a tab: left 38.2 % and right 61.8 % columns; data-o gives the phone order (one column, by importance). */
function ovTab(title,b){return '<div class="panel-h"><h1 tabindex="-1">'+title+'</h1><span class="chip ok">'+t('данные модуля «Свой VPN»','«Own VPN» module data')+'</span></div><div data-b="'+b+'"></div>';}
function ovLeads(){return typeof ovShown==='function'&&ovShown()==='own';}
function srvCard(r){var k=r==='primary'?'p':'r';return '<section class="card srv" data-b-class="'+k+'.srv" data-ch="'+r+'"><h2>'+esc(roleName(r))+' · '+esc(chName(r))+'</h2><div class="f"><label for="pk-'+r+'">'+t('Подбирать лучший сервер','Pick the best server')+'</label><input class="tg" type="checkbox" id="pk-'+r+'" data-set="pick"'+(D().pick?' checked':'')+'><div class="h">'+t('Меняет сервер только когда канал простаивает. Один выключатель на оба канала.','Changes the server only while the channel is idle. One switch for both channels.')+'</div></div><div data-b="'+k+'.srvs"></div></section>';}
function tabSrv(){if(ovLeads())return ovTab(t('Серверы','Servers'),'ovsrv');return '<div class="panel-h"><h1 tabindex="-1">'+t('Серверы','Servers')+'</h1></div><div class="srvpair">'+srvCard('primary')+srvCard('reserve')+'</div>'+
 '<section class="card"><h2>'+t('Серверы, не проходящие проверку','Servers failing checks')+'</h2><div data-b="deadsrv"></div></section>'+
 '<section class="card"><h2>'+t('Подключения аккаунта VPN','VPN account connections')+hq('account-sessions')+'</h2><div data-b="acct"></div><p class="tiny mute">'+t('Лимит и число подключений других устройств задаются в «Каналы» → «Изменить пару каналов».','The limit and the connections of other devices are set in «Channels» → «Change the channel pair».')+'</p></section>'+
 '<section class="card"><h2>'+t('Внешние причины: проверка провайдера','External causes: provider check')+hq('external-causes')+'</h2><div data-b="ext"></div></section>'+
 '<section class="card spd"><div><h2>'+t('Тест скорости','Speed test')+'</h2><div data-b="speed" class="tbox"></div><div class="row"><button class="btn sm" data-act="speed" data-role="primary">'+t('Основной','Primary')+'</button><button class="btn sm" data-act="speed" data-role="reserve">'+t('Резерв','Reserve')+'</button></div></div><div>'+more('dSp',t('Параметры теста скорости','Speed test parameters'),'<div data-secid="speed">'+secBody('speed')+'</div>')+'</div></section>'+
 '<p class="small srvnote"><a href="'+esc(glVpnUrl()||'#')+'" target="_blank" rel="noopener noreferrer" data-act="glvpn">'+t('Добавить или удалить серверы — в панели GL.iNet → VPN ↗','Add or remove servers in the GL.iNet panel → VPN ↗')+'</a> <button class="btn sm" data-act="lanes">'+t('Линии','Lanes')+'</button></p>';}
/* «Загрузка по секундам» (owner 12.11.2026): read-only RPC boot_timeline (built once per boot on the router, asked at most
   once a minute here); the lines come formatted in both languages (boot_timeline.format_rows), servers by the standard line */
var BT={};
function bootTL(){var g=t('ru','en'),z=function(h){BT[g]=h;$$('[data-lazy="boot"]',HV.root).forEach(function(x){x.innerHTML=h;});},m=function(r,e){return '<p class="small mute">'+t(r,e)+'</p>';};
  if(Date.now()-(BT.t||0)<6e4&&BT[g])return BT[g];BT={t:Date.now()};
  rpcCall('boot_timeline')().then(function(r){var l=r&&r.lines&&r.lines[g];z(l&&l.length?'<pre class="hv-cmd">'+esc(l.join('\n'))+'</pre>':m('Журнал загрузки пуст.','The boot log is empty.'));},function(){BT={};z(m('Роутер не ответил.','The router did not answer.'));});
  return m('Загрузка…','Loading…');}

/* ---------------- First-run wizard (mockup C, wizard only) ---------------- */
/* owner 25.11.2026: the FIRST question of the wizard is the mode - «Свой VPN» (the HomenS.AI module runs VPN itself, GL VPN off entirely)
   or «Надстройка над GL» (GL runs the tunnels, the product Auto switches them). Each answer has its own branch, with what it does and what
   can be chosen. Nothing is accepted or confirmed for the owner in either branch. */
function wizChoice(){
  var o=function(v,ru,en,dru,den,lru,len){return '<section class="card wz-mode'+(HV.wmode===v?' cur':'')+'" data-wmode="'+v+'"><h3>'+t(ru,en)+'</h3><p class="small">'+t(dru,den)+'</p><ul class="small">'+lru.map(function(x,i){return '<li>'+t(x,len[i])+'</li>';}).join('')+'</ul>'+(v==='gl'&&AUTO_RETIRED?autoRetiredHTML():'')+'<button class="btn pri" data-act="wmode" data-v="'+v+'">'+t('Выбрать','Choose')+' ›</button></section>';};
  return '<h2>'+t('Как будет работать VPN','How VPN will work')+'</h2><p class="mute">'+t('Выберите один из двух режимов. Его можно сменить позже переключателем «Свой VPN» / «GL» в полосе состояния на «Главной» или в «Настройки › Свой VPN › Режим и мост».','Choose one of the two modes. You can change it later with the switch «Own VPN» / «GL» in the state band on «Home» or in «Settings › Own VPN › Mode and bridge».')+'</p>'+
    o('own','Свой VPN','Own VPN','Туннели WireGuard и OpenVPN ведёт сам модуль HomenS.AI. VPN в GL выключается целиком (обратимо), Auto продукта не нужен.','The HomenS.AI module runs the WireGuard and OpenVPN tunnels itself. GL VPN is switched off entirely (reversibly); the product Auto is not needed.',
      ['Серверы, ключи и вход берутся из GL один раз и хранятся в копии модуля','При отказе сервера — сначала все серверы того же канала, потом другой протокол (золотое правило)','Мост: пока идёт перебор, интернет идёт через живой туннель другого протокола','Kill switch: если не работает ничего, трафик мимо VPN не идёт','Проверено на GL.iNet MT3000 с прошивкой 4.11'],
      ['Servers, keys and the login are taken from GL once and kept in the module\'s copy','On a server failure: every server of the same channel first, then the other protocol (the golden rule)','The bridge: during the walk the internet goes through the live tunnel of the other protocol','Kill switch: when nothing works, no traffic bypasses the VPN','Verified on GL.iNet MT3000 with firmware 4.11'])+
    o('gl','Надстройка над GL','On top of GL','Туннели ведёт GL, как обычно. Продукт выбирает два канала (основной и резерв), следит за ними и переключает (Auto).','GL runs the tunnels as usual. The product picks two channels (primary and reserve), watches them and switches (Auto).',
      ['Вы выбираете основной и резервный канал из клиентов GL','Правила переключения и нагрузка на роутер настраиваются','Auto включается только вашей кнопкой после принятия условий','Отчёты в Telegram (необязательно)'],
      ['You choose the primary and the reserve channel from the GL clients','The switching rules and the router load can be set','Auto starts only with your button after you accept the terms','Telegram reports (optional)']);
}
/* a12-107: the networks the module found in GL (status.nets) with their path - shown in the wizard step «Как работает» */
function wizNets(){var s=(typeof ovSt==='function'&&ovSt())||{},l=Array.isArray(s.nets)?s.nets:[];if(!l.length)return '';
  return ' <span class="mute" data-wiz-netlist>'+t('Сейчас: ','Now: ')+esc(l.map(function(n){return (typeof infoNetName==='function'?infoNetName(n):n.name)+' — '+({vpn:t('через VPN','through VPN'),direct:t('напрямую','direct'),block:t('блокировать','block')}[n.mode]||n.mode);}).join(', '))+'.</span>';}
function wizardOwn(step){
  var names=[t('Режим','Mode'),t('Роутер','Router'),t('Как работает','How it works'),t('Надёжность','Reliability'),t('Включение','Enabling')],body='',ov=(typeof ovSt==='function'&&ovSt())||{},br=((ov.settings||{}).bridge)!=='off';
  if(HV.wbridge===undefined&&ov.settings)HV.wbridge=br;  // Fable a1279 M8: only a value the router told (else the box shows the default)
  // a12-107 usb (owner 29.11 13:02 «вкл флешки — и объяснить для чего — сразу в визарде «Надёжность»»): the value the router told, else auto
  if(HV.wusb===undefined&&ov.settings&&[0,1,2].indexOf(ov.settings.usb_logs)>=0)HV.wusb=String(ov.settings.usb_logs);
  var usbv=HV.wusb||'0',USBN={'1':['авто: флешка, если вставлена','auto: the stick when plugged in'],'0':['выключено (как раньше)','off (as before)'],'2':['только флешка (беречь память роутера)','stick only (spare the router memory)']};
  if(step===1)body='<h2>'+t('2. Проверяем роутер','2. Checking the router')+'</h2><p class="mute">'+t('«Свой VPN» работает только на проверенной плате и прошивке (сейчас GL.iNet MT3000 и GL.iNet MT6000, прошивка 4.11.0): другая плата или версия не включится (VPN-OWN-044 / VPN-OWN-045). Модель выбрать вручную нельзя.','«Own VPN» runs only on a verified board and firmware (now GL.iNet MT3000 and GL.iNet MT6000, firmware 4.11.0): another board or version will not switch on (VPN-OWN-044 / VPN-OWN-045). The model cannot be chosen by hand.')+'</p><div data-b="ready"></div>';
  if(step===2)body='<h2>'+t('3. Как работает и что можно выбрать','3. How it works and what you can choose')+'</h2>'+
    '<h3>'+t('Что делает модуль','What the module does')+'</h3><ul class="small">'+
    '<li>'+t('При включении берёт из GL серверы каждого туннеля (в порядке GL), ключи WireGuard и вход OpenVPN и дальше работает по своей копии — VPN в GL можно выключить или удалить.','On enabling it takes from GL the servers of every tunnel (in GL\'s order), the WireGuard keys and the OpenVPN login, and then runs from its own copy - GL VPN may be switched off or deleted.')+'</li>'+
    '<li>'+t('Выключает в GL всё, что ведёт VPN: клиентов, правила, сторож переключения. Защита GL (родительский контроль, блокировка по MAC, межсетевой экран) не трогается.','Switches off everything in GL that runs VPN: the clients, the rules, the switching watcher. GL protection (parental control, MAC block, firewall) is not touched.')+'</li>'+
    '<li>'+t('Держит пару каналов: основной и горячий резерв другого протокола (обычно WireGuard и OpenVPN; какой из них основной, задаётся на «Серверы и линии»). При отказе сервера сначала пробует все серверы того же канала, по одному разу, потом другой протокол.','Keeps a pair of channels: the primary and a hot reserve of the other protocol (usually WireGuard and OpenVPN; which one is the primary is set on «Servers and lines»). On a server failure it first tries every server of the same channel once, then the other protocol.')+'</li>'+
    '<li>'+t('Быстрые серверы поднимаются вверх списка, медленные опускаются (таблица скорости обновляется после каждой попытки). Не больше 6 входов OpenVPN за 10 минут — так NordVPN не отказывает.','Fast servers move up the list, slow ones down (the speed table is updated after every attempt). At most 6 OpenVPN logins per 10 minutes - so NordVPN does not refuse.')+'</li>'+
    '<li>'+t('Kill switch: пока не работает ни один туннель, трафик LAN мимо VPN не идёт.','Kill switch: while no tunnel works, no LAN traffic goes past the VPN.')+'</li>'+
    '<li data-wiz-nets>'+t('Все сети роутера со стороны LAN (LAN, гостевая сеть, IoT, клиенты VPN-сервера роутера) по умолчанию идут через VPN модуля с тем же Kill Switch и DNS; сеть, которую включат в GL позже, модуль подхватит сам. Путь каждой сети (через VPN, напрямую, блокировать) — в «Настройки › Свой VPN › Режим и мост».','Every LAN-side network of the router (the LAN, the guest network, IoT, the clients of the router VPN server) goes through the module VPN by default, with the same Kill Switch and DNS; a network switched on in GL later is taken by the module itself. The path of every network (through VPN, direct, block) is in «Settings › Own VPN › Mode and bridge».')+wizNets()+'</li></ul>'+
    '<h3>'+t('Что можно выбрать','What you can choose')+'</h3>'+
    '<label class="row rowtop10"><input type="checkbox" class="mt4" data-act="wbridge"'+(HV.wbridge!==false?' checked':'')+'> <span class="small"><b>'+t('Мост через резерв другого протокола','Bridge through the reserve of the other protocol')+'</b> — '+t('пока перебираются серверы упавшего канала, интернет идёт через живой туннель другого протокола (рекомендуется; без моста интернета нет весь перебор: около 11 с на сервер WireGuard и около 2 минут на сервер OpenVPN).','while the servers of a failed channel are tried, the internet goes through the live tunnel of the other protocol (recommended; without it there is no internet for the whole walk: about 11 s per WireGuard server and about 2 minutes per OpenVPN server).')+'</span></label>'+setCodes(bridgeEstHTML(HV.wbridge!==false))+  // a12-111: the time without internet per position (the box's own position)
    
    '<p class="small mute">'+t('Порядок серверов («сначала самые быстрые» или «по списку GL») и возврат на основной канал после аварии берутся из общих настроек продукта: возврат — «Настройки › Свой VPN › Режим и мост», порядок — «Серверы и линии» › «Порядок». Значения по умолчанию проверены на стенде.','The server order («fastest first» or «by the GL list») and the return to the primary after a failure come from the common product settings: the return - «Settings › Own VPN › Mode and bridge», the order - «Servers and lines» › «Order». The defaults were verified on the stand.')+'</p>';
  if(step===3)body='<h2>'+t('4. Надёжность: журналы на USB-флешку','4. Reliability: logs on a USB stick')+'</h2>'+
    '<p class="small" data-wiz-usb-why>'+esc(t('Внутренняя флеш-память роутера изнашивается от частой записи, а обрыв питания во время записи может её повредить (тогда настройки роутера становятся «только для чтения»). С USB-флешкой журнал событий, длинная история переходов и диагностика пишутся на флешку, а во внутренней памяти остаётся только небольшое важное состояние: режим, копия GL, серверы, настройки и ключи — они нужны при загрузке, поэтому на флешку не попадают никогда. Флешку можно вынуть в любой момент: модуль сразу вернётся к прежней записи, VPN не прерывается.',"The router's internal flash wears with frequent writes, and a power cut during a write can damage it (then the router's settings become «read-only»). With a USB stick the event log, the long transition history and the diagnostics are written to the stick, while the internal memory keeps only the small important state: the mode, the GL copy, the servers, the settings and the keys - the boot needs them, so they never go to the stick. The stick can be pulled out at any moment: the module goes back to the previous writing at once, VPN keeps working."))+'</p>'+
    '<div class="small" data-wiz-usb role="radiogroup" aria-label="'+t('Журналы на USB-флешку','Logs on a USB stick')+'">'+['0','1','2'].map(function(v){return '<label class="row rowtop10"><input type="radio" name="wusb" data-act="wusb" data-v="'+v+'"'+(usbv===v?' checked':'')+'> <span>'+t(USBN[v][0],USBN[v][1])+'</span></label>';}).join('')+'</div>'+
    '<p class="small mute">'+t('По умолчанию выключено: всё остаётся в роутере как раньше, на флешку ничего не пишется. «Авто» — флешка берётся сама, когда вставлена и принимает запись; нет флешки — всё как раньше. «Только флешка» — без флешки дополнительная история хранится только в RAM.','Off by default: everything stays on the router as before, nothing is written to a stick. «Auto» - the stick is taken by itself when it is plugged in and takes writes; no stick - everything as before. «Stick only» - without a stick the extra history is kept only in RAM.')+'</p>'+
    '<p class="small" data-wiz-usb-fmt>'+esc(t('Рекомендуем exFAT (читается в Windows, macOS и Linux): один раздел, разметка MBR, свободно не меньше 20 МБ. Подходят и FAT32, ext4, NTFS; рабочую флешку форматировать заново не нужно. Папка на флешке: HomenSAI/<имя роутера> (имя роутера видно на флешке).','We recommend exFAT (read by Windows, macOS and Linux): one partition, MBR, at least 20 MB free. FAT32, ext4 and NTFS work too; no need to reformat a working stick. The folder on the stick: HomenSAI/<router name> (the router name is visible on the stick).'))+'</p>'+
    '<p class="note small" data-wiz-usb-now>'+esc(typeof logsWhere==='function'?logsWhere():t('Журналы: внутренняя память','Logs: internal memory'))+'</p>'+
    '<p class="small"><a href="#" data-act="help" data-h="own-usb-logs">'+t('Подробнее: как проверить, что будет, если флешку вынуть','More: how to check, what happens when the stick is pulled out')+'</a></p>';
  if(step===4)body='<h2>'+t('5. Включение','5. Enabling')+'</h2><dl class="kv mb10"><dt>'+t('Режим','Mode')+'</dt><dd>'+t('Свой VPN','Own VPN')+'</dd><dt>'+t('Мост','Bridge')+'</dt><dd>'+(HV.wbridge!==false?t('вкл.','on'):t('выкл.','off'))+'</dd><dt>'+t('Журналы на USB-флешку','Logs on a USB stick')+'</dt><dd data-wiz-usb-sum>'+t(USBN[usbv][0],USBN[usbv][1])+'</dd><dt>Auto</dt><dd>'+t('не используется (никогда не работает вместе с «Своим VPN»)','not used (never runs together with «Own VPN»)')+'</dd></dl>'+
    '<p class="note">'+t('Следующее окно покажет предупреждение. Режим включится только после того, как вы сами его прочитаете и подтвердите, и нажмёте «Включить «Свой VPN»». Вернуть всё в GL можно в любой момент переключателем «GL».','The next window shows the warning. The mode switches on only after you read and confirm it yourself and press «Enable «Own VPN»». Everything goes back to GL at any time with the «GL» switch.')+'</p>';
  var nav='<div class="nav"><button class="btn" data-act="wprev">‹ '+t('Назад','Back')+'</button>'+(step<4?'<button class="btn pri" data-act="wnext">'+t('Далее','Next')+' ›</button>':'<span class="row"><button class="btn" data-act="wownsave">'+t('Сохранить без включения','Save without enabling')+'</button><button class="btn ok" data-act="wownstart">'+t('Перейти к включению','Go to enabling')+'</button></span>')+'</div>';
  var exit='<div class="wz-exit"><button class="btn" data-act="wskip">'+t('Пропустить — открыть интерфейс','Skip — open the interface')+'</button></div>';
  return '<div class="wiz" data-g="wizard" data-wiz-branch="own"><div class="wz-side"><p class="wz-lead mute">'+t('Первая настройка · «Свой VPN»','First setup · «Own VPN»')+'</p><ol class="steps">'+names.map(function(n,i){var k=i;return '<li class="'+(k<step?'done':k===step?'cur':'')+'"'+(k===step?' aria-current="step"':'')+'>'+(i+1)+' <span>'+n+'</span></li>';}).join('')+'</ol></div><section class="card wz-main">'+body+nav+exit+'</section></div>';
}
/* «Свой VPN» branch end: the first run is marked done (setup_onboarding_skip - nothing of Auto changes), the bridge is saved in the module
   (ownvpn set:bridge), then (start) the own VPN window opens with its warning: the owner confirms and enables himself */
function wizardOwnFinish(start){
  if(HV.busy.wiz)return;HV.busy.wiz=true;
  var mark=onboardingComplete(HV.inv)?Promise.resolve():rpcCall('setup_onboarding_skip')().then(function(){return reloadInventory();},function(){});
  var bad=null;
  mark.then(function(){if(HV.wbridge===undefined)return;return rpcCall('ownvpn',['action','version'])('set:bridge',HV.wbridge?1:0).then(function(r){if(!r||r.done!==true)bad=(r&&r.code)||'AUTO-CONTROL-UNVERIFIED';},function(){bad='AUTO-CONTROL-UNVERIFIED';});})
    // a12-107 usb: the choice of the step «Надёжность» (only when the owner chose one: an untouched step sends nothing - the module keeps auto)
    .then(function(){if(HV.wusb===undefined||bad)return;return rpcCall('ownvpn',['action','version'])('set:usb_logs',Number(HV.wusb)).then(function(r){if(!r||r.done!==true)bad=(r&&r.code)||'AUTO-CONTROL-UNVERIFIED';},function(){bad='AUTO-CONTROL-UNVERIFIED';});})
    .then(function(){HV.busy.wiz=false;go(function(){HV.wiz=false;HV.wmode=null;});setHash();
      if(bad)return failModal(t('Настройка моста или журналов не сохранена','The bridge or logs setting was not saved'),bad);
      if(start)lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV);else toast(t('Сохранено. «Свой VPN» не включён; включить можно переключателем «Свой VPN» на «Главной».','Saved. «Own VPN» is not enabled; enable it with the «Own VPN» switch on «Home».'));});
}
function wizTerms(){
  return '<div class="wiz" data-g="wizard" data-wiz-branch="terms"><div class="wz-side"><p class="wz-lead mute">'+t('Первая настройка','First setup')+'</p><ol class="steps"><li class="cur" aria-current="step">1 <span>'+t('Условия','Terms')+'</span></li><li>2 <span>'+t('Режим','Mode')+'</span></li></ol></div><section class="card wz-main">'+
    '<h2>'+t('Условия использования','Terms of use')+'</h2><p class="mute">'+t('Сначала прочитайте и примите условия: без них ни «Свой VPN», ни Auto не включатся. Галочки ставите только вы.','First read and accept the terms: without them neither «Own VPN» nor Auto is switched on. Only you tick the boxes.')+'</p>'+
    '<div class="terms-box">'+termsText()+'</div>'+termsChecks('w')+
    '<div class="nav"><span></span><button class="btn ok" data-act="wterms" id="wterms" disabled>'+t('Принять условия и продолжить','Accept the terms and continue')+' ›</button></div>'+
    '<div class="wz-exit"><button class="btn" data-act="wskip">'+t('Пропустить — открыть интерфейс','Skip — open the interface')+'</button><p class="tiny mute">'+t('Условия не будут приняты за вас.','The terms are not accepted for you.')+'</p></div></section></div>';
}
function wizard(){
  if(!HV.wmode&&!V.terms)return wizTerms();  // owner 25.11: the terms first, then the mode
  if(!HV.wmode)return '<div class="wiz" data-g="wizard" data-wiz-branch="choice"><div class="wz-side"><p class="wz-lead mute">'+t('Первая настройка','First setup')+'</p><ol class="steps"><li class="cur" aria-current="step">1 <span>'+t('Режим','Mode')+'</span></li></ol></div><section class="card wz-main">'+wizChoice()+'<div class="wz-exit"><button class="btn" data-act="wskip">'+t('Пропустить — открыть интерфейс','Skip — open the interface')+'</button></div></section></div>';
  if(HV.wmode==='own')return wizardOwn(HV.step);
  var names=[t('Роутер','Router'),t('Каналы','Channels'),t('Поведение','Behaviour'),t('Условия и запуск','Terms and start')],body='',d=D(),step=HV.step,running=step===4&&needsStop();
  if(step===1)body='<h2>'+t('1. Проверяем роутер','1. Checking the router')+'</h2><p class="mute">'+t('Модель и нужные части определяются автоматически. Выбрать модель вручную нельзя — проверки готовности обязательны.','The model and required parts are detected automatically. A model cannot be chosen by hand — readiness checks are mandatory.')+'</p><div data-b="ready"></div>';
  if(step===2){var rows=pairChoices();body='<h2>'+t('2. Выберите два канала','2. Choose two channels')+'</h2><p class="mute">'+(rows.length?t('Основной используется всегда, резерв — при сбое.','Primary is used always, reserve on a failure.'):t('VPN-клиенты не найдены.','No VPN clients found.'))+'</p>'+recoIf()+'<div class="prof">'+(rows.length?rows.map(function(p){var jp=joinedProfile(p),x=readingOf(jp,pairKeyOf(p));return '<div><i class="lamp '+x.lamp+'"></i><b class="fx1">'+esc(profileName(jp))+'</b><span class="small mute">'+(p.protocol==='wireguard'?'WireGuard':'OpenVPN')+' · '+esc(x.text)+(x.ms!=null?' · '+x.ms+' '+t('мс','ms'):'')+'</span></div>';}).join(''):'<div><i class="lamp n"></i><b class="fx1">'+t('Подходящих VPN-клиентов нет','No suitable VPN clients')+'</b></div>')+'</div><div class="mt10">'+fSel('pairP',t('Основной','Primary'),pairOptions())+fSel('pairR',t('Резерв','Reserve'),pairOptions())+'</div><p class="small">'+(VER().gl?'<a href="'+esc(glVpnUrl()||'#')+'" target="_blank" rel="noopener noreferrer" data-act="glvpn">'+t('Нет нужного? Добавьте профиль в GL.iNet → VPN ↗','Missing one? Add a profile in GL.iNet → VPN ↗')+'</a>':'')+'</p>'+(rows.length?'':recoEmpty());}
  if(step===3)body='<h2>'+t('3. Как переключать','3. How to switch')+'</h2><p class="mute">'+t('Значения по умолчанию можно оставить: они проверены тестами и на тестовом роутере MT3000, но не в каждой сети.','You can keep the defaults: they are checked by tests and on the MT3000 test router, but not in every network.')+'</p>'+wizOnce(noSave(secBody('rules')))+'<hr class="sep"><h3>'+t('Нагрузка на роутер','Router load')+'</h3>'+wizOnce(noSave(secBody('load')))+'<hr class="sep"><h3>'+t('Telegram (необязательно)','Telegram (optional)')+'</h3>'+fTog('tg',t('Присылать отчёты о переходах','Send switch reports'))+(d.tg?fTxt('tgToken',t('Токен бота','Bot token'),(HV.inv.settings||{}).telegram_configured?'••••••••':'123456:ABC…','','password'):'')+fTxt('tgChat',t('Получатель','Recipient'),t('@channel или Chat ID','@channel or Chat ID'));
  if(step===4)body='<h2>'+t('4. Условия и запуск','4. Terms and start')+'</h2><dl class="kv mb10"><dt>'+t('Основной','Primary')+'</dt><dd>'+esc(nameOf(d.pairP))+'</dd><dt>'+t('Резерв','Reserve')+'</dt><dd>'+esc(nameOf(d.pairR))+'</dd><dt>'+t('Переключение','Switching')+'</dt><dd>'+esc(presetName())+'</dd><dt>'+t('Нагрузка','Load')+'</dt><dd>'+esc(levelText())+'</dd><dt>Telegram</dt><dd>'+(d.tg?t('вкл.','on'):t('выкл.','off'))+'</dd></dl>'+
    (running?'<p class="note warn" data-wiz-running>'+t('Auto работает — настройки меняются после Stop. Откройте интерфейс; остановить Auto можно там.','Auto is running — settings change after Stop. Open the interface; you can stop Auto there.')+'</p>':(V.terms?'<p class="note">'+t('Условия уже приняты вами (версия '+TERMS_VERSION+').','Terms already accepted by you (version '+TERMS_VERSION+').')+'</p>':'<div class="terms-box">'+termsText()+'</div>'+termsChecks('w'))+
    (VER().plain?'':AUTO_RETIRED?autoRetiredHTML('small')+'<p class="tiny mute">'+t('«Сохранить без запуска» сохранит выбранное; VPN ведёт GL.','"Save without starting" keeps your choices; GL runs VPN.')+'</p>':'<p class="tiny mute">'+t('Auto включится только по кнопке ниже. «Сохранить без запуска» оставит Auto выключенным.','Auto turns on only with the button below. "Save without starting" leaves Auto off.')+'</p>'));
  var nav='<div class="nav"><button class="btn" data-act="wprev">‹ '+t('Назад','Back')+'</button>'+(step<4?'<button class="btn pri" data-act="wnext">'+t('Далее','Next')+' ›</button>':running?'<span></span>':'<span class="row"><button class="btn" data-act="wsave">'+t('Сохранить без запуска','Save without starting')+'</button>'+(VER().plain?'':AUTO_RETIRED?'<button class="btn ok" data-act="wstart" id="wstart-off" disabled data-auto-retired-btn>'+t('Включить Auto','Turn Auto on')+'</button>':'<button class="btn ok" data-act="wstart" id="wstart"'+(V.terms?'':' disabled')+'>'+(V.terms?t('Включить Auto','Turn Auto on'):t('Принять условия и включить Auto','Accept terms and turn Auto on'))+'</button>')+'</span>')+'</div>';
  var exit='<div class="wz-exit"><button class="btn" data-act="wskip">'+t('Пропустить — открыть интерфейс','Skip — open the interface')+'</button><p class="tiny mute">'+(onboardingComplete(HV.inv)?t('Мастер закроется без изменений.','The wizard closes without changes.'):t('Настройки останутся текущими или по умолчанию. Auto не включится, условия не будут приняты за вас.','The current or default settings stay. Auto is not started and the terms are not accepted for you.'))+'</p></div>';
  return '<div class="wiz" data-g="wizard"><div class="wz-side"><p class="wz-lead mute">'+t('Первая настройка · около 2 минут','First setup · about 2 minutes')+'</p><ol class="steps"><li class="done" data-wiz-mode="gl">✓ <span>'+t('Режим: GL','Mode: GL')+'</span><i class="vh"> — '+t('выполнен','done')+'</i></li>'+names.map(function(n,i){return '<li class="'+(i+1<step?'done':i+1===step?'cur':'')+'"'+(i+1===step?' aria-current="step"':'')+'>'+(i+1)+' <span>'+n+'</span>'+(i+1<step?'<i class="vh"> — '+t('выполнен','done')+'</i>':'')+'</li>';}).join('')+'</ol>'+(onboardingComplete(HV.inv)?'<p class="small"><a href="#" data-act="wclose">'+t('Закрыть мастер без изменений','Close the wizard without changes')+'</a></p>':'')+'</div><section class="card wz-main">'+body+nav+exit+'</section></div>';
}
function noSave(h){return h.replace(/<div class="savebar">[\s\S]*?<\/div>/g,'');}
function nameOf(id){var p=((HV.inv||{}).profiles||[]).filter(function(x){return x.id===id;})[0];return p?profileName(p):'—';}
function onboardingDraft(){
  var d=D(),s=HV.inv.settings||{},n=function(v,x){return Number.isFinite(Number(v))&&v!==''&&v!=null?Number(v):x;};
  return {system:{defer_pair:false,source:d.pairP,target:d.pairR,duration:n(s.native_duration,10),session_loss:d.allowDrop===true,servers:serversRows()},
    monitor:{interval:Number(d.interval),checkpoint:n(s.checkpoint,900),probe_limit:Math.min(32,n(s.probe_limit,16)),planning_enabled:s.plan_enabled===true,live_log_limit:n(s.live_log_limit,2000),history_days:n(s.history_days,7)},
    recovery:{failures:Number(d.fails),successes:Number(d.resOk),cooldown:Number(d.cooldown),min_dwell:Number(d.dwell),primary_successes:Number(d.retOk),primary_stable:Number(d.stab),attempt_limit:Number(d.attempts),attempt_window:Number(d.window),rescue_stable:Number(d.rescue),return_policy:d.returnPolicy,priority_member:d.priorityMember==='reserve'?'reserve':'primary'},
    speed:{enabled:s.speed_enabled===true,auto_new:s.speed_auto_new===true,budget_mib:n(s.speed_budget_mib,8),duration:n(s.speed_duration,5),streams:n(s.speed_streams,2),daily_mib:n(s.speed_daily_mib,128),busy_mbps:n(s.speed_busy_mbps,2)},
    telegram:d.tg||String(d.tgToken||'').trim()?{configure:true,token:String(d.tgToken||'').trim(),chat:tgChatClean(d.tgChat),enabled:d.tg===true,interval:n(s.telegram_interval,60),schedule:s.telegram_schedule==='daily'?'daily':'interval',hour:n(s.telegram_hour,7),weekly:s.telegram_weekly!==false,monthly:s.telegram_monthly!==false,items:s.telegram_items||TG_PRESETS.maximum.join(','),layout:s.telegram_layout||'compact'}:{configure:false},
    appearance:{language:locale==='en'?'en':'ru',theme:HV.theme,design:'b',router_model:'auto'}};
}
/* The exit of the wizard (owner 04.11.2026): always there, with Auto running or stopped. It only marks the first run as
   done (rpc setup_onboarding_skip); it never starts Auto or accepts the terms. A refused mark never keeps the person in. */
function wizardSkip(){
  if(HV.busy.wiz)return Promise.resolve(false);
  var leave=function(msg){go(function(){HV.wiz=false;});setHash();if(msg)toast(msg);return true;};
  HV.wizPend={};  // a12-108: «Пропустить» drops the toggles changed in the wizard (nothing of them was written)
  if(onboardingComplete(HV.inv))return Promise.resolve(leave());
  HV.busy.wiz=true;
  return rpcCall('setup_onboarding_skip')().then(function(r){if(!(r&&(r.saved===true||r.pending)))throw {code:r&&r.code};return reloadInventory();})
    .then(function(){snapshotDraft();return leave(t('Интерфейс открыт. Настройки остались как были; Auto не менялся.','The interface is open. Settings stayed as they were; Auto was not changed.'));})
    .catch(function(e){var c=e&&codeOk(e.code)?e.code:'SETUP-SAVE-UNCONFIRMED';return leave(t('Интерфейс открыт, но отметка не сохранилась ('+c+'): мастер может появиться снова.','The interface is open, but the mark was not saved ('+c+'): the wizard may appear again.'));})
    .finally(function(){HV.busy.wiz=false;});
}
/* E-2: a lost or pending save: re-read until it shows (F-35) */
function wizConfirm(p,n){if(n===36)toast(t('Сохраняем… проверяем роутер','Saving… checking the router'));
  return new Promise(function(ok){setTimeout(ok,HV.waitMs||5000);}).then(reloadInventory).then(function(i){var s=i.settings||{};
    if(onboardingComplete(i)&&s.plan_source===p.system.source&&s.plan_target===p.system.target)return;
    if(n>1)return wizConfirm(p,n-1);throw {code:'ONBOARDING-SAVE-UNCONFIRMED'};});}
/* The wizard opens by itself only on a really unconfigured router: never over a running Auto or an existing pair. */
function wizardNeeded(){
  if(HV.inv.error||onboardingComplete(HV.inv))return false;
  V=snap();var s=HV.inv.settings||{};
  return !(autoOn()||V.d.enabled||(s.plan_source&&s.plan_target)||(s.plan_source_tunnel&&s.plan_target_tunnel));
}
/* O2: Telegram follows the page language */
function appearanceLanguage(lang){var s=(HV.inv&&HV.inv.settings)||{};if(s.appearance_language===lang||(lang!=='ru'&&lang!=='en'))return Promise.resolve(false);
  return rpcCall('setup_appearance',['language'])(lang).then(function(r){if(r&&r.saved===true){s.appearance_language=lang;return true;}return false;},function(){return false;});}
/* a12-108 (owner 29.11 ~19:54; UI audit -107: the GL wizard's step 3 said «сохраняется сразу», but its toggles were written before the
   final save and stayed after «Пропустить»): inside the wizard a «saved at once» toggle only goes into HV.wizPend; the final save of
   step 4 writes them (through the save queue, after the onboarding save), «Пропустить» drops them; the step's texts say so. */
function saveOrWiz(k,v){if(HV.wiz){HV.wizPend=HV.wizPend||{};HV.wizPend[k]=v;return Promise.resolve(true);}return saveImmediate(k,v);}
function wizPendFlush(){var p=HV.wizPend||{};HV.wizPend={};return Promise.all(Object.keys(p).map(function(k){return saveImmediate(k,p[k]);}));}
function wizOnce(h){return String(h).split('Сохраняется сразу.').join('Сохраняется только кнопкой сохранения на шаге 4 мастера.')
  .split('Saved at once.').join('Saved only by the save button of step 4 of the wizard.');}
function wizardSave(start){
  if(HV.busy.wiz)return Promise.resolve(false);var d=D();
  if(!d.pairP||!d.pairR||d.pairP===d.pairR){HV.step=2;render();needTwo();return Promise.resolve(false);}
  HV.busy.wiz=true;var p=onboardingDraft(),pp=((HV.st||{}).probe_policy||{}),keys=['system','monitor','recovery','speed','telegram','appearance'];
  if(Number(d.level)!==Number(pp.level)||(d.boost===true)!==(pp.boost_enabled!==false)){p.probe={level:Number(d.level),boost:d.level<=2?true:d.boost===true};keys.push('probe');}
  return rpcCall('setup_onboarding',keys).apply(null,keys.map(function(k){return p[k];})).then(function(r){
    if(r&&r.pending)return wizConfirm(p,36);
    if(!(r&&r.saved===true&&r.onboarding_complete===true&&r.onboarding_version===1))throw {code:(r&&r.code)||'ONBOARDING-SAVE-FAILED'};
  },function(){return wizConfirm(p,36);}).then(function(){return reloadInventory();}).then(function(){snapshotDraft();wizPendFlush();return true;})
    .catch(function(e){failModal(t('Настройки не сохранены','Settings not saved'),e&&codeOk(e.code)?e.code:'ONBOARDING-SAVE-UNCONFIRMED');return false;}).finally(function(){HV.busy.wiz=false;});
}

/* ---------------- Render ---------------- */
function render(){
  if(!HV.root)return;viewNorm();V=snap();SNAP=null;if(typeof ovRefresh==='function')ovRefresh();SNAP=infoSnap();
  var y=window.pageYOffset||0,focus=document.activeElement&&HV.root.contains(document.activeElement)?document.activeElement.id:null;
  HV.root.className='hvx v-'+(HV.wiz?'wizard':HV.view);
  if(HV.theme==='system')HV.root.removeAttribute('data-theme');else HV.root.setAttribute('data-theme',HV.theme);
  HV.root.setAttribute('lang',locale);
  /* owner 26.11 (decision 26): one header per view (Ф-5 / Ф-1) with the 5-item menu; the wizard keeps the brand, the tools and its own exit */
  var hdr=HV.wiz?'<header class="hdr sh"><div class="wrap shtop">'+brandHTML()+'<span class="fx1"></span>'+hdrLampsHTML()+'<span class="shtools">'+toolsHTML()+'</span></div></header>':shellHeader(),main;
  if(HV.wiz)main='<main><div class="wrap">'+wizard()+'</div></main>';
  else if(HV.help)main=helpHost();
  else main='<main><div class="wrap">'+pageMain()+'</div></main>';
  if(!HV.wiz)hdr+='<div data-b="neuro.panel" id="nrpanel"></div>';  // a13-158: the panel «Нейро» (ui/neuro.js; empty = closed)
  if(!HV.wiz)hdr+='<div data-b="news.line"></div>';  // a12-110: the news line right under the header (ui/news.js; empty = no line)
  HV.root.innerHTML=hdr+main+footerHTML()+topHTML();
  if(!HV.wiz&&(HV.page==='settings'||HV.page==='exp')&&HV.open['fold-exp'])expMount();
  var cs=$$('.wacc',HV.root),b=$('#wstart',HV.root)||$('#wterms',HV.root);if(cs.length&&b)cs.forEach(function(c){c.onchange=function(){b.disabled=!cs.every(function(x){return x.checked;});};});
  paintLive();recoFill();lwiFill();if(typeof svMount==='function')svMount();if(LAZY_HELP.api&&LAZY_HELP.api.page)LAZY_HELP.api.page.paint(HV.root);
  if($('[data-help-list]',HV.root)&&HV.open['sec-help'])fillHelpLists();
  if(focus){var f=document.getElementById(focus);if(f)f.focus();}
  window.scrollTo(0,y);topUpdate();luciTop();
}
/* a12-110 T1 (owner screenshots 16/17): the page header is sticky, but LuCI keeps its own dark bar FIXED over the top of the window - the
   header slid under it. The height of LuCI's fixed / sticky top bar (measured; 0 outside LuCI) becomes --hv-top, the offset of every sticky
   top part of the page (.hdr, the help tree, the full-screen servers page) */
function luciTop(){try{if(!HV.root||!HV.root.style||typeof document==='undefined'||!document.querySelectorAll||typeof getComputedStyle!=='function')return;
  var L=document.querySelectorAll('header,.navbar,.navbar-fixed-top,#header,body>.header,[data-emu-luci-bar]'),h=0,i,r,cs;
  for(i=0;i<L.length;i++){if(HV.root.contains(L[i]))continue;cs=getComputedStyle(L[i]);if(!/fixed|sticky/.test(cs.position))continue;r=L[i].getBoundingClientRect();
    if(r.height>0&&r.height<200&&r.top<=1&&r.bottom>h)h=Math.round(r.bottom);}
  HV.root.style.setProperty('--hv-top',h+'px');}catch(e){}}
var LUCI_TOP_ON=false;function luciTopWatch(){if(LUCI_TOP_ON||typeof window==='undefined'||!window.addEventListener)return;LUCI_TOP_ON=true;window.addEventListener('resize',luciTop,{passive:true});}
/* the two views of decision 26 (Ф-5 main, Ф-1); a page name of the old menu (8 tabs, help links of the optional module) -> the new page */
var OLD_PAGE={own:'home',ch:'home',auto:'settings',srv:'servers',log:'log',set:'settings',sys:'settings',exp:'settings',home:'home',settings:'settings'};
function viewNorm(){
  if(HV.view==='console'&&HV.tab)HV.page=OLD_PAGE[HV.tab]||'home';
  if(HV.view!=='f1'&&HV.view!=='f5')HV.view=store.get(VIEW_KEY,'f5')==='f1'?'f1':'f5';
  if(['home','panel','stats','servers','settings','log','help','exp'].indexOf(HV.page)<0)HV.page=OLD_PAGE[HV.page]||'home';
  if(HV.page==='servers'){HV.page='settings';if(HV.sset!=='rules')HV.sset='servers';}  // a12-83: one page, inside the settings
  HV.tab=null;
}
/* Top button («Наверх»): one in every view, repainted with the page; shown after more than one screen of scrolling by the single scroll listener of boot(). */
function topHTML(){var l=t('Наверх','Back to top');return '<button type="button" class="totop" data-act="top" aria-label="'+l+'" title="'+l+'" hidden><span aria-hidden="true">↑</span></button>';}
function topUpdate(){var b=HV.root&&$('.totop',HV.root);if(b)b.hidden=!((window.pageYOffset||0)>(window.innerHeight||600))||!!$('.modal-bg',HV.root);}
function toTop(){var m=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)');window.scrollTo({top:0,behavior:m&&m.matches?'auto':'smooth'});var h=$('h1',HV.root);if(h&&h.focus)try{h.focus({preventScroll:true});}catch(e){}}
function go(fn){$$('.modal-bg',HV.root).forEach(function(m){m.remove();});HV.help=null;fn();render();window.scrollTo(0,0);var h=$('h1',HV.root);if(h&&h.focus)try{h.focus({preventScroll:true});}catch(e){}}
function setHash(){try{history.replaceState(null,'',window.location.pathname+window.location.search+'#'+(HV.help?'help'+(HV.help.r?'/'+HV.help.r:''):HV.page==='settings'&&typeof ssetCur==='function'?'settings/'+ssetCur():HV.page));}catch(e){}}

/* ---------------- Events ---------------- */
function onClick(e){var a=e.target.closest('[data-act]');if(!a||!HV.root.contains(a))return;var act=a.dataset.act;
  if(/^hp/.test(act)){e.preventDefault();if(LAZY_HELP.api)LAZY_HELP.api.page.act(act,a,e);return;}
  if(/^adv/.test(act)){e.preventDefault();if(a.disabled||a.getAttribute('aria-disabled')==='true')return;advClick(act,a);return;}
  if(act==='keyaccept'){keyAccept(a);return;}
  if(act==='recper'){ADV.per=a.dataset.p;$$('[data-lazy="rec"]',HV.root).forEach(function(z){if(z.innerHTML)z.innerHTML=recStatsHTML();});return;}
  if(act==='owncheck'){e.preventDefault();if(typeof shOwnCheck==='function')shOwnCheck(e.target.closest('button'));return;}  // a12-117
  if(act==='ownpick'){e.preventDefault();if(typeof shOwnPickDlg==='function')shOwnPickDlg();return;}  // a12-117
  if(/^jfull-/.test(act)&&typeof jfAct==='function'){e.preventDefault();if(jfAct(act,a))return;}  // a12-119: the full journal
  if(act==='vcell'){e.preventDefault();if(typeof shVcell==='function')shVcell(a.dataset.k);return;}  // a13-124: a cell of the table «provider x protocol»
  if(act==='vundo'){e.preventDefault();if(typeof shVundo==='function')shVundo();return;}
  if(act==='vbad'){e.preventDefault();if(typeof shVbad==='function')shVbad(a.dataset.k);return;}  // a13-126: the red card of an unavailable variant
  if(act==='vsave'){e.preventDefault();if(typeof shVordSave==='function')shVordSave(a);return;}  // a13-122: the order of the four variants (op variants)
  if(act==='vprefer'){e.preventDefault();if(typeof shVariantPrefer==='function')shVariantPrefer(a.dataset.prov,a.dataset.on==='1',a);return;}  // a13-120: «Предпочитать» (op provider_prefer)
  if(act==='vgo'){e.preventDefault();if(typeof shGoNow==='function')shGoNow(a.dataset.tun,a.dataset.proto,a);return;}  // a13-123: «Перейти сюда сейчас» on a variant
  if(act==='vfirst'){e.preventDefault();if(typeof shVariantFirst==='function')shVariantFirst(a.dataset.prov,a.dataset.proto,a);return;}  // a13-119: «Сделать первым» (op variant_first)
  if(act==='transreset'){e.preventDefault();if(typeof shTransReset==='function')shTransReset();return;}  // a12-119: «Сбросить» in the transitions section
  if(act==='picknow'){e.preventDefault();if(typeof shPickNow==='function')shPickNow(a.dataset.tun);return;}  // a12-114: «Переключиться сюда» with the chosen server (ui/shell.js)
  if(act==='indgo'){e.preventDefault();indGo(a.dataset.i);return;}  // a12-111 rc2: an indicator of «Режимы и настройки» (ui/indicators.js)
  if(act==='gokeys'){e.preventDefault();go(function(){HV.page='settings';HV.open['sec-system']=true;ssetOpen('sec-system');});setHash();return;}
  var H={
    lang:function(){locale=locale==='ru'?'en':'ru';store.set(LANG_KEY,locale);appearanceLanguage(locale);render();},
    theme:function(){HV.theme={system:'light',light:'dark',dark:'system'}[HV.theme];store.set(THEME_KEY,HV.theme);D().theme=HV.theme;render();},
    view:function(){HV.view=a.dataset.v==='f1'?'f1':'f5';store.set(VIEW_KEY,HV.view);go(function(){});setHash();},
    page:function(){go(function(){HV.page=a.dataset.p;if(HV.page==='servers'){HV.page='settings';HV.sset='servers';}else if(HV.page==='settings'&&(HV.sset==='servers'||HV.sset==='rules'))HV.sset=null;});setHash();},
    sset:function(){e.preventDefault();go(function(){HV.page='settings';HV.sset=a.dataset.v;});setHash();},setlang:function(){var v=a.dataset.v==='en'?'en':'ru';if(v!==locale){locale=v;store.set(LANG_KEY,locale);appearanceLanguage(locale);render();}},
    setsave:function(){setSave(a.dataset.id);},setundo:function(){setUndo(a.dataset.id);},sethelp:function(){var k='sh-'+a.dataset.id;HV.open[k]=!HV.open[k];var h=$('[data-help-of="'+a.dataset.id+'"]',HV.root);if(h)h.hidden=!HV.open[k];a.setAttribute('aria-expanded',String(!!HV.open[k]));},
    lhview:function(){lhSetView(a.dataset.v);},lhgo:function(){lhGo(a.dataset.l);},lhonoff:function(){lhOnOff(a.dataset.l,a.dataset.on==='1');},  // a12-107: the lanes card of «Главная» (ui/lanes_home.js)
    setgo:function(){var n=$('[data-sec="'+a.dataset.sec+'"]',HV.root);if(n&&n.scrollIntoView)n.scrollIntoView({block:'start'});},holdrelease:function(){ovHoldRelease();},fwcheck:function(){fwRecheck();},news:function(){newsAct(a,e);},shadow:function(){shadowAct(a,e);},neuro:function(){nrAct(a);},usbprep:function(){usbPrepare();},usbstick:function(){stickAsk(a.dataset.do,a.dataset.token);},stick:function(){stkAct(a,e);},usbforget:function(){usbForget();},  // 30.11 a12-110
    usbkit:function(){usbKitCheck();},usbkey:function(){usbKeygen();},  // a12-108 «Подготовить флешку», the kit check  // a12-97 B-05: the a95 F94-10 «autoafteroff» (cancel the Auto-after-return promise) is gone with the promise
    go:function(){go(function(){HV.page=a.dataset.p;});setHash();},tab:function(){go(function(){HV.tab=a.dataset.t;});setHash();},
    top:toTop,helpall:function(){openHelp('');},helpold:helpModal,hq:function(){e.preventDefault();helpDo('topic',a.dataset.h,a);},gohelp:function(){go(function(){HV.page='help';HV.open['sec-help']=true;});},
    goready:function(){go(function(){HV.page='settings';HV.open['sec-system']=true;ssetOpen('sec-system');});},
    auto:toggleAuto,switch:function(){switchTo(a.dataset.role);},check:function(){checkNow(a);},speed:function(){speedTest(a.dataset.role);},speedcancel:speedCancel,
    fault:faultTest,stopfault:stopFault,reset:resetStats,writerclear:writerClear,all:function(){HV.all=!HV.all;render();},
    evx:function(){var w=a.parentNode.querySelector('.ev-why');w.hidden=!w.hidden;a.setAttribute('aria-expanded',String(!w.hidden));HV.evOpen[a.dataset.k]=!w.hidden;},
    code:function(){e.stopPropagation();showCode(a.dataset.code,a);},codepage:function(){if(a.tagName!=='SELECT')moveCodes(a.dataset.page,a);},codeclear:function(){HV.codeQ='';HV.codePage=0;refreshCodePanels();var f=$('[data-act=codeq]',HV.root);if(f)f.focus();},filter:function(){if(a.dataset.id==='a')HV.filters.a=a.dataset.f;else HV.filters.d=a.dataset.f;render();},
    save:function(){saveSection(a.dataset.sec);},discard:function(){discardSection(a.dataset.sec);},
    defaults:function(){Object.assign(D(),{fails:3,resOk:2,cooldown:60,dwell:60,attempts:3,window:15,retOk:2,stab:120,rescue:10,returnPolicy:'hold_reserve',priorityMember:'primary',preset:'balanced'});HV.dirty.rules=true;render();},
    terms:function(){modal({title:t('Условия использования','Terms of use'),body:'<div class="terms-box">'+termsText()+'</div><p class="small mute">'+(V.terms?t('Вы приняли эти условия. Версия '+TERMS_VERSION+'.','You accepted these terms. Version '+TERMS_VERSION+'.'):t('Условия ещё не приняты. Их предложат при включении Auto.','Terms are not accepted yet. They are offered when Auto is turned on.'))+'</p>'});},
    help:function(){helpDo('topic',a.dataset.h,a);},prompt:function(){copyPrompt(a.dataset.h);},learn:openLearn,helpretry:function(){fillHelpLists(1);},
    tgtest:tgTest,extcheck:extCheckNow,tgshow:tgShow,tgfind:tgFind,manualretry:manualRetry,tgforget:tgForget,glvpn:function(){if(!glVpnUrl()){e.preventDefault();toast(t('Откройте штатную панель GL.iNet → VPN','Open the GL.iNet panel → VPN'));}},
    incident:incidentReport,restore:restoreOpen,vpnadd:vpnAddOpen,lanes:function(){HV.lv=a.dataset.v;lazyOpen(LNM,t('Линии','Lanes'),'UI-HELP-LOAD-FAILED',HV);},vpnch:function(){vpnAddOpen({ch:(HV.inv||{}).profiles,st:(HV.st||{}).profiles});},ownvpn:function(){lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV);},ovservers:ovServersOpen,ownlane:function(){lazyOpen(OVM,t('Адреса линии','Lane addresses'),'UI-HELP-LOAD-FAILED',{ovLane:a.dataset.v});},ovmode:function(){ovModeSwitch(a.dataset.v);},ovlog:function(){HV.ovlogAll=a.dataset.v==='all';paintLive();},ovbridge:function(){ovBridgeSet(!!a.checked);},bridgeest:function(){bridgeEstHow();},ovautostop:function(){stopAuto();},decisions:decisionsModal,monrestore:restoreMonitor,
    rewiz:function(){go(function(){HV.wiz=true;HV.step=1;HV.wmode=null;snapshotDraft();});},wclose:function(){go(function(){HV.wiz=false;HV.wmode=null;});},
    wnext:function(){if(HV.wmode!=='own'&&HV.step===2){var d=D();if(!d.pairP||!d.pairR||d.pairP===d.pairR){needTwo();return;}}HV.step++;render();window.scrollTo(0,0);},
    wprev:function(){if(HV.step<=1){HV.wmode=null;HV.step=1;}else HV.step--;render();},
    wmode:function(){HV.wmode=a.dataset.v==='own'?'own':'gl';HV.step=1;render();window.scrollTo(0,0);},
    wbridge:function(){HV.wbridge=HV.wbridge===false;},wusb:function(){HV.wusb=['0','1','2'].indexOf(a.dataset.v)>=0?a.dataset.v:'0';},wownsave:function(){wizardOwnFinish(false);},wownstart:function(){wizardOwnFinish(true);},
    wskip:function(){wizardSkip();},
    wterms:function(){var cs=$$('.wacc',HV.root);if(!cs.length||!cs.every(function(c){return c.checked;}))return;  // owner 25.11: only the owner ticks them
      acceptTerms().then(function(){return refreshNow();}).then(function(){render();window.scrollTo(0,0);}).catch(function(){});},
    wsave:function(){wizardSave(false).then(function(ok){if(ok){go(function(){HV.wiz=false;});toast(t('Настройки сохранены. Auto выключен.','Settings saved. Auto is off.'));}});},
    wstart:function(){if(AUTO_RETIRED)return autoRetiredModal();var accepted=V.terms;if(!accepted){var cs=$$('.wacc',HV.root);if(!cs.length||!cs.every(function(c){return c.checked;}))return;}
      wizardSave(true).then(function(ok){if(!ok)return;return (accepted?Promise.resolve():acceptTerms()).then(function(){go(function(){HV.wiz=false;});return refreshNow();}).then(function(){toggleAuto();}).catch(function(){});});}
  };
  if(H[act]){if(a.tagName==='A'&&act!=='glvpn')e.preventDefault();if(a.getAttribute('aria-disabled')==='true'&&act!=='switch')return;H[act]();}
}
function onInput(e){var el=e.target;if(!HV.root.contains(el))return;
  if(el.dataset&&el.dataset.setrow){setInput(el);return;}  // the rows of the settings data table (ui/settings_table.js)
  if(advInput(el)||xdInput(el,e))return;
  if(el.matches('[data-act="codeq"]')){HV.codeQ=el.value;HV.codePage=0;refreshCodePanels();return;}
  if(el.matches('select[data-act="codepage"]')){moveCodes(el.value,el);return;}
  if(!el.dataset||!el.dataset.set)return;var k=el.dataset.set,d=D(),v=el.type==='checkbox'?el.checked:el.value;
  if(k==='extMode'){v=EXT_MODES[Number(v)]||'manual';d.extMode=v;if(e.type==='change')saveOrWiz(k,v);else{var eh=HV.root.querySelector&&HV.root.querySelector('[data-ext-hint]'),en=HV.root.querySelector&&HV.root.querySelector('[data-ext-name]');if(eh)eh.textContent=extHint(v);if(en)en.textContent=extStepName(v);}return;}if(el.type==='number'||el.type==='range'||['level','pingInt','tgHour','diagHours','deadK','authK','accLim','accOther'].indexOf(k)>=0)v=Number(v);
  if(k==='pick'||k==='fast'||k==='nowait'||k==='bootMode'||k==='geo'||k==='wgfix'||k==='fwzone'||k==='lsrep'||k==='deadK'||k==='authK'||k==='accLim'||k==='accOther'||k==='lrebind'||k==='nfreeze'){d[k]=v;if(e.type==='change')saveOrWiz(k,v);return;}
  if(k==='preset'){d.preset=v;var pv=presetValues(v);Object.keys(REC_MAP).forEach(function(x){d[x]=pv[REC_MAP[x]];});/* a12-38: the return policy is chosen separately and is not changed by a preset */}
  else{d[k]=v;if(REC_KEYS.indexOf(k)>=0&&k!=='interval')d.preset=presetOf(d);}
  if(k==='theme'){HV.theme=v;store.set(THEME_KEY,v);render();return;}
  if(k==='returnPolicy'){$$('#s-priorityMember',HV.root).forEach(function(i){i.disabled=v!=='priority_channel';});}
  if(k==='level'){$$('[data-lvl]',HV.root).forEach(function(l){l.textContent=levelText();});var bx=$('#s-boost',HV.root);if(bx){bx.disabled=v<=2;if(v<=2)bx.checked=true;}}
  var sec=secOf(el)||(el.closest('[data-secid]')||{}).dataset;if(typeof sec==='object')sec=sec&&sec.secid;
  if(!sec&&el.closest('#ready,.more'))sec=el.closest('details.more[data-open="monMore"]')?'monitor':null;
  if(el.closest('details.more[data-open="monMore"]'))sec='monitor';
  if(sec){HV.dirty[sec]=true;$$('[data-dirty="'+sec+'"]',HV.root).forEach(function(x){x.hidden=false;});var sm=$('#sec-'+sec+' summary .t>span',HV.root);if(sm&&SECTIONS[sec])sm.textContent=secSum(sec);}
  if(k==='preset'){$$('input[type=number][data-set]',HV.root).forEach(function(i){if(d[i.dataset.set]!==undefined)i.value=d[i.dataset.set];});}
  if(k==='tgSchedule'||k==='mode'||(k==='tg'&&HV.wiz))render();
}
function onToggle(e){var d=e.target;if(!d.dataset||!d.dataset.open)return;HV.open[d.dataset.open]=d.open;
  if(d.open&&/^sec-(xdet|adv)$/.test(d.dataset.open))xdLoad();
  if(d.open&&d.dataset.open==='fold-exp'){var lt=$('[data-exp-later]',d);if(lt){lt.outerHTML=expHost();expMount();}}
  if(d.open){var z=$('[data-lazy]',d);if(z&&!z.innerHTML)z.innerHTML={lat:latencyChart,sw:switchTimesTable,tr:trafficChart,rec:recStatsHTML,boot:bootTL}[z.dataset.lazy]();if(d.hasAttribute('data-help-sec'))fillHelpLists();}}
function onKey(e){var g=e.target;  // a12-110 A: Enter in a number / text field of a settings data row saves that row (as its «Сохранить»)
  if(e.key==='Enter'&&g&&g.dataset&&g.dataset.setrow&&g.tagName==='INPUT'&&g.type!=='checkbox'){e.preventDefault();setInput(g);setSave(g.dataset.setrow);return;}
  if((e.key==='Enter'||e.key===' ')&&e.target.matches&&e.target.matches('.ev-h,.codes-tbl tr')){e.preventDefault();e.target.click();}}

/* ---------------- Data: load, poll, refresh ---------------- */
/* Inventory replies can overtake each other: only the newest request writes the page state. */
var INV_GEN=0;
function reloadInventory(){var gen=++INV_GEN;return loadInventory(0).then(function(inv){if(gen!==INV_GEN)return HV.inv;if(inv&&!inv.error)HV.inv=inv;else HV.inv=Object.assign({},HV.inv,{error:inv&&inv.error||'RPC-INVENTORY-UNAVAILABLE'});return HV.inv;});}
/* One status request at a time. A request made while one is in flight (an action has just finished) cannot be answered by that older
   reply: it waits for it and then asks once more (one trailing refresh, shared by all such callers). */
var STATUS_BUSY=null,STATUS_TRAIL=null;
/* BH2-03: any object reply without a transport error is a router answer; 'error' (SERVICE-STOPPED, SYSTEM-001) is the monitor's state. */
function uiRouterAnswered(st){return !!st&&typeof st==='object'&&!Array.isArray(st)&&!st.rpc_error;}
function refreshNow(){
  if(STATUS_BUSY){if(!STATUS_TRAIL)STATUS_TRAIL=STATUS_BUSY.then(function(){STATUS_TRAIL=null;return refreshNow();});return STATUS_TRAIL;}
  var current=HV.st;
  STATUS_BUSY=infoAutoRead().then(function(st){HV.st=uiNewestStatus(HV.st,st);if(uiRouterAnswered(st))HV.answerAt=Date.now()/1000;},function(){HV.st=uiStatusFailure(current,0);}).then(function(){STATUS_BUSY=null;paintLive();});
  return STATUS_BUSY;
}
/* ?lang=, stored choice, router setting, then the browser language (G13: ru/uk/be/kk -> RU, else EN) */
function browserLocale(){var l='';try{l=String((navigator.languages&&navigator.languages[0])||navigator.language||'').toLowerCase();}catch(e){}
  return !l?'ru':/^(ru|uk|be|kk)\b/.test(l)?'ru':'en';}
function pickLocale(s){var q=null;try{q=new URLSearchParams(window.location.search).get('lang');}catch(e){}var saved=store.get(LANG_KEY,null);return q==='en'||q==='ru'?q:saved==='en'||saved==='ru'?saved:s.appearance_language==='en'||s.appearance_language==='ru'?s.appearance_language:browserLocale();}
function boot(root,data){
  HV.root=root;HV.inv=data[0]||{};HV.st=data[1]||{rpc_error:'RPC-UNAVAILABLE'};HV.shownAt=Date.now()/1000;if(uiRouterAnswered(data[1]))HV.answerAt=HV.shownAt;
  locale=pickLocale(HV.inv.settings||{});
  /* a12-112 (owner 02.12.2026 14:02): Telegram speaks the page language - the router keeps it (appearance_language); critic B4 T-4: on open
     it is saved ONLY when the router has none yet (never saved); afterwards only the owner's explicit switch writes it (no flash write per open,
     no language ping-pong between devices, a ?lang= link never changes the Telegram language silently) */
  if(!HV.inv.error&&HV.inv.settings&&HV.inv.settings.appearance_language!=='ru'&&HV.inv.settings.appearance_language!=='en')appearanceLanguage(locale);
  var th=store.get(THEME_KEY,null);HV.theme=['system','light','dark'].indexOf(th)>=0?th:['light','dark'].indexOf((HV.inv.settings||{}).appearance_theme)>=0?(HV.inv.settings||{}).appearance_theme:'system';
  HV.view=store.get(VIEW_KEY,'f5')==='f1'?'f1':'f5';
  var h=(window.location.hash||'').slice(1);if(/^err-[A-Za-z0-9*_-]{1,96}$/.test(h)){HV.help={r:'errdb/'+h.slice(4)};HV.hfrom=HV.page;}  // a12-111: #err-<CODE>, the offline link of a database entry
  else if(/^help(\/|$)/.test(h)){HV.help={r:h.slice(5)};HV.hfrom=HV.page;}else if(OLD_PAGE[h]||['servers','log','panel','stats'].indexOf(h)>=0){HV.page=h==='servers'||h==='log'||h==='panel'||h==='stats'?h:OLD_PAGE[h];}  // a12-111 rc2: + #panel
  else if(/^settings\/[a-z]+$/.test(h)){HV.page='settings';HV.sset=h.slice(9);}  // a12-83: #settings/<sub-page>
  var wq=null;try{wq=new URLSearchParams(window.location.search).get('wizard');}catch(e){}
  HV.wiz=wizardNeeded()||(!HV.inv.error&&wq==='1');
  HV.refresh=refreshNow;UI_STATUS_REFRESH=function(){refreshNow();};
  root.addEventListener('click',onClick);root.addEventListener('input',onInput);root.addEventListener('change',onInput);root.addEventListener('change',function(e){if(typeof shPickRemember==='function')shPickRemember(e.target);if(typeof jfChange==='function')jfChange(e.target);if(typeof shVordChange==='function'&&e.target&&e.target.getAttribute&&e.target.getAttribute('data-vsel')!==null)shVordChange(e.target);});root.addEventListener('toggle',onToggle,true);root.addEventListener('keydown',onKey);
  window.addEventListener('scroll',topUpdate,{passive:true});luciTopWatch();
  snapshotDraft();render();if(HV.help)helpApi().then(render,render);
  try{advLoad();}catch(e){}  // the read-only advisor curve at boot (as the former home card did), so a later page never redraws under the cursor
  // a12-82: the numeric codes of the error database (ui/error_db.js); a12-111 errdb-final: read on demand - the first former code shown
  // (info.js codeNum / codeDb -> errorDbNeed) reads errdb.txt once, then the page repaints its codes
  try{if(typeof ERRDB_DONE!=='undefined')ERRDB_DONE.push(function(){V=null;paintLive();});}catch(e){}  // Nano efB2 X1: never stop boot
  window.addEventListener('hashchange',function(){var h=(window.location.hash||'').slice(1);if(/^err-[A-Za-z0-9*_-]{1,96}$/.test(h)){openHelp('errdb/'+h.slice(4));return;}if(/^help(\/|$)/.test(h)&&(!HV.help||HV.help.r!==h.slice(5)))openHelp(h.slice(5));});
  /* "/" and Ctrl+K: the Help search (outside text fields) */
  document.addEventListener('keydown',function(e){var k=String(e.key||''),g=e.target||{};if(HV.wiz||!(k==='/'&&!/^(INPUT|TEXTAREA|SELECT)$/.test(g.tagName||'')&&!g.isContentEditable||(e.ctrlKey||e.metaKey)&&k.toLowerCase()==='k'))return;e.preventDefault();HV.hfocus=1;if(HV.help&&LAZY_HELP.api)LAZY_HELP.api.page.paint(HV.root);else openHelp(HV.help?HV.help.r:'');});
  poll.add(function(){if(typeof document!=='undefined'&&document.hidden)return Promise.resolve();
    /* G12: retry the settings read */
    if(HV.inv.error)return reloadInventory().then(function(inv){if(inv&&!inv.error){if(wizardNeeded())HV.wiz=true;snapshotDraft();render();}}).then(refreshNow,refreshNow);
    return refreshNow();},10);
  setInterval(function(){if(!document.hidden)paintLive();},1000);
  document.addEventListener('visibilitychange',function(){if(!document.hidden){HV.shownAt=Date.now()/1000;refreshNow();}});
}
