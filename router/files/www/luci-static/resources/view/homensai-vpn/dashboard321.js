// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
'use strict';
'require view';
'require rpc';
'require poll';
'require ui';
'require baseclass';
'require request';
function hvElementChildren(value){
if(value===null||value===undefined)return [];
if(!Array.isArray(value))return typeof value==='object'||typeof value==='function'?value:[String(value)];
var result=[];
value.forEach(function(child){
if(child===null||child===undefined)return;
if(Array.isArray(child)){var nested=hvElementChildren(child);Array.prototype.push.apply(result,nested);}
else result.push(child);
});return result;
}
function hvCss(el,css){
if(!el||css==null)return el;
if(el.style&&typeof el.style.setProperty==='function')String(css).split(';').forEach(function(d){var i=d.indexOf(':'),v=d.slice(i+1).trim(),imp=/!important$/.test(v);if(i>0)el.style.setProperty(d.slice(0,i).trim(),imp?v.slice(0,-10).trim():v,imp?'important':'');});
else if(el.setAttribute)el.setAttribute('style',String(css));
return el;
}
var E=(function(nativeElement){
nativeElement=nativeElement&&nativeElement.__homensaiRawElement||nativeElement;
if(typeof nativeElement!=='function')throw new Error('DOM element factory unavailable');
function element(){
var args=Array.prototype.slice.call(arguments),a=args[1],css=null;
if(a&&typeof a==='object'&&!Array.isArray(a)&&!a.nodeType&&typeof a.style==='string'){css=a.style;a=Object.assign({},a);delete a.style;args[1]=a;}
if(Array.isArray(args[0]))args[0]=hvElementChildren(args[0]);
if(args.length>2)args[2]=hvElementChildren(args[2]);
else if(args.length===2&&Array.isArray(args[1]))args[1]=hvElementChildren(args[1]);
if(args.length>=2&&args[1]!=null&&typeof args[1]!=='object'&&typeof args[1]!=='function')args[1]=[String(args[1])];
return hvCss(nativeElement.apply(null,args),css);
}
Object.defineProperty(element,'__homensaiRawElement',{value:nativeElement});return element;
})(typeof L!=='undefined'&&L.dom&&typeof L.dom.create==='function'?L.dom.create.bind(L.dom):typeof globalThis!=='undefined'?globalThis.E:window.E);
var savedLanguage='en';
var requestedLanguage=new URLSearchParams(window.location.search).get('lang');
var locale=(requestedLanguage||savedLanguage)==='ru'?'ru':'en';
var translations = {"Туннель не подключён": "Tunnel disconnected", "HTTPS через VPN не проходит": "HTTPS through VPN failed", "DNS не отвечает": "DNS unavailable", "Маршрут не соответствует VPN": "Route does not match VPN", "Путь проверки не подтверждён": "Probe path unverified", "Ошибка службы или зависимости": "Service or dependency error", "Ошибка сохранения статистики": "Statistics storage error", "Статистика восстановлена из резервной копии": "Statistics restored from backup", "Время роутера ещё не установлено": "Router clock is not set", "Профиль сейчас не подключён": "This VPN is not connected", "Профиль вне лимита текущего раунда": "Skipped this round (check limit reached)", "Служба остановлена": "Service unavailable", "График появится после двух успешных измерений. Искусственных данных здесь нет.": "The chart appears after two successful checks. Nothing is made up.", "Приоритет": "Priority", "Наблюдать": "Monitor", "ожидается": "pending", " из ": " of ", "Нет данных": "No data", "Ошибка": "Error", "Каждые ": "Every ", " мин": " min", "Отключён": "Disabled", "Отправлен ": "Sent ", "Нет подтверждённой отправки": "No confirmed delivery", "Измерено ": "Measured ", "нет данных": "no data", "Подключённые серверы не обнаружены.": "No connected servers detected.", "Задержка серверов во времени": "Server latency over time", "Сервер": "Server", "Канал": "Channel", "Протокол": "Protocol", "Интерфейс": "Interface", "Результат": "Result", "Время проверки": "Checked at", "Текущие проверки серверов": "Current check per server", "Неактивные профили перечислены без запуска: тестирование такого сервера требует отдельного согласованного окна подключения.": "VPNs that are not connected are listed but never started by this program. To test one, connect it yourself in the GL.iNet VPN Dashboard.", "Рейтинг измеренных профилей": "Ranking of measured servers", "Успех проверок": "Checks passed", " мс": " ms", "Это рейтинг по часовым агрегатам до семи дней наблюдения, не тест пропускной способности. Приоритеты не применяются автоматически.": "The ranking uses hourly averages from up to seven days of checks. It is not a speed test and changes no priorities by itself.", "VPN-трафик по календарным месяцам · Europe/Berlin": "VPN traffic by calendar month · Europe/Berlin", "Месяц": "Month", "Входящий": "Received", "Исходящий": "Sent", "Всего": "Total", "Наблюдение": "Observation", " интерфейс-часов": " interface-hours", " · граница оценена": " · estimated month boundary", "Уникальные VPN-интерфейсы считаются один раз. Это объёмы интерфейсов, включая служебный трафик. Пропуски наблюдения: ": "Unique VPN interfaces are counted once, including protocol overhead. Observation gaps: ", ". После потери питания возможна потеря последнего интервала checkpoint.": ". A power loss may lose the latest checkpoint interval.", "Монитор служб": "Service monitor", "Скачать журнал": "Export events"};
function tr(value){return locale==='ru'?value:(translations[value]||value);}
function bi(en,ru){return locale==='ru'?ru:en;}
function diagnosticText(value){return translations[value]||value;}
var statusRpc=rpc.declare({object:'homensai-vpn',reject:true,method:'status',expect:{}});
var statusCall=function(){return uiStatusRequest(statusRpc);};
var inventoryCall=rpc.declare({object:'homensai-vpn',reject:true,method:'inventory',expect:{}});
var codes={
'VPN-001':diagnosticText("Туннель не подключён"), 'VPN-003':diagnosticText("HTTPS через VPN не проходит"),
'DNS-001':diagnosticText("DNS не отвечает"), 'ROUTE-001':diagnosticText("Маршрут не соответствует VPN"),
'CHECK-001':diagnosticText("Путь проверки не подтверждён"), 'SYSTEM-001':diagnosticText("Ошибка службы или зависимости"),
'STORAGE-001':diagnosticText("Ошибка сохранения статистики"), 'STORAGE-RECOVERED':diagnosticText("Статистика восстановлена из резервной копии"), 'CLOCK-001':diagnosticText("Время роутера ещё не установлено"), 'PROFILE-INACTIVE':diagnosticText("Профиль сейчас не подключён"),
'CHECK-LIMIT':diagnosticText("Профиль вне лимита текущего раунда"), 'SERVICE-STOPPED':diagnosticText("Служба остановлена")
};
function text(value){return value==null?'—':String(value);}
function bytes(value){return Number.isFinite(value)?(value/1000000000).toFixed(3)+' GB':'—';}
var MANUAL_SWITCH_PENDING=false,MANUAL_SWITCH_DIRECTION=null,MANUAL_SWITCH_OPERATION=null,MANUAL_SWITCH_FEEDBACK=null;
var MANUAL_RESULT_SEEN=new Map();
var MANUAL_TERMINAL_STATES=['COMPLETED','REFUSED','CANCELLED','UNCONFIRMED'];
function manualClockTick(){return typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now():Date.now();}
function manualOperationModel(status,now){
var row=status.manual_switch||{},op=MANUAL_SWITCH_OPERATION,valid=!status.rpc_error&&!status.error&&observationFresh(status,now);
var same=op&&typeof row.request_id==='string'&&(op.request_id?row.request_id===op.request_id:row.request_id!==op.previous&&row.direction===op.direction&&Number.isFinite(row.requested_at)&&row.requested_at>=op.baseline-5);
var terminal=MANUAL_TERMINAL_STATES.indexOf(row.state)>=0,typedTerminal=terminal&&row.completed===(row.state==='COMPLETED')&&Number.isFinite(row.updated_at)&&row.updated_at>=0&&(op&&op.request_id&&row.request_id===op.request_id||row.updated_at>=(op?op.baseline:0)-5&&row.updated_at<=now+5);
if(op&&valid&&same&&typedTerminal){
MANUAL_SWITCH_FEEDBACK=row;MANUAL_SWITCH_OPERATION=op=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;
}else if(op&&valid&&same){op.request_id=row.request_id;op.acknowledged=true;if(terminal)op.uncertain=true;}
var backendPending=['QUEUED','CLAIMED','APPLYING','WAIT-CLIENT'].indexOf(row.state)>=0,ours=backendPending&&(!op||same);
var transition=typeof uiTransitionModel==='function'?uiTransitionModel(status,now):{live:false},stage=op&&!op.acknowledged?'SENT':null,deadline=null;
if(ours&&valid){stage=row.state;deadline=row.state==='QUEUED'&&Number.isFinite(row.requested_at)?row.requested_at+60:Number.isFinite(row.updated_at)?row.updated_at+125:null;}
if((op||backendPending)&&transition.live){stage=transition.state;deadline=transition.deadline;}
var elapsed=op&&Number.isFinite(op.tick)?(manualClockTick()-op.tick)/1000:op?(Date.now()-op.t0)/1000:backendPending&&Number.isFinite(row.requested_at)?now-row.requested_at:null;
var late=Number.isFinite(deadline)?now>deadline+15:Number.isFinite(elapsed)&&elapsed>120;
if(op&&late)op.uncertain=true;
return {busy:!!op||backendPending,direction:op?op.direction:backendPending?row.direction:null,
uncertain:!!(op&&op.uncertain)||backendPending&&(!valid||late),request:op||row,
stage:stage,deadline:deadline,elapsed:elapsed,checking:transition.live&&transition.phase==='checking'||Number.isFinite(deadline)&&now>deadline};
}
function uiOperationTimerText(status,now){
status=status||{};var timing=status.switch_timing;UI_SWITCH_AVG=timing&&Number.isFinite(timing.avg_seconds)&&timing.avg_seconds>0&&timing.avg_seconds<=600?timing.avg_seconds:null;var manual=manualOperationModel(status,now),transition=typeof uiTransitionModel==='function'?uiTransitionModel(status,now):{live:false};
if(manual.busy)return manual.uncertain?bi('Result not confirmed','Результат не подтверждён')+(Number.isFinite(manual.elapsed)?' · '+uiClock(manual.elapsed)+bi(' elapsed',' прошло'):''):uiOperationTimer(manual.stage,manual.elapsed,Number.isFinite(manual.deadline)?manual.deadline-now:null,manual.checking,!!(status.manual_switch_control&&status.manual_switch_control.instant===true));
var command=typeof autoCommandPending!=='undefined'&&(autoCommandPending||autoObservedOperation),elapsed=command?autoElapsedMs(command)/1000:transition.started?now-transition.started:null;
if(transition.live)return uiTransitionText(transition,elapsed,now);
if(command)return uiOperationTimer(null,elapsed,null,false);
return '';
}
function uiTransitionText(transition,elapsed,now){return uiOperationTimer(transition.state,elapsed,transition.deadline-now,transition.phase==='checking');}
function manualFresh(time,now,limit){return Number.isFinite(time)&&now-time>=-5&&now-time<=limit;}
function manualResultFresh(row,now){
var stamp=row.updated_at,id=row.request_id,tick=manualClockTick();
if(!Number.isFinite(stamp)||stamp<0)return false;
var known=typeof id==='string'&&/^[a-f0-9]{32}$/.test(id),first=known?MANUAL_RESULT_SEEN.get(id):undefined;
if(known&&first===undefined){first=tick;MANUAL_RESULT_SEEN.set(id,first);}
return (!known||tick-first>=0&&tick-first<=300000)&&(manualFresh(stamp,now,300)||known&&stamp>now+5);
}
var UI_PATH_MEMORY=null,UI_PATH_MEMORY_SECONDS=120;
function heldConfirmedPath(status,source,target,now){
var proof=manualConfirmedPath(status,source,target,now),ns=(status||{}).native_failover||{},sid=source&&source.id,tid=target&&target.id;
if(proof.selected){UI_PATH_MEMORY={selected:proof.selected,source:sid,target:tid,at:now};return proof;}
var blockers=Array.isArray(ns.blockers)?ns.blockers:[];
if(!proof.moving&&!proof.pending&&UI_PATH_MEMORY&&UI_PATH_MEMORY.source===sid&&UI_PATH_MEMORY.target===tid&&now-UI_PATH_MEMORY.at>=-5&&now-UI_PATH_MEMORY.at<=UI_PATH_MEMORY_SECONDS
&&((status||{}).auto_control||{}).requested==='on'&&['OBSERVING','COMMITTED','DEGRADED-ON-RESERVE','BLOCKED'].indexOf(ns.state)>=0
&&(typeof AUTO_TRANSIENT==='undefined'||blockers.every(function(c){return AUTO_TRANSIENT.indexOf(c)>=0;})))
return Object.assign({},proof,{selected:UI_PATH_MEMORY.selected,code:null,held:true});
return proof;
}
function manualConfirmedPath(status,source,target,now){
var neutral={source:'neutral',target:'neutral',direction:'none',moving:false,selected:null};
var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
if(proof.authoritative){
if(proof.moving)return {source:'checking',target:'checking',direction:'forward',moving:true,selected:null};
if(!proof.selected)return Object.assign({},neutral,{code:proof.code});
var selected=source&&proof.selected===source.id?'source':target&&proof.selected===target.id?'target':null;
var operation=manualOperationModel(status,now),autoOperation=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null;return {source:selected?'ready':'neutral',target:selected?'ready':'neutral',direction:operation.busy?(operation.direction==='primary'?'back':operation.direction==='reserve'?'forward':'none'):selected==='target'?'forward':'none',moving:false,pending:operation.busy||!!autoOperation,uncertain:operation.uncertain||autoOperation==='unconfirmed',selected:selected,code:proof.code};
}
if(status.rpc_error||status.error||!observationFresh(status,now))return neutral;
var ns=status.native_failover||{};
if(!source||!target||ns.source&&ns.source!==source.id||ns.target&&ns.target!==target.id)return neutral;
var path=autoPathModel(status,source,target,now),model=autoControlModel(status,now);
if(model.fresh&&model.off&&ns.original_restored===true&&source&&target&&source.id!==target.id)path.selected='source';
if(model.fresh&&ns.state==='STOPPED-ON-RESERVE'&&source&&target&&source.id!==target.id&&ns.original_restored===false)path.selected='target';
return path;
}
function manualChannelTone(profile,key,path,now,autoRuns,status){
var health=profile?profileHealth(profile,now).state:'unknown',selected=path.selected===key;
var waitText=channelAliveText(key==='target'||key==='reserve'?'reserve':'primary',status,now);
if(!profile)return {color:'grey',text:bi('Not chosen','Не выбран'),carrier:false};
if((path.moving||path.pending)&&(health==='failed'||health==='inactive'))return {color:'red',text:health==='failed'?bi('Not working','Не работает'):bi('Not connected','Не подключён'),carrier:false};
if(path.moving||path.pending)return {color:'yellow',switching:true,text:path.uncertain?bi('Request not confirmed · waiting for fresh router state','Запрос не подтверждён · ждём актуального состояния роутера'):bi('Switching · waiting for the router','Переключение · ждём роутер'),carrier:false};
if(!path.selected&&(health==='failed'||health==='inactive'))return {color:'red',text:health==='failed'?bi('Not working','Не работает'):bi('Not connected','Не подключён'),carrier:false};
if(path.code&&!path.selected)return {color:autoRuns===false||(health!=='healthy'&&health!=='checking')||!(status&&!status.rpc_error&&!status.error&&observationFresh(status,now))?'grey':'yellow',switching:autoRuns!==false,text:bi('Router is confirming the route','Роутер подтверждает маршрут')+' · '+path.code,carrier:false};
if(health==='healthy'&&autoRuns===false)return {color:'yellow',text:selected?bi('Live · carries your traffic; Auto is not running','Живой · несёт трафик; Auto не работает'):waitText,carrier:selected};
var answered=!!status&&!status.rpc_error&&!status.error&&observationFresh(status,now);
if(!path.selected&&answered&&autoRuns!==false&&(health==='healthy'||health==='checking'))return {color:'yellow',switching:true,text:bi('Router is confirming the route','Роутер подтверждает маршрут'),carrier:false};
if(!path.selected||health==='unknown'||health==='checking')return {color:'grey',text:bi('Waiting for the router\'s answer','Ждём ответа роутера'),carrier:false};
if(selected&&health==='healthy')return {color:'green',text:bi('Works in Auto · carries your traffic','Работает в автомате · несёт трафик'),carrier:true};
if(selected)return {color:'red',text:health==='failed'?bi('In use · connectivity failed','Используется · ошибка доступности'):bi('Selected tunnel is not connected','Выбранный туннель не подключён'),carrier:true};
if(health==='healthy')return {color:'yellow',text:waitText,carrier:false};
return {color:'red',text:health==='failed'?bi('Not in use · connectivity failed','Не используется · ошибка доступности'):health==='inactive'?bi('Not in use · not connected','Не используется · не подключён'):bi('Not in use · available','Не используется · доступен'),carrier:false};
}
function manualControlModel(status,now){
var control=status.manual_switch_control||{},request=status.manual_switch||{},revision=control.control_revision;
var fresh=!status.rpc_error&&!status.error&&observationFresh(status,now)&&manualFresh(control.time,now,30);
var operation=manualOperationModel(status,now),autoOperation=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null,busy=operation.busy||!!autoOperation;
function direction(key){var row=control[key]||{},codes=Array.isArray(row.blockers)?row.blockers:Array.isArray(control.blockers)?control.blockers:[];
return {allowed:fresh&&!busy&&control.available===true&&row.allowed===true&&typeof revision==='string'&&/^[a-f0-9]{32}$/.test(revision),blockers:codes.filter(function(c){return typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c);})};}
return {fresh:fresh,busy:busy,uncertain:operation.uncertain,direction:operation.direction,revision:revision,mode:control.mode||'legacy',hold:control.hold||null,reserve:direction('reserve'),primary:direction('primary'),resume:direction('resume')};
}
function manualReason(codes){
if(!codes.length)return bi('Manual switching is unavailable until the router confirms that it is ready.','Ручное переключение недоступно, пока роутер не подтвердит готовность.');
return codes.map(function(code){
var pairNotes={
'PAIR-MANUAL-COOLDOWN':['Wait for the minimum dwell/cooldown interval before another forward switch.','Дождитесь окончания минимального интервала между переключениями.'],
'PAIR-RATE-LIMIT':['The configured number of forward attempts has been used for the selected period. Wait; Stop and return remain available.','Достигнут заданный лимит попыток за выбранный период. Подождите; Stop и возврат остаются доступны.'],
'PAIR-MANUAL-TARGET-UNHEALTHY':['The reserve has no fresh successful DNS/HTTPS confirmation. It will not be selected.','У резерва нет свежего успешного подтверждения DNS/HTTPS. Он не будет выбран.'],
'PAIR-MANUAL-BUSY':['A transition or request is already in progress. The Auto switch remains available to turn Auto off or cancel startup.','Переключение или запрос уже выполняется. Переключатель Auto остаётся доступным, чтобы выключить Auto или отменить запуск.']};
if(Object.prototype.hasOwnProperty.call(pairNotes,code))return bi(pairNotes[code][0],pairNotes[code][1]);
if(/^FAST-/.test(code))return bi('The instant switch could not write the channel order for the current routing rules, so nothing was switched: the channels stay as they were. Auto keeps running. If it repeats, send the code via Help.','Мгновенное переключение не смогло записать порядок каналов для текущих правил маршрутизации, поэтому ничего не переключено: каналы остались прежними. Auto продолжает работать. Если повторяется, отправьте код через «Помощь».');
var row=typeof ERROR_EXTRA_ROWS!=='undefined'?ERROR_EXTRA_ROWS.filter(function(item){return item[0]===code;})[0]:null;
if(!row&&typeof ERROR_ROWS!=='undefined')row=ERROR_ROWS.filter(function(item){return item[0]===code;})[0];
if(row)return row.length>=8?bi(row[4],row[5])+(row[6]?' '+bi(row[6],row[7]):''):code+' · '+bi(row[2],row[3]);
return typeof AUTO_BLOCKERS!=='undefined'&&Object.prototype.hasOwnProperty.call(AUTO_BLOCKERS,code)?autoBlockerText(code):bi('Switching is currently unavailable.','Переключение сейчас недоступно.');}).filter(function(text,index,all){return all.indexOf(text)===index;}).join(' ');
}
function manualSelectionModel(status,source,target,now){
var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
if(proof.authoritative)return {selected:source&&proof.selected===source.id?'primary':target&&proof.selected===target.id?'reserve':null,moving:proof.moving,code:proof.code};
var native=status.native_failover||{};
if(!status.rpc_error&&observationFresh(status,now)&&manualFresh(native.time,now,30)&&['STOPPED','DISABLED','EXPIRED'].indexOf(native.state)>=0&&source&&target&&profileHealth(source,now).state==='inactive'&&profileHealth(target,now).state==='inactive')return {selected:null,moving:false,off:true};
var path=manualConfirmedPath(status,source,target,now);
return {selected:path.selected==='source'?'primary':path.selected==='target'?'reserve':null,moving:path.moving};
}
function autoRequestAcknowledged(result,stop){return !!result&&typeof result==='object'&&result.queued===true&&result.accepted!==false&&(stop||result.accepted===true);}
function autoControlModel(status,now){
var ns=status.native_failover||{}, intent=status.auto_control||{};
var paused=!!status.speed_pause&&status.speed_pause.active===true&&status.speed_pause.auto_paused===true;
var monitorFresh=typeof observationFresh==='function'?observationFresh(status,now):Number.isFinite(status.time)&&now-status.time>=-5&&now-status.time<=90;
var live=typeof uiTransitionModel==='function'&&uiTransitionModel(status,now).live;
var servedAt=typeof statusServedAt==='function'?statusServedAt(status,now):now;
var fresh=!status.rpc_error&&!status.error&&monitorFresh&&Number.isFinite(ns.time)&&servedAt-ns.time>=-5&&(servedAt-ns.time<=30||live);
var pairScope=ns.mode==='continuous-pair'||ns.proof_scope==='router-probed-ipv4'||(status.channel_path||{}).mode==='continuous-pair';
var pairPermitsOn=intent.requested==='on'&&['RUNNING','HELD'].indexOf(intent.pair_phase)>=0,runningPair=pairScope&&pairPermitsOn;
var on=!paused&&fresh&&(!pairScope||pairPermitsOn)&&((ns.state==='OBSERVING'&&(ns.certified===true||ns.mode==='continuous-pair'&&ns.readiness_verified===true))||ns.state==='COMMITTED'||ns.state==='ROLLED-BACK'&&runningPair);
var transitioning=fresh&&['ARMED','APPLYING','WAIT-CLIENT','RESTORING'].indexOf(ns.state)>=0;
var off=fresh&&!on&&(['DISABLED','STOPPED','EXPIRED','ROLLED-BACK'].indexOf(ns.state)>=0||pairScope&&intent.requested==='off'&&intent.pair_phase==='STOPPED');
var awaiting=fresh&&intent.requested_at>ns.time&&!(pairScope&&(pairPermitsOn||intent.requested==='off'&&intent.pair_phase==='STOPPED'));
var held=fresh&&!on&&intent.requested!=='on'&&(ns.state==='HELD-ON-RESERVE'||ns.state==='BLOCKED'&&ns.original_restored===false);
return {fresh:fresh,on:on,paused:paused,transitioning:transitioning,off:off,awaiting:awaiting,held:held,
stop:on||held||transitioning||intent.requested==='on'||['DEGRADED-ON-RESERVE','COMMITTED','ARMED','APPLYING','WAIT-CLIENT','RESTORING','STOPPED-ON-RESERVE'].indexOf(ns.state)>=0,
returned:off&&ns.original_restored===true,
color:paused?'pending':!fresh?'unknown':awaiting||transitioning?'pending':on?'on':off?'off':'error'};
}
function autoPathModel(status,source,target,now){
var model=autoControlModel(status,now),ns=status.native_failover||{};
var neutral={source:'neutral',target:'neutral',direction:'none',moving:false,selected:null};
var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
if(proof.authoritative){
var picked=source&&proof.selected===source.id?'source':target&&proof.selected===target.id?'target':null;
function tone(p,key){var h=p?profileHealth(p,now).state:'unknown';return h==='failed'?'failed':h==='inactive'?'inactive':h==='unknown'?'neutral':proof.moving||h==='checking'?'checking':picked===key?'healthy':picked?'ready':'neutral';}
return {source:tone(source,'source'),target:tone(target,'target'),direction:proof.moving?'forward':picked==='target'?'forward':'none',moving:proof.moving,selected:picked,code:proof.code};
}
if(!model.fresh||model.off||model.awaiting)return neutral;
if(source&&target&&source.id&&source.id===target.id)return neutral;
var selected=ns.state==='COMMITTED'||ns.state==='DEGRADED-ON-RESERVE'?'target':ns.state==='OBSERVING'&&ns.certified===true?'source':null;
if(!selected&&!model.transitioning)return neutral;
var destination=model.transitioning?(ns.state==='RESTORING'?'source':'target'):null;
function color(p,key){
var state=p?profileHealth(p,now).state:'unknown';
if(state==='failed')return 'failed';
if(state==='inactive')return 'inactive';
if(state==='unknown')return 'neutral';
if(destination===key)return 'checking';
if(state==='checking')return 'checking';
return selected===key?'healthy':'ready';
}
return {source:color(source,'source'),target:color(target,'target'),direction:destination?(ns.state==='RESTORING'?'back':'forward'):selected==='target'?'forward':'none',moving:!!destination,selected:selected};
}
var AUTO_BLOCKERS={
'GUARD-DEVICE-UNVERIFIED':['An enabled VPN interface has no readable live state. Check Network → Interfaces for the selected clients; deleted or disabled profiles are excluded.','Не удалось прочитать рабочее состояние включённого VPN-интерфейса. Проверьте выбранные клиенты в «Сеть → Интерфейсы»; удалённые и отключённые профили исключаются.'],
'EXISTING-TUNNEL-BINDING-UNVERIFIED':['The two selected VPN clients need distinct, confirmed live interfaces, routing tables and marks. Check the selected pair and current tunnel state.','У двух выбранных VPN-клиентов должны быть разные подтверждённые интерфейсы, таблицы маршрутизации и метки. Проверьте выбранную пару и текущее состояние туннелей.'],
'MT3000-FIRMWARE-UNVERIFIED':['The actual MT3000 firmware, kernel or architecture does not match the verified profile. Keep monitoring and check the router facts.','Фактическая прошивка, ядро или архитектура MT3000 не совпадает с проверенным профилем. Оставьте мониторинг и проверьте данные роутера.'],
'MT3000-FIREWALL-UNVERIFIED':['This MT3000 firewall arrangement is not verified. Native switching remains blocked.','Этот вариант firewall MT3000 не проверен. Нативное переключение остаётся заблокировано.'],
'FW3-INCLUDE-CONTRACT-UNVERIFIED':['The stock FW3 VPN include differs from the verified configuration. Review it before switching.','VPN include штатного FW3 отличается от проверенной конфигурации. Проверьте его перед переключением.'],
'FW3-RUNTIME-STATE-UNVERIFIED':['The running FW3 state cannot be verified. A connected VPN alone is insufficient.','Не удалось проверить рабочее состояние FW3. Одного подключённого VPN недостаточно.'],
'FW3-SELECTED-ZONE-UNVERIFIED':['The running firewall does not contain both verified VPN zones.','Рабочий firewall не содержит обе проверенные VPN-зоны.'],
'FW3-TUNNEL-ZONE-MISSING':['The GL firewall settings have no zone for a tunnel of the pair. Re-create the line in GL, or allow the zone restore in the settings.','В настройках брандмауэра GL нет зоны для туннеля пары. Пересоздайте линию в GL или разрешите восстановление зоны в настройках.'],
'VENDOR-WORKER-QUIET-UNVERIFIED':['Completion of the router background work is unconfirmed. New switching stays blocked.','Завершение фоновой работы роутера не подтверждено. Новое переключение заблокировано.'],
'MONITOR-ONLY-DEPLOYMENT':['This installation is limited to monitoring. Native switching is disabled; monitoring does not certify router firmware coordination or the LAN path.','Эта установка ограничена мониторингом. Нативное переключение выключено; мониторинг не подтверждает координацию с прошивкой роутера и путь LAN.'],
'MONITOR-ONLY-INVALID':['The deployment mode could not be verified. Native actions remain blocked until the deployment settings are checked.','Не удалось проверить режим установки. Нативные действия остаются заблокированы до проверки параметров установки.'],
'NATIVE-PROGRESS-UNVERIFIED':['Controller progress records cannot be trusted. New actions are blocked; Stop and recovery from a trusted journal remain available. Review the diagnostics before retrying.','Записям состояния контроллера нельзя доверять. Новые действия заблокированы; остановка и восстановление по доверенному журналу остаются доступны. Перед повтором проверьте диагностику.'],
'RESERVE-IDENTITY-UNKNOWN':['Current reserve identity could not be matched to comparable observations. Its health and any automatic return remain unconfirmed.','Не удалось сопоставить текущий резерв с подходящими наблюдениями. Его здоровье и автоматический возврат остаются неподтверждёнными.'],
'OBSERVATION-STALE':['Current tunnel or probe observations are missing or stale. Wait for fresh matching observations; old measurements cannot authorize a change.','Текущие наблюдения туннеля или проверок отсутствуют либо устарели. Дождитесь свежих согласованных данных; старые измерения не разрешают изменение.'],
'VENDOR-IDENTITY-UNKNOWN':['The router tunnel binding is unknown or ambiguous. Save an active source and reserve in Settings after their exact bindings are observed.','Привязка туннеля роутера неизвестна или неоднозначна. Сохраните активный основной и резервный профили в настройках после наблюдения точных привязок.'],
'VENDOR-SAME-TUNNEL':['Both profiles belong to one router tunnel. Server selection inside it belongs to the router firmware; this app does not switch that pair.','Оба профиля относятся к одному туннелю роутера. Выбор серверов внутри него относится к штатной прошивке; приложение не переключает такую пару.'],
'RESERVE-NOT-CONNECTED':['The reserve channel is enabled but not connected. Auto tries to start it by itself (at most every two minutes); the primary keeps working meanwhile. If it stays down, check or replace the reserve server.','Резервный канал включён, но не подключён. Auto сам пытается его запустить (не чаще раза в две минуты); основной канал пока работает. Если резерв не поднимается, проверьте или замените сервер резерва.'],
'PROFILE-IDENTITY-CHANGED':['The configured profile or tunnel binding changed. Old checks no longer describe the current member; wait for fresh observations and repeat validation.','Профиль или привязка туннеля изменились. Старые проверки больше не описывают текущий сервер; дождитесь свежих наблюдений и повторите проверку.'],
'VENDOR-SETTLING':['The configured tunnel identity observation window is still pending. This does not establish whether firmware retries have finished.','Окно наблюдения за конфигурацией туннеля ещё не завершено. Это не устанавливает, закончились ли повторные попытки прошивки.'],
'CONTROL-REVISION-STALE':['Auto controls changed. Refresh the current state before starting again.','Состояние управления Auto изменилось. Обновите данные перед новым запуском.'],
'START-STATE-UNVERIFIED':['Saved Auto state could not be verified. Stop Auto, review the settings, then try again.','Не удалось проверить сохранённое состояние Auto. Остановите Auto, проверьте настройки и повторите попытку.'],
'STOP-SUPERSEDED-START':['Turning Auto off cancelled this pending start. Turn the Auto switch on again when ready.','Выключение Auto отменило ожидающий запуск. При необходимости снова включите переключатель Auto.'],
'START-CONFIG-CHANGED':['Settings changed while checking. Review them and try Start again.','Настройки изменились во время проверки. Проверьте их и повторите запуск.'],
"LAN-TRIAL-REQUIRED":["This selected client-confirmed mode requires its matching LAN trial. Prepared continuous router-probed mode does not use this certificate.", "Выбранному клиентскому режиму нужен соответствующий LAN-тест. Подготовленный непрерывный router-probed режим этот сертификат не использует."],
"BOUNDED-DEADLINE-REQUIRED":["A bounded window is missing/expired for the selected trial. Verify actual recovery and time before a new authorized run.", "Для выбранного теста нет действующего ограниченного окна. До нового разрешённого запуска проверьте фактическое восстановление и время."],
'SESSION-LOSS-NOT-ACCEPTED':['Confirm in Settings that a short reconnection of calls and sessions is acceptable.','Подтвердите в настройках, что кратковременный разрыв звонков и сессий допустим.'],
'TRANSACTION-IN-PROGRESS':['An unfinished switch record is open on the router. If a switch is running, wait for it or turn Auto off with its switch; without a running switch, recovery is needed.','На роутере открыта запись незавершённого переключения. Если переключение выполняется, дождитесь его или выключите Auto переключателем; без выполняющегося переключения нужно восстановление.'],
"TRIAL-ATTEMPT-LIMIT":["The trial attempt budget is exhausted. Preserve failures and respect the budget/cooldown; never reset a nonce or ledger to bypass it.", "Бюджет попыток теста исчерпан. Сохраните отказы и соблюдайте бюджет/паузу; не сбрасывайте nonce или журнал ради обхода."],
'UNSUPPORTED-BOARD':['Native switching requires a verified GL-MT6000 or GL-MT3000 firmware profile. Choosing a model does not bypass these checks.','Нативное переключение требует проверенного профиля прошивки GL-MT6000 или GL-MT3000. Выбор модели не отменяет эти проверки.'],
'UNSUPPORTED-FIRMWARE':['Switching is verified only for GL.iNet firmware 4.11.0.','Переключение проверено только для прошивки GL.iNet 4.11.0.'],
'FIRMWARE-UNKNOWN':['The router model or firmware could not be read.','Не удалось определить модель или прошивку роутера.'],
'VENDOR-CODE-CHANGED':['GL.iNet system scripts differ from the audited ones. Switching stays blocked.','Системные скрипты GL.iNet отличаются от проверенных. Переключение заблокировано.'],
'VENDOR-CODE-UNVERIFIED':['GL.iNet system scripts could not be verified.','Не удалось проверить системные скрипты GL.iNet.'],
'VENDOR-WORKER-BUSY':['The router is applying its own VPN change right now. Try again in a minute.','Роутер сейчас сам применяет изменение VPN. Повторите через минуту.'],
'HARDWARE-ACCELERATOR-UNVERIFIED':['Hardware acceleration (HNAT) is not confirmed disabled. It must be off for the LAN check to be trustworthy.','Аппаратное ускорение (HNAT) не подтверждено как выключенное. Для достоверной проверки оно должно быть выключено.'],
'SOFTWARE-ACCELERATOR-UNVERIFIED':['A software acceleration module is loaded and not confirmed disabled.','Загружен модуль программного ускорения, его отключение не подтверждено.'],
'FLOW-OFFLOAD-ENABLED':['Firewall flow offloading is on. Turn it off in the router firewall settings.','Включён flow offloading в firewall. Выключите его в настройках firewall роутера.'],
'IPV6-NOT-EXPLICITLY-DISABLED':['IPv6 must be explicitly turned off on the router (IPv6 leaks are not covered).','IPv6 на роутере должен быть явно выключен (утечки IPv6 не контролируются).'],
'KILLSWITCH-NOT-ENABLED':['Kill Switch must be on for every active VPN rule.','Kill Switch должен быть включён для каждого активного VPN-правила.'],
'DIRECT-WAN-FALLBACK':['The router is allowed to bypass the VPN. Disable the direct-internet fallback in GL.iNet VPN settings.','Роутеру разрешён выход мимо VPN. Отключите прямой выход в интернет в настройках VPN GL.iNet.'],
'VPN-POLICY-DISABLED':['The global VPN policy is off in the router settings.','Глобальная VPN-политика выключена в настройках роутера.'],
'TWO-TO-SIXTEEN-GENERIC-RULES-REQUIRED':['Two or more general (all-traffic) VPN rules are required.','Нужно два или больше общих VPN-правил (для всего трафика).'],
'GENERIC-RULES-NOT-ADJACENT':['The general VPN rules must follow one another without special rules between them.','Общие VPN-правила должны идти подряд, без специальных правил между ними.'],
'GENERIC-DUPLICATE-INTERFACE':['Two general rules use the same VPN interface.','Два общих правила используют один и тот же VPN-интерфейс.'],
'SPECIAL-RULES-MUST-PRECEDE-GENERIC':['Special rules (by device or destination) must be placed before the general rules.','Специальные правила (по устройствам или назначениям) должны стоять до общих.'],
'SOURCE-RESERVE-NOT-CONFIGURED':['Choose a primary and a different reserve profile in Settings.','Выберите в настройках основной и другой, резервный профиль.'],
'PROFILE-INACTIVE':['The primary or the reserve tunnel is not connected. Connect both in GL.iNet VPN Dashboard.','Основной или резервный туннель не подключён. Подключите оба в VPN Dashboard GL.iNet.'],
'PROFILES-NOT-GENERIC-RULES':['The chosen profiles are not general VPN rules in the router policy.','Выбранные профили не являются общими VPN-правилами в политике роутера.'],
'SAME-INTERFACE':['Primary and reserve use the same interface.','Основной и резервный профили используют один интерфейс.'],
"POLICY-ORDER-DIRECTION-UNVERIFIED":["Policy-order direction has not been established for this mode. The client-confirmed helper and prepared continuous workflow have different setup evidence.", "Направление политики для этого режима ещё не установлено. У клиентского помощника и подготовленного непрерывного режима разные данные настройки."],
'LAN-LAYOUT-UNSUPPORTED':['The LAN is not on the standard br-lan bridge.','Локальная сеть не на стандартном мосту br-lan.'],
'PROFILE-NOT-MONITORED':['Enable monitoring for both chosen profiles in Settings.','Включите наблюдение для обоих выбранных профилей в настройках.'],
'NFT-GUARD-UNAVAILABLE':['The router firewall tool (nft) is unavailable.','Недоступен инструмент firewall роутера (nft).'],
'POLICY-READ-FAILED':['The router VPN policy could not be read.','Не удалось прочитать VPN-политику роутера.'],
'UPLINK-LINK-DOWN':['The internet cable/uplink is down; changing VPN would not help.','Нет связи с интернет-провайдером; смена VPN не поможет.'],
"LEASE-INTEGRITY-FAILED":["The bounded lease record failed integrity checks. Preserve it and inspect recovery/storage; do not delete it or create another lease as a bypass.", "Запись ограниченного окна не прошла проверку целостности. Сохраните её и проверьте восстановление/хранилище; не удаляйте и не создавайте другое окно как обход."],
'LEASE-STORAGE-FAILED':['The test window could not be stored on the router.','Не удалось сохранить окно теста на роутере.'],
'LEGACY-LEASE-RECOVERY':['An old transaction needs recovery; wait or turn Auto off with its switch.','Старая транзакция требует восстановления; подождите или выключите Auto переключателем.'],
'JOURNAL-INTEGRITY-FAILED':['The transaction journal is damaged. Switching is blocked and LAN traffic may be held; see the emergency steps in router-test-kit/EMERGENCY.md.','Журнал транзакций повреждён. Переключение заблокировано, трафик LAN может удерживаться; см. аварийные шаги в router-test-kit/EMERGENCY.md.'],
'HISTORY-001':['The history file is damaged or the router clock went backwards.','Файл истории повреждён или часы роутера пошли назад.'],
'EXTERNAL-POLICY-CHANGE-GUARD-RETAINED':['The router VPN policy was changed by someone else during a switch; LAN traffic is held. Check the rule order and see router-test-kit/EMERGENCY.md.','Политику VPN роутера изменили во время переключения; трафик LAN удерживается. Проверьте порядок правил, см. router-test-kit/EMERGENCY.md.'],
'ROLLBACK-UNVERIFIED-GUARD-RETAINED':['The rollback could not be verified; LAN traffic is held. See router-test-kit/EMERGENCY.md.','Откат не удалось подтвердить; трафик LAN удерживается. См. router-test-kit/EMERGENCY.md.'],
"CLIENT-CONFIRMATION-TIMEOUT":["Required client confirmation did not arrive in time. Recovery was requested; verify whether the original route returned or reserve was retained.", "Нужное подтверждение клиента не пришло вовремя. Восстановление запрошено; проверьте, вернулся ли исходный маршрут или сохранён резерв."],
'CLIENT-STOP':['Stopped by request.','Остановлено по запросу.'],
'TARGET-HTTPS-DNS-FAILED':['The reserve did not pass the DNS/HTTPS check.','Резерв не прошёл проверку DNS/HTTPS.'],
'LAN-BASELINE-NOT-SOURCE':['The LAN computer is not currently using the primary route.','Компьютер в LAN сейчас не использует основной маршрут.'],
'RESERVE-EXIT-NOT-DISTINCT':['Primary and reserve have the same external IP; the switch could not be proven.','У основного и резервного одинаковый внешний IP; переключение невозможно доказать.'],
'VENDOR-APPLY-FAILED':['The router failed to apply the change; it was rolled back.','Роутер не смог применить изменение; выполнен откат.'],
'POLICY-CHANGED-DURING-APPLY':['The policy changed while switching; it was rolled back.','Политика изменилась во время переключения; выполнен откат.'],
'NATIVE-SYSTEM-001':['Internal controller error. See the Service monitor.','Внутренняя ошибка контроллера. См. «Службу мониторинга».'],
'TERMS-NOT-ACCEPTED':['The terms of use are not accepted yet. Open this page in LuCI and accept them on the first screen.','Условия использования ещё не приняты. Откройте эту страницу в LuCI и примите их на первом экране.'],
'RETURN-NOT-APPLICABLE':['There is nothing to return from: Auto is not holding the reserve.','Возвращаться не откуда: Auto не удерживает резерв.'],
'SOURCE-NOT-HEALTHY':['The primary does not pass its check right now, so the router stays on the reserve. Try again when the primary works.','Основной VPN сейчас не проходит проверку, роутер остаётся на резерве. Повторите, когда основной заработает.'],
'JOURNAL-UNVERIFIED':['The transaction journal could not be verified. Use the emergency steps in router-test-kit/EMERGENCY.md.','Журнал транзакций не удалось проверить. Используйте аварийные шаги из router-test-kit/EMERGENCY.md.'],
'EXTERNAL-POLICY-CHANGE':['The router VPN rules were changed by someone else. Auto stopped and released its traffic block; check the VPN rules in GL.iNet.','Правила VPN на роутере изменил кто-то другой. Auto остановлен и снял свою блокировку трафика; проверьте правила VPN в GL.iNet.'],
'EXTERNAL-POLICY-CHANGE-RELEASED':['The router VPN rules were changed by someone else. Auto stopped and released its traffic block; check the VPN rules in GL.iNet.','Правила VPN на роутере изменил кто-то другой. Auto остановлен и снял свою блокировку трафика; проверьте правила VPN в GL.iNet.'],
'ROLLBACK-UNVERIFIED':['The return to the previous route could not be verified. Traffic is allowed only through VPN tunnels; check the VPN rule order in GL.iNet.','Возврат на прежний маршрут не удалось подтвердить. Трафик разрешён только через VPN-туннели; проверьте порядок правил VPN в GL.iNet.'],
'ENVIRONMENT-EVIDENCE-UNAVAILABLE':['The router has not yet reported what it is made of (model, firmware, installed tools). Monitoring starts by itself: wait a minute and reload the page.','Роутер ещё не сообщил, из чего он состоит (модель, прошивка, установленные программы). Мониторинг запускается сам: подождите минуту и обновите страницу.'],
'MONITOR-EVIDENCE-STALE':['There is no fresh data from the monitor. Monitoring starts by itself; wait a minute and reload. If it stays, press Restore monitoring in Monitoring service (Settings → System and diagnostics; Console: System tab) or see Help → “The page is old, empty or says the monitor is not running”.','Нет свежих данных от мониторинга. Мониторинг запускается сам; подождите минуту и обновите страницу. Если не помогло, нажмите «Восстановить мониторинг» в «Служба мониторинга» («Настройки → Система и диагностика»; в «Пульте» — вкладка «Система») или см. «Помощь» → «Страница старая, пустая или пишет, что мониторинг не работает». Без мониторинга Auto использовать нельзя.'],
'NATIVE-START-CERTIFICATION-REQUIRED':['Nothing blocks you here, but the router itself still checks everything again at the moment you turn Auto on (current device, time window, your computer’s confirmation, safe return).','Здесь ничто не мешает, но роутер всё равно перепроверит всё в момент включения Auto (текущее устройство, окно времени, подтверждение вашего компьютера, безопасный возврат).'],
'OPERATOR-RETURN':['Returned to the primary on your request.','Возврат на основной выполнен по вашему запросу.'],
'PRIMARY-RECOVERED':['The primary recovered and Auto returned to it.','Основной восстановился, Auto вернулся на него.']
};
function autoBlockerText(code){
if(code==='RESERVE-NOT-CONNECTED'&&UI_AUTO_LAST_ON===null)return bi('The reserve is not connected; Auto is off.','Резерв не подключён; Auto выключен.');
var row=Object.prototype.hasOwnProperty.call(AUTO_BLOCKERS,code)?AUTO_BLOCKERS[code]:null;
var guide=typeof AUTO_REMEDIES!=='undefined'&&AUTO_REMEDIES[autoRemedyKey(code)];
if(!row&&!/^[A-Z][A-Z0-9-]{1,95}$/.test(String(code)))return bi('Unrecognised controller code; see the Service monitor.','Неизвестный код контроллера; см. «Службу мониторинга».');
var table=!row&&!guide&&typeof ERROR_ROWS!=='undefined'?ERROR_ROWS.filter(function(r){return r[0]===code;})[0]:null;
return row?bi(row[0],row[1]):guide?bi(guide.title[0],guide.title[1]):table?bi(table[2],table[3]):bi('Code '+code+': see its row in Events and errors.','Код '+code+': описание в «События и ошибки».');
}
var AUTO_REMEDIES={
'acceleration':{
title:['Disable network acceleration','Отключите сетевое ускорение'],path:['GL.iNet → NETWORK → Network Acceleration','GL.iNet → Сеть → Сетевое ускорение (Network Acceleration)'],
text:['Turn Enable off and click Apply. Selecting Auto, Hardware or Software mode does not disable acceleration. Return here and check readiness again; Auto VPN needs a separate Start. Older firmware calls this menu Hardware Acceleration.','Выключите переключатель Enable («Включить») и нажмите Apply («Применить»). Выбор режима Auto, Hardware или Software не отключает ускорение. Вернитесь сюда и обновите готовность; Auto VPN запускается отдельно. В старых прошивках пункт называется Hardware Acceleration.'],
route:'/#/netnat',docs:'https://docs.gl-inet.com/router/en/4/interface_guide/network_acceleration/'},
'offload':{
title:['Disable firewall flow offloading','Отключите flow offloading в firewall'],path:['LuCI → Network → Firewall → General Settings → Routing/NAT Offloading','LuCI → Сеть → Межсетевой экран → Общие настройки → Routing/NAT Offloading'],
text:['Clear Software flow offloading and Hardware flow offloading, then Save & Apply. Return here and check readiness again.','Снимите Software flow offloading и Hardware flow offloading, затем нажмите Save & Apply («Сохранить и применить»). Вернитесь сюда и обновите готовность.'],route:'/cgi-bin/luci/admin/network/firewall'},
'pair':{
title:['Review the current VPN pair','Проверьте текущую пару VPN'],path:['Settings → Channels: primary and reserve (Console: Channels → Change the channel pair)','Настройки → Каналы: основной и резерв (в «Пульте» — Каналы → Изменить пару каналов)'],
text:['The selected channel was removed, rebound or is not supported by this controller. Review the actual tunnel bindings in GL.iNet → VPN → VPN Dashboard, then explicitly save a supported pair here. On the prepared MT3000 mode these are wgclient1 and ovpnclient1; a server catalogue entry is not a second tunnel.','Выбранный канал удалён, перепривязан или не поддерживается этим контроллером. Проверьте привязки в GL.iNet → VPN → VPN Dashboard, затем явно сохраните здесь поддерживаемую пару. Для подготовленного режима MT3000 это wgclient1 и ovpnclient1; запись каталога серверов не является вторым туннелем.'],route:'#settings'},
'recovery':{
title:['Router configuration differs from the saved session','Конфигурация роутера отличается от сохранённой сессии'],path:['Home → Auto switch (Console: the top strip)','Главная → переключатель Auto (в «Пульте» — верхняя полоса)'],
text:['A protected router setting no longer matches the saved Auto session. Who or what changed it is not established: an edit in the stock panel and the stock router services can both change it. When you turn Auto on, it archives the old session and adopts the current settings by itself. If it refuses again within 15 minutes, the settings are still changing: wait and turn the Auto switch on once more.','Защищённая настройка роутера не совпадает с сохранённой сессией Auto. Кто или что её изменил, не установлено: её могут менять и правка в штатной панели, и штатные службы роутера. При включении Auto сам архивирует старую сессию и примет текущие настройки. Если в течение 15 минут отказ повторяется, настройки ещё меняются: подождите и включите переключатель Auto ещё раз.'],route:'#settings'},
'unfinished':{
title:['Unfinished switch needs recovery','Незавершённое переключение требует восстановления'],path:['Home → Events and reasons → this code (Console: Log tab)','Главная → События и причины → этот код (в «Пульте» — вкладка «Журнал»)'],
text:['A previous switch or Auto session did not finish and is not running. Its journal and safety guard are kept; the traffic channel is not verified. Start and manual switching are refused until recovery completes, so repeated presses do not help. If Auto is already off, press Stop (the switch offers it): the program returns the original route and finishes the recovery. This is not a sign that you changed settings.','Предыдущее переключение или сессия Auto не завершились и не выполняются. Журнал и защита сохранены; канал трафика не подтверждён. Start и ручное переключение отклоняются до завершения восстановления, поэтому повторные нажатия не помогут. Если Auto уже выключен, нажмите Stop (переключатель предлагает его): программа вернёт исходный маршрут и завершит восстановление. Это не признак того, что вы меняли настройки.'],route:'#events',label:['Open events','Открыть события']}
};
AUTO_REMEDIES.preparation={title:['Complete router preparation','Завершите подготовку роутера'],path:['Settings → System and diagnostics → Router readiness (Console: System tab)','Настройки → Система и диагностика → Готовность роутера (в «Пульте» — вкладка «Система»)'],text:['Open Router readiness: the row Router preparation (acceleration) says whether preparation is needed. Turning Auto on performs what can be repaired without a restart; a refusal names its code, press it for the exact step. A failed boot or runtime check remains separate from the hardware acceleration switch.','Откройте «Готовность роутера»: строка «Подготовка роутера (ускорение)» показывает, нужна ли подготовка. Включение Auto выполняет то, что можно исправить без перезагрузки; отказ называет свой код — нажмите его, чтобы увидеть точный шаг. Ошибки автозапуска и работающих модулей проверяются отдельно от переключателя аппаратного ускорения.'],route:'#readiness'};
AUTO_REMEDIES.stockboot={title:['Disable competing VPN startup','Отключите конкурирующий автозапуск VPN'],path:['LuCI → System → Startup → vpn-client','LuCI → Система → Автозагрузка → vpn-client'],text:['After stopping Auto and verifying completed recovery, use Disable for vpn-client in the startup list. Disable changes startup; Stop is a different action and disconnects the running service. Return here and check preparation again.','После остановки Auto и подтверждённого завершения восстановления нажмите Disable («Отключить») у vpn-client в списке автозапуска. Это отключает запуск при загрузке. Кнопка Stop («Остановить») выполняет другое действие и останавливает работающую службу. Вернитесь сюда и повторите проверку подготовки.'],route:'/cgi-bin/luci/admin/system/startup'};
function autoRemedyKey(code){
if(code==='PREP-SOURCE-AUTOSTART')return 'sourceboot';
if(code==='PREP-TARGET-AUTOSTART')return 'targetboot';
if(code==='PREPARATION-RESTART-REQUIRED')return 'restart';
if(/^PREPARATION-/.test(code||''))return 'preparation';
if(code==='PREP-WGCLIENT1-AUTOSTART')return 'autostart-wgclient1';
if(code==='PREP-OVPNCLIENT1-AUTOSTART')return 'autostart-ovpnclient1';
if(code==='PREP-STOCK-VPN-BOOT')return 'stockboot';
if(['HARDWARE-ACCELERATOR-UNVERIFIED','SOFTWARE-ACCELERATOR-UNVERIFIED','PREP-HNAT-CONFIG','PREP-SFE-BOOT','PREP-SFE-AUTOLOAD','PREP-SFE-RUNTIME'].indexOf(code)>=0)return 'acceleration';
if(code==='FLOW-OFFLOAD-ENABLED')return 'offload';
if(code==='PAIR-PREPARATION-REQUIRED'||/^PREP-/.test(code||''))return 'preparation';
if(['SOURCE-RESERVE-NOT-CONFIGURED','VENDOR-IDENTITY-UNKNOWN','PROFILE-IDENTITY-CHANGED','RESERVE-NOT-CONNECTED','EXISTING-TUNNEL-BINDING-UNVERIFIED','PAIR-PROFILES-UNVERIFIED'].indexOf(code)>=0)return 'pair';
if(/^PAIR-(RECOVERY-REQUIRED|STATE-UNVERIFIED)$/.test(code||'')||code==='JOURNAL-INTEGRITY-FAILED'||code==='SWITCH-RESULT-UNCONFIRMED')return 'unfinished';
if(/^PAIR-EXTERNAL-/.test(code||''))return 'recovery';
return null;
}
function autoRemedyHref(guide){
if(guide.route==='/#/netnat'){
var loc=typeof window!=='undefined'&&window.location;
return loc&&loc.hostname?(loc.protocol==='https:'?'https:':'http:')+'//'+loc.hostname+guide.route:guide.docs;
}
return guide.route;
}
function renderAutoRemedy(code){
var g=AUTO_REMEDIES[autoRemedyKey(code)];if(!g)return null;
var nodes=[E('strong',{},bi(g.title[0],g.title[1])),E('p',{},bi(g.path[0],g.path[1])),E('p',{},bi(g.text[0],g.text[1])),E('a',{'href':autoRemedyHref(g),'class':'cbi-button','target':g.route.charAt(0)==='#'?null:'_blank','rel':'noopener noreferrer','click':function(event){if(g.route.charAt(0)==='#'&&typeof minimumNavigate==='function'&&minimumNavigate){event.preventDefault();minimumNavigate(g.route.slice(1));}}},bi((g.label||['Open settings'])[0],(g.label||[0,'Открыть настройки'])[1]))];
if(g.docs)nodes.push(E('p',{},E('a',{'href':g.docs,'target':'_blank','rel':'noopener noreferrer'},bi('GL.iNet instructions','Инструкция GL.iNet'))));
if(typeof renderPreparationButtons==='function'){var preparationButtons=renderPreparationButtons(code);if(preparationButtons)nodes.splice(1,0,preparationButtons);}
if(autoRemedyKey(code)==='acceleration')nodes.push(E('p',{},bi('If it is already off but the check still fails, open Router readiness (Settings → System and diagnostics; Console: System tab) and the code of the refusal for the exact failed check. Saved configuration and loaded runtime acceleration are checked separately.','Если уже выключено, а ошибка остаётся, откройте «Готовность роутера» («Настройки → Система и диагностика»; в «Пульте» — вкладка «Система») и код отказа: там указан конкретный непрошедший пункт. Сохранённые настройки и фактически работающее ускорение проверяются отдельно.')));
return E('div',{'class':'hv-chart-card hv-auto-remedy','data-auto-remedy':code},nodes);
}
AUTO_REMEDIES.restart={title:['Router restart required','Нужна перезагрузка роутера'],path:['LuCI → System → Reboot','LuCI → Система → Перезагрузка'],text:['The boot/acceleration setting is saved and verified. Restart this router deliberately, then wait for fresh preparation checks before a separate Auto Start. The preparation button never reboots the router itself.','Настройка автозапуска/ускорения сохранена и проверена. Отдельно перезагрузите этот роутер, дождитесь новых проверок подготовки и затем явно запустите Auto. Кнопка подготовки сама роутер не перезагружает.'],route:'/cgi-bin/luci/admin/system/reboot'};
AUTO_BLOCKERS['PREPARATION-RESTART-REQUIRED']=AUTO_REMEDIES.restart.title.slice();
AUTO_BLOCKERS['PREPARATION-RECOVERY-REQUIRED']=['A preparation change needs recovery','Изменение подготовки требует восстановления'];
var AUTO_LAN_ONLY=['LAN-TRIAL-REQUIRED','BOUNDED-DEADLINE-REQUIRED','SESSION-LOSS-NOT-ACCEPTED'];
var AUTO_SIGNAL_TABLE={
working:{lamp:'green',enabled:true,working:true,text:['Auto works','Auto работает']},
checking:{lamp:'yellow',enabled:true,working:false,text:['Auto is on · waiting or checking','Auto включён · ожидание или проверка']},
pending:{lamp:'yellow',enabled:false,working:false,text:['Auto state is being confirmed','Состояние Auto подтверждается']},
failure:{lamp:'red',enabled:true,working:false,text:['Auto is on · needs attention','Auto включён · требует внимания']},
refused:{lamp:'red',enabled:false,working:false,text:['Auto needs attention','Auto требует внимания']},
off:{lamp:'off',enabled:false,working:false,text:['Auto is off','Auto выключен']}
};
function autoPresentation(light){
if(!light)return AUTO_SIGNAL_TABLE.pending;
var enabled=light.enabled===true||light.enabled===undefined&&(light.running===true||light.hold===true||light.key==='ok'||light.key==='reserve');
return AUTO_SIGNAL_TABLE[light.key==='off'?'off':light.key==='problem'?(enabled?'failure':'refused'):light.key==='ok'||light.key==='reserve'?(enabled?'working':'pending'):enabled?'checking':'pending'];
}
function autoEnabled(light){return autoPresentation(light).enabled;}
function autoStateText(light){var words=autoPresentation(light).text;return bi(words[0],words[1]);}
var AUTO_RPC_GRACE=90,UI_AUTO_LAST_ON=null,UI_RPC_LOST_SINCE=null,UI_DATA_LATE_SINCE=null,UI_TRANSIENT_SINCE=null,AUTO_TRANSIENT_GRACE=180;
var AUTO_TRANSIENT=['OBSERVATION-STALE','VENDOR-SETTLING','VENDOR-WORKER-BUSY','VENDOR-WORKER-QUIET-UNVERIFIED','PROFILE-IDENTITY-CHANGED','VENDOR-IDENTITY-UNKNOWN','KERNEL-POLICY-UNVERIFIED','STATUS-STALE','MONITOR-DATA-STALE','PAIR-READINESS-CHANGED'];
function autoLightModel(status,inventory,now){
var model=autoControlModel(status,now),ns=status.native_failover||{},intent=status.auto_control||{},state=ns.state;
var blockers=(Array.isArray(ns.blockers)?ns.blockers:[]).filter(function(code){return AUTO_LAN_ONLY.indexOf(code)<0;});
var sessionRuns=intent.requested==='on'&&['RUNNING','HELD'].indexOf(intent.pair_phase)>=0&&!model.awaiting;
var confirmedOn=intent.requested==='on'&&['RUNNING','HELD'].indexOf(intent.pair_phase)>=0||intent.pair_phase==='STOPPING'&&UI_AUTO_LAST_ON!==null||model.on||(status.rpc_error||status.error)&&UI_AUTO_LAST_ON!==null;
function out(key,title,hint,code,running){if(key==='ok'||key==='reserve'||key==='off')UI_TRANSIENT_SINCE=null;var light={enabled:key!=='off'&&(confirmedOn||!intent.pair_phase&&running===true),running:running===true,key:key,
icon:key==='off'?'○':key==='problem'?'!':key==='ok'?'✓':'⟳',title:title,hint:hint,code:code||null};
light.lamp=autoSignal(light)==='off'?null:autoSignal(light);
if(autoEnabled(light)&&typeof channelLampTone==='function'&&typeof manualConfirmedPath==='function')light.tunnels=['source','target'].map(function(role){var tone=channelLampTone(status,inventory,role,now,light);return {color:tone.color,carrier:tone.carrier};});
return light;}
if(!status.rpc_error&&!status.error){UI_RPC_LOST_SINCE=null;
if(confirmedOn)UI_AUTO_LAST_ON=now;else UI_AUTO_LAST_ON=null;}
else if(UI_RPC_LOST_SINCE===null)UI_RPC_LOST_SINCE=now;
if(model.fresh)UI_DATA_LATE_SINCE=null;else if(UI_DATA_LATE_SINCE===null)UI_DATA_LATE_SINCE=now;
var monitorLamp=typeof monitorLightModel==='function'?monitorLightModel(status,inventory,now,false):null;
if(monitorLamp&&monitorLamp.lamp==='red'&&!model.fresh&&!status.rpc_error&&!status.error)return out('problem',bi('No connection to the router program','Нет связи с программой роутера'),bi('Monitoring cannot be read, so the page cannot see Auto. If the router is running, Auto keeps working on it by itself; after a power cut it comes back by itself.','Мониторинг не читается, поэтому страница не видит Auto. Если роутер работает, Auto продолжает работать на нём сам; после отключения питания он возвращается сам.'),monitorLamp.code||'STATUS-STALE');
if(typeof uiBootResuming==='function'&&uiBootResuming(status,now))return out('switching',bi('Restoring after a router restart','Восстановление после перезапуска роутера'),bi('The router was restarted. Auto finishes the interrupted switch, waits for the VPN channels and turns itself back on. Nothing needs to be pressed; this usually takes 3–4 minutes after power-on.','Роутер перезапускался. Auto завершает прерванное переключение, ждёт VPN-каналы и включится сам. Нажимать ничего не нужно; обычно это 3–4 минуты после включения питания.'),'AUTO-RESUME-PENDING',false);
var br=status.boot_resume;if(br&&br.state==='FAILED'&&br.trigger==='boot'&&intent.requested!=='on'&&!/^AUTO-RESUME-/.test(br.code||'A'))return out('problem',bi('Auto did not resume','Auto не вернулся'),bi('The router keeps trying every 10 min; tunnels keep working. Start, or Stop to cancel.','Роутер пробует каждые 10 мин; туннели работают. Start или Stop для отмены.'),br.code);
var command=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null;
var silent=!model.fresh&&Math.max(UI_RPC_LOST_SINCE===null?0:now-UI_RPC_LOST_SINCE,UI_DATA_LATE_SINCE===null?0:now-UI_DATA_LATE_SINCE)>AUTO_RPC_GRACE;
if((command==='starting'||command==='stopping')&&!silent)return out('switching',command==='starting'?bi('Turning Auto on…','Включение Auto…'):bi('Turning Auto off…','Выключение Auto…'),bi('Waiting for the router to confirm the command.','Ждём подтверждения команды роутером.'));
if(command==='unconfirmed')return out('unknown',bi('Auto command is not confirmed','Команда Auto не подтверждена'),bi('The router has not confirmed completion. Refreshing its state; Stop remains available.','Роутер не подтвердил завершение. Обновляем его состояние; Stop остаётся доступен.'),'AUTO-CONTROL-UNCONFIRMED');
if(model.paused)return out('switching',bi('Auto paused for speed test','Auto на паузе для теста скорости'),bi('Background checks are paused. They resume before Auto; a manual Stop stays in force.','Фоновые проверки приостановлены. Они возобновятся перед Auto; ручной Stop сохраняет силу.'));
var manual=typeof manualOperationModel==='function'?manualOperationModel(status,now):null,recovery=typeof uiRecoveryModel==='function'&&!(manual&&manual.busy&&!manual.uncertain)?uiRecoveryModel(status,now):null;
if(recovery)return out('problem',recovery.code==='SWITCH-RESULT-UNCONFIRMED'?bi('Switch result not confirmed','Результат переключения не подтверждён'):bi('Recovery needed','Нужно восстановление'),uiRecoveryText(recovery),recovery.code);
var lostFor=Math.max(UI_RPC_LOST_SINCE===null?0:now-UI_RPC_LOST_SINCE,UI_DATA_LATE_SINCE===null?0:now-UI_DATA_LATE_SINCE),turnedOn=confirmedOn;
var onlyTransient=blockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;});
if(!model.fresh&&state==='BLOCKED'&&!onlyTransient)return out('problem',autoStateText({key:'problem',enabled:confirmedOn}),autoBlockerText(blockers[0]),blockers[0]);
if(!model.fresh&&turnedOn&&onlyTransient&&lostFor<=AUTO_RPC_GRACE){var late=out('unknown',status.rpc_error||status.error?bi('No answer, retrying','Нет ответа, повтор'):bi('Updating data','Обновление данных'),bi('Auto stays on. Fresh data from the router has not arrived yet; this is not an error. Red is shown only if the router stays silent for 90 s.','Auto остаётся включённым. Свежие данные роутера ещё не пришли; это не ошибка. Красный будет, только если роутер молчит дольше 90 с.'),null,true);late.stale=true;return late;}
if(!model.fresh&&intent.requested==='off'&&intent.pair_phase==='STOPPED'&&onlyTransient&&lostFor<=AUTO_RPC_GRACE)return out('off',bi('Auto is off · updating data','Auto выключен · обновление данных'),bi('Auto was off in the last router answer. Fresh data has not arrived yet; red is shown only if the router stays silent for 90 s.','В последнем ответе роутера Auto был выключен. Свежие данные ещё не пришли; красный будет, только если роутер молчит дольше 90 с.'));
if(!model.fresh)return out(silent?'problem':'unknown',status.rpc_error||status.error?bi('No connection to the router program','Нет связи с программой роутера'):bi('Controller state is out of date','Состояние контроллера устарело'),status.rpc_error||status.error?bi('The page gets no answer from the router program.','Страница не получает ответ от программы роутера.'):bi('The router answers, but the Auto controller has not reported a current state. Check Monitoring service in Settings → System and diagnostics (Console: System tab) and make sure the monitor is running.','Роутер отвечает, но контроллер Auto не сообщил актуальное состояние. Проверьте «Служба мониторинга» в «Настройки → Система и диагностика» (в «Пульте» — вкладка «Система»): мониторинг должен работать.'));
if(ns.proof_scope==='router-probed-ipv4'&&ns.mode==='continuous-pair'){
var scopeHint='';
if(model.awaiting)return out('switching',bi('Starting or stopping Auto','Запуск или остановка Auto'),scopeHint);
if(model.transitioning&&typeof uiTransitionModel==='function'&&uiTransitionModel(status,now).state==='RECOVERING')return out('switching',bi('Recovery after an interrupted switch','Восстановление после прерванного переключения'),bi('The previous route is being restored; the channel is not verified yet.','Возвращается прежний маршрут; канал ещё не подтверждён.'),'TRANSACTION-IN-PROGRESS');
if(manual&&manual.busy)return out(manual.uncertain?'unknown':'switching',manual.uncertain?bi('Manual request is not confirmed','Ручной запрос не подтверждён'):manual.direction==='resume'?bi('Resuming Auto','Возобновление Auto'):bi('Switching channel','Переключение канала'),manual.uncertain?bi('Waiting for the result from the router. Stop remains available.','Ждём результат от роутера. Stop остаётся доступен.'):bi('Waiting for the router to confirm the manual request.','Ждём подтверждения ручного запроса роутером.'),manual.uncertain?'MANUAL-REQUEST-UNCONFIRMED':null,sessionRuns&&!manual.uncertain&&manual.direction!=='resume');
if(model.transitioning)return out('switching',bi('Switching the route','Переключение маршрута'),scopeHint,null,sessionRuns);
var route=channelPathSelection(status,now,ns.source,ns.target),active=(status.profiles||[]).filter(function(p){return p.id===route.selected;})[0],health=active&&profileHealth(active,now).state;
if((model.on||sessionRuns)&&route.selected&&(health==='failed'||health==='inactive'))return out('problem',bi('The selected VPN channel has failed','Выбранный VPN-канал не работает'),bi('Auto is watching the route, but the selected channel has failed its connection check.','Auto следит за маршрутом, но выбранный канал не прошёл проверку соединения.'),active&&active.code);
if((model.on||sessionRuns)&&['OBSERVING','COMMITTED','DEGRADED-ON-RESERVE','ROLLED-BACK'].indexOf(state)>=0){
if(!route.selected)return out('unknown',bi('Route check','Проверка маршрута'),bi('The router is confirming its VPN rules again. Auto keeps working.','Роутер заново подтверждает действующие правила VPN. Auto продолжает работать.'),route.code||'KERNEL-POLICY-UNVERIFIED',true);
if(!active||health!=='healthy')return out('unknown',bi('Waiting for a current channel check','Ждём актуальную проверку канала'),bi('The selected route is verified, but current channel health has not been confirmed.','Выбранный маршрут проверен, но актуальная доступность канала не подтверждена.'),null,true);
if(state==='DEGRADED-ON-RESERVE')return out('unknown',bi('Recovery is being confirmed','Восстановление подтверждается'),bi('The latest channel check passed after a controller failure. Waiting for Auto to confirm recovery.','Последняя проверка канала прошла после сбоя контроллера. Ждём подтверждения восстановления от Auto.'));
if(route.selected===ns.target)return out('reserve',bi('Working on the reserve','Работаю на резерве'),scopeHint);
return out('ok',bi('Two-channel Auto is on','Авторежим двух каналов включён'),scopeHint);
}
var failedCode=blockers.filter(function(code){return AUTO_TRANSIENT.indexOf(code)<0;})[0]||ns.busy_seconds&&ns.reason||blockers[0]||(intent.failure&&intent.failure.code&&intent.requested!=='on'?intent.failure.code:null);
var onButStopped=model.off&&intent.requested==='on'&&!intent.failure&&(!failedCode||onlyTransient)&&['STARTING','STOPPING'].indexOf(intent.pair_phase)<0;
var waitingNow=sessionRuns&&blockers.length&&blockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;})||onButStopped;
if(!waitingNow)UI_TRANSIENT_SINCE=null;
if(waitingNow){if(UI_TRANSIENT_SINCE===null)UI_TRANSIENT_SINCE=now;var vendorWait=blockers.some(function(code){return code.indexOf('VENDOR-')===0;}),waitCode=failedCode||blockers[0]||null;
var waited=out('unknown',vendorWait?bi('Auto is on, waiting for the router','Auto включён, ждёт прошивку'):bi('Updating data','Обновление данных'),
waitCode?autoBlockerText(waitCode):bi('Auto is on, but the controller reported a stop; waiting for its next pass.','Auto включён, но контроллер сообщил об остановке; ждём его следующего прохода.'),waitCode,true);
waited.stuck=now-UI_TRANSIENT_SINCE>AUTO_TRANSIENT_GRACE;waited.stale=vendorWait||waited.stuck;return waited;}
var ownerStopped=intent.requested==='off'&&intent.pair_phase==='STOPPED'&&state==='STOPPED'&&blockers.indexOf('GUARD-RELEASE-UNCONFIRMED')<0;
if(model.off&&!intent.failure&&(!failedCode||onlyTransient||ownerStopped)){
var nextStart=failedCode&&!onlyTransient?failedCode:null;
var s0=(inventory&&inventory.settings)||{},pp=(status.profiles||[]).filter(function(p){return (p.id===s0.plan_source||p.id===s0.plan_target)&&p.interface;}),up=pp.filter(function(p){return p.administrative_state!=='disabled'&&p.code!=='VPN-001';});
if(pp.length?!up.length:ns.vpn_up===false)return out('problem',bi('No working VPN tunnel','Нет работающего VPN-туннеля'),bi('Kill Switch is on — devices have no internet. Press Start or turn a tunnel on in GL.','Kill Switch включён — устройства без интернета. Нажмите Start или включите туннель в GL.'),'TUNNEL-DISCONNECTED');
var offHint=state==='STOPPED'&&up.length?bi('VPN keeps working through the ','VPN продолжает работать через ')+(up[0].id===s0.plan_source?bi('primary','основной канал'):bi('reserve','резерв')):scopeHint;
if(nextStart)offHint=(offHint?offHint+' · ':'')+bi('Before the next Start: ','Перед следующим запуском: ')+autoBlockerText(nextStart);
return out('off',bi('Auto is off','Auto выключен'),offHint,nextStart);
}
if(!failedCode&&['BLOCKED','RELEASE-PENDING','STOPPED-ON-RESERVE','TRIAL-REQUIRED','DEGRADED-ON-RESERVE'].indexOf(state)<0)return out('unknown',autoStateText({key:'unknown',enabled:confirmedOn}),scopeHint);
return out('problem',bi('Auto needs attention','Auto требует внимания'),failedCode?autoBlockerText(failedCode):scopeHint,failedCode);
}
if(ns.proof_scope==='router-hosted-ipv4')return out('problem',bi('Checked by the router itself','Проверку делает сам роутер'),bi('This trial checks IPv4 forwarding with a client inside the router. It does not certify traffic from a separate LAN computer.','Этот тест проверяет пересылку IPv4 клиентом внутри роутера. Трафик отдельного компьютера LAN им не подтверждён.'));
if(model.awaiting)return out('switching',intent.requested==='off'?bi('Stopping Auto','Auto останавливается'):bi('Starting Auto','Auto запускается'),bi('Waiting for the router to confirm. The lamp changes when it does.','Ожидается подтверждение роутера. Лампа изменится, когда оно придёт.'));
if(state==='RESTORING')return out('switching',bi('Returning to the previous route','Возврат на прежний маршрут'),bi('The router is putting the original route back and checking it.','Роутер возвращает исходный маршрут и проверяет его.'));
if(model.transitioning)return out('switching',bi('Switching the route','Переключение маршрута'),bi('The router is changing the route and waits for a LAN computer to confirm it. This takes up to 2 minutes.','Роутер меняет маршрут и ждёт подтверждения от компьютера в LAN. Это занимает до 2 минут.'));
if(state==='OBSERVING'&&ns.certified===true)return out('ok',bi('Auto is on','Auto включён'),bi('Watching the primary. If it fails, the router switches to the reserve after a LAN computer confirms the new route.','Следит за основным. При его отказе роутер переключится на резерв после подтверждения нового маршрута компьютером в LAN.'));
if(state==='COMMITTED')return out('reserve',bi('Working on the reserve','Работаю на резерве'),bi('The reserve route is selected. Primary health is shown separately; return depends on policy, fresh evidence and operator hold.','Выбран резервный маршрут. Исправность основного показана отдельно; возврат зависит от политики, свежих данных и ручного удержания.'));
if(state==='DEGRADED-ON-RESERVE')return out('problem',bi('The reserve is failing too','Резерв тоже не работает'),bi('The selected reserve has problems. Check both VPNs; any return must satisfy the current mode, saved policy and fresh primary readiness.','На выбранном резерве есть проблемы. Проверьте оба VPN; возврат должен соответствовать текущему режиму, политике и свежей готовности основного.'));
if(state==='STOPPED-ON-RESERVE')return out('problem',bi('Stopped, but still on the reserve','Остановлен, но роутер всё ещё на резерве'),bi('The original route is not restored. Press Switch here on the Primary card when the primary works.','Исходный маршрут не восстановлен. Нажмите «Переключить сюда» на карточке «Основной», когда основной заработает.'));
if(state==='RELEASE-PENDING'||blockers.indexOf('GUARD-RELEASE-UNCONFIRMED')>=0)return out('problem',bi('Internet may be blocked: the return has not finished','Интернет может быть заблокирован: возврат не закончился'),bi('Recovery is still pending. See Help → “I have no internet” (emergency return); turning Auto off has not completed.','Восстановление ещё не завершено. См. «Помощь» → «У меня пропал интернет» (аварийный возврат); выключение Auto не завершено.'),'GUARD-RELEASE-UNCONFIRMED');
if(state==='BLOCKED'&&intent.requested==='on'&&blockers.length===1&&blockers[0]==='VENDOR-WORKER-BUSY')return out('switching',bi('The router is busy; Auto will continue by itself','Роутер занят, Auto продолжит сам'),bi('A stock network worker or lock is busy. Auto continues after it clears.','Штатный сетевой обработчик или блокировка заняты. Auto продолжит работу после их завершения.'));
if(state==='BLOCKED'&&intent.requested==='on')return out('problem',bi('Auto is blocked','Auto заблокирован'),blockers.length?autoBlockerText(blockers[0]):bi('The router reports a condition that blocks Auto. See the list below.','Роутер сообщает условие, блокирующее Auto. См. список ниже.'),blockers[0]);
if(state==='TRIAL-REQUIRED')return out('problem',bi('A LAN trial is required','Нужен LAN-тест'),autoBlockerText('LAN-TRIAL-REQUIRED'),'LAN-TRIAL-REQUIRED');
if(state==='EXPIRED')return out('off',bi('Auto is off: the test window ended','Auto выключен: окно теста закончилось'),autoBlockerText('BOUNDED-DEADLINE-REQUIRED'));
if(state==='STOPPED'&&ns.original_restored===true&&ns.vpn_up!==false)return out('off',bi('Auto is off','Auto выключен'),bi('Control is back with the router; the original route is verified.','Управление вернулось роутеру; исходный маршрут проверен.'));
return out('off',bi('Auto is off','Auto выключен'),bi('Monitoring continues; nothing is switched while Auto is off.','Мониторинг продолжается; пока Auto выключен, ничего не переключается.'));
}
function autoWorking(light){return autoPresentation(light).working;}
function autoSignal(light){return autoPresentation(light).lamp;}
function autoRuns(light){return autoEnabled(light)&&autoSignal(light)!=='red';}
var autoRequestBusy=false,autoStopBusy=false,autoStartPending=false;
var autoCommandPending=null,autoCommandUnconfirmed=null,autoCommandSequence=0,autoObservedOperation=null,autoControlRefresh=function(){};
var AUTO_COUNTDOWN=null,AUTO_COUNTDOWN_TIMER=null,AUTO_COUNTDOWN_NODES=null,AUTO_DURATION_KEY='hv-auto-durations';
function autoClockTick(){return typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now():Date.now();}
function autoElapsedMs(value){return Math.max(0,Number.isFinite(value.tick)?autoClockTick()-value.tick:Date.now()-value.t0);}
function autoDurations(){try{var v=JSON.parse(window.localStorage.getItem(AUTO_DURATION_KEY)||'{}');return v&&typeof v==='object'?v:{};}catch(error){return {};}}
function autoDurationEstimate(kind){
var rows=(autoDurations()[kind]||[]).filter(function(n){return Number.isFinite(n)&&n>0&&n<600;}).sort(function(a,b){return a-b;});
if(!rows.length)return kind==='stop'?10:30;
var mid=Math.floor(rows.length/2),median=rows.length%2?rows[mid]:(rows[mid-1]+rows[mid])/2;
return Math.max(3,Math.ceil(median));
}
function autoCommandOperation(status,now){
var model=autoControlModel(status,now),intent=status.auto_control||{},phase=intent.pair_phase;
var startBlockers=Array.isArray((status.native_failover||{}).blockers)?status.native_failover.blockers:[];
var failedStart=model.fresh&&(status.native_failover||{}).state==='BLOCKED'&&!model.awaiting&&!model.on&&!model.transitioning&&!(startBlockers.length&&startBlockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;}));
if(autoCommandPending&&autoCommandPending.acknowledged&&model.fresh&&intent.requested_at>autoCommandPending.baseline){
var terminal=['FAILED','STOPPED','HELD'].indexOf(phase)>=0||!autoCommandPending.stop&&failedStart;
var done=autoCommandPending.stop?terminal:terminal||phase==='RUNNING'&&model.on&&!model.awaiting&&!model.transitioning;
var legacyDone=!phase&&!model.awaiting&&!model.transitioning&&
(autoCommandPending.stop?model.off:model.on||model.off||model.color==='error');
if(done||legacyDone){autoCommandPending=null;autoCommandUnconfirmed=null;}
}
if(autoCommandPending&&Number.isFinite(autoCommandPending.t0)&&autoElapsedMs(autoCommandPending)>Math.max(120000,2000*autoDurationEstimate(autoCommandPending.stop?'stop':'start'))){
autoCommandUnconfirmed=autoCommandPending;autoCommandUnconfirmed.observed=model.fresh&&autoCommandPending.acknowledged&&intent.requested_at>autoCommandPending.baseline;autoCommandUnconfirmed.baseline=Math.max(autoCommandUnconfirmed.baseline||0,intent.requested_at||0);autoCommandPending=null;autoStopBusy=false;autoRequestBusy=false;autoStartPending=false;
}
if(autoCommandUnconfirmed&&model.fresh&&(intent.requested_at>autoCommandUnconfirmed.baseline||autoCommandUnconfirmed.observed&&intent.requested_at===autoCommandUnconfirmed.baseline&&!model.awaiting&&!model.transitioning&&['FAILED','STOPPED','HELD','RUNNING'].indexOf(phase)>=0))autoCommandUnconfirmed=null;
if(autoCommandPending)return autoCommandPending.stop?'stopping':'starting';
if(autoCommandUnconfirmed)return 'unconfirmed';
var observed=phase==='STARTING'&&!failedStart?'starting':phase==='STOPPING'?'stopping':null;
if(observed){
var observedKey=observed+':'+intent.requested_at;
if(!autoObservedOperation||autoObservedOperation.key!==observedKey)autoObservedOperation={key:observedKey,t0:Date.now(),tick:autoClockTick()};
if(autoElapsedMs(autoObservedOperation)>120000)return 'unconfirmed';
}else autoObservedOperation=null;
if(phase==='STARTING')return failedStart?null:'starting';
if(phase==='STOPPING')return 'stopping';
if(phase==='UNKNOWN')return 'unknown';
if(model.awaiting)return intent.requested==='off'?'stopping':'starting';
if(model.transitioning)return intent.requested==='off'?'stopping':['RUNNING','HELD'].indexOf(phase)>=0?null:'starting';
return null;
}
var PROBE_APPLIED=null,PROBE_LOG_KEY='homensai-vpn-probe-log-open',PROBE_LOG_ROWS=null,PROBE_RPC='homensai-vpn',PROBE_LEVELS={1:[60,300],2:[30,120],3:[20,60],4:[15,45],5:[10,30]},PROBE_DRAFT=null,PROBE_BUSY=false,PROBE_LOG_OPEN=false;
function probeDecision(row){
var level=bi('level ','уровень ')+row.level,cadence=bi('check every ','проверка раз в ')+row.interval+bi(' s, websites every ',' с, сайты раз в ')+row.measure_interval+bi(' s',' с');
var role=row.role==='source'?bi('primary channel','основной канал'):row.role==='target'?bi('reserve channel','резервный канал'):bi('channel','канал');
if(row.kind==='level')return [bi('Level ','Выбран уровень ')+row.level,cadence+'; '+(row.boost_enabled?bi('boost on','ускорение включено'):bi('boost off','ускорение выключено'))];
if(row.kind==='boost-start')return [bi('Boost started','Ускорение включено'),role+bi(' failed a check; checks every ',' не прошёл проверку; проверка раз в ')+row.boost_interval+bi(' s for 10 min (',' с на 10 мин (')+level+')'];
if(row.kind==='suspicion-start'||row.kind==='suspicion-end'){
var ev=row.evidence||{},why={'rx-stall':bi('sends data but receives nothing','отправляет данные, но ничего не получает')+(ev.stalled_s!=null?bi(' for '+Math.round(ev.stalled_s)+' s',' '+Math.round(ev.stalled_s)+' с'):''),
'wg-handshake-stale':bi('WireGuard handshake is older than 3 min while sending','рукопожатие WireGuard старше 3 мин при отправке данных'),
'link-missing':bi('the tunnel interface disappeared','интерфейс туннеля пропал'),
'cusum-loss':bi('heartbeat echoes keep getting lost','ответы пульса теряются снова и снова')}[row.reason]||String(row.reason||'');
if(row.kind==='suspicion-start')return [bi('Suspicion: dense checks','Подозрение: частые проверки'),role+' '+why+bi('; full checks every ','; полные проверки раз в ')+row.dense_interval+bi(' s. A suspicion alone never switches.',' с. Одно подозрение никогда не переключает.')];
var ended={'false-alarm':bi('Suspicion cleared: checks passed','Подозрение снято: проверки пройдены'),'failure-confirmed':bi('Suspicion confirmed by failed checks','Подозрение подтверждено неудачными проверками'),'switched':bi('Suspicion ended: Auto switched','Подозрение завершено: Auto переключил канал'),'expired':bi('Suspicion ended without confirmation','Подозрение завершено без подтверждения'),'cancelled':bi('Suspicion ended: Auto is not watching','Подозрение завершено: Auto не наблюдает')};
return [ended[row.result]||row.result,role+'; '+(row.failures||0)+bi(' failed of ',' неудачных из ')+(row.checks||0)+bi(' checks in ',' проверок за ')+(row.duration||0)+bi(' s; back to ',' с; возврат на ')+level];
}
var results={'switched':bi('Boost ended: the channel was switched','Ускорение завершено: было переключение'),'failure-confirmed':bi('Boost ended: failure confirmed','Ускорение завершено: сбой подтверждён'),'false-alarm':bi('Boost ended: false alarm, the channel recovered','Ускорение завершено: ложная тревога, канал восстановился'),'disabled':bi('Boost turned off by the owner','Ускорение выключено владельцем')};
return [results[row.result]||row.result,role+'; '+row.failures+bi(' failed checks in ',' неудачных проверок за ')+Math.round((row.duration||0)/60)+bi(' min; back to ',' мин; возврат на ')+level];
}
function statsModeModel(source,now){
var s=(source&&source.stats_mode&&typeof source.stats_mode==='object')?source.stats_mode:null;
if(s)return {diagnostic:s.mode==='diagnostic',until:Number(s.until)||0};
var settings=(source&&source.settings)||{},until=Number(settings.stats_until)||0;
return {diagnostic:settings.stats_mode==='diagnostic'&&until>now,until:until};
}
function collectionModel(status){
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000,m=statsModeModel(status||{},now);
var sm=(status&&status.stats_mode)||{};
return {diagnostic:m.diagnostic,until:m.until,storage:sm.storage||{},retention:sm.retention,capacity:sm.capacity,
saveRetention:function(kind,value){return rpc.declare({object:PROBE_RPC,reject:true,method:'setup_stats',params:['mode','retention',kind==='time'?'days':'mb'],expect:{}})('retention',kind,value);},
save:function(mode,hours){return mode==='work'?rpc.declare({object:PROBE_RPC,reject:true,method:'setup_stats',params:['mode'],expect:{}})('work')
:rpc.declare({object:PROBE_RPC,reject:true,method:'setup_stats',params:['mode','hours'],expect:{}})('diagnostic',hours);},
notify:function(text){ui.addNotification(null,E('p',{},text));}};
}
var TG_ITEMS=[
['servers','Connected servers and their state','Подключённые серверы и их состояние','One line per server: name, protocol, OK or error code, response time. (Period reports: hours up/down per server.)','По строке на сервер: имя, протокол, OK или код ошибки, время ответа. (В сводках: часы работы и простоя сервера.)'],
['events','State changes','Изменения состояния','How many times a server changed state in the period, with the last ones listed.','Сколько раз сервер менял состояние за период, последние перечислены.'],
['traffic','VPN traffic','Трафик VPN','Gigabytes through the VPN this month (period reports: WAN and VPN traffic).','Гигабайты через VPN в этом месяце (в сводках: трафик WAN и VPN).'],
['delta','Traffic since the last report','Трафик с прошлого отчёта','How much traffic passed since the last confirmed report.','Сколько трафика прошло с прошлого подтверждённого отчёта.'],
['controller','Auto controller state','Состояние контроллера Auto','One line: what the automatic switching is doing now.','Одна строка: что сейчас делает автопереключение.'],
['controller_events','Controller events','События контроллера','Attempts, trials and switches during the period, with codes.','Попытки, тесты и переключения за период, с кодами.'],
['controller_totals','Controller monthly totals','Итоги контроллера за месяц','Attempts, passed trials, commits and rollbacks this month.','Попытки, пройденные тесты, переключения и откаты за месяц.'],
['gaps','Monitoring gaps and notes','Пропуски наблюдений и пометки','How often monitoring missed a check, plus the standard reading notes.','Сколько раз мониторинг пропустил проверку и стандартные пометки.']];
var TG_PRESETS={minimum:['servers'],standard:['servers','events','traffic','controller'],maximum:TG_ITEMS.map(function(i){return i[0];}),brief:['brief']};
var RECOVERY_PRESETS={"fast_recovery":{"attempt_limit":3,"attempt_window":15,"cooldown":60,"failures":3,"min_dwell":60,"primary_stable":60,"primary_successes":3,"priority_member":"primary","rescue_stable":10,"return_policy":"healthy_primary","successes":2},"hold_reserve":{"attempt_limit":3,"attempt_window":15,"cooldown":180,"failures":3,"min_dwell":180,"primary_stable":60,"primary_successes":3,"priority_member":"primary","rescue_stable":10,"return_policy":"hold_reserve","successes":2},"stability":{"attempt_limit":3,"attempt_window":15,"cooldown":300,"failures":5,"min_dwell":300,"primary_stable":300,"primary_successes":5,"priority_member":"primary","rescue_stable":20,"return_policy":"healthy_primary","successes":3}};
function faultCurrentBinding(status,inventory){
status=status||{};inventory=inventory||{};
var now=(typeof routerWall==='function'?routerWall():Date.now()/1000),native=(status||{}).native_failover||{},settings=(inventory||{}).settings||{};
var source=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'source',now):null,target=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'target',now):null;
var model=typeof vendorDiagnosticsModel==='function'?vendorDiagnosticsModel(status,inventory,now):null,coord=model&&model.coordination;
var fresh=!status.rpc_error&&!status.error&&Number.isFinite(status.time)&&0<=now-status.time&&now-status.time<=90&&Number.isFinite(native.time)&&0<=now-native.time&&now-native.time<=30;
var healthy=source&&target&&Number.isFinite(source.time)&&0<=now-source.time&&now-source.time<=90&&Number.isFinite(target.time)&&0<=now-target.time&&now-target.time<=90&&source.code===null&&target.code===null&&source.dns_ok===true&&target.dns_ok===true&&Number.isInteger(source.https_success)&&source.https_success>=2&&Number.isInteger(target.https_success)&&target.https_success>=2;
var ready=!!(fresh&&native.state==='OBSERVING'&&native.certified===true&&settings.native_session_loss===true&&source&&target&&healthy&&native.source===source.id&&native.target===target.id&&typeof native.vendor_identity==='string'&&/^[0-9a-f]{64}$/.test(native.vendor_identity)&&native.source_generation===source.vendor_generation&&native.target_generation===target.vendor_generation&&coord&&coord.known&&coord.state==='READY'&&coord.code==='CROSS-TUNNEL-READY'&&coord.source===source.vendor_tunnel_id&&coord.target===target.vendor_tunnel_id);
var pairMode=settings.pair_auto_mode==='router-probed-ipv4';
if(pairMode){
var running=(status.auto_control||{}).pair_phase==='RUNNING';
var path=typeof channelPathSelection==='function'?channelPathSelection(status,now,source&&source.id,target&&target.id):null;
var selected=path&&path.selected&&source&&path.selected===source.id?'source':path&&path.selected&&target&&path.selected===target.id?'target':null;
ready=!!(fresh&&running&&selected&&healthy&&settings.native_session_loss===true&&native.mode==='continuous-pair'&&native.proof_scope==='router-probed-ipv4'&&source&&target&&native.source===source.id&&native.target===target.id&&coord&&coord.known&&coord.state==='READY'&&coord.code==='CROSS-TUNNEL-READY');
if(selected==='target'){var original=source;source=target;target=original;}
}
return {ready:ready,source:source,target:target,pairMode:pairMode,certificate:pairMode&&source&&target?source.vendor_generation+target.vendor_generation:native.vendor_identity||null};
}
function faultBlockers(status,inventory,source){
var native=status.native_failover||{},settings=(inventory||{}).settings||{},profiles=status.profiles||[],now=(typeof routerWall==='function'?routerWall():Date.now()/1000);
var reasons=[],hash=function(tab,label){return E('a',{'class':'cbi-button','href':'#'+tab},label);};
var target=faultCurrentBinding(status,inventory).target;
if(!settings.plan_source||!settings.plan_target||!source)reasons.push({en:'No primary and reserve VPN are chosen.',ru:'Не выбраны основной и резервный VPN.',link:hash('settings',bi('Go to Settings → Channels: primary and reserve','Перейти в «Настройки → Каналы: основной и резерв»'))});
if(status.rpc_error||!(0<=now-status.time&&now-status.time<=90))reasons.push({en:'The router sends no fresh data, so the monitor may not be running.',ru:'Роутер не присылает свежих данных, возможно, мониторинг не работает.',link:hash('settings',bi('Check Monitoring service in Settings → System and diagnostics','Проверить «Служба мониторинга» в «Настройки → Система и диагностика»'))});
var current=faultCurrentBinding(status,inventory);
if(!current.ready&&!current.pairMode)reasons.push({en:'The current tunnel identity, fresh coordination and a certificate for exactly these current profiles must agree. The router independently rechecks the private certificate.',ru:'Текущая идентичность туннеля, свежая координация и сертификат именно этих текущих профилей должны совпадать. Роутер независимо перепроверяет закрытый сертификат.',link:hash('channels',bi('Review current tunnel observations','Проверить текущие наблюдения туннелей'))});
if(settings.native_session_loss===false||settings.native_session_loss==='0')reasons.push({en:'You have not allowed a short reconnection of calls and sessions (Settings → How fast to switch → Allow a brief drop of calls and downloads).',ru:'Вы не разрешили короткое переподключение звонков и сессий («Настройки → Как быстро переключать» → «Разрешить короткий обрыв звонков и загрузок»).',link:hash('settings',bi('Go to Settings → How fast to switch and tick Allow a brief drop of calls and downloads','Перейти в «Настройки → Как быстро переключать» и включить «Разрешить короткий обрыв звонков и загрузок»'))});
if(target&&profileHealth(target,now).state!=='healthy')reasons.push({en:'The reserve VPN does not work now; the test needs a healthy reserve.',ru:'Резервный VPN сейчас не работает; для теста нужен исправный резерв.',link:hash('home',bi('Check the Reserve card on Home','Проверить карточку «Резерв» на «Главной»'))});
var running=['OBSERVING','COMMITTED'].indexOf(native.state)>=0;
if(!running)reasons.push({en:'Auto is not on. The test requires a confirmed current channel and running Auto.',ru:'Auto не включён. Для теста нужен подтверждённый текущий канал и работающий Auto.',link:hash('home',bi('Turn Auto on with the Auto switch on Home','Включить Auto переключателем на «Главной»'))});
else if(!current.pairMode&&native.certified!==true)reasons.push({en:'This fault trial requires an independent client-confirmed certificate. Router-probed Auto may already be running; this is a separate permission for deliberate interruption.',ru:'Для этого теста сбоя нужен отдельный сертификат с подтверждением LAN-клиента. Router-probed Auto при этом может уже работать; это отдельное разрешение на преднамеренное прерывание.',link:[hash('settings',bi('Go to Settings → LAN trial','Перейти в «Настройки» → LAN-тест')),' ',helpLink('helper-what',bi('Help: how to run the LAN helper','Помощь: как запустить LAN-помощник'))]});
else if(!(0<=now-native.time&&now-native.time<=30))reasons.push({en:'The controller status is old.',ru:'Статус контроллера устарел.',link:hash('home',bi('Check the Auto status line on Home','Посмотреть строку состояния Auto на «Главной»'))});
if(current.pairMode&&!current.ready&&!reasons.length)reasons.push({en:'The current pair is not ready yet. Press Check now and check both channel cards on Home (Console: Channels tab).',ru:'Текущая пара ещё не готова. Нажмите «Проверить сейчас» и проверьте обе карточки каналов на «Главной» (в «Пульте» — вкладка «Каналы»).',link:hash('home',bi('Home','Главная'))});
if(!reasons.length)reasons.push({en:'The router refused to start the test.',ru:'Роутер отказался запускать тест.',link:errorCodeLink('FAULT-CERTIFIED-AUTO-REQUIRED')});
return reasons;
}
function loadInventory(attempt){
return inventoryCall().then(function(data){
if(!data||typeof data!=='object'||!Array.isArray(data.profiles)||!Array.isArray(data.servers)||!data.settings||typeof data.settings.enabled!=='boolean')throw new Error('RPC-INVENTORY-INVALID');
return data;
}).catch(function(){
if(attempt<2)return new Promise(function(resolve){setTimeout(resolve,250*(attempt+1));}).then(function(){return loadInventory(attempt+1);});
return {profiles:[],servers:[],settings:{},error:'RPC-INVENTORY-UNAVAILABLE'};
});
}
var UI_DISPLAY_GRACE=25;
function observationValidFor(row){var n=row&&row.observation_valid_for;return (Number.isFinite(n)&&n>=30&&n<=900?n:90)+UI_DISPLAY_GRACE;}
function observationFresh(row,now){return !!row&&Number.isFinite(row.time)&&Number.isFinite(now)&&now-row.time>=-5&&now-row.time<=observationValidFor(row);}
var UI_STATUS_REQUEST_SEQUENCE=0,UI_STATUS_ORDER=new WeakMap();
var UI_HISTORY=null,UI_HISTORY_AT=0,UI_HISTORY_BUSY=false;
function uiHistoryDue(){
var page=typeof activeTab==='string'?activeTab:'';
var every=['statistics','events','services','tests','analytics','switches','collection'].indexOf(page)>=0?60000:300000;
return !UI_HISTORY_BUSY&&Date.now()-UI_HISTORY_AT>=every;
}
function uiHistoryRefresh(){
if(!uiHistoryDue()||typeof rpc==='undefined'||!rpc.declare)return;
UI_HISTORY_BUSY=true;
Promise.resolve().then(function(){return rpc.declare({object:'homensai-vpn',method:'history',expect:{}})();})
.then(function(h){if(h&&typeof h==='object'&&!h.error){var first=!UI_HISTORY;UI_HISTORY=h;UI_HISTORY_AT=Date.now();if(first&&typeof UI_STATUS_REFRESH==='function')UI_STATUS_REFRESH();}})
.catch(function(){UI_HISTORY_AT=Date.now()-240000;}).finally(function(){UI_HISTORY_BUSY=false;});
}
function uiMergeHistory(status){
if(!status||typeof status!=='object'||!Array.isArray(status.history_split)||!UI_HISTORY)return status;
status.history_split.forEach(function(path){
var value=UI_HISTORY[path];if(value===undefined)return;
var keys=path.split('.'),node=status;
if(keys.some(function(k){return k==='__proto__'||k==='constructor'||k==='prototype';}))return;
for(var i=0;i<keys.length-1;i++){if(!node[keys[i]]||typeof node[keys[i]]!=='object')return;node=node[keys[i]];}
node[keys[keys.length-1]]=value;
});
return status;
}
function uiStatusRequest(call){
uiHistoryRefresh();
var order=++UI_STATUS_REQUEST_SEQUENCE,tick=typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now()/1000:Date.now()/1000;
var promise=Promise.resolve().then(call).then(function(status){if(status&&typeof status==='object'){uiMergeHistory(status);UI_STATUS_ORDER.set(status,order);if(Number.isFinite(status.server_time))UI_STATUS_CLOCKS.set(status,{server:status.server_time,tick:tick});}return status;});
UI_STATUS_ORDER.set(promise,order);return promise;
}
function uiStatusOrder(value){return value&&typeof value==='object'?UI_STATUS_ORDER.get(value)||0:0;}
function uiStatusFailure(current,order){
var failed=Object.assign({},current,{rpc_error:'RPC-UNAVAILABLE',server_time:typeof routerWall==='function'?routerWall():Date.now()/1000});
UI_STATUS_ORDER.set(failed,order);return failed;
}
function uiNewestStatus(current,next){
if(!current||current===next||!next)return next||current;
var before=uiStatusOrder(current),after=uiStatusOrder(next);
return before&&(!after||after<before)?current:next;
}
var UI_OPERATION_REFRESH=function(){},UI_STATUS_REFRESH=function(){};
var UI_STATUS_CLOCKS=new WeakMap();
var UI_CLOCK_SKEW=0;
function routerWall(){return Date.now()/1000+UI_CLOCK_SKEW;}
function statusNow(status){
var wall=Date.now()/1000;
if(!status||typeof status!=='object'||!Number.isFinite(status.server_time)||status.server_time<=0||status.server_time>253370764799)return wall;
var tick=typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now()/1000:wall;
var saved=UI_STATUS_CLOCKS.get(status);
if(!saved){saved={server:status.server_time,tick:tick};UI_STATUS_CLOCKS.set(status,saved);}
var value=saved.server+Math.max(0,tick-saved.tick);UI_CLOCK_SKEW=value-wall;return value;
}
function websiteMs(value){return (Math.floor(value*10+.5)/10).toFixed(1);}
var WEBSITE_METRIC='websites-https-mean-ms-v1',WEBSITE_TARGET_SET='google-cloudflare-wikipedia-v1';
var WEBSITE_URLS={google:'https://www.google.com/generate_204',cloudflare:'https://www.cloudflare.com/cdn-cgi/trace',wikipedia:'https://www.wikipedia.org/'};
var UI_LAST_DELAY={};
function lastHistoryDelay(status,id){
var h=(status||{}).website_response_history||{},side=Array.isArray(h.pair)?h.pair.indexOf(id):-1;
if(side<0||!Array.isArray(h.rows))return null;
for(var i=h.rows.length-1;i>=0;i--){var r=h.rows[i];if(Array.isArray(r)&&Number.isInteger(r[side+3])&&r[side+3]>0&&Number.isFinite(r[side+1]))return {rtt_ms:r[side+1]/(10*r[side+3]),time:r[0]+30,metric:h.metric};}
return null;
}
function delayAge(seconds){seconds=Math.max(0,Math.round(seconds));return seconds<90?seconds+' '+bi('s ago','с назад'):seconds<5400?Math.round(seconds/60)+' '+bi('min ago','мин назад'):Math.round(seconds/3600)+' '+bi('h ago','ч назад');}
function pingReading(p,status,now){
if(!p||typeof p!=='object')return null;
var best=null;
function take(x){if(x&&typeof x==='object'&&Number.isFinite(x.rtt_ms)&&x.rtt_ms>=0&&x.rtt_ms<=60000&&Number.isFinite(x.time)&&(!best||x.time>best.time))best={rtt_ms:x.rtt_ms,time:x.time,target:typeof x.target==='string'?x.target:null};}
if(p.ping&&p.ping.metric==='icmp-rtt-ms'&&p.ping.state==='ok')take(p.ping);
take(p.ping_last);
if(!best)return null;
var at=Number.isFinite(now)?now:(typeof statusNow==='function'&&status?statusNow(status):Date.now()/1000),age=Math.max(0,at-best.time);
return {rtt_ms:best.rtt_ms,time:best.time,age:age,target:best.target,text:websiteMs(best.rtt_ms)+' '+bi('ms','мс')+' ('+delayAge(age)+')'};
}
function channelPingModel(p,status,now){
if(status&&typeof status.response_metric==='string'&&status.response_metric.indexOf('icmp-')===0)return channelIcmpModel(p,status,now);
return channelWebsiteModel(p,status,now);
}
function channelDelayModel(p,status,now){
var ping=status&&typeof status.response_metric==='string'&&status.response_metric.indexOf('icmp-')===0;
var model=channelPingModel(p,status,now),id=p&&p.id;
if(!id)return model;
if(ping){
var r=pingReading(p,status,now);
if(!r)return model;
return {state:model.state==='ok'?'ok':'last',code:model.state==='ok'?null:model.code,rtt_ms:r.rtt_ms,successes:model.successes,kind:'ping',
time:r.time,age:r.age,target:r.target||String(status.response_metric).slice(5),text:r.text};
}
if(model.state==='ok'&&Number.isFinite(model.rtt_ms)){UI_LAST_DELAY[id+'|websites']={rtt_ms:model.rtt_ms,time:now};return model;}
if(model.state==='inactive')return model;
var last=UI_LAST_DELAY[id+'|websites'];
if(!last){var h=lastHistoryDelay(status,id);if(h&&h.metric===WEBSITE_METRIC)last=h;}
if(!last)return model;
return {state:'last',code:model.code,rtt_ms:last.rtt_ms,successes:model.successes,kind:model.kind,
text:websiteMs(last.rtt_ms)+' '+bi('ms','мс')+' · '+bi('three sites','три сайта')+' · '+bi('last measured ','последний замер ')+delayAge(now-last.time)};
}
function channelIcmpModel(p,status,now){
var x=p&&p.ping,target=String(status.response_metric).slice(5);
function no(state,code){return {state:state,code:code,rtt_ms:null,successes:0,kind:'ping',text:bi('No fresh ping','Нет свежего пинга')};}
if(!status||status.rpc_error||status.error)return no('unavailable','STATUS-REQUEST-FAILED');
if(!observationFresh(status,now))return no('stale','MONITOR-DATA-STALE');
if(!p||!p.interface||p.administrative_state==='disabled')return no('inactive','PING-UNAVAILABLE');
if(!x||x.state==='checking')return no('checking','PING-PENDING');
if(x.metric!=='icmp-rtt-ms'||x.target!==target||x.interface!==p.interface)return no('checking','PING-PENDING');
if(!Number.isFinite(x.time)||!Number.isFinite(x.valid_for)||x.valid_for<=0||x.valid_for>465||now-x.time< -5||now-x.time>x.valid_for+(typeof UI_DISPLAY_GRACE==='number'?UI_DISPLAY_GRACE:0))return no('stale','PING-DATA-STALE');
if(x.state!=='ok'||!Number.isFinite(x.rtt_ms))return no(x.state==='failed'?'failed':'unavailable',x.code||'PING-FAILED');
return {state:'ok',code:null,rtt_ms:x.rtt_ms,successes:1,kind:'ping',text:websiteMs(x.rtt_ms)+' '+bi('ms','мс')+' · '+bi('ping ','пинг ')+target};
}
function channelWebsiteModel(p,status,now){
var x=p&&p.website_response,n=x&&Number.isInteger(x.successes)&&x.successes>=0&&x.successes<=3?x.successes:0;
function no(state,code){return {state:state,code:code,rtt_ms:null,successes:n,text:bi('No complete three-site check','Нет полной проверки трёх сайтов')+' · '+n+'/3'};}
if(!status||status.rpc_error||status.error)return no('unavailable','STATUS-REQUEST-FAILED');
if(!observationFresh(status,now))return no('stale','MONITOR-DATA-STALE');
if(!p||!p.interface||p.administrative_state==='disabled')return no('inactive','WEBSITE-UNAVAILABLE');
if(!x)return no('checking','WEBSITE-CHECK-PENDING');
if(x.metric!==WEBSITE_METRIC||x.target_set!==WEBSITE_TARGET_SET||p.vendor_state!=='SETTLED'||typeof p.vendor_generation!=='string'||!/^[a-f0-9]{32}$/.test(p.vendor_generation)||x.generation!==p.vendor_generation||x.interface!==p.interface||typeof p.vendor_tunnel_id!=='string'||p.vendor_tunnel_id!==p.protocol+':'+p.interface||x.vendor_tunnel_id!==p.vendor_tunnel_id)return no('checking','WEBSITE-IDENTITY-CHANGED');
if(x.state==='checking')return no('checking','WEBSITE-CHECK-PENDING');
if(x.state==='inactive'||x.state==='unavailable')return no(x.state,'WEBSITE-UNAVAILABLE');
if(!Number.isFinite(x.time)||!Number.isFinite(x.valid_for)||x.valid_for<=0||x.valid_for>465||now-x.time< -5||now-x.time>x.valid_for||x.state==='stale')return no('stale','WEBSITE-DATA-STALE');
if(x.state!=='ok')return no(x.state==='partial'?'partial':'failed',x.state==='partial'?'WEBSITE-PARTIAL':'WEBSITE-RESPONSE-FAILED');
var results=x.results,seen={},sum=0;
if(x.successes!==3||x.attempted!==3||!Array.isArray(results)||results.length!==3)return no('unavailable','WEBSITE-UNAVAILABLE');
if(!results.every(function(r){if(!r||!Object.prototype.hasOwnProperty.call(WEBSITE_URLS,r.id)||seen[r.id]||r.url!==WEBSITE_URLS[r.id]||r.state!=='ok'||r.code!=null||!Number.isFinite(r.elapsed_ms)||r.elapsed_ms<0||r.elapsed_ms>6000)return false;seen[r.id]=true;sum+=r.elapsed_ms;return true;})||!Number.isFinite(x.avg_ms)||x.avg_ms<0||x.avg_ms>6000||Math.abs(x.avg_ms-sum/3)>.051)return no('unavailable','WEBSITE-UNAVAILABLE');
return {state:'ok',code:null,rtt_ms:x.avg_ms,successes:3,text:websiteMs(x.avg_ms)+' '+bi('ms','мс')};
}
function responseHistoryKind(h){return !h?null:h.metric===WEBSITE_METRIC&&h.target_set===WEBSITE_TARGET_SET?'websites':h.metric==='icmp-rtt-ms'&&h.target_set==='icmp-echo'?'ping':null;}
var UI_DATA_CAUSE=null;
function dataCause(status,now){
if(!status||status.rpc_error)return {code:'STATUS-REQUEST-FAILED',text:bi('the page got no answer from the router program','страница не получила ответ от программы на роутере')};
if(!observationFresh(status,now)&&status.served_code==='STATUS-SNAPSHOT-OLD'&&Number.isFinite(status.served_age))return {code:'STATUS-SNAPSHOT-OLD',text:bi('the router program has not refreshed its status snapshot for '+Math.round(status.served_age)+' s','программа роутера не обновляла снимок состояния уже '+Math.round(status.served_age)+' с')};
if(!observationFresh(status,now))return {code:'MONITOR-DATA-STALE',text:bi('the router has not sent fresh data'+(Number.isFinite(status.time)?' for '+Math.round(now-status.time)+' s':''),'роутер не присылает свежие данные'+(Number.isFinite(status.time)?' уже '+Math.round(now-status.time)+' с':''))};
return {code:'VENDOR-OBSERVATION-PENDING',text:bi('the monitor has not finished observing this channel yet (up to a minute after a start or change)','мониторинг ещё не закончил наблюдение этого канала (до минуты после запуска или изменения)')};
}
function profileHealth(profile,now){
if(!profile.interface||profile.administrative_state==='disabled')return {state:'inactive',label:bi('Inactive','Неактивен')};
if(!observationFresh(profile,now))return {state:'unknown',label:bi('Check data unavailable','Нет данных проверки')};
if(['CHECK-001','CHECK-LIMIT'].indexOf(profile.code)>=0)return {state:'checking',label:bi('Checking','Проверяется')};
if(profile.code)return {state:'failed',label:bi('Failed','Сбой')};
if(profile.dns_ok===true&&profile.https_success>=2)return {state:'healthy',label:bi('Healthy','Работает')};
return {state:'checking',label:bi('Checking','Проверяется')};
}
var UI_TRANSITION_STATES=['ARMED','APPLYING','WAIT-CLIENT','RESTORING'],UI_TRANSITION_GRACE=15;
function uiTransitionModel(status,now){
status=status||{};var ns=status.native_failover||{};
if(UI_TRANSITION_STATES.indexOf(ns.state)<0||Array.isArray(ns.blockers)&&ns.blockers.length||status.rpc_error||status.error||!observationFresh(status,now)||!Number.isFinite(ns.time)||now-ns.time< -5)return {live:false,overdue:false,state:null};
var started=Number.isFinite(ns.started)&&ns.started<=ns.time+5&&ns.time-ns.started<=125?ns.started:null;
var deadline=Number.isFinite(ns.deadline)&&ns.deadline>=ns.time-125&&ns.deadline<=(started||ns.time)+125?ns.deadline:(started||ns.time)+120;
var phase=now<=deadline?'running':now<=deadline+UI_TRANSITION_GRACE?'checking':'overdue';
var state=ns.state==='RESTORING'&&(ns.restore_proof_source==='vendor-rebuild'||ns.reason==='SUPERVISOR-RECOVERY')?'RECOVERING':ns.state;
return {live:phase!=='overdue',overdue:phase==='overdue',phase:phase,state:state,started:started,deadline:deadline};
}
var UI_RECOVERY_CODES=['PAIR-RECOVERY-REQUIRED','PAIR-STATE-UNVERIFIED','JOURNAL-INTEGRITY-FAILED'];
function uiBootResuming(status,now){
var b=(status||{}).boot_resume,intent=(status||{}).auto_control||{};
return !!b&&typeof b==='object'&&/^(WAITING|RESUMED)$/.test(b.state)&&Number.isFinite(b.time)&&now-b.time>=-5&&now-b.time<=240&&intent.requested!=='on';
}
function uiRecoveryModel(status,now){
status=status||{};if(status.rpc_error||status.error||!observationFresh(status,now))return null;
if(uiBootResuming(status,now))return null;
var ns=status.native_failover||{},intent=status.auto_control||{},t=uiTransitionModel(status,now);
if(t.overdue)return {code:'SWITCH-RESULT-UNCONFIRMED',stage:t.state,deadline:t.deadline};
if(t.live)return null;
var blockers=Array.isArray(ns.blockers)?ns.blockers:[],failure=intent.failure&&intent.failure.code;
var code=blockers.filter(function(c){return UI_RECOVERY_CODES.indexOf(c)>=0;})[0]||(UI_RECOVERY_CODES.indexOf(failure)>=0&&intent.requested!=='on'?failure:null);
return code?{code:code,stage:null,deadline:null}:null;
}
function uiRecoveryText(recovery){
if(!recovery)return '';
if(recovery.code==='SWITCH-RESULT-UNCONFIRMED')return bi('The router did not report the end of the switch by its deadline. The channel is not verified; do not repeat the switch. Stop remains available.','Роутер не сообщил о завершении переключения к предельному сроку. Канал не подтверждён; не повторяйте переключение. Stop остаётся доступен.');
var text=typeof AUTO_REMEDIES!=='undefined'&&AUTO_REMEDIES.unfinished?AUTO_REMEDIES.unfinished.text:['A previous switch did not finish; recovery is needed.','Предыдущее переключение не завершилось; нужно восстановление.'];return bi(text[0],text[1]);
}
var UI_STAGE_TEXT={ARMED:['Preparing','Подготовка'],APPLYING:['Applying router rules','Применение правил роутера'],'WAIT-CLIENT':['Checking the new route','Проверка нового маршрута'],RESTORING:['Restoring the previous route','Возврат прежнего маршрута'],RECOVERING:['Recovery after an interrupted switch','Восстановление после прерванного переключения'],QUEUED:['Waiting for the controller','Ожидание контроллера'],CLAIMED:['Accepted by the controller','Принято контроллером'],SENT:['Sending the request','Отправка запроса']};
function uiClock(seconds){seconds=Math.max(0,Math.floor(seconds));return Math.floor(seconds/60)+':'+('0'+seconds%60).slice(-2);}
var UI_SWITCH_AVG=null,UI_SWITCH_MEASURED=56;
var UI_INSTANT_EXPECTED=4;
function uiOperationTimer(stage,elapsed,remaining,checking,instant){
var text=stage&&UI_STAGE_TEXT[stage]?bi(UI_STAGE_TEXT[stage][0],UI_STAGE_TEXT[stage][1]):'';
if(Number.isFinite(elapsed))text+=(text?' · ':'')+uiClock(elapsed)+bi(' elapsed',' прошло');
if(Number.isFinite(elapsed)&&!checking){
var expected=instant?UI_INSTANT_EXPECTED:Math.round((Number.isFinite(UI_SWITCH_AVG)?UI_SWITCH_AVG:UI_SWITCH_MEASURED)*1.25),left=expected-elapsed;
text+=(text?' · ':'')+(left>=1?bi('about ','ещё около ')+uiClock(left)+bi(' (expected ',' (ожидается ')+uiClock(expected)+')':bi('longer than expected (','дольше ожидаемого (')+uiClock(expected)+')');
if(left<1&&Number.isFinite(remaining))text+=' · '+bi('limit in ','предел через ')+uiClock(remaining);
return text;
}
if(checking)text+=(text?' · ':'')+bi('checking the result','проверяем результат');
else if(Number.isFinite(remaining))text+=(text?' · ':'')+bi('limit in ','предел через ')+uiClock(remaining);
return text;
}
function channelAliveText(direction,status,now){var m=status&&typeof manualControlModel==='function'?manualControlModel(status,now):null;return m&&m[direction]&&m[direction].allowed?bi('Live, you can switch to it manually','Живой, можно переключиться на него вручную'):bi('Live; manual switching is unavailable now','Живой; ручное переключение сейчас недоступно');}
function statusServedAt(status,now){var t=status&&status.server_time;return Number.isFinite(t)&&t>0&&t<=now+5?Math.min(t,now):now;}
function channelPathSelection(status,now,sourceId,targetId){
status=status||{};var native=status.native_failover||{},path=status.channel_path;
var required=native.mode==='continuous-pair'||native.proof_scope==='router-probed-ipv4'||!!(path&&(path.mode==='continuous-pair'||path.selection_proof==='fw3-kernel-marking')),authoritative=required||Object.prototype.hasOwnProperty.call(status,'channel_path');
var result={authoritative:authoritative,selected:null,moving:false,code:authoritative?'KERNEL-POLICY-UNVERIFIED':null};
if(!authoritative)return result;
if(status.rpc_error||status.error){result.code='STATUS-REQUEST-FAILED';return result;}
if(!observationFresh(status,now)){result.code='MONITOR-DATA-STALE';return result;}
if(!path||typeof path!=='object'||Array.isArray(path))return result;
if(required&&path.transitioning===true&&uiTransitionModel(status,now).live&&(!sourceId||!path.source_profile_id||path.source_profile_id===sourceId)&&(!targetId||!path.target_profile_id||path.target_profile_id===targetId)){result.moving=true;result.code=null;return result;}
if(required&&(path.mode!=='continuous-pair'||path.selection_proof!=='fw3-kernel-marking'||!Number.isFinite(path.valid_for)||path.valid_for<=0||path.valid_for>15||!Number.isFinite(path.checked_at)||path.time!==path.checked_at))return result;
var maxAge=required?path.valid_for:30;
var checkedAt=required?path.checked_at:path.time;
var servedAt=statusServedAt(status,now);
if(!Number.isFinite(checkedAt)||servedAt-checkedAt< -5||servedAt-checkedAt>maxAge){result.code=required?'KERNEL-POLICY-UNVERIFIED':'MONITOR-DATA-STALE';result.expired=Number.isFinite(checkedAt)&&servedAt-checkedAt>maxAge;return result;}
var source=path.source_profile_id,target=path.target_profile_id;
if(typeof source!=='string'||!source||typeof target!=='string'||!target||source===target||sourceId&&source!==sourceId||targetId&&target!==targetId){result.code='PAIR-POLICY-UNVERIFIED';return result;}
result.moving=path.transitioning===true;
if(result.moving){result.code=null;return result;}
if(path.confirmed!==true||required&&path.kernel_policy_verified!==true)return result;
if(path.active_profile_id!==source&&path.active_profile_id!==target){result.code='PAIR-POLICY-UNVERIFIED';return result;}
result.selected=path.active_profile_id;result.code=null;return result;
}
function savedTransition(entry){
entry=entry||{};
var fields=['from_role','from_profile_id','destination_role','destination_profile_id','route_changed','transition_completed','transition_outcome','activation_reapply','before_policy_role'];
var present=Object.prototype.hasOwnProperty.call(entry,'transition_metadata_present')||fields.some(function(key){return Object.prototype.hasOwnProperty.call(entry,key);});
if(!present)return {present:false};
function role(key,idKey){var value=entry[key],identifier=entry[idKey];return (value==='source'||value==='target')&&typeof identifier==='string'&&/^(openvpn:[0-9]+_[0-9]+|wireguard:peer_[0-9]+)$/.test(identifier)&&entry.source!==entry.target&&identifier===entry[value]?value:null;}
var from=role('from_role','from_profile_id'),to=role('destination_role','destination_profile_id'),changed=entry.route_changed===true,unchanged=entry.route_changed===false;
var outcome=['committed','restored','refused','policy-verified'].indexOf(entry.transition_outcome)>=0?entry.transition_outcome:null;
var invalid=changed&&from&&to&&from===to||unchanged&&from&&to&&from!==to&&outcome!=='refused';
if(invalid){from=null;to=null;}
return {present:true,from:from,to:to,changed:changed,unchanged:unchanged,completed:entry.transition_completed===true,outcome:outcome,reapply:entry.activation_reapply===true,invalid:!!invalid};
}
function channelLampPair(status,inventory){
var path=status.channel_path||{},ns=status.native_failover||{},settings=(inventory||{}).settings||{},rows=status.profiles||[];
var sourceId=settings.plan_source||path.source_profile_id||ns.source,targetId=settings.plan_target||path.target_profile_id||ns.target;
return {source:rows.filter(function(p){return p.id===sourceId;})[0],target:rows.filter(function(p){return p.id===targetId;})[0]};
}
function channelLampTone(status,inventory,role,now,light){
var pair=channelLampPair(status,inventory);
if(status.rpc_error||status.error||!observationFresh(status,now))return {color:'grey',text:typeof dataCause==='function'?dataCause(status,now).text:bi('no router data','нет данных роутера'),carrier:false};
light=light||(typeof autoLightModel==='function'?autoLightModel(status,inventory,now):null);
var confirmed=(typeof heldConfirmedPath==='function'?heldConfirmedPath:manualConfirmedPath)(status,pair.source,pair.target,now);
return manualChannelTone(pair[role],role,confirmed,now,!light||(typeof autoRuns==='function'?autoRuns(light):autoWorking(light)),status);
}
function transitionOrigin(e){var s=e&&e.transition_source;if(['manual','automatic','test','programmatic'].indexOf(s)>=0)return s;return e&&e.action_source==='manual'?'manual':'unknown';}
function retainedTransitions(history){
var events=(history.events||[]).slice().sort(function(a,b){return a.sequence-b.sequence;}),rows=[],open=null,last=null,lastTime=null;
function close(outcome,event,reason){if(!open)return;open.outcome=outcome;open.close_reason=reason||null;open.terminal_state=event&&event.state||null;
if(event&&event.clock_stepped_back===true)open.clock_stepped_back=true;
if(event&&Number.isFinite(event.time)&&event.time>=open.start){open.end=event.time;open.duration=open.applied_at==null||open.clock_stepped_back?null:event.time-open.applied_at;}
rows.push(open);open=null;
}
function identifier(value){return Number.isSafeInteger(value)&&value>0?value:null;}
function begin(e){var transition=savedTransition(e);open={id:identifier(e.attempt_id)||e.sequence,retry_episode_id:identifier(e.retry_episode_id),
prepared_at:e.state==='ARMED'?e.time:null,applied_at:e.state==='APPLYING'?e.time:null,start:e.time,end:null,duration:null,
pair_source:e.source||'unknown',pair_target:e.target||'unknown',
source:transition.present?(transition.from?e[transition.from]:'unknown'):e.source||'unknown',target:transition.present?(transition.to?e[transition.to]:'unknown'):e.target||'unknown',
source_role:transition.present?transition.from:'source',target_role:transition.present?transition.to:'target',transition_metadata_present:transition.present,
kind:['server','channel','protocol'].indexOf(e.transition_kind)>=0?e.transition_kind:'unknown',
trial:e.trial===true,provenance:transitionOrigin(e),outcome:'pending',phases:[],codes:[],probe_evidence:{}};}
events.forEach(function(e){
if(!Number.isFinite(e.time)||e.time<0||e.time>253402300799||!Number.isSafeInteger(e.sequence)||e.sequence<1)return;
if(last!==null&&e.sequence<=last)return;
if(lastTime!==null&&e.time<lastTime){close('unknown',null,'clock-order');last=e.sequence;return;}
lastTime=e.time;
if(last!==null&&e.sequence!==last+1)close('unknown',null,'missing-events');
last=e.sequence;
var transition=savedTransition(e),refused=transition.present&&transition.completed&&transition.outcome==='refused';
if(transition.present&&(!transition.changed||transition.unchanged||transition.reapply)&&!refused)return;
var restoration=transition.present&&transition.completed&&transition.outcome==='restored';
if(restoration&&(!open||identifier(e.attempt_id)&&e.attempt_id!==open.id||e.source&&e.source!==open.pair_source||e.target&&e.target!==open.pair_target)){
close('unknown',null,'next-operation');begin(e);open.operation='restoration';open.applied_at=null;
}
var trialPassed=(e.codes||[]).indexOf('TRIAL-PASSED')>=0;
var starting=e.state==='APPLYING'||e.state==='ARMED'&&!trialPassed;
if(starting){
var same=open&&open.applied_at==null&&(e.state==='APPLYING'||!identifier(e.attempt_id)||identifier(e.attempt_id)===open.id)&&
(!e.attempt_id||e.attempt_id===open.id)&&(!e.source||e.source===open.pair_source)&&(!e.target||e.target===open.pair_target);
if(!same){close('unknown',null,'next-attempt');begin(e);}
else if(e.state==='APPLYING'){open.applied_at=e.time;open.start=e.time;if(['server','channel','protocol'].indexOf(e.transition_kind)>=0)open.kind=e.transition_kind;}
}
if(!open)return;
if(e.clock_stepped_back===true)open.clock_stepped_back=true;
if(e.trial===true)open.trial=true;
if(open.provenance==='unknown'){var origin=transitionOrigin(e);if(origin!=='unknown')open.provenance=origin;}
if((identifier(e.attempt_id)&&e.attempt_id!==open.id)||(e.source&&e.source!==open.pair_source)||(e.target&&e.target!==open.pair_target)){close('unknown',null,'pair-changed');return;}
open.phases.push({state:e.state,time:e.time});
(e.codes||[]).forEach(function(code){if(typeof code==='string'&&/^[A-Z0-9_-]{1,96}$/.test(code)&&open.codes.indexOf(code)<0)open.codes.push(code);});
var evidence=e.probe_evidence||{};
['source_streak_met','reserve_streak_met'].forEach(function(key){if(typeof evidence[key]==='boolean')open.probe_evidence[key]=evidence[key];});
['required_failures','required_successes'].forEach(function(key){if(Number.isInteger(evidence[key])&&evidence[key]>=2&&evidence[key]<=10)open.probe_evidence[key]=evidence[key];});
if(Array.isArray(e.phase_evidence)){
var phases=e.phase_evidence.filter(function(p){return p&&/^[A-Z0-9_-]{1,96}$/.test(p.phase)&&Number.isFinite(p.time)&&p.time<=e.time;});
if(phases.length){open.phases=phases.map(function(p){return {state:p.phase,time:p.time};});if(open.phases[open.phases.length-1].state!==e.state)open.phases.push({state:e.state,time:e.time});}
}
if(transition.present&&transition.completed){
if(transition.outcome==='committed'&&transition.to)close('committed',e);
else if(transition.outcome==='restored'&&transition.to)close(open.operation==='restoration'?'restored':'rolled_back',e);
else if(transition.outcome==='refused')close('refused',e);
else close('unknown',e,'metadata-unverified');
}
else if(!transition.present&&e.state==='COMMITTED')close('committed',e);
else if(!transition.present&&trialPassed)close('trial_passed',e);
else if(!transition.present&&e.state==='ROLLED-BACK')close('rolled_back',e);
else if(!transition.present&&['BLOCKED','STOPPED','STOPPED-ON-RESERVE','EXPIRED'].indexOf(e.state)>=0)close('held',e);
});
close('pending',null);
return rows;
}
var P95_MIN_N=59;
function p95Honest(n){return n>=P95_MIN_N;}
function quantileUpperRank(n,q,conf){
q=q||0.95;conf=conf||0.95;if(!(n>=1))return null;
var lf=[0],i;for(i=1;i<=n;i++)lf.push(lf[i-1]+Math.log(i));
var cum=0;
for(i=0;i<n;i++){cum+=Math.exp(lf[n]-lf[i]-lf[n-i]+i*Math.log(q)+(n-i)*Math.log(1-q));if(cum>=conf-1e-12)return i+1;}
return null;
}
function p95UpperText(value,n,fmt){
if(value==null)return '— ('+bi('needs ≥'+P95_MIN_N+' samples; n='+n,'нужно ≥'+P95_MIN_N+' измерений; n='+n)+')';
return fmt?fmt(value):String(value);
}
function p95MaxCoverage(n){return n>0?Math.floor(Math.pow(0.05,1/n)*100+1e-9):0;}
function p95Text(value,n,fmt){
if(value==null)return '—';
var v=fmt?fmt(value):String(value);
return p95Honest(n)?v:'≈'+v+' ('+bi('too few samples: n='+n+', needs ≥'+P95_MIN_N,'мало данных: n='+n+', нужно ≥'+P95_MIN_N)+')';
}
function p95MaxText(value,n,fmt){
if(value==null||p95Honest(n))return fmt?fmt(value):String(value);
return (fmt?fmt(value):String(value))+' (≥'+p95MaxCoverage(n)+' %)';
}
function p95MaxClaim(value,n,fmt){
if(value==null||p95Honest(n))return '';
return bi('max '+(fmt?fmt(value):value)+': with 95 % confidence ≥'+p95MaxCoverage(n)+' % of cases are no slower than the max','max '+(fmt?fmt(value):value)+': с 95 % уверенностью ≥'+p95MaxCoverage(n)+' % случаев не медленнее max');
}
function recoverySummary(rows,start,end){
var selected=rows.filter(function(r){return r.start>=start&&r.start<end&&r.operation!=='restoration';}),durations=[],known=0,committed=0,trialsPassed=0;
var streaks=Object.create(null),maxFailures=0;
selected.slice().sort(function(a,b){return a.start-b.start;}).forEach(function(r){
var outcome=r.end!=null&&r.end>=end?'pending':r.outcome;
if(['committed','trial_passed','rolled_back','held'].indexOf(outcome)>=0)known++;
if(outcome==='committed')committed++;
if(outcome==='trial_passed')trialsPassed++;
if(['committed','trial_passed','rolled_back'].indexOf(outcome)>=0&&Number.isFinite(r.duration)&&r.duration>=0)durations.push(r.duration);
streaks[r.target]=['rolled_back','held'].indexOf(outcome)>=0?(streaks[r.target]||0)+1:0;
maxFailures=Math.max(maxFailures,streaks[r.target]);
});
durations.sort(function(a,b){return a-b;});
var n=durations.length;
return {attempts:selected.length,known_outcomes:known,unknown_or_pending:selected.length-known,
trial_attempts:selected.filter(function(r){return r.trial===true;}).length,
automatic_attempts:selected.filter(function(r){return r.trial!==true&&r.provenance==='automatic';}).length,
manual_attempts:selected.filter(function(r){return r.provenance==='manual';}).length,
other_attempts:selected.filter(function(r){return r.trial!==true&&r.provenance!=='automatic'&&r.provenance!=='manual';}).length,
committed:committed,trials_passed:trialsPassed,success_ratio:known?(committed+trialsPassed)/known:null,recovered_samples:n,
median:n?(durations[Math.floor((n-1)/2)]+durations[Math.floor(n/2)])/2:null,
p95:n?durations[Math.ceil(n*0.95)-1]:null,p95_upper:n&&quantileUpperRank(n)?durations[quantileUpperRank(n)-1]:null,p95_honest:p95Honest(n),p95_max_coverage:p95MaxCoverage(n),worst:n?durations[n-1]:null,max_consecutive_failures:maxFailures};
}
function recoveryWindow(period,now,timezone){
timezone=timezone||'Europe/Berlin';
var formatter=new Intl.DateTimeFormat('en-GB',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
function localEpoch(stamp){var parts={};formatter.formatToParts(new Date(stamp)).forEach(function(p){parts[p.type]=p.value;});return Date.UTC(Number(parts.year),Number(parts.month)-1,Number(parts.day),Number(parts.hour),Number(parts.minute),Number(parts.second));}
var d=new Date(localEpoch(now*1000));d.setUTCHours(0,0,0,0);
if(period==='week')d.setUTCDate(d.getUTCDate()-((d.getUTCDay()+6)%7));
else if(period==='month')d.setUTCDate(1);
else if(period!=='day')throw new Error('RECOVERY-PERIOD');
var desired=d.getTime(),candidate=desired;
for(var i=0;i<3;i++)candidate=desired-(localEpoch(candidate)-candidate);
return {start:candidate/1000,end:now,timezone:timezone};
}
function recoveryPreparation(row){return row.operation!=='restoration'&&row.applied_at==null&&(!row.source||row.source==='unknown'||!row.target||row.target==='unknown');}
function resolveRouterVpnUrl(pageUrl,previewOrigin){
var page;try{page=new URL(pageUrl);}catch(e){return null;}
if(['http:','https:'].indexOf(page.protocol)<0||page.username||page.password)return null;
var local=['localhost','127.0.0.1','[::1]'].indexOf(page.hostname.toLowerCase())>=0;
if(local){
if(!previewOrigin)return null;
var router;try{router=new URL(previewOrigin);}catch(e){return null;}
if(['http:','https:'].indexOf(router.protocol)<0||router.username||router.password||router.search||router.hash||router.pathname!=='/'||['localhost','127.0.0.1','[::1]'].indexOf(router.hostname.toLowerCase())>=0)return null;
return router.origin+'/#/vpndashboard';
}
return page.protocol+'//'+page.hostname+'/#/vpndashboard';
}
var connectivityRequest=null,connectivityBusy=false,connectivityControl=null,connectivityLatest={},connectivityFailure=false;
function connectivityModel(status,request,now){
var row=status.scan||{},id=request&&request.request_id||row.request_id;
var requested=request&&request.requested_at||row.requested_at;
if(!id)return {state:status.rpc_error||status.error?'UNAVAILABLE':'IDLE',busy:false};
if(status.rpc_error)return {state:'UNAVAILABLE',busy:true};
if(!Number.isFinite(requested)||now<requested-5||(row.state!=='COMPLETED'&&now-requested>300))return {state:'FAILED',busy:false,code:'SCAN-DEADLINE-EXCEEDED'};
if(row.request_id!==id)return {state:'QUEUED',busy:true};
if(row.state==='COMPLETED'){
if(row.measurement_request_id!==id||!Number.isFinite(row.measured_at)||row.measured_at<requested||!Number.isFinite(row.finished_at)||row.finished_at>now+5||!Number.isInteger(row.checked)||!Number.isInteger(row.failed)||row.checked<0||row.failed<0||row.failed>row.checked)return {state:'UNAVAILABLE',busy:false,code:'SCAN-SNAPSHOT-UNCONFIRMED'};
return {state:row.checked?'COMPLETED':'EMPTY',busy:false,time:row.measured_at,checked:row.checked,failed:row.failed};
}
if(row.state==='FAILED')return {state:'FAILED',busy:false,code:row.code||'SCAN-MEASUREMENT-FAILED'};
return {state:row.state==='RUNNING'?'RUNNING':'QUEUED',busy:true};
}
function readinessProof(status,now,fresh){
var proof={},ns=status.native_failover||{};if(!fresh)return proof;
proof['DEPENDENCY-UBUS']=proof['RPC-PLUGIN']='page';
if((status.lua_backend||{}).monitor==='lua')proof['DEPENDENCY-LUA']='page';
if(typeof autoControlModel==='function'&&autoControlModel(status,now).on&&ns.mode==='continuous-pair'&&ns.readiness_verified===true&&ns.kernel_policy_verified===true)proof['DEPENDENCY-UCI']=proof['DEPENDENCY-IP']='auto';
return proof;
}
function readinessModel(status,now){
var data=status.system_readiness||{},native=status.native_failover||{};
var fresh=!status.rpc_error&&Number.isFinite(status.time)&&now>=status.time&&now-status.time<=90;
var reported=!status.rpc_error&&Number.isFinite(data.time)&&data.time<=now+5;
var environmentFresh=fresh&&reported&&now>=data.time&&now-data.time<=90;
var blockers=Array.isArray(native.blockers)?native.blockers.slice(0,32):[];
if(!environmentFresh)blockers.push('ENVIRONMENT-EVIDENCE-UNAVAILABLE');
if(!fresh)blockers.push('MONITOR-EVIDENCE-STALE');
if(!blockers.length)blockers.push('NATIVE-START-CERTIFICATION-REQUIRED');
var proof=readinessProof(status,now,fresh),checks=[],seen={};
(reported&&Array.isArray(data.checks)?data.checks.slice(0,16):[]).forEach(function(c){
var code=String(c.code);if(seen[code])return;seen[code]=1;
checks.push(proof[code]&&!(environmentFresh&&c.state==='pass')?{code:code,state:'pass',proof:proof[code]}:{code:code,state:String(c.state),stale:!environmentFresh});
});
Object.keys(proof).forEach(function(code){if(!seen[code])checks.push({code:code,state:'pass',proof:proof[code]});});
return {fresh:fresh,environmentFresh:environmentFresh,reported:reported,age:reported?Math.max(0,now-data.time):null,board:reported?data.board||{}:{},
checks:checks,blockers:blockers,
auto:(status.auto_control||{}).requested==='on'&&fresh?'requested':'off_or_unknown'};
}
var READINESS_CHECKS={
'PYTHON-39-MINIMUM':['Python 3.9 or newer','Python 3.9 или новее','Runs the program','Запускает программу','🐍'],
'DEPENDENCY-UBUS':['ubus','ubus','Talks to the router system','Связь с системой роутера','⇄'],
'DEPENDENCY-UCI':['uci','uci','Reads and saves settings','Чтение и сохранение настроек','⚙'],
'DEPENDENCY-LUA':['Lua','Lua','Settings helper','Помощник настроек','λ'],
'DEPENDENCY-IP':['ip','ip','Network tool','Сетевой инструмент','⛓'],
'RPC-PLUGIN':['Program plugin','Модуль программы','Connects this page to the program','Связывает эту страницу с программой','🔌'],
'CA-BUNDLE':['Certificates','Сертификаты','For HTTPS checks','Для проверок HTTPS','🔒'],
'CONFIG-STORAGE-FREE':['Writable configuration storage','Записываемое хранилище настроек','Writable filesystem and at least 1 MB free','Доступная запись и не менее 1 МБ свободно','💾']
};
var READINESS_GUIDES={
'PYTHON-39-MINIMUM':{packages:'python3',install:'opkg install python3',verify:'python3 --version',en:'Runs the application. Version 3.9 or newer is required; installing an older vendor Python is not a pass.',ru:'Выполняет программу. Нужен Python 3.9 или новее; установка более старой версии из feeds не означает готовность.'},
'DEPENDENCY-UBUS':{packages:'ubus',install:'opkg install ubus',verify:'ubus call system board',en:'Connects the application to router services. A missing command and a stopped ubus service need different diagnoses.',ru:'Обеспечивает связь со службами роутера. Отсутствующая команда и остановленная служба ubus — разные причины.'},
'DEPENDENCY-UCI':{packages:'uci',install:'opkg install uci',verify:'command -v uci',en:'Reads and saves router settings. Never delete configuration or reset the router to repair this check.',ru:'Читает и сохраняет настройки. Не удаляйте конфигурацию и не сбрасывайте роутер ради исправления проверки.'},
'DEPENDENCY-LUA':{packages:'lua lua-cjson libuci-lua libubus-lua libubox-lua',install:'opkg update && opkg install lua lua-cjson libuci-lua libubus-lua libubox-lua',verify:'lua -e "require(\'cjson\'); require(\'uci\'); require(\'ubus\'); require(\'uloop\')"',en:'Runs the settings helper and the fast Lua monitor. The interpreter and its JSON/UCI/ubus/uloop modules must load; without ubus or uloop the slower Python monitor runs instead (LUA-MODULE-MISSING).',ru:'Запускает помощник настроек и быстрый мониторинг на Lua. Должны загружаться интерпретатор и модули JSON/UCI/ubus/uloop; без ubus или uloop вместо него работает более медленный мониторинг на Python (LUA-MODULE-MISSING).'},
'DEPENDENCY-IP':{packages:'ip-full',install:'opkg install ip-full',verify:'ip -Version',en:'Inspects interfaces and policy routes. Keep the matching vendor package; do not remove networking packages to force a replacement.',ru:'Проверяет интерфейсы и маршруты. Нужен пакет этой прошивки; не удаляйте сетевые компоненты ради принудительной замены.'},
'RPC-PLUGIN':{packages:'application / rpcd',install:'',verify:'ubus -v list homensai-vpn',en:'Connects this page to the installed application. Check the verified application package and rpcd registration; a Python package alone cannot repair it. Follow the installation prompt for a verified repair, without force flags.',ru:'Связывает страницу с приложением. Проверьте проверенный пакет программы и регистрацию в rpcd: установка Python сама по себе это не исправит. Для восстановления используйте установочный промпт без force-флагов.'},
'CA-BUNDLE':{packages:'ca-bundle',install:'opkg install ca-bundle',verify:'test -s /etc/ssl/certs/ca-certificates.crt',en:'Supplies trusted certificate authorities for HTTPS. Also check the router clock; never disable TLS verification to make a probe pass.',ru:'Содержит доверенные центры сертификатов HTTPS. Проверьте и часы роутера; не отключайте проверку TLS ради зелёного результата.'},
'CONFIG-STORAGE-FREE':{packages:'none',install:'',verify:'df -k /etc/config; cat /proc/mounts',en:'Settings need a writable filesystem and at least 1 MiB free; installation preflight separately needs 20 MiB. Read-only storage can have plenty of space but cannot save settings. Diagnose filesystem/recovery first; never automatically remount a production router, delete arbitrary files or reset it.',ru:'Для настроек нужна записываемая файловая система и минимум 1 МиБ; установочный preflight отдельно требует 20 МиБ. Read-only хранилище может иметь много места, но не сохранять настройки. Сначала диагностика файловой системы/восстановления; не перемонтируйте рабочий роутер автоматически, не удаляйте произвольные файлы и не сбрасывайте его.'}
};
function readinessRepairPrompt(code){
var g=READINESS_GUIDES[code],r=READINESS_CHECKS[code];if(!g||!r)return '';
return bi('On the specific router I identify, diagnose and repair this failed application check: ','На указанном мной роутере проверь и исправь этот пункт готовности приложения: ')+code+' — '+bi(r[0],r[1])+'.\n'+
bi('Start read-only: verify model/firmware, package feeds, actual failure and free space. Preserve a verified private backup. Use existing authorized access; never request secrets in chat.\n','Сначала только чтением: модель/прошивка, штатные feeds, фактическая причина и место. Сохрани проверенную приватную копию. Используй разрешённый доступ; не запрашивай секреты в чат.\n')+
bi('Purpose: ','Назначение: ')+bi(g.en,g.ru)+'\n'+
(g.install?bi('After checking compatibility, install only from this firmware\'s original vendor feeds. Example: ','После проверки совместимости устанавливай только из штатных feeds этой прошивки. Пример: ')+g.install+'\n':'')+
bi('Verify using: ','Проверь командой: ')+g.verify+'\n'+
bi('Do not use force flags, mass upgrades, foreign feeds, firmware flashing, firewall resets or computer network changes. Do not start Auto or accept terms for me. Reload readiness and verify a fresh result, not only installer exit. Report PASS/FAIL/BLOCKED/UNKNOWN and remaining checks.\n','Без force, массового обновления, чужих feeds, прошивки, сброса firewall и изменений сети компьютера. Не запускай Auto и не принимай соглашение за меня. Обнови готовность и проверь свежий результат, не только exit установщика. Отчитайся PASS/FAIL/BLOCKED/UNKNOWN и перечисли непроверенное.\n')+
'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/blob/main/docs/INSTALL.'+(locale==='ru'?'ru':'en')+'.md';
}
function renderReadinessHelp(code){
var g=READINESS_GUIDES[code],r=READINESS_CHECKS[code];
var prompt=E('textarea',{'readonly':'readonly','rows':'12','style':'width:100%;box-sizing:border-box','aria-label':bi('AI repair prompt','Промпт исправления с ИИ')});prompt.value=readinessRepairPrompt(code);
var copy=E('button',{'type':'button','class':'cbi-button','click':function(){
function select(){prompt.focus();prompt.select();}
if(typeof navigator!=='undefined'&&navigator.clipboard)return navigator.clipboard.writeText(prompt.value).then(function(){copy.textContent=bi('Copied','Скопировано');}).catch(select);
select();
}},bi('Copy repair prompt','Скопировать промпт исправления'));
return E('div',{'data-readiness-help':code},[
E('h3',{},bi(r[0],r[1])+' · '+code),E('p',{},bi(g.en,g.ru)),
E('h4',{},bi('Install manually','Установить самостоятельно')),
E('p',{},bi('Connect to the correct router, check firmware and free space, preserve a verified private backup. Use only the original matching vendor feeds. Run opkg update only when package lists need refreshing. Never run opkg upgrade or use force.','Подключитесь к нужному роутеру, проверьте прошивку/место и сохраните проверенную приватную копию. Используйте только штатные feeds этой прошивки. Выполняйте opkg update лишь для обновления списка пакетов. Не запускайте opkg upgrade и не используйте force.')),
g.install?E('pre',{'class':'hv-cmd'},g.install):E('p',{},bi('This needs diagnosis/recovery, not an arbitrary additional package.','Здесь нужна диагностика/восстановление, а не произвольный дополнительный пакет.')),
E('h4',{},bi('Verify the result','Проверить результат')),E('pre',{'class':'hv-cmd'},g.verify),
E('p',{},bi('Reload the page and reopen Router readiness (Settings → System and diagnostics; Console: System tab); require fresh evidence. A failed or stale check remains unverified even after a successful install command.','Обновите страницу и снова откройте «Готовность роутера» («Настройки → Система и диагностика»; в «Пульте» — вкладка «Система»); дождитесь свежих данных. Ошибка или устаревшая проверка остаётся непроверенной даже после успешной команды установки.')),
E('h4',{},bi('Let ChatGPT/Codex or Claude do it','Поручить ChatGPT/Codex или Claude')),E('p',{},bi('Use an agent with a terminal and router access. This prompt addresses only this check; it does not authorize other network changes.','Нужен агент с терминалом и доступом к роутеру. Промпт относится только к этому пункту и не разрешает другие сетевые изменения.')),copy,prompt
].filter(Boolean));
}
function monitorStartedRecently(now){
try{var at=Number(window.sessionStorage.getItem('homensai-vpn-monitor-requested'));return Number.isFinite(at)&&at>0&&now-at>=0&&now-at<=90;}catch(e){return false;}
}
function monitorLightModel(status,inventory,now,recent){
var settings=(inventory||{}).settings||{},serviceOff=settings.enabled===false;
var age=Number.isFinite(status.time)?now-status.time:Infinity;
var fresh=!status.rpc_error&&!status.error&&(typeof observationFresh==='function'?observationFresh(status,now):age>=-5&&age<=90);
function out(key,lamp,icon,title,hint,code){return {key:key,lamp:lamp,icon:icon,title:title,hint:hint,code:code||null,serviceOff:serviceOff,maintenance:code==='MAINTENANCE-IN-PROGRESS'};}
if(!status.rpc_error&&status.speed_pause&&status.speed_pause.active&&status.speed_pause.monitor_paused)return out('transition','yellow','Ⅱ',bi('Monitoring paused for speed test','Мониторинг на паузе для теста скорости'),bi('A fresh check runs after the test, before Auto continues.','После теста выполнится свежая проверка, затем продолжит работу Auto.'));
if(status.rpc_error)return out('problem','red','!',bi('Cannot read the monitor','Не удаётся прочитать мониторинг'),bi('The page could not get the status from the router. Reload the page and sign in again; see Help → “The page is old, empty or says the monitor is not running”.','Страница не смогла получить статус от роутера. Обновите страницу и войдите снова; см. «Помощь» → «Страница старая, пустая или пишет, что мониторинг не работает».'),'RPC-UNAVAILABLE');
if(!status.rpc_error&&status.speed_pause&&status.speed_pause.active&&status.speed_pause.phase==='RESUMING')return out('transition','yellow','⟳',bi('Monitoring is resuming','Мониторинг возобновляется'),bi('Waiting for the first post-test observation.','Ожидается первая проверка после теста.'));
var maintenance=!status.rpc_error&&status.maintenance&&status.maintenance.state==='active';
if(maintenance&&!fresh)return out('transition','yellow','⟳',bi('Package update in progress','Идёт обновление пакета'),bi('The package installation stopped monitoring for a moment; it starts again by itself when the installation ends. Wait and reload the page.','Установка пакета ненадолго остановила мониторинг; он запустится сам, когда установка закончится. Подождите и обновите страницу.'),'MAINTENANCE-IN-PROGRESS');
if(fresh)return out('ok','green','✓',bi('Monitor is running','Мониторинг работает'),bi('Fresh data arrived '+Math.max(0,Math.round(age))+' s ago. Each connected VPN is checked about every '+(Number(settings.interval)||10)+' seconds.','Свежие данные пришли '+Math.max(0,Math.round(age))+' с назад. Каждый подключённый VPN проверяется примерно раз в '+(Number(settings.interval)||10)+' с.'));
if(recent||(!status.error&&age<=300))return out('transition','yellow','⟳',bi('Starting or catching up','Запускается или догоняет'),bi('Monitoring starts by itself and the first fresh data is not here yet. This takes up to a minute.','Мониторинг запускается сам, первых свежих данных ещё нет. Это занимает до минуты.'));
return out('problem','red','!',bi('ERROR: monitoring is not running','ОШИБКА: мониторинг не работает'),bi('Monitoring must always run, so this is an error (the router program stopped by a failure and produces no data). Press “Restore monitoring”; if it does not come back, reinstall the package. Auto needs monitoring.','Мониторинг должен работать всегда, поэтому это ошибка (программа на роутере остановилась из-за сбоя и не выдаёт данные). Нажмите «Восстановить мониторинг»; если он не вернулся, переустановите пакет. Для Auto нужен мониторинг.'),status.error||'SERVICE-STOPPED');
}
function monitorServiceOffText(){return bi('The Auto service is switched off (service option enabled is not 1), so Auto cannot be started (SERVICE-AUTO-OFF). Monitoring is not affected.','Служба Auto выключена (параметр службы enabled не равен 1), поэтому Auto запустить нельзя (SERVICE-AUTO-OFF). На мониторинг это не влияет.');}
var COUNTRIES={
al:['Albania','Албания'],ar:['Argentina','Аргентина'],am:['Armenia','Армения'],au:['Australia','Австралия'],at:['Austria','Австрия'],az:['Azerbaijan','Азербайджан'],
bd:['Bangladesh','Бангладеш'],be:['Belgium','Бельгия'],ba:['Bosnia and Herzegovina','Босния и Герцеговина'],br:['Brazil','Бразилия'],bg:['Bulgaria','Болгария'],
by:['Belarus','Беларусь'],ca:['Canada','Канада'],ch:['Switzerland','Швейцария'],cl:['Chile','Чили'],co:['Colombia','Колумбия'],cr:['Costa Rica','Коста-Рика'],
hr:['Croatia','Хорватия'],cy:['Cyprus','Кипр'],cz:['Czechia','Чехия'],dk:['Denmark','Дания'],de:['Germany','Германия'],ee:['Estonia','Эстония'],es:['Spain','Испания'],
fi:['Finland','Финляндия'],fr:['France','Франция'],gb:['United Kingdom','Великобритания'],ge:['Georgia','Грузия'],gr:['Greece','Греция'],hk:['Hong Kong','Гонконг'],
hu:['Hungary','Венгрия'],is:['Iceland','Исландия'],in:['India','Индия'],id:['Indonesia','Индонезия'],ie:['Ireland','Ирландия'],il:['Israel','Израиль'],it:['Italy','Италия'],
jp:['Japan','Япония'],kz:['Kazakhstan','Казахстан'],kr:['South Korea','Южная Корея'],lv:['Latvia','Латвия'],lt:['Lithuania','Литва'],lu:['Luxembourg','Люксембург'],
md:['Moldova','Молдова'],me:['Montenegro','Черногория'],mk:['North Macedonia','Северная Македония'],mx:['Mexico','Мексика'],my:['Malaysia','Малайзия'],nl:['Netherlands','Нидерланды'],
nz:['New Zealand','Новая Зеландия'],no:['Norway','Норвегия'],pa:['Panama','Панама'],pe:['Peru','Перу'],ph:['Philippines','Филиппины'],pl:['Poland','Польша'],pt:['Portugal','Португалия'],
ro:['Romania','Румыния'],rs:['Serbia','Сербия'],ru:['Russia','Россия'],sg:['Singapore','Сингапур'],sk:['Slovakia','Словакия'],si:['Slovenia','Словения'],za:['South Africa','Южная Африка'],
se:['Sweden','Швеция'],th:['Thailand','Таиланд'],tr:['Turkey','Турция'],tw:['Taiwan','Тайвань'],ua:['Ukraine','Украина'],ae:['United Arab Emirates','ОАЭ'],us:['United States','США'],
uy:['Uruguay','Уругвай'],uz:['Uzbekistan','Узбекистан'],vn:['Vietnam','Вьетнам']
};
var COUNTRY_ALIASES={uk:'gb',usa:'us',uae:'ae',holland:'nl','czech republic':'cz','south korea':'kr',korea:'kr'};
function countryCodeFromName(text){
if(typeof text!=='string'||!text)return null;
var name=text.toLowerCase().slice(0,96),code;
var words=[];Object.keys(COUNTRIES).forEach(function(key){words.push([COUNTRIES[key][0].toLowerCase(),key]);words.push([COUNTRIES[key][1].toLowerCase(),key]);});
Object.keys(COUNTRY_ALIASES).forEach(function(alias){words.push([alias,COUNTRY_ALIASES[alias]]);});
words.sort(function(a,b){return b[0].length-a[0].length;});
for(var i=0;i<words.length;i++){
var at=name.indexOf(words[i][0]);
if(at>=0&&words[i][0].length>=3&&!/[a-zа-я]/.test(name.charAt(at-1)||' ')&&!/[a-zа-я]/.test(name.charAt(at+words[i][0].length)||' '))return words[i][1];
}
var match=/^([a-z]{2})(?:[0-9]{1,5}(?=[._-]|$)|[-_ ])/.exec(name)||/^([a-z]{2})$/.exec(name);
if(match){code=COUNTRY_ALIASES[match[1]]||match[1];if(COUNTRIES[code])return code;}
return null;
}
function countryOf(profile){
if(!profile)return null;
var code=countryCodeFromName(profile.router_name)||countryCodeFromName(profile.name)||countryCodeFromName(profile.channel);
return code?{code:code,en:COUNTRIES[code][0],ru:COUNTRIES[code][1]}:null;
}
function countryName(profile){var country=countryOf(profile);return country?bi(country.en,country.ru):'';}
function protocolLabel(profile){return profile&&profile.protocol==='wireguard'?'WireGuard':'OpenVPN';}
function customName(profile){return profile&&profile.router_name&&profile.name&&profile.name!==profile.router_name?String(profile.name):'';}
function serverTitle(profile){
var country=countryName(profile);
return country?country+' · '+protocolLabel(profile)+(customName(profile)?' · '+customName(profile):''):(customName(profile)||(profile&&profile.name)||'—');
}
var VENDOR_COORDINATION_TEXT={
'CROSS-TUNNEL-READY':['Ready: if the primary fails, the reserve can take over. This is only a plan; this line switches nothing.','Готово: если основной откажет, резерв сможет принять трафик. Это только план, эта строка ничего не переключает.'],
'VENDOR-SAME-TUNNEL':['Both choices are the same router tunnel. The router picks its server itself; the app does not switch inside it.','Выбран один и тот же туннель роутера. Сервер в нём выбирает сам роутер, приложение внутри него не переключает.'],
'VENDOR-SETTLING':['Watching: the app waits until the channel settings stop changing.','Идёт наблюдение: приложение ждёт, пока настройки каналов перестанут меняться.'],
'VENDOR-IDENTITY-UNKNOWN':['The app cannot tell which router tunnel this is yet.','Приложение пока не может определить, какой это туннель роутера.'],
'OBSERVATION-STALE':['The latest checks are too old to rely on.','Последние проверки слишком старые, на них нельзя опираться.'],
'PROFILE-IDENTITY-CHANGED':['The channel profile changed; new checks are needed.','Профиль канала изменился; нужны новые проверки.'],
'UPLINK-LINK-DOWN':['The router has no internet cable or Wi-Fi uplink; switching VPN would not help, so it is paused.','У роутера нет интернета (кабель или Wi-Fi). Переключение VPN не поможет, поэтому оно приостановлено.'],
'PLAN-CONFIG':['The chosen pair of tunnels needs to be reviewed in Settings → Channels: primary and reserve (Console: Channels → Change the channel pair).','Выбранную пару туннелей нужно проверить в «Настройки → Каналы: основной и резерв» (в «Пульте» — «Каналы» → «Изменить пару каналов»).']
};
function vendorTunnelId(value){return typeof value==='string'&&/^(openvpn|wireguard):[A-Za-z0-9_.-]{1,64}$/.test(value)?value:null;}
function vendorProfileId(value){return typeof value==='string'&&/^[A-Za-z0-9_.:-]{1,96}$/.test(value)?value:null;}
function vendorLabel(value){return typeof value==='string'&&Array.from(value).length<=64&&value.trim()&&!/[\p{C}\p{Zl}\p{Zp}]/u.test(value)?value:null;}
function vendorFresh(stamp,now,age){return typeof stamp==='number'&&Number.isFinite(stamp)&&stamp>=0&&stamp<=now&&now-stamp<=age;}
function vendorDiagnosticsModel(status,inventory,now){
if(typeof dataCause==='function')UI_DATA_CAUSE=dataCause(status,now);
status=status&&typeof status==='object'?status:{};inventory=inventory&&typeof inventory==='object'?inventory:{};
var settings=inventory.settings||{},interval=Number(settings.interval),age=Number.isFinite(status.observation_valid_for)?observationValidFor(status):Number.isInteger(interval)&&interval>=10&&interval<=300?Math.max(30,interval*3):90;
var observation=status.vendor_observation,available=!!observation&&observation.version===1&&Array.isArray(observation.groups);
var fresh=available&&!status.rpc_error&&!status.error&&vendorFresh(status.time,now,age)&&vendorFresh(observation.time,now,age);
var profiles=Array.isArray(status.profiles)?status.profiles.slice(0,400):[],metadata=Array.isArray(inventory.servers)?inventory.servers.slice(0,400):[],profileMap=Object.create(null),metadataMap=Object.create(null);
profiles.forEach(function(p){if(p&&vendorProfileId(p.id))profileMap[p.id]=Object.prototype.hasOwnProperty.call(profileMap,p.id)?null:p;});
metadata.forEach(function(p){if(p&&vendorProfileId(p.profile))metadataMap[p.profile]=Object.prototype.hasOwnProperty.call(metadataMap,p.profile)?null:p;});
function profileName(id){var row=metadataMap[id],measured=profileMap[id],configured=(Array.isArray(inventory.profiles)?inventory.profiles:[]).filter(function(p){return p&&p.id===id;})[0];return row&&vendorLabel(row.name)||measured&&vendorLabel(measured.name)||measured&&vendorLabel(measured.router_name)||configured&&vendorLabel(configured.name)||id||bi('Not reported by the router','Роутер не сообщил');}
var groups=[],seen={};
(available?observation.groups.slice(0,400):[]).forEach(function(raw){
if(!raw||typeof raw!=='object')return;
var id=vendorTunnelId(raw.id);if(!id||raw.protocol!==id.split(':')[0])return;
if(seen[id]){seen[id].state='unknown';seen[id].health='unknown';seen[id].current=null;return;}
var ids=Array.isArray(raw.profiles)?raw.profiles.slice(0,8).filter(function(v,i,a){return vendorProfileId(v)&&a.indexOf(v)===i;}):[];
var active=Array.isArray(raw.active_profiles)?raw.active_profiles.slice(0,2).filter(function(v,i,a){return vendorProfileId(v)&&ids.indexOf(v)>=0&&a.indexOf(v)===i;}):[];
var current=vendorProfileId(raw.current_profile),generation=typeof raw.generation==='string'&&/^[0-9a-f]{32}$/.test(raw.generation)?raw.generation:null;
var coherent=!!generation&&!!current&&Array.isArray(raw.profiles)&&raw.profiles.length===ids.length&&Array.isArray(raw.active_profiles)&&raw.active_profiles.length===1&&active.length===1&&active[0]===current;
var stable=fresh&&vendorFresh(raw.time,now,age)&&raw.state==='SETTLED'&&Number.isInteger(raw.stable_samples)&&raw.stable_samples>=2&&raw.stable_samples<=1000000&&coherent;
var state=!fresh||!vendorFresh(raw.time,now,age)?'unknown':stable?'stable':raw.state==='PENDING'&&coherent&&raw.stable_samples===1?'pending':'unknown';
var row=profileMap[current],health='unknown';
var member=stable&&row&&!(metadataMap[current]&&metadataMap[current].enabled===false)&&row.protocol===raw.protocol&&row.interface===id.split(':')[1]&&row.vendor_state==='SETTLED'&&row.vendor_tunnel_id===id&&row.vendor_generation===generation&&vendorFresh(row.time,now,age)&&vendorFresh(raw.changed_at,now,now)&&row.vendor_changed_at===raw.changed_at&&raw.changed_at<=row.time&&raw.changed_at<=raw.time?row:null;
if(member){
if(row.code===null&&row.dns_ok===true&&Number.isInteger(row.https_success)&&row.https_success>=2)health='healthy';
else if(['VPN-001','VPN-003','DNS-001','VPN-MTU','ROUTE-001'].indexOf(row.code)>=0)health='failed';
}
var labels=[];ids.forEach(function(profile){var measured=profileMap[profile],saved=metadataMap[profile],label=vendorLabel(saved&&saved.channel)||vendorLabel(measured&&measured.channel);if(label&&labels.indexOf(label)<0)labels.push(label);});
var profileGroup=typeof raw.profile_group_id==='string'&&/^(openvpn|wireguard):[0-9]{1,20}$/.test(raw.profile_group_id)&&raw.profile_group_id.split(':')[0]===raw.protocol?raw.profile_group_id:null;
var group={id:id,protocol:raw.protocol,profileGroup:profileGroup,current:state!=='unknown'&&current&&ids.indexOf(current)>=0?current:null,member:member,name:profileName(current),state:state,health:health,labels:labels,changedAt:vendorFresh(raw.changed_at,now,now)?raw.changed_at:null};seen[id]=group;groups.push(group);
});
var rawCoord=(status.failover_plan||{}).coordination,coordination={known:false,code:null,state:'UNKNOWN',source:null,target:null,transition:null,settleUntil:null};
if(rawCoord&&rawCoord.version===1&&!status.rpc_error&&!status.error&&vendorFresh(status.time,now,age)&&vendorFresh(rawCoord.time,now,age)&&rawCoord.can_apply===false&&rawCoord.vendor_attempts_exhausted===null&&rawCoord.vendor_reason==='UNOBSERVED'&&Object.prototype.hasOwnProperty.call(VENDOR_COORDINATION_TEXT,rawCoord.code)&&['READY','HOLD','UNKNOWN'].indexOf(rawCoord.state)>=0){
var source=vendorTunnelId(rawCoord.source_tunnel),target=vendorTunnelId(rawCoord.target_tunnel);
var sourceGroup=groups.filter(function(g){return g.id===source;})[0],targetGroup=groups.filter(function(g){return g.id===target;})[0];
var transition=source&&target&&(source.split(':')[0]===target.split(':')[0]?'channel':'protocol');
var ready=rawCoord.code!=='CROSS-TUNNEL-READY'||rawCoord.state==='READY'&&source&&target&&source!==target&&rawCoord.transition===transition&&sourceGroup&&sourceGroup.state==='stable'&&sourceGroup.health!=='unknown'&&targetGroup&&targetGroup.state==='stable'&&targetGroup.health==='healthy';
if(ready)coordination={known:true,code:rawCoord.code,state:rawCoord.state,source:source,target:target,transition:['channel','protocol'].indexOf(rawCoord.transition)>=0?rawCoord.transition:null,settleUntil:typeof rawCoord.settle_until==='number'&&Number.isFinite(rawCoord.settle_until)&&rawCoord.settle_until>now?rawCoord.settle_until:null};
}
var events=[];
(available&&Array.isArray(observation.events)?observation.events.slice(-50):[]).forEach(function(event){
if(!event||event.cause!=='UNOBSERVED'||!vendorFresh(event.time,now,now)||!vendorTunnelId(event.tunnel))return;
if(['VENDOR-PROFILE-CHANGED','VENDOR-BINDING-CHANGED','VENDOR-BINDING-UNKNOWN','VENDOR-FIRST-OBSERVATION'].indexOf(event.code)<0)return;
var before=vendorProfileId(event.previous_profile),after=vendorProfileId(event.current_profile);
if(event.code==='VENDOR-PROFILE-CHANGED'&&(!before||!after||before===after))return;
events.push({time:event.time,tunnel:event.tunnel,before:before,after:after,code:event.code});
});
events.sort(function(a,b){return b.time-a.time;});
return {available:available,fresh:fresh,groups:groups,coordination:coordination,events:events.slice(0,8),source:vendorTunnelId(settings.plan_source_tunnel),target:vendorTunnelId(settings.plan_target_tunnel)};
}
function vendorDisplayMember(status,inventory,role,now,legacyId){
if(role!=='source'&&role!=='target')return null;
var settings=(inventory||{}).settings||{},anchor=settings['plan_'+role+'_tunnel'];
if(anchor!=null&&anchor!==''){
if(!vendorTunnelId(anchor))return null;
var group=vendorDiagnosticsModel(status,inventory,now).groups.filter(function(g){return g.id===anchor;})[0];
return group&&group.state==='stable'&&group.member||null;
}
var id=legacyId||settings['plan_'+role],rows=Array.isArray((status||{}).profiles)?status.profiles.filter(function(p){return p&&p.id===id;}):[];
return rows.length===1?rows[0]:null;
}
var ERROR_ROWS=(function(g){return [["CLIENT-CONTROL-PATH-MISMATCH",0,"The computer reaches the router through another adapter","Компьютер связывается с роутером через другой адаптер"],["WAN-001",1,"The router has no Internet","У роутера нет интернета"],["DNS-001",1,"The DNS check did not pass","Проверка DNS не прошла"],["VPN-001",1,"The VPN did not connect","VPN не подключился"],["VPN-002",1,"The VPN server rejected the login","VPN-сервер отклонил вход"],["VPN-003",1,"Some secure connections do not pass","Часть защищённых соединений не проходит"],["VPN-MTU",1,"Large packets do not pass through the VPN","Большие пакеты не проходят через VPN"],["VPN-004",1,"The VPN server name cannot be found","Не найден адрес VPN-сервера"],["TLS-001",1,"A site certificate was not accepted","Сертификат сайта не принят"],["ROUTE-001",1,"Traffic goes another way","Трафик идёт другим путём"],["CHECK-001",1,"The check is not confirmed yet","Проверка ещё не подтверждена"],["SWITCH-001",2,"No ready reserve","Нет готового резерва"],["AUTO-CONTROL-UNVERIFIED",2,"Auto command not confirmed","Команда Auto не подтверждена"],["AUTO-CONTROL-FAILED",2,"The router did not answer the Auto command","Роутер не ответил на команду Auto"],["AUTO-START-REFUSED",2,"Auto start refused","Запуск Auto отклонён"],["ROLLBACK-GIVEN-UP",2,"Automatic return stopped","Автоматический возврат остановлен"],["EXIT-TRACE-FAILED",2,"The exit address could not be read","Не удалось узнать адрес выхода"],["STOP-UNCONFIRMED",2,"Stop not confirmed","Stop не подтверждён"],["SWITCH-002",2,"Internet not restored after the switch","Интернет не восстановился после переключения"],["SWITCH-003",2,"Switch could not be applied","Переключение не удалось применить"],["CONFIG-001",2,"Auto paused after a manual change","Auto на паузе после ручного изменения"],["SYSTEM-001",3,"Unsupported firmware or missing tool","Прошивка не поддерживается или нет нужного инструмента"],["MONITOR-START-REQUESTED",3,"Monitoring start requested","Запуск наблюдения запрошен"],["MONITOR-ALWAYS-ON",3,"Monitoring always runs","Наблюдение за связью работает всегда"],["MONITOR-JOURNAL-UNVERIFIED",3,"Switch record cannot be read","Запись о переключениях не читается"],["MONITOR-SAVE-FAILED",3,"Setting not saved","Настройка не сохранена"],["MONITOR-SERVICE-UNCONFIRMED",3,"Service change not confirmed","Изменение службы не подтверждено"],["MONITOR-INVALID",3,"Invalid request","Неверный запрос"],["MONITOR-RPC-UNCONFIRMED",3,"No confirmed answer","Нет подтверждённого ответа"],["RPC-UNAVAILABLE",3,"The router does not answer the page","Роутер не отвечает странице"],["PRIMARY-PROVEN",2,"Restart: the primary is already proven","Перезапуск: основной канал уже исправен"],["SESSION-ORDER",2,"The saved channel order does not match","Сохранённый порядок каналов не совпал"],["RESUME-MARKER-UNREADABLE",2,"Could not read the note about the last channel","Не удалось прочитать отметку о прошлом канале"],["BOOT-RESERVE-ADOPTED",2,"Auto continued on the reserve after a restart","Auto продолжил на резерве после перезапуска"],["BOOT-RESERVE-UNVERIFIED",2,"Reserve not confirmed after a restart","Резерв не подтверждён после перезапуска"],["DNS-MARK-UNVERIFIED",2,"LAN DNS channel not confirmed","DNS локальной сети не переведён на канал"],["DNS-MARK-UNAVAILABLE",2,"No per-tunnel DNS marking","Нет привязки DNS к туннелю"],["DNS-DUAL-UNVERIFIED",2,"DNS through both tunnels not confirmed","DNS через оба туннеля не подтверждён"],["DNS-DUAL-UNAVAILABLE",2,"DNS through both tunnels is not possible here","DNS через оба туннеля здесь невозможен"],["SERVER-PICKED",2,"Channel server changed","Сервер канала сменён"],["SERVER-PICK-FAILED",2,"Channel server not changed","Сервер канала не сменён"],["SERVER-PICK-WAITING-VENDOR",2,"The router firmware is switching the server itself","Прошивка роутера сама меняет сервер"],["SERVER-PICK-LIMIT",2,"Server change limit reached","Достигнут предел смен сервера"],["SERVER-PICK-CARRYING",2,"Channel carries traffic: server kept","Канал передаёт трафик: сервер не меняется"],["SERVER-PICK-REQUESTED",2,"Server change handed to Auto","Смена сервера передана Auto"],["SERVER-PICK-DEFERRED",2,"Server change waits for Auto","Смена сервера ждёт Auto"],["SERVER-CHANGING",2,"Auto is changing the server of an idle channel","Auto меняет сервер незанятого канала"],["SERVER-PICK-OFF",2,"Server pick is off","Выбор сервера выключен"],["SERVER-KEY-PINNED",1,"Server key remembered","Ключ сервера запомнен"],["SERVER-KEY-CHANGED",1,"Server key changed","Ключ сервера изменился"],["SERVER-KEY-ACCEPTED",1,"New server key accepted","Новый ключ сервера принят"],["SERVER-KEY-FORGOTTEN",1,"Remembered server key removed","Запомненный ключ сервера удалён"],["SERVER-KEY-UNACCEPTED",2,"Changed server key not accepted yet","Изменённый ключ сервера ещё не принят"],["SERVER-KEY-STATE-CORRUPT",1,"Remembered server keys unreadable","Запомненные ключи серверов не читаются"],["SERVER-KEY-PROFILE-INVALID",1,"Server key request not understood","Запрос о ключе сервера не распознан"],["SERVER-KEY-NOT-CHANGED",1,"No such key change to accept","Нет такой смены ключа для принятия"],["KEYPAIR-CREATED",1,"Secure connection established","Защищённое соединение установлено"],["REKEY-TIMEOUT",1,"The server did not answer a connection renewal","Сервер не ответил на обновление соединения"],["REKEY-GIVEUP",1,"The tunnel stopped renewing its secure connection","Туннель перестал обновлять защищённое соединение"],["ADVISOR-BUSY-OUTAGE",4,"Not now: a channel outage is in progress","Не сейчас: идёт обрыв канала"],["ADVISOR-BUSY-SWITCH",4,"Not now: a switch is in progress","Не сейчас: идёт переключение"],["ADVISOR-CALM-UNKNOWN",4,"Calm state not confirmed","Спокойное состояние не подтверждено"],["ADVISOR-MODEL-CONSECUTIVE",4,"The slider does not apply to the selected detector","Ползунок не действует на выбранный детектор"],["ADVISOR-NO-RECOMMENDATION",4,"No recommendation to apply","Нет рекомендации для применения"],["ADVISOR-OUT-OF-BOUNDS",4,"Value outside the allowed range","Значение вне допустимого диапазона"],["ADVISOR-PG-BELOW-THETA",4,"Return threshold below the leave threshold","Порог возврата ниже порога ухода"],["ADVISOR-RESCUE-ABOVE-STABLE",4,"Return after a reserve failure is longer than primary stability","Возврат после отказа резерва дольше стабильности основного"],["ADVISOR-RIDE-NOT-BELOW-LEAVE",4,"This setting might never leave a dead channel","С такой настройкой можно не уйти с неработающего канала"],["ADVISOR-RANGE",4,"Slider value not accepted","Значение ползунка не принято"],["ADVISOR-ONCE-A-DAY",4,"Auto-adaptation already changed the settings today","Автоподстройка сегодня уже меняла настройки"],["ADVISOR-UNAVAILABLE",4,"Auto-adaptation status unavailable","Состояние автоподстройки недоступно"],["AUTO-RESUME-PENDING",3,"Auto is coming back after a restart","Auto возвращается после перезагрузки"],["RESTART-CLEAN",3,"Clean restart","Штатный перезапуск"],["RESTART-FIRST-START",3,"First start","Первый запуск"],["RESTART-PROCESS",3,"Program process restarted","Процесс программы перезапущен"],["RESTART-INTERRUPTED-BOOT",3,"Interrupted while starting","Сбой во время запуска роутера"],["RESTART-INTERRUPTED-SWITCH",3,"Power cut during a switch","Сбой питания во время переключения"],["RESTART-INTERRUPTED-RESERVE-HOLD",3,"Power cut while on the reserve","Сбой питания на резервном канале"],["RESTART-INTERRUPTED-OPERATION",3,"Power cut during normal operation","Сбой питания при обычной работе"],["RESTART-INTERRUPTED-AUTO-OFF",3,"Power cut while Auto was off","Сбой питания при выключенном Auto"],["RESTART-PLANNED-REBOOT",3,"Planned reboot","Плановая перезагрузка"],["RESTART-KERNEL-CRASH",3,"Router kernel crash","Сбой ядра роутера"],["STATUS-STALE",3,"The status is out of date","Данные состояния устарели"],["RPC-PLUGIN",3,"The page connector is missing","Нет связующего модуля страницы"],["RPC-INPUT-SIZE",3,"The request is too large","Запрос слишком большой"],["CLIENT-CABLE-LINK-DOWN",0,"The computer's cable adapter is not connected","Кабельный адаптер компьютера не подключён"],["CLIENT-CABLE-ADDRESS-AMBIGUOUS",0,"The computer's cable connection has more than one address","У кабельного подключения компьютера несколько адресов"],["CLIENT-CABLE-NOT-LOCAL",0,"The chosen cable does not lead directly to this router","Выбранный кабель не ведёт напрямую к этому роутеру"],["CLIENT-CABLE-PROBE-ROUTE-MISMATCH",0,"Checks over the cable do not go through this router","Проверки через кабель идут мимо этого роутера"],["CLIENT-CABLE-HTTPS-FAILED",0,"HTTPS check over the cable failed","Проверка HTTPS через кабель не прошла"],["CLIENT-GATEWAY-MISMATCH",0,"The computer reaches the internet not through this router","Компьютер выходит в интернет не через этот роутер"],["CLIENT-DNS-CONFIG-UNVERIFIED",0,"The computer's DNS does not go through the router","DNS компьютера работает не через роутер"],["CLIENT-IPV6-DEFAULT-UNVERIFIED",0,"The computer's IPv6 path is not verified","Путь IPv6 компьютера не проверен"],["CLIENT-PROBE-ROUTE-CONFLICT",0,"Old test route on the computer","Старый проверочный маршрут на компьютере"],["CLIENT-CANCELLED",0,"Check cancelled","Проверка отменена"],["CLIENT-TRIAL-UNCONFIRMED",0,"Trial switch not confirmed","Пробное переключение не подтверждено"],["CLIENT-RESERVE-NOT-VERIFIED",0,"Reserve channel not confirmed","Резервный канал не подтверждён"],["POWERSHELL-7-REQUIRED",0,"PowerShell 7 is needed","Нужен PowerShell 7"],["PRIVATE-LAN-ROUTER-REQUIRED",0,"The router address is not a local network address","Адрес роутера не из локальной сети"],["TELEGRAM-TOKEN-REQUIRED",5,"Bot token missing","Токен бота не задан"],["TELEGRAM-TOKEN-FORMAT",5,"The token looks wrong","Токен выглядит неверно"],["TELEGRAM-TOKEN-REJECTED",5,"Telegram rejected the token","Telegram не принял токен"],["TELEGRAM-DESTINATION-FORMAT",5,"The chat ID looks wrong","ID чата выглядит неверно"],["TELEGRAM-PERMISSION",5,"The bot cannot write to this chat","Бот не может писать в этот чат"],["TELEGRAM-RATE-LIMIT",5,"Too many messages","Слишком много сообщений"],["TELEGRAM-DNS",5,"Telegram address not found","Адрес Telegram не найден"],["TELEGRAM-TLS",5,"Secure connection failed","Не удалось установить защищённое соединение"],["TELEGRAM-DELIVERY-UNKNOWN",5,"Delivery not confirmed","Доставка не подтверждена"],["TELEGRAM-DELIVERED",5,"Report delivered","Отчёт доставлен"],["TELEGRAM-TEST-DELIVERED",5,"Test message delivered","Тестовое сообщение доставлено"],["TELEGRAM-CONFIG",5,"Telegram setup is incomplete","Настройка Telegram не завершена"],["TELEGRAM-CLOCK-BACKWARD",5,"The router clock went back: Telegram reports paused","Часы роутера сдвинулись назад: отчёты Telegram приостановлены"],["TELEGRAM-STATE-CORRUPT",5,"The saved report state is damaged","Сохранённое состояние отчётов повреждено"],["SETUP-INVALID",4,"Invalid value in the wizard","Неверное значение в мастере"],["SETUP-RANGE",4,"Value out of range: the settings form","Значение вне допустимых пределов: форма настроек"],["SETUP-SAVE-FAILED",4,"Settings not saved","Настройки не сохранены"],["SETUP-STOP-FIRST",4,"Stop Auto first: this change cannot be made","Сначала остановите Auto: это изменение нельзя сделать"],["SETUP-SAVE-UNCONFIRMED",4,"Settings save not confirmed","Сохранение настроек не подтверждено"],["SETUP-PENDING-DELTA",4,"The router has unsaved changes","На роутере есть несохранённые изменения"],["SETUP-PRIMARY-RESERVE-DISABLED",4,"Main or reserve channel is off","Основной или резервный канал выключен"],["SETUP-PROFILES",4,"Profile not found","Профиль не найден"],["SPEED-DISABLED",6,"Speed tests are off","Тесты скорости выключены"],["SPEED-DAILY-LIMIT",6,"Daily data limit for tests used up","Дневной лимит трафика на тесты исчерпан"],["SPEED-COOLDOWN",6,"This server was tested recently","Этот сервер недавно уже проверяли"],["SPEED-BUSY",6,"Another test is running","Уже идёт другой тест"],["SPEED-TRAFFIC-BUSY",6,"The VPN is busy","VPN сейчас загружен"],["SPEED-ROUTE-UNVERIFIED",6,"The test route is not confirmed","Маршрут теста не подтверждён"],["SPEED-PROFILE-INACTIVE",6,"This VPN is not connected","Этот VPN не подключён"],["SPEED-NETWORK",6,"The test could not connect","Тест не смог подключиться"],["SPEED-CANCELLED",6,"Speed test cancelled","Тест скорости отменён"],["SCAN-DEADLINE-EXCEEDED",6,"The check took too long","Проверка длилась слишком долго"],["SCAN-STATE-CORRUPT",6,"The saved check state is damaged","Сохранённое состояние проверки повреждено"],["CLOCK-001",7,"Wrong date on the router","Неверная дата на роутере"],["HISTORY-001",7,"Switch history is unavailable","История переключений недоступна"],["FAULT-CERTIFIED-AUTO-REQUIRED",2,"Transition test needs Auto running","Тесту перехода нужен работающий Auto"],["FAULT-UNVERIFIED",2,"Failure test not confirmed","Тест отказа не подтверждён"],["FAULT-UNKNOWN",2,"Test result unknown","Результат теста неизвестен"],["FAULT-CANCEL-UNKNOWN",2,"Cancellation not confirmed","Отмена не подтверждена"],["FAULT-RPC-UNCONFIRMED",2,"No answer from the router","Нет ответа от роутера"],["FAULT-FIELDS",2,"Invalid test request","Неверный запрос теста"],["FAULT-HISTORY-UNAVAILABLE",7,"Test history unavailable","История тестов недоступна"],["FAULT-STATE-CORRUPT",2,"Test state damaged","Состояние теста повреждено"],["FAULT-NFT-QUERY-FAILED",2,"Cannot read the test rule","Не удаётся прочитать правило теста"],["FAULT-TABLE-ALREADY-EXISTS",2,"A previous test is still active","Предыдущий тест ещё активен"],["HISTORY-PARTIAL",7,"Old history is summarised","Старая история сокращена"],["SPEED-HISTORY-TRUNCATED",6,"Speed history shortened","История скорости сокращена"],["JOURNAL-INTEGRITY-FAILED",2,"Switch record damaged","Запись о переключении повреждена"],["INTEGRITY-MODE-DIFFERS",3,"File permissions differ","Права доступа файлов отличаются"],["INTEGRITY-OK",3,"Program files verified","Файлы программы проверены"],["INTEGRITY-RESTORED",3,"Damaged program files restored","Повреждённые файлы программы восстановлены"],["INTEGRITY-FILE-RESTORED",3,"A program file was restored","Файл программы восстановлен"],["INTEGRITY-FILE-DAMAGED",3,"A program file is damaged","Файл программы повреждён"],["INTEGRITY-FILE-MISSING",3,"A program file is missing","Файл программы отсутствует"],["INTEGRITY-FILE-MODE",3,"A program file has wrong permissions","У файла программы неверные права доступа"],["INTEGRITY-MANIFEST-UNREADABLE",3,"List of package files damaged","Список файлов пакета повреждён"],["INTEGRITY-SOURCE-MISSING",3,"No clean copy to restore from","Нет чистой копии для восстановления"],["INTEGRITY-SOURCE-DAMAGED",3,"Clean copy damaged","Чистая копия повреждена"],["INTEGRITY-SOURCE-VERSION",3,"Clean copy belongs to another version","Чистая копия от другой версии"],["INTEGRITY-RESTORE-LIMIT",3,"Restore paused: damage keeps coming back","Восстановление приостановлено: повреждение повторяется"],["INTEGRITY-RESTORE-FAILED",3,"Restoring program files did not succeed","Восстановить файлы программы не удалось"],["INTEGRITY-NEVER-RESTORED",3,"A restore never touches your data","Восстановление никогда не трогает ваши данные"],["INTEGRITY-LUA-DAMAGED",3,"Main program files damaged, backup version runs","Основные файлы программы повреждены, работает запасная версия"],["INTEGRITY-C-MODULE-DAMAGED",3,"Fast program part damaged, slower part runs","Ускоренная часть программы повреждена, работает медленная"],["INTEGRITY-SERVICE-STOPPED",3,"Program damaged, service stays off","Программа повреждена, служба выключена"],["INTEGRITY-UNVERIFIED",3,"Program files not verified","Файлы программы не проверены"],["INTEGRITY-DEFERRED",3,"File check postponed during installation","Проверка файлов отложена на время установки"],["INTEGRITY-RECHECKED",3,"Postponed file check done","Отложенная проверка файлов выполнена"],["INTEGRITY-RECHECK-DAMAGED",3,"Damaged files found after installation","После установки найдены повреждённые файлы"],["INTEGRITY-RECHECK-TIMEOUT",3,"Postponed file check did not run","Отложенная проверка файлов не выполнилась"],["INTEGRITY-SNAPSHOT-MADE",3,"Clean copy of the program saved","Чистая копия программы сохранена"],["INTEGRITY-SNAPSHOT-REFUSED",3,"Clean copy not saved","Чистая копия не сохранена"],["INTEGRITY-PAYLOAD-DAMAGED",3,"Installed files damaged, service not started","Установленные файлы повреждены, служба не запущена"],["INTEGRITY-HELPER-FAILED",3,"File check failed during installation, service not started","Проверка файлов при установке не удалась, служба не запущена"],["UPGRADE-ROLLED-BACK",3,"Update damaged, previous version restored","Обновление повреждено, прежняя версия возвращена"],["UPGRADE-ROLLBACK-UNAVAILABLE",3,"Update damaged, no previous version to restore","Обновление повреждено, прежней версии для возврата нет"],["UPGRADE-ROLLBACK-FAILED",3,"Update damaged, restoring the previous version failed","Обновление повреждено, вернуть прежнюю версию не удалось"],["UPGRADE-ROLLBACK-VERSION",3,"The kept copy is another version","Сохранённая копия другой версии"],["UPGRADE-NOT-INSTALLED",3,"Rolled-back update not installed","Откаченное обновление не установлено"],["MAINTENANCE-IN-PROGRESS",3,"Package update in progress","Идёт обновление пакета"],["MAINTENANCE-INTERRUPTED",3,"Package update did not finish","Обновление пакета не завершилось"],["MAINTENANCE-CLEAR-FAILED",3,"Mark of an interrupted operation not cleared","Отметка прерванной операции не снята"],["INTEGRITY-SNAPSHOT-NO-SPACE",3,"No space for the clean copy","Нет места для чистой копии"],["INTEGRITY-TOOL-MISSING",3,"Self-check missing, Auto not started","Самопроверка отсутствует, Auto не запущен"],["INTEGRITY-TOOL-DAMAGED",3,"Self-check damaged","Самопроверка повреждена"],["INTEGRITY-TOOL-FAILED",3,"Self-check gave no answer, Auto not started","Самопроверка не ответила, Auto не запущен"],["INTEGRITY-NO-AUTO",3,"Installation not verified, Auto not started","Установка не проверена, Auto не запущен"],["INTEGRITY-AUTO-BLOCKED",3,"Start refused: program files not verified","Запуск отклонён: файлы программы не проверены"],["SERVICE-AUTO-OFF",3,"Start refused: the Auto service is switched off","Start отклонён: служба Auto выключена"],["EXT-CHECK-HOURLY-REVERTED",2,"The hourly check returned to daily","Проверка «каждый час» вернулась к «раз в день»"],["EXT-CHECK-TOO-SOON",2,"The provider check was requested recently","Проверка провайдера уже запрашивалась недавно"],["EXT-CHECK-REQUEST-FAILED",2,"The provider check request was not saved","Запрос проверки провайдера не записан"],["NO-WAN",2,"The provider check was skipped: no Internet (WAN)","Проверка провайдера пропущена: нет интернета (WAN)"],["EXT-CHECK-WAN-LOST",2,"The WAN was lost during the check","WAN пропал во время проверки"],["EXT-CHECK-START-FAILED",2,"The provider check did not start, retried in a minute","Проверка провайдера не запустилась, повтор через минуту"],["EXT-CHECK-CHILD-FAILED",2,"The provider check ended without a report, it can be started again","Проверка провайдера оборвалась без отчёта, её можно запустить снова"],["PROVIDER-LOGIN-RATE-LIMIT",2,"The VPN provider likely limits the login rate","Вероятно, VPN-провайдер ограничивает частоту входов"],["PROVIDER-ACCOUNT-SESSION-LIMIT",2,"The VPN account connection limit is likely reached","Вероятно, исчерпан лимит подключений аккаунта VPN"],["PROVIDER-SERVER-SILENT-TO-KEY",2,"A provider server likely ignores our key","Вероятно, сервер провайдера не отвечает на наш ключ"],["PROVIDER-SERVER-OVERLOADED",2,"A provider server is likely overloaded","Вероятно, сервер провайдера перегружен"],["PROVIDER-WIDE-OUTAGE",2,"Likely a VPN provider outage: many servers fail","Вероятно, сбой у VPN-провайдера: не отвечают многие серверы"],["EXT-CHECK-STARTED",2,"The external causes check started","Проверка внешних причин запущена"],["EXT-CHECK-FINISHED",2,"The external causes check finished","Проверка внешних причин завершена"],["ISP-NO-INTERNET",2,"Likely no Internet from the provider (WAN)","Вероятно, нет интернета у провайдера (WAN)"],["ISP-CAPTIVE-PORTAL",2,"The network likely requires a login page (captive portal)","Вероятно, сеть требует входа через страницу (портал)"],["ISP-BLOCKS-VPN-PROTOCOLS",2,"The Internet provider likely blocks VPN protocols","Вероятно, интернет-провайдер блокирует VPN-протоколы"],["ISP-DNS-BROKEN",2,"The Internet provider DNS is likely broken","Вероятно, сломан DNS интернет-провайдера"],["ISP-LOSS-LATENCY",2,"Likely packet loss or delay at the Internet provider","Вероятно, потери или задержки у интернет-провайдера"],["ISP-MTU-BLACK-HOLE",2,"The provider likely drops large packets (MTU)","Вероятно, у провайдера теряются крупные пакеты (MTU)"],["ISP-NTP-BLOCKED",2,"The clock likely cannot sync: NTP is blocked","Вероятно, время не сверяется: NTP закрыт"],["ACCOUNT-BUSY-OTHER-DEVICES",2,"The VPN account is likely busy with other devices","Вероятно, аккаунт VPN занят другими устройствами"],["SITE-BLOCKS-VPN",2,"The website likely blocks VPN addresses","Вероятно, сайт блокирует адреса VPN"],["PROBE-TARGET-NOISY",2,"A probe target is noisy: one target fails, the others answer","Цель проверки шумит: одна цель не отвечает, остальные отвечают"],["GL-WORKER-BUSY-LONG",2,"The GL firmware scripts are likely busy for a long time","Вероятно, скрипты прошивки GL надолго заняты"],["GL-OVPN-LOGIN-STORM",2,"The GL firmware OpenVPN client likely repeats its login non-stop","Вероятно, клиент OpenVPN прошивки GL повторяет вход без остановки"],["GL-RULES-REWRITTEN",2,"The GL firmware likely rewrites the routing rules","Вероятно, прошивка GL переписывает правила маршрутизации"],["GL-SCRIPTS-CHANGED",2,"The GL firmware scripts changed (likely a firmware update)","Скрипты прошивки GL изменились (вероятно, обновление прошивки)"],["GL-SETTINGS-CHANGED-OUTSIDE",2,"VPN settings are likely changed from outside (GL app or cloud)","Вероятно, настройки VPN меняются снаружи (приложение или облако GL)"],["GL-RPC-OVERLOADED",2,"The router management service is likely overloaded","Вероятно, служба управления роутером перегружена"],["ROUTER-UNEXPLAINED-REBOOTS",2,"The router likely hangs or reboots by itself","Вероятно, роутер зависает или перезагружается сам"],["ROUTER-MEMORY-FOREIGN",2,"The router memory is likely taken by other programs","Вероятно, память роутера занята другими программами"],["ROUTER-FLASH-FULL",2,"The router flash is nearly full","Флеш-память роутера почти заполнена"],["ROUTER-OVERHEAT",2,"The router likely overheats","Вероятно, роутер перегревается"],["UPLINK-WIFI-WEAK",2,"The Wi-Fi signal from the upstream router is likely weak","Вероятно, слабый сигнал Wi-Fi от верхнего роутера"],["UPLINK-WIFI-CHANGED",2,"The upstream router likely changed its Wi-Fi channel or password","Вероятно, верхний роутер сменил канал или пароль Wi-Fi"],["PROVIDER-API-BAD",2,"The VPN provider server-list service is likely down","Вероятно, сервис списка серверов VPN-провайдера не работает"],["PROVIDER-SERVER-RETIRED",2,"A server was likely taken out of service by the provider","Вероятно, сервер выведен провайдером из работы"],["PROVIDER-KEY-REJECTED",2,"The VPN key or account is likely no longer accepted","Вероятно, ключ или аккаунт VPN больше не принимается"],["PROVIDER-TUNNEL-DNS",2,"The provider DNS inside the tunnel likely does not answer","Вероятно, DNS провайдера внутри туннеля не отвечает"],["PROVIDER-ENDPOINT-MOVED",2,"A provider server likely changed its address","Вероятно, сервер провайдера сменил адрес"],["LANE-*",2,"Lane: incomplete server set","Полоса: неполный набор серверов"],["MONITOR-SELF-RESTART",1,"The monitor restarted itself: memory above the limit","Монитор перезапустил сам себя: память выше предела"],["MONITOR-HEAP-HIGH",1,"Monitor memory above 3/4 of the self-watch limit","Память монитора выше 3/4 предела самоконтроля"],["PAIR-LANE-PAIR-DAMAGED",2,"A lane server change damaged the pair tunnel","Смена сервера полосы повредила туннель пары"],["WG-ENDPOINT-POOL-KEY-MISMATCH",2,"WireGuard endpoint is a pool address with one server key","Адрес WireGuard-сервера — общий пул, ключ — одного сервера"],["WG-ENDPOINT-CORRECTED",2,"WireGuard server address corrected","Адрес сервера WireGuard исправлен"],["WG-ENDPOINT-UNVERIFIED",2,"WireGuard server address not changed: no proof","Адрес сервера WireGuard не исправлен: нет подтверждения"],["WG-ENDPOINT-ROLLBACK",2,"WireGuard server address correction rolled back","Исправление адреса сервера WireGuard отменено"],["FW3-TUNNEL-ZONE-MISSING",8,"GL firewall settings have no zone for the tunnel","В настройках брандмауэра GL нет зоны для туннеля"],["FW3-TUNNEL-ZONE-RESTORED",2,"The firewall zone of the tunnel was recreated","Зона брандмауэра для туннеля создана заново"],["START-PAIR-TUNNELS-RAISED",2,"Your Auto start brought up the stopped pair tunnels","Ваш запуск Auto поднял остановленные туннели пары"],["WG-SERVER-NO-HANDSHAKE",2,"The new WireGuard server did not answer","Новый сервер WireGuard не ответил"],["WG-SERVER-NO-ANSWER",2,"The code is invalid - replaced by WG-SERVER-SILENT (VPN-SRV-063)","Код недействителен — заменён на WG-SERVER-SILENT (VPN-SRV-063)"],["WG-SERVER-HOST-SHARED",2,"The server is already used by another channel with the same key","Сервер уже занят другим каналом с тем же ключом"],["OVPN-SERVER-AUTH-FAILED",2,"The OpenVPN server refused the sign-in","Сервер OpenVPN отклонил вход"],["OVPN-SERVER-TLS-FAILED",2,"The TLS handshake with the OpenVPN server failed","TLS-рукопожатие с сервером OpenVPN не удалось"],["OVPN-SERVER-NO-CONNECT",2,"The OpenVPN server did not connect in time","Сервер OpenVPN не подключился вовремя"],["OVPN-SERVER-HOST-SHARED",2,"The OpenVPN server is already used by another channel","Сервер OpenVPN уже занят другим каналом"],["PAIR-SAME-HOST",2,"Both tunnels of the pair use one server host","Оба туннеля пары на одном хосте сервера"],["WG-SERVER-SILENT",2,"The WireGuard server is silent to a test handshake","Сервер WireGuard молчит на пробное рукопожатие"],["WG-SERVER-LOADED",2,"The WireGuard server is under load: it answers only with an overload signal","Сервер WireGuard перегружен: отвечает только сигналом перегрузки"],["SERVER-CHECK-CLOCK-UNSYNCED",2,"A server check before the clock sync is no evidence","Проверка сервера до синхронизации часов — не улика"],["ACCOUNT-SESSION-LIMIT-SUSPECTED",2,"Login limited by the account or the login rate (session limit or rate limit)","Вход ограничен аккаунтом или частотой входов (лимит сессий или ограничение частоты)"],["OVPN-AUTH-RETRY-PAUSED",2,"Sign-in refused: server kept, retry after a pause","Вход отклонён: сервер не исключён, повтор после паузы"],["TUNNEL-DATA-SILENT",2,"The tunnel sends but receives nothing","Туннель отправляет, но ничего не получает"],["ACCOUNT-SESSION-BUDGET-FULL",2,"The VPN account has no free session","У аккаунта VPN нет свободной сессии"],["OVPN-AUTH-CLIENT-HELD",2,"The lane OpenVPN client is held for the account pause","Клиент OpenVPN полосы остановлен на паузу аккаунта"],["SERVER-DEAD",2,"The code is invalid - replaced by SERVER-FAILED-REPEATEDLY (VPN-SRV-070)","Код недействителен — заменён на SERVER-FAILED-REPEATEDLY (VPN-SRV-070)"],["SERVER-FAILED-REPEATEDLY",2,"The server failed its check several times in a row","Сервер не прошёл проверку несколько раз подряд"],["SERVER-DEAD-REPLACE",2,"We recommend replacing a server that fails its check","Рекомендуем заменить сервер, который не проходит проверку"],["SERVER-DEAD-NO-ALTERNATIVE",2,"A server fails its check: no proven replacement in the channel","Сервер не проходит проверку: проверенной замены в канале нет"],["SERVER-ALIVE-AGAIN",2,"The server works again","Сервер снова работает"],["SERVER-PICK-EXHAUSTED",2,"Channel server changes exhausted","Смены сервера канала исчерпаны"],["PAIR-RETURN-JOURNAL-CLOSED",2,"The journal of the return to the primary was closed","Журнал возврата на основной канал закрыт"],["SUPERVISOR-RETURN-FINISHED",2,"An interrupted return to the primary was finished","Прерванный возврат на основной канал завершён"],["ROLLBACK-CLOSED-ON-LIVE-CHANNEL",2,"The rollback was closed on the channel that already carries the traffic","Откат закрыт на канале, через который уже идёт трафик"],["ROLLBACK-GIVE-UP-SLOW",2,"The recovery after the give-up repeats every 10 minutes","Восстановление после остановки повторяется раз в 10 минут"],["PAIR-CLEANUP-TUNNEL-START",2,"The boot cleanup brought up the pair tunnels","Очистка после загрузки подняла туннели пары"],["PAIR-RECOVERY-FALLBACK",2,"Recovery after a failure did not finish in 4 min - fallback path","Восстановление после сбоя не завершилось за 4 мин — запасной путь"],["PAIR-RECOVERY-FALLBACK-NO-ROUTE",2,"Recovery after a failure did not finish and no channel works - protection kept","Восстановление после сбоя не завершилось, рабочего канала нет — защита держится"],["ROLLBACK-IDENTITY-DIFF",2,"What changed in the route policy (for the developer)","Что изменилось в политике маршрутов (для разработчика)"],["RESTART-SELF-RECOVERY",3,"The Auto control restarted itself to recover","Управление Auto перезапустилось для восстановления"],["SUPERVISOR-EXIT-RECOVERY",3,"The Auto control ends itself to recover","Управление Auto завершается для восстановления"],["ROLLBACK-GIVE-UP-RESCUED",2,"LAN internet restored through the working pair channel","Интернет LAN восстановлен через рабочий канал пары"],["ROLLBACK-GIVE-UP-AUTO-RESUME",2,"The give-up ended by itself - Auto comes back on its own","Аварийная остановка закончилась сама — Auto возвращается сам"],["ROLLBACK-GIVE-UP-NO-ROUTE",2,"No pair channel is proven working for the LAN","Нет доказанно рабочего канала для LAN"],["PAIR-FAST-SWITCH-NOWAIT",2,"The pair switch was written directly to the kernel, without waiting for GL","Переход пары выполнен прямой записью ядра, без ожидания GL"],["PAIR-FAST-VENDOR-BUSY-IGNORED",2,"GL is busy - the pair switch does not wait for it","GL занят — переход пары его не ждёт"],["PAIR-FAST-FALLBACK",2,"The fast switch is not available - the GL rebuild is used","Быстрый переход недоступен — используется пересборка GL"],["PAIR-FAST-REASSERT",2,"GL rewrote the pair rule during the switch - the rule was restored","GL переписал правило пары во время перехода — правило восстановлено"],["PAIR-FAST-REASSERT-LIMIT",2,"GL keeps rewriting the pair rule - the switch is rolled back","GL снова и снова переписывает правило пары — переход откатывается"],["DNS-MARK-ON-LANE",2,"The whole LAN DNS may go through a lane tunnel","DNS всей LAN может идти через туннель полосы"],["GUARD-LANES-REPAIRED",2,"The VPN-only guard lets the lane tunnels through again","Защита «только VPN» снова пропускает туннели полос"],["NET-FREEZE-REBOOT-ARMED",2,"Reboot on a network freeze is on","Перезагрузка при зависании сети включена"],["NET-FREEZE-UNSUPPORTED",2,"The router kernel cannot reboot on a freeze","Ядро роутера не умеет перезагрузку при зависании"],["NET-FREEZE",2,"Network freeze option: what was set at boot","Параметр «перезагрузка при зависании сети»: что установлено при загрузке"],["NET-FREEZE-CANARY-ARMED",2,"The network freeze watch is on (kernel queue check)","Сторож зависания сети включён (проверка очереди ядра)"],["NET-FREEZE-CANARY-REBOOT",2,"The kernel queue froze - the router reboots","Очередь ядра зависла — роутер перезагружается"],["NET-FREEZE-CANARY-REBOOTED",2,"The router was rebooted by the network freeze watch","Роутер был перезагружен сторожем зависания сети"],["NET-FREEZE-CANARY-HELD",2,"The router network froze again - the reboot is held by the loop guard","Сеть роутера снова зависла — перезагрузка удержана защитой от цикла"],["NET-FREEZE-TXHANG-REBOOT",2,"MediaTek network path hang (TX timeout) - the router reboots","Зависание сетевого тракта MediaTek (TX timeout) — роутер перезагружается"],["NET-FREEZE-RECORD-FAILED",2,"The network freeze watch does not reboot: the reboot record could not be written","Сторож зависания сети не перезагружает: отметку перезагрузки не удалось записать"],["NET-FREEZE-TXHANG-NOT-FOR-THIS-DEVICE",2,"The MediaTek path hang check is off on this model","Проверка зависания тракта MediaTek выключена на этой модели"],["NET-FREEZE-KMEM-REBOOT",2,"Kernel memory exhausted (MediaTek Wi-Fi driver) - the router reboots","Нехватка памяти ядра (драйвер Wi-Fi MediaTek) — роутер перезагружается"],["NET-FREEZE-KMEM-ASH-REBOOT",2,"The independent memory guard rebooted the router (kernel memory leak, MediaTek Wi-Fi driver)","Независимый сторож памяти перезагрузил роутер (утечка памяти ядра, драйвер Wi-Fi MediaTek)"],["NET-FREEZE-KMEM-ASH-RATE-LIMITED",2,"The independent memory guard did not reboot the router: the rate limit holds it","Независимый сторож памяти не перезагрузил роутер: его удерживает лимит частоты"],["FREE-ROUTE-OFF",9,"Free route is off: by the rules","Свободный маршрут выключен: «По правилам»"],["FREE-ROUTE-STABLE-LOCKED",9,"Free route is closed for a Stable lane","Свободный маршрут закрыт для «Стабильной» полосы"],["FREE-ROUTE-ANY-COUNTRY",9,"Free route: any country","Свободный маршрут: любая страна"],["FREE-ROUTE-L2-PENDING",9,"Free route: any tunnel chosen","Свободный маршрут: выбран любой туннель"],["FREE-ROUTE-NO-LANE",10,"Line data cannot be read","Данные о линии не читаются"],["FREE-ROUTE-ALL-DOWN",9,"All lanes are down: it is the internet","Все полосы не работают: проблема в интернете"],["FREE-ROUTE-NO-DONOR",9,"No tunnel to borrow","Нет туннеля, который можно позаимствовать"],["FREE-ROUTE-BORROW-WAIT",9,"Borrowing waits for its turn","Заимствование ждёт своей очереди"],["FREE-ROUTE-RETURN-OFF",2,"Return: level 2 is no longer allowed","Возврат: уровень 2 больше не разрешён"],["FREE-ROUTE-DONOR-LOST",2,"Return: the donor tunnel was lost","Возврат: туннель-донор потерян"],["FREE-ROUTE-RETURN-OWN",2,"Return: the own tunnel works again","Возврат: собственный туннель снова работает"],["BOOT-CARRY-PRIMARY-KEPT",2,"After power-on the internet stays on the working primary","После включения питания интернет оставлен на работающем основном канале"],["PRIORITY-CHANNEL-HEALTHY",2,"Switch to the priority channel: it is healthy again","Переход на приоритетный канал: он снова здоров"],["PRIORITY-CHANNEL-LIMIT",2,"Paused: already 3 switches in 15 minutes","Пауза: уже 3 перехода за 15 минут"],["ROLLBACK-TRANSIENT",9,"Return at boot: a command did not finish - repeated, not counted","Возврат при загрузке: команда не завершилась — повтор без счёта"],["OWNER-RECOVERY",9,"Your Start or Stop ended the stopped automatic return","Ваш «Старт» или «Стоп» завершил остановленный автоматический возврат"],["SYSTEM-CAPABILITIES",9,"System features detected, the program adapts","Возможности системы определены, программа подстроилась"],["PAIR-STATE-FLASH-UNWRITABLE",9,"The router's flash memory cannot be written","Во флеш-память роутера нельзя записать"],["BOOT-RECOVERY-STEP",9,"Journal: a recovery step after start","Журнал: шаг восстановления после запуска"],["ROLLBACK-BOOT-RETRY",9,"Return after a power cut is being retried","Возврат после отключения питания повторяется"],["CLIENT-STOP",2,"Switch stopped","Переключение остановлено"],["FLOW-OFFLOAD-ENABLED",2,"Traffic offloading is on","Включено ускорение трафика"],["WRITER-UNRESOLVED-ALARM",2,"A settings write did not confirm its end","Команда записи настроек не подтвердила завершение"],["WRITER-STILL-RUNNING",2,"The write command is still running","Команда записи ещё работает"],["WRITER-CLEARED-BY-OWNER",2,"The stuck write note was cleared","Зависшая отметка записи удалена"],["WAN-DOWN",1,"The router has no Internet, Auto is waiting","У роутера нет интернета, Auto ждёт"],["WAN-RECOVERING",1,"The Internet is back, the VPN is being checked","Интернет вернулся, проверяется VPN"],["DIAG-TUNNEL-DOWN",1,"Diagnosis: the main tunnel is down","Диагноз: основной туннель не работает"],["DIAG-VPN-SERVER",1,"The VPN server passes nothing","VPN-сервер ничего не пропускает"],["DIAG-VPN-BOTH-DOWN",1,"Both VPN channels are down, the Internet works","Оба VPN-канала не работают, интернет есть"],["DIAG-WAN-SUSPECT",1,"The router's Internet is probably down","Вероятно, у роутера нет интернета"],["DIAG-DNS-FAILED",1,"Name lookup fails on both channels","Поиск адресов не работает в обоих каналах"],["DIAG-UNSURE",1,"Diagnosis: the cause is not clear yet","Диагноз: причина пока неясна"],["CHANNEL-CONGESTED",1,"The channel's delay is climbing","Задержка канала растёт"],["CHANNEL-CONGESTED-ON",1,"Channel congested: the delay went up","Канал перегружен: задержка выросла"],["CHANNEL-CONGESTED-OFF",1,"Channel congestion cleared","Перегрузка канала прошла"],["DATAPLANE-SILENT",1,"The primary is silent: fast verdict from the tunnel counters","Основной канал молчит: быстрый вердикт по счётчикам туннеля"],["DATAPLANE-RECHECK",1,"An echo of the channel got no answer: the full check started at once","Эхо канала без ответа: полная проверка начата сразу"],["TRACE-DUMPED",1,"Trace of the last minutes saved","След последних минут сохранён"],["WEBSITE-*",1,"Site response measurement code","Код измерения отклика сайтов"],["WEBSITE-IDENTITY-CHANGED",1,"The VPN connection has changed","Подключение VPN сменилось"],["WEBSITE-DNS-FAILED",1,"A site name could not be looked up through the VPN","Адрес сайта не найден через VPN"],["WEBSITE-HTTP-FAILED",1,"A site gave an unexpected answer","Сайт ответил неправильно"],["WEBSITE-TIMEOUT",1,"A site did not answer in time","Сайт не ответил вовремя"],["WEBSITE-TLS-FAILED",1,"No secure connection to a site","Защищённое соединение с сайтом не установлено"],["WEBSITE-RESPONSE-FAILED",1,"The site check failed","Проверка сайтов не удалась"],["WEBSITE-UNAVAILABLE",1,"The site response measurement is unavailable","Измерение отклика сайтов недоступно"],["WEBSITE-PARTIAL",1,"Not all sites answered","Ответили не все сайты"],["WEBSITE-CHECK-PENDING",1,"Waiting for the site check","Ожидается проверка сайтов"],["WEBSITE-NOT-SELECTED",1,"The VPN is not in the measured pair: site response","VPN не входит в измеряемую пару: отклик сайтов"],["WEBSITE-DATA-STALE",1,"The site check result is old","Результат проверки сайтов устарел"],["WEBSITE-HISTORY-WRITE-FAILED",1,"The site response history was not saved","История отклика сайтов не сохранена"],["WEBSITE-HISTORY-UNAVAILABLE",1,"The site response history is unavailable","История отклика сайтов недоступна"],["WEBSITE-HISTORY-PAIR-LIMIT",1,"The site response history is full","История отклика сайтов заполнена"],["PING-HISTORY-WRITE-FAILED",1,"The ping history was not saved","История пинга не сохранена"],["PING-HISTORY-UNAVAILABLE",1,"The ping history is unavailable","История пинга недоступна"],["PING-HISTORY-PAIR-LIMIT",1,"The ping history is full","История пинга заполнена"],["KNOWN-STOCK-DERIVED-RECOVERY",9,"Known firmware changes reconciled","Известные изменения прошивки учтены"],["RTP-BOOT-PRECONDITION-UNVERIFIED",8,"Router VPN runtime preparation is not confirmed","Подготовка встроенного VPN роутера не подтверждена"],["KERNEL-POLICY-VERIFIED",8,"Router VPN rules confirmed","Правила VPN на роутере подтверждены"],["KERNEL-POLICY-UNVERIFIED",8,"VPN selection rules on the router not confirmed","Правила выбора VPN на роутере не подтверждены"],["PAIR-POLICY-UNVERIFIED",2,"Primary and reserve VPN rules could not be checked","Не удалось проверить правила основного и резервного VPN"],["PROBE-SETTINGS-FIELDS",4,"Check level request is incomplete","Запрос уровня проверок неполный"],["PROBE-SETTINGS-RANGE",4,"Unknown check level","Неизвестный уровень проверок"],["PROBE-SETTINGS-BUSY",4,"A channel switch is running: the check level is not changed","Идёт переключение канала: уровень проверок не меняется"],["SQM-OFF",3,"SQM on the VPN is off","SQM на VPN выключен"],["SQM-BANDWIDTH-UNSET",3,"SQM is on, but no upload rate is set","SQM включён, но скорость отдачи не задана"],["SQM-ROOT-QDISC-BUSY",3,"The tunnel already has its own queue setting","У туннеля уже есть своя настройка очереди"],["SQM-APPLY-FAILED",3,"Queue management (SQM) could not be applied","Управление очередью (SQM) не включилось"],["SQM-RESTORE-FAILED",3,"The SQM setting could not be removed","Не удалось снять настройку SQM"],["PROBE-POLICY-UNAVAILABLE",3,"Connection check level unavailable","Уровень проверок связи недоступен"],["PROBE-HISTORY-UNAVAILABLE",3,"Decision log unavailable","Журнал решений недоступен"],["PING-PENDING",3,"Ping not measured yet","Задержка ещё не измерена"],["PING-INTERVAL-INVALID",4,"Ping interval not accepted","Интервал пинга не принят"],["RESPONSE-METRIC-INVALID",4,"Unknown response measurement","Неизвестный способ измерения отклика"],["MANUAL-ALREADY-SELECTED",11,"This channel is already selected","Этот канал уже выбран"],["PING-FAILED",1,"No ping reply","Нет ответа на пинг"],["PING-DATA-STALE",1,"The ping result is old","Результат пинга устарел"],["PING-CHECK-PENDING",1,"Waiting for a ping measurement","Ожидается измерение пинга"],["PING-UNAVAILABLE",1,"The ping measurement is unavailable","Измерение пинга недоступно"],["PING-INACTIVE",1,"Ping is not being measured","Пинг не измеряется"],["PING-IDENTITY-CHANGED",1,"The ping result belongs to an earlier connection","Результат пинга относится к прошлому подключению"],["PING-NOT-SELECTED",1,"The VPN is not in the measured pair: ping","VPN не входит в измеряемую пару: пинг"],["UI-HELP-LOAD-FAILED",3,"Help could not be loaded","Не удалось загрузить «Помощь»"],["PUBLICATION-RECORD-SCOPE",10,"The release record differs from the tested source","Запись выпуска отличается от проверенного исходника"],["PUBLICATION-CI-LUA",10,"The build report does not prove the internal tests ran","Отчёт сборки не подтверждает, что внутренние тесты прошли"],["SPEED-PAUSE-UNVERIFIED",6,"The Auto pause for the test is not confirmed","Пауза Auto для теста не подтверждена"],["SPEED-PAUSE-BUSY",6,"Test waits: Auto is returning from a pause","Тест ждёт: Auto возвращается из паузы"],["SPEED-PAUSE-LOST",6,"The Auto pause for the test was interrupted","Пауза Auto для теста прервана"],["SPEED-PAUSE-TIMEOUT",6,"Auto did not confirm the pause in time","Auto не подтвердил паузу вовремя"],["SPEED-PAUSE-MODE",6,"Auto cannot be paused for the test now","Auto сейчас нельзя приостановить для теста"],["SPEED-CPU-UNKNOWN",6,"Processor load is unknown","Загрузка процессора неизвестна"],["DEVICE-MODEL-INVALID",8,"Choose a supported router model","Выберите поддерживаемую модель роутера"],["DEVICE-MODEL-MISMATCH",8,"Router model does not match","Модель роутера не совпадает"],["MANUAL-FIELDS",11,"Manual request form changed","Форма ручного запроса изменилась"],["MANUAL-DIRECTION-INVALID",11,"Choose a supported direction","Выберите поддерживаемое направление"],["MANUAL-STATE-UNVERIFIED",11,"Manual control state is unknown","Состояние ручного управления неизвестно"],["MANUAL-ALREADY-CLAIMED",11,"The request was already taken","Запрос уже принят"],["MANUAL-REQUEST-EXPIRED",11,"Manual request expired: not picked up in time","Ручной запрос устарел: не был взят вовремя"],["STOP-SUPERSEDED-MANUAL",11,"Stop cancelled the pending switch","Stop отменил ожидающее переключение"],["MANUAL-CONFIG-CHANGED",11,"Settings changed during the request","Настройки изменились во время запроса"],["MANUAL-SUPERVISOR-UNAVAILABLE",11,"No fresh state from the router","Нет свежего состояния от роутера"],["MANUAL-STOP-AUTO-FIRST",11,"Stop Auto before switching by hand","Сначала остановите Auto: ручное переключение"],["MANUAL-SELECTION-UNVERIFIED",11,"Selected pair is not verified","Выбранная пара не проверена"],["MANUAL-REQUEST-PENDING",11,"Another manual request is pending","Другой ручной запрос уже в работе"],["MANUAL-REQUEST-UNCONFIRMED",11,"Request not confirmed","Запрос не подтверждён"],["MANUAL-RESULT-INVALID",11,"Result record is invalid","Запись результата неверна"],["MANUAL-COMPLETION-UNVERIFIED",11,"Switch completion not confirmed","Завершение переключения не подтверждено"],["RETURN-UNCONFIRMED",11,"Return to the primary is not confirmed","Возврат на основной канал не подтверждён"],["MANUAL-RESULT-UNCONFIRMED",11,"Manual result is unknown","Результат ручного запроса неизвестен"],["MANUAL-SUPERVISOR-RECOVERED",11,"Unfinished request found after restart","Найден незавершённый запрос"],["MANUAL-TRANSACTION-STATE-UNVERIFIED",11,"The previous switch did not finish","Предыдущее переключение не завершено"],["MANUAL-REQUEST-INVALID",11,"Manual request could not be trusted","Ручному запросу нельзя доверять"],["OPERATOR-MANUAL",11,"Manual channel control command","Команда ручного управления каналом"],["MT3000-MANUAL-ADAPTER-NOT-CERTIFIED",8,"MT3000 manual switching not certified","Ручное переключение на MT3000 не подтверждено"],["MT3000-COLLECTION-DEADLINE",8,"Readiness check took too long","Проверка готовности заняла слишком много времени"],["MT3000-COLLECTION-CLOCK-CHANGED",8,"Router clock changed during the check","Часы роутера изменились во время проверки"],["MT3000-READ-TIMEOUT",8,"Router read timed out","Чтение данных роутера не уложилось во время"],["MT3000-READ-FAILED",8,"Router data could not be read","Не удалось прочитать данные роутера"],["MT3000-READ-UNVERIFIED",8,"Router answer failed its check","Ответ роутера не прошёл проверку"],["MT3000-PLATFORM-UNVERIFIED",8,"Router model not confirmed: the board is not an MT3000","Модель роутера не подтверждена: плата не MT3000"],["MT3000-FIRMWARE-UNVERIFIED",8,"Router firmware not verified","Прошивка роутера не проверена"],["MT3000-FIREWALL-UNVERIFIED",8,"Firewall type not confirmed","Тип межсетевого экрана не подтверждён"],["FW3-INCLUDE-CONTRACT-UNVERIFIED",8,"Firmware firewall integration not confirmed","Связь с межсетевым экраном прошивки не подтверждена"],["FW3-RUNTIME-STATE-UNVERIFIED",8,"Live firewall state unknown","Текущее состояние межсетевого экрана неизвестно"],["VENDOR-WORKER-QUIET-UNVERIFIED",8,"Router VPN changes may still be running","Изменения VPN в роутере, возможно, ещё идут"],["NATIVE-CONTROLLER-STATE-UNVERIFIED",8,"Auto not confirmed off","Не подтверждено, что Auto выключен"],["SELECTED-RULES-NOT-ADJACENT",8,"The selected VPN rules are not next to each other","Правила выбранных VPN стоят не рядом"],["EXISTING-TUNNEL-BINDING-UNVERIFIED",8,"Working VPN not confirmed","Работающий VPN не подтверждён"],["FW3-SELECTED-ZONE-UNVERIFIED",8,"VPN firewall protection not confirmed","Защита VPN-канала не подтверждена"],["SHARED-KERNEL-BINDING",8,"The VPN choices share the same routing resource","Выбранные VPN используют общий ресурс маршрутизации"],["TARGET-ROUTER-PATH-UNVERIFIED",8,"Reserve channel checks have not passed","Проверки резервного канала не пройдены"],["MT3000-EVIDENCE-UNVERIFIED",8,"MT3000 readiness data incomplete","Данные о готовности MT3000 неполные"],["MONITOR-ONLY-DEPLOYMENT",2,"Installation is limited to monitoring","Установка только для наблюдения"],["MONITOR-ONLY-INVALID",2,"Installation mode could not be verified","Режим установки не проверен"],["NATIVE-PROGRESS-UNVERIFIED",2,"Progress records are unverified","Записи хода работы не проверены"],["VENDOR-IDENTITY-UNKNOWN",2,"This VPN cannot be found on the router","Этот VPN не найден на роутере"],["VENDOR-IDENTITY-CHANGED",1,"VPN changed during a check","VPN изменился во время проверки"],["PROFILE-IDENTITY-CHANGED",2,"VPN profile has changed","Профиль VPN изменился"],["PAIR-EXTERNAL-POLICY-CHANGE",2,"Route rules differ from the saved session","Правила маршрутов отличаются от сохранённой сессии"],["PAIR-EXTERNAL-NETWORK-CHANGE",2,"Network settings differ from the saved session","Сетевые настройки отличаются от сохранённой сессии"],["PAIR-EXTERNAL-CONFIG-CHANGE",2,"Protected router settings have changed","Защищённые настройки роутера изменились"],["PAIR-RECOVERY-REQUIRED",2,"Unfinished switch needs recovery","Незавершённое переключение требует восстановления"],["PAIR-OUTSIDE-CHANGE-HELD",2,"Settings changed outside the app: your decision is needed","Настройки изменены вне приложения: нужно ваше решение"],["PAIR-OUTSIDE-CHANGE-ADOPTED",9,"Wi-Fi, DHCP or DNS change adopted","Принято изменение Wi-Fi, DHCP или DNS"],["ADOPT-PACKAGES-ONLY",9,"Only safe settings were changed","Изменены только безопасные настройки"],["FOREIGN-PACKAGES",2,"Protected settings were changed","Изменены защищённые настройки"],["OWNER-START",9,"Change adopted after your Start","Изменение принято после вашего Start"],["PAIR-STOP-KEPT-CARRYING",9,"Stop kept the working tunnel up","Stop оставил рабочий туннель включённым"],["PAIR-STOP-KEPT-LAST-TUNNEL",9,"Stop kept the last tunnel up","Stop оставил последний туннель включённым"],["PAIR-READOPTED",9,"Auto adopted the changed settings","Auto принял изменённые настройки"],["SWITCH-RESULT-UNCONFIRMED",2,"Switch result not confirmed in time","Результат переключения не подтверждён вовремя"],["VENDOR-REASON-UNOBSERVED",1,"Firmware server choice is not visible","Выбор сервера прошивкой не виден"],["AUTOMATIC-EXTERNAL-CHANGE-READOPT",9,"Auto adopted the new settings by itself","Auto сам принял новые настройки"],["STATUS-REQUEST-FAILED",1,"The program on the router did not answer","Программа на роутере не ответила"],["MONITOR-DATA-STALE",1,"The router's data is old","Данные роутера устарели"],["VENDOR-OBSERVATION-PENDING",1,"Channel not checked yet","Канал ещё не проверен"],["AUTO-CONTROL-UNCONFIRMED",2,"Auto did not confirm the command","Auto не подтвердил команду"],["UI-ACTION-FAILED",1,"The page could not finish the action","Страница не смогла завершить действие"],["UI-RENDER-FAILED",1,"Part of the page could not be drawn","Часть страницы не отобразилась"],["MANUAL-SWITCH-UNCONFIRMED",2,"Manual switch not confirmed: the router gave no reason","Ручное переключение не подтверждено: роутер не назвал причину"],["STATS-RESET-ARCHIVE-UNVERIFIED",1,"Reset cancelled: the archive failed its check","Сброс отменён: архив не прошёл проверку"],["STATS-RESET-FIELDS",1,"The reset request was not accepted","Запрос сброса не принят"],["STATS-RESET-FAILED",1,"The statistics reset was not done","Сброс статистики не выполнен"],["STATS-RESET-ARCHIVE-PATH",1,"Reset refused: the archive location is not safe","Сброс отклонён: место архива ненадёжно"],["STATS-RESET-UNCONFIRMED",1,"The reset result was not confirmed in time","Результат сброса не подтверждён вовремя"],["PRIMARY-RECOVERED-BEFORE-SWITCH",9,"The primary recovered before the switch","Основной канал восстановился до переключения"],["RESERVE-ALREADY-FIRST",9,"The reserve is already the router's first choice","Резерв уже стоит первым в роутере"],["CHANNEL-UNRELIABLE",1,"The channel is unreliable","Канал работает ненадёжно"],["RESERVE-NOT-CONNECTED",2,"Reserve channel is not connected","Резервный канал не подключён"],["VENDOR-SAME-TUNNEL",2,"Both channels use the same tunnel","Оба канала используют один туннель"],["SETUP-SAME-TUNNEL",4,"Choose two different tunnels","Выберите два разных туннеля"],["VENDOR-SETTLING",2,"The router is still checking VPN settings","Роутер ещё проверяет настройки VPN"],["CROSS-TUNNEL-READY",2,"This VPN pair is suitable for Auto","Эта пара VPN подходит для Auto"],["CURRENT-PROFILE-FAILURE-STREAK",2,"The current profile failed repeated checks","Текущий профиль не прошёл проверки подряд"],["RESERVE-IDENTITY-UNKNOWN",2,"Could not match the reserve to a router tunnel","Не удалось сопоставить резерв с туннелем роутера"],["VENDOR-FIRST-OBSERVATION",7,"VPN seen for the first time","VPN замечен впервые"],["VENDOR-PROFILE-CHANGED",7,"Another VPN profile on the same tunnel","Другой профиль VPN на том же туннеле"],["VENDOR-BINDING-CHANGED",7,"VPN settings changed","Настройки VPN изменились"],["VENDOR-BINDING-UNKNOWN",7,"VPN profile changed or removed on the router","Профиль VPN на роутере изменён или удалён"],["VENDOR-OBSERVATION-TIME",7,"Router clock not valid for checks","Часы роутера непригодны для проверок"],["ONBOARDING-FIELDS",4,"Setup form has changed","Форма первой настройки изменилась"],["ONBOARDING-SYSTEM-FIELDS",4,"Check the VPN setup step","Проверьте шаг настройки VPN"],["ONBOARDING-PAIR-DEFERRED",4,"Check the postponed VPN pair","Проверьте отложенную пару VPN"],["ONBOARDING-APPEARANCE",4,"Check language, theme and design","Проверьте язык, тему и оформление"],["ONBOARDING-TELEGRAM-FIELDS",4,"Check the Telegram setup","Проверьте настройку Telegram"],["ONBOARDING-TOO-LARGE",4,"Setup request is too large","Запрос настройки слишком большой"],["ONBOARDING-SAVE-UNCONFIRMED",4,"Setup save not confirmed","Сохранение настройки не подтверждено"],["ONBOARDING-SAVE-PENDING",4,"Setup is still saving","Настройка ещё сохраняется"],["CONTROL-REVISION-STALE",2,"Auto controls changed","Настройки Auto изменились"],["START-STATE-UNVERIFIED",2,"Saved Auto state could not be checked","Сохранённое состояние Auto не проверено"],["STOP-SUPERSEDED-START",2,"Pending Start cancelled","Ожидающий Start отменён"],["START-CONFIG-CHANGED",2,"Settings changed during Start","Настройки изменились во время Start"],["GUARD-RELEASE-ARM-FAILED",2,"Safety timer unavailable","Защитный таймер не запустился"],["GUARD-RELEASE-UNCONFIRMED",2,"Safety block removal unconfirmed","Снятие блокировки не подтверждено"],["RELEASE-PENDING",9,"Waiting for the block to be removed","Ожидание снятия блокировки"],["RETURN-TRANSACTION-MISMATCH",2,"Old return request rejected","Старый запрос на возврат отклонён"],["RETURN-REQUEST-EXPIRED",2,"Return request expired","Запрос на возврат устарел"],["JOURNAL-PHASE-INVALID",2,"Unknown recovery stage","Неизвестный этап восстановления"],["OBSERVING",9,"Auto is watching the primary channel","Auto следит за основным каналом"],["ARMED",9,"Ready to switch","Готов к переключению"],["APPLYING",9,"Switching now","Идёт переключение"],["WAIT-CLIENT",9,"Waiting for your computer","Ждём подтверждения от вашего компьютера"],["COMMITTED",9,"Reserve confirmed","Резерв подтверждён"],["ROLLED-BACK",9,"Returned to the previous route","Возвращён прежний маршрут"],["ROLLING-BACK",9,"Returning now","Идёт возврат"],["RESTORING",9,"Restoring the route","Маршрут восстанавливается"],["TRIAL-REQUIRED",9,"A trial in your home network is needed","Нужна пробная проверка в домашней сети"],["BLOCKED",9,"Action blocked","Действие заблокировано"],["STOPPED",9,"Auto is off: it is stopped","Auto выключен: он остановлен"],["STOPPED-ON-RESERVE",9,"Stopped on the reserve","Auto остановлен на резерве"],["DEGRADED-ON-RESERVE",9,"The reserve is failing too","Резерв тоже не работает"],["HELD-ON-RESERVE",9,"Staying on the reserve; Auto keeps watching","Работа на резерве, Auto продолжает следить"],["DISABLED",9,"Auto is off in the settings","Auto выключен в настройках"],["EXPIRED",9,"The test window has ended","Окно проверки закончилось"],["SERVICE-STOPPED",9,"Monitoring service is not running","Служба наблюдения не работает"],["WAIT-CONFIRM",9,"Waiting for confirmation of the new route","Ждём подтверждения нового маршрута"],["CLIENT-CONFIRMED",2,"Switch confirmed","Переключение подтверждено"],["TRIAL-PASSED",2,"The trial passed","Проверка пройдена"],["TRIAL-ENDED",2,"The trial time is over","Время проверки закончилось"],["SOURCE-FAILED",2,"The primary failed","Основной канал отказал"],["SOURCE-HEALTH-UNKNOWN",2,"Primary state unknown","Состояние основного канала неизвестно"],["OPERATOR-TRIAL",2,"Switch started by you as a trial","Переключение запущено вами для проверки"],["OPERATOR-HOLD-RESERVE",2,"Reserve held by your rule","Резерв удерживается по вашему правилу"],["PRIMARY-STABLY-RECOVERED",2,"Primary recovered for good","Основной канал устойчиво восстановился"],["RESERVE-FAILED",2,"The reserve failed","Резервный канал отказал"],["RESERVE-FAILED-PRIMARY-VERIFIED",2,"Reserve failed, primary is fine","Резерв отказал, основной исправен"],["RESERVE-HEALTH-UNKNOWN",2,"Reserve state unknown","Состояние резерва неизвестно"],["SOURCE-NOT-VERIFIED",2,"Primary not verified","Основной канал не проверен"],["SUPERVISOR-RECOVERY",2,"Recovery after a restart","Восстановление после перезапуска"],["SUPERVISOR-FORWARD-RESUMED",2,"Switch finished after a restart","Переключение завершено после перезапуска"],["NOT-PAIR",2,"Restart: the interrupted switch was not made by Auto","Перезапуск: прерванное переключение было не от Auto"],["NOT-AUTOMATIC",2,"Restart: the switch was not automatic","Перезапуск: переключение было не автоматическим"],["NOT-FORWARD",2,"Restart: not a switch to the reserve","Перезапуск: переключение было не на резерв"],["NOT-RETURN",2,"Restart: the interrupted switch was not a return to the primary","Перезапуск: прерванное переключение было не возвратом на основной"],["NO-HEALTHY-CHANNEL",2,"Give-up: no working pair channel","Остановка: нет рабочего канала пары"],["ROLLBACK-STARTED",2,"Restart: rollback already begun","Перезапуск: откат уже начат"],["ALREADY-RESUMED",2,"Restart: switch rolled back","Перезапуск: переключение отменено"],["OTHER-BOOT",2,"Restart: the router rebooted","Перезапуск: роутер перезагрузился"],["OWNER-STOP",2,"Restart: Auto was turned off","Перезапуск: Auto выключен"],["SOURCE-NOT-FAILED",2,"Restart: primary not down","Перезапуск: основной канал не упал"],["RESERVE-NOT-HEALTHY",2,"Restart: reserve not proven","Перезапуск: резерв не подтверждён"],["TRANSACTION-FAILED",2,"The switch failed","Переключение не удалось"],["FAILED-BEFORE-APPLY",2,"Failed before any change","Сбой до каких-либо изменений"],["TIMEOUT-ELAPSED",2,"Time ran out","Время вышло"],["SELECTED-BY-CONTROLLER",2,"Chosen by Auto","Выбран программой"],["EDGE-NOT-CERTIFIED",2,"Works, switch not certified","Работает, но переключение не проверено"],["THREE-CONFIRMED-FAILURES",2,"Several failures in a row","Несколько сбоев подряд"],["CONFIGURED-FAILURE-STREAK",2,"The primary failed checks in a row","Основной канал не прошёл проверки подряд"],["RESTORE-PRIMARY",2,"Returning to the primary","Возврат на основной канал"],["SWITCH-RECOMMENDED",2,"A switch is recommended","Прогноз советует переключение"],["TARGET-INACTIVE",2,"Reserve not connected","Резерв не подключён"],["TARGET-NOT-READY",2,"Reserve not ready","Резерв ещё не готов"],["PLAN-CONFIG",2,"Primary and reserve not chosen","Основной и резервный каналы не выбраны"],["UPLINK-DOWN",2,"No connection to your internet provider","Нет связи с интернет-провайдером"],["STOPPED-NO-HEALTHY-PATH",2,"No healthy channel","Нет исправного канала"],["GUARD-RETAINED",2,"Safety block kept","Защитная блокировка сохранена"],["WATCHDOG-DID-NOT-ARM",2,"The safety timer did not start","Страховочный таймер не запустился"],["TRANSACTION-EXPIRED",2,"The switch ran out of time","Переключение не уложилось во время"],["DNS-FAILED",1,"Name lookup through the VPN fails","Поиск адресов через VPN не работает"],["LARGE-PACKETS-FAILED",1,"Large packets are lost","Большие пакеты теряются"],["HTTPS-FAILED",1,"Too few secure connections pass through the VPN","Защищённые соединения через VPN проходят плохо"],["TUNNEL-DISCONNECTED",1,"The tunnel is not connected","Туннель не подключён"],["ROUTE-MISMATCH",1,"The check did not go through the VPN","Проверка прошла не через VPN"],["PATH-UNVERIFIED",1,"The check path is not confirmed","Путь проверки не подтверждён"],["VPN-PROBE-HEALTHY",1,"The VPN works","VPN работает"],["OBSERVATION-STALE",1,"The measurements are old","Измерения устарели"],["OBSERVATION-UNKNOWN",1,"Not enough measurements yet","Пока мало измерений"],["LINK-UP",1,"The line is connected","Линия подключена"],["CHECK-LIMIT",1,"The VPN is waiting for its turn to be checked","VPN ждёт своей очереди на проверку"],["FOREIGN-GUARD-TABLE",2,"A foreign table uses our name","Чужая таблица с нашим именем"],["GUARD-CHECK-FAILED",2,"Safety block rejected","Защитная блокировка отклонена"],["GUARD-INSTALL-FAILED",2,"Safety block not installed","Защитная блокировка не установлена"],["GUARD-QUERY-FAILED",2,"Safety block cannot be read","Не удаётся прочитать защитную блокировку"],["POLICY-DUPLICATE-IDENTITY",2,"Two identical VPN rules","Два одинаковых правила VPN"],["POLICY-GENERATION-CHANGED",2,"VPN rules changed before the switch","Правила VPN изменились до переключения"],["POLICY-IDENTITY-CHANGED",2,"A VPN rule changed or disappeared","Правило VPN изменилось или пропало"],["POLICY-REORDER-UNVERIFIED",2,"New rule order not confirmed","Новый порядок правил не подтверждён"],["SOURCE-ORDER-MISMATCH",2,"Rule order is not as expected","Порядок правил не такой, как ожидается"],["EXIT-CHANGED",2,"The exit address changed","Адрес выхода изменился"],["EXIT-IP-NOT-GLOBAL",2,"The exit address is private","Адрес выхода — частный"],["JOURNAL-ORDER-INVALID",2,"Switch record order invalid","Порядок в записи о переключении неверен"],["JOURNAL-SECTION-INVALID",2,"Switch record names an invalid rule","Запись о переключении называет неверное правило"],["DEADLINE-TIMEZONE-REQUIRED",2,"The test window has no time zone","У окна проверки нет часового пояса"],["INVALID-ACCELERATION-REQUEST",2,"Invalid preparation request","Неверный запрос подготовки"],["ACCELERATION-PREPARE-ATTEMPT-LIMIT",2,"Router preparation failed several times","Подготовка роутера не удалась несколько раз"],["ACCELERATION-PREPARE-DURING-TRANSACTION",2,"Preparation refused: a switch is running","Подготовка отклонена: идёт переключение"],["ACCELERATION-PREPARE-UNAVAILABLE",2,"Preparation is not available in this version","Подготовка недоступна в этой версии"],["HNAT-DISABLE-UNVERIFIED",2,"Hardware acceleration did not turn off","Аппаратное ускорение не выключилось"],["SFE-DISABLE-UNVERIFIED",2,"Software acceleration not confirmed off","Не подтверждено отключение программного ускорения"],["UNEXPECTED-DEBUGFS-PATH",2,"Unexpected system folder","Неожиданная системная папка"],["UNEXPECTED-HNAT-PATH",2,"Unexpected network acceleration switch","Неожиданный переключатель ускорения сети"],["UNSAFE-FIREWALL-SECTION",2,"Unsafe firewall section name","Небезопасное имя раздела брандмауэра"],["UNSAFE-GUARD-DEVICE",2,"Unsafe network interface name","Небезопасное имя сетевого интерфейса"],["UNSAFE-SECTION",2,"Unsafe VPN rule name","Небезопасное имя правила VPN"],["FAULT-ACTIVE",2,"Failure test is running","Идёт тест отказа"],["FAULT-ALREADY-ACTIVE",2,"A failure test is already running","Тест отказа уже идёт"],["FAULT-CANCELLED",2,"Failure test cancelled","Тест отказа отменён"],["FAULT-TRANSITION-CONFIRMED",2,"Transition test passed","Тест перехода пройден"],["FAULT-TRANSITION-NOT-CONFIRMED",2,"Transition not confirmed","Переход не подтверждён"],["FAULT-CLEANED",2,"Failure test cleaned up","Тест отказа завершён и убран"],["FAULT-NOT-ACTIVE",2,"No failure test is running","Тест отказа не идёт"],["FAULT-NATIVE-PREREQUISITES",2,"Router checks not passed","Проверки роутера не пройдены"],["FAULT-SESSION-CONSENT-REQUIRED",2,"Brief drop not allowed","Короткий обрыв не разрешён"],["FAULT-WINDOW-TOO-SHORT",2,"Test window too short","Окно теста слишком короткое"],["FAULT-NOT-CURRENT-SOURCE",2,"Not the current main channel","Это не текущий основной канал"],["FAULT-HEALTHY-RESERVE-REQUIRED",2,"Reserve channel must work","Нужен исправный резервный канал"],["FAULT-WOULD-REMOVE-RESERVE",2,"The test would also cut the reserve","Тест задел бы и резервный канал"],["FAULT-PATH-UNVERIFIED",2,"VPN path not confirmed","Путь VPN не подтверждён"],["FAULT-WATCHDOG-NOT-READY",2,"Safety timer not ready","Защитный таймер не готов"],["FAULT-UNSAFE-SCOPE",2,"Test scope not allowed","Недопустимая область теста"],["FAULT-FOREIGN-TABLE",2,"Foreign rule with the same name","Чужое правило с тем же именем"],["FAULT-TIMEOUT-RULE-FAILED",2,"Automatic end could not be set","Не удалось задать автоматическое окончание"],["FAULT-APPLY-UNCONFIRMED",2,"Interruption not confirmed","Прерывание не подтверждено"],["FAULT-CLEANUP-UNCONFIRMED",2,"Removal not confirmed","Снятие прерывания не подтверждено"],["FAULT-STATE-UNVERIFIED",2,"Test state not confirmed","Состояние теста не подтверждено"],["FAULT-HISTORY-CORRUPT",2,"Test history damaged","История тестов повреждена"],["FAULT-WORKER-INVALID",2,"Test helper invalid","Помощник теста неверный"],["FAULT-WORKER-STALE",2,"Test helper outdated","Помощник теста устарел"],["TELEGRAM-FORMAT-FAILED",5,"The report could not be built","Не удалось составить отчёт"],["TELEGRAM-REPORT-UNAVAILABLE",5,"No data for the report yet","Данных для отчёта пока нет"],["TELEGRAM-REQUEST-REJECTED",5,"Telegram rejected the message","Telegram отклонил сообщение"],["TELEGRAM-RETRY",5,"Sending will be retried","Отправка будет повторена"],["TELEGRAM-VPN-WAIT",5,"The message waits for a working VPN channel","Сообщение ждёт рабочий VPN-канал"],["TELEGRAM-SCHEDULE",5,"The report schedule is not valid","Неверное расписание отчётов"],["TELEGRAM-SETUP-FIELDS",5,"The Telegram form arrived in a wrong form","Форма Telegram пришла в неверном виде"],["TELEGRAM-STATE-RECOVERED",5,"The report state was rebuilt","Состояние отчётов восстановлено"],["TELEGRAM-STATE-WRITE-FAILED",5,"The report state was not saved","Состояние отчётов не сохранено"],["TELEGRAM-TEST-RATE-LIMIT",5,"Test message sent too often","Тестовое сообщение отправляется слишком часто"],["SETUP-FIELDS",4,"Setup form not accepted","Форма настройки не принята"],["SETUP-KIND",4,"Unknown kind of setup","Неизвестный вид настройки"],["SETUP-NAME",4,"Invalid name","Недопустимое имя"],["SETUP-SERVER",4,"Server row is incomplete","Строка сервера заполнена не полностью"],["SETUP-DELTA-UNVERIFIED",4,"Unsaved changes could not be checked","Не удалось проверить несохранённые изменения"],["SETUP-CHECK-OK",4,"Saving settings works","Запись настроек работает"],["SETUP-CHECK-FAILED",4,"Saving settings is blocked","Сохранение настроек заблокировано"],["TERMS-VERSION",4,"Terms version does not match","Версия условий не совпадает"],["MONITOR-PREFERENCES-FIELDS",4,"Monitoring settings form not accepted","Форма настроек наблюдения не принята"],["PRIORITY-SAVED",4,"Priorities saved","Приоритеты сохранены"],["PRIORITY-SAVE-FAILED",4,"Priorities not saved","Приоритеты не сохранены"],["PRIORITY-STALE-REVIEW",4,"The reviewed order is outdated","Просмотренный порядок устарел"],["PRIORITY-FIELDS",4,"Priorities form not accepted","Форма приоритетов не принята"],["PRIORITY-INVALID-SELECTION",4,"This server selection is not valid","Такой выбор серверов не подходит"],["PRIORITY-PROFILE-INELIGIBLE",4,"Server cannot be ordered","Сервер нельзя упорядочить"],["RECOVERY-FIELDS",4,"Switching rules form not accepted","Форма правил переключения не принята"],["RECOVERY-RANGE",4,"Value out of range: the switch and return rules","Значение вне допустимых пределов: правила переключения и возврата"],["RECOVERY-REQUIRED",4,"Switching and return rules are needed","Нужны правила переключения и возврата"],["RECOVERY-RETURN-POLICY",4,"Invalid return rule","Недопустимое правило возврата"],["CONFIG-STOP-AUTO-FIRST",4,"Stop Auto first: this setting cannot change","Сначала остановите Auto: эту настройку нельзя менять"],["CONFIG-RECOVERY-UNVERIFIED",4,"Settings could not be confirmed","Настройки не удалось подтвердить"],["CONFIG-STORAGE-FREE",7,"Not enough free space on the router","Мало свободного места на роутере"],["LIFECYCLE-STOP-AUTO-FIRST",3,"Stop Auto first: update or stop of the service","Сначала остановите Auto: обновление или остановка службы"],["STORAGE-001",7,"Router storage problem","Проблема с памятью роутера"],["STORAGE-RECOVERED",7,"Data restored","Данные восстановлены"],["SCAN-MEASUREMENT-FAILED",6,"The check gave no result","Проверка не дала результата"],["SCAN-SNAPSHOT-MISMATCH",6,"The measurement does not belong to this request","Замер не относится к этому запросу"],["SCAN-STORAGE",6,"The check request was not saved","Запрос проверки не сохранён"],["RPC-DUPLICATE-FIELD",3,"A field is repeated in the request","Поле в запросе повторяется"],["RPC-INPUT-COMPLEXITY",3,"The request is too complex","Запрос слишком сложный"],["RPC-INPUT-DEPTH",3,"The request is nested too deeply","Запрос слишком глубоко вложен"],["RPC-INPUT-OBJECT",3,"The request has a wrong form","Запрос в неверном виде"],["RPC-UNCONFIRMED",3,"The button result is not confirmed","Результат нажатия не подтверждён"],["RPC-BRIDGE-UNCONFIRMED",3,"The answer to a button press was lost","Ответ на нажатие кнопки потерян"],["RPC-BRIDGE-STALE",3,"A late request was dropped","Запоздавший запрос отброшен"],["STATUS-SNAPSHOT-OLD",3,"The status answer came from an old snapshot","Ответ состояния взят из старого снимка"],["STATUS-SNAPSHOT-BUSY",3,"The status snapshot is still being prepared","Снимок состояния ещё готовится"],["RPC-PATH-CLOSED",3,"The router RPC path is closed","Путь RPC роутера закрыт"],["AUTO-RETIRED",3,"Auto is off in this version","Auto отключён в этой версии"],["STATS-SETTINGS-FIELDS",3,"Statistics setting not accepted","Настройка статистики не принята"],["STATS-RETENTION-FIELDS",3,"Statistics storage choice not accepted","Способ хранения статистики не принят"],["STATS-RETENTION-DAYS",3,"Statistics period not accepted","Срок хранения статистики не принят"],["STATS-RETENTION-SIZE",3,"Statistics size limit not accepted","Предел размера статистики не принят"],["LUA-CORE-UNAVAILABLE",2,"Instant switch module did not answer","Модуль мгновенного переключения не ответил"],["JOURNAL-DELEGATED-UNVERIFIED",2,"Prepared switch record refused","Подготовленная запись о переключении отклонена"],["CONTROL-LOCK-TIMEOUT",2,"Control stayed busy with another operation too long","Управление долго занято другой операцией"],["CONTROL-LOCK-UNAVAILABLE",2,"Control is busy right now","Управление сейчас занято"],["CONTROL-LOCK-REENTRY",2,"Internal lock taken twice","Внутренняя блокировка взята дважды"],["COMMAND-FAILED",2,"A system command failed","Системная команда не выполнилась"],["LUA-AUTO-FALLBACK",2,"Fast Auto controller replaced by the standard one","Быстрый контроллер Auto заменён стандартным"],["BRIDGE-REQUEST-INVALID",2,"The live channel check was not started","Живая проверка канала не запущена"],["STATE-FILE-DAMAGED",2,"Saved state file damaged","Файл сохранённого состояния повреждён"],["STATE-FILE-UNREADABLE",2,"Saved state file unreadable","Файл сохранённого состояния не читается"],["DIAG-BUNDLE-UNVERIFIED",3,"Diagnostic archive not verified","Архив диагностики не прошёл проверку"],["DIAG-BUNDLE-UNSAFE-OUTPUT",3,"Diagnostic archive: unsafe destination","Архив диагностики: небезопасное место записи"],["RPC-NONFINITE-NUMBER",3,"An invalid number in the request","Неверное число в запросе"],["OFFLINE-FIXTURE",7,"Test data of the offline preview","Тестовые данные автономного просмотра"],["AUTO-STOP-QUEUED",2,"Stop accepted","Команда «Стоп» принята"],["RETURN-REFUSED",2,"Return refused","Возврат отклонён"],["RECOVERY-SAVED",4,"Switching rules saved","Правила переключения сохранены"],["RECOVERY-SAVE-FAILED",4,"Switching rules not saved","Правила переключения не сохранены"],["RECOVERY-SAVE-UNCONFIRMED",4,"Rules save not confirmed","Сохранение правил не подтверждено"],["SPEED-CONFIG-SAVED",6,"Speed test settings saved","Настройки теста скорости сохранены"],["SPEED-CONFIG-FAILED",6,"Speed test settings were not saved","Настройки теста скорости не сохранены"],["SPEED-QUEUED",6,"Speed test queued","Тест скорости поставлен в очередь"],["SPEED-START-FAILED",6,"The speed test did not start","Тест скорости не запущен"],["SPEED-CANCEL-QUEUED",6,"Test cancellation accepted","Отмена теста принята"],["SCAN-ACK-UNCONFIRMED",6,"Check request not confirmed","Запрос проверки не подтверждён"],["SCAN-SNAPSHOT-UNCONFIRMED",6,"The check result is not confirmed","Результат проверки не подтверждён"],["MONITOR-PREFERENCES-SAVED",4,"Monitoring settings saved","Настройки наблюдения сохранены"],["MONITOR-PREFERENCES-FAILED",4,"Monitoring settings not saved","Настройки наблюдения не сохранены"],["MONITOR-PREFERENCES-UNCONFIRMED",4,"Save not confirmed","Сохранение не подтверждено"],["MONITOR-UNKNOWN",3,"Monitoring answer unclear","Ответ службы наблюдения непонятен"],["PRIORITY-PREVIEW-FAILED",4,"Order preview failed","Предпросмотр порядка не удался"],["PRIORITY-PREVIEW-UNCONFIRMED",4,"Preview not confirmed","Предпросмотр не подтверждён"],["PRIORITY-RPC-UNCONFIRMED",4,"Router answer not confirmed","Ответ роутера не подтверждён"],["PRIORITY-SELECT-ELIGIBLE-SERVERS",4,"Choose servers first","Сначала выберите серверы"],["PRIORITY-UNKNOWN",4,"Unclear answer about priorities","Неясный ответ о приоритетах"],["RECOVERY-PERIOD",4,"Invalid period","Недопустимый период"],["RPC-INVENTORY-INVALID",3,"The VPN profile list could not be read","Список VPN-профилей не прочитан"],["RPC-INVENTORY-UNAVAILABLE",3,"The VPN profile list is unavailable","Список VPN-профилей недоступен"],["LUA-MODULE-MISSING",3,"Fast mode component missing: backup mode runs","Нет компонента быстрого режима: работает запасной"],["VENDOR-CODE-CHANGED",2,"Router firmware scripts differ from the tested ones","Скрипты прошивки отличаются от проверенных"],["LIFECYCLE-RESTORE-IN-PROGRESS",3,"Package operation refused: a restore is running","Работа с пакетом отклонена: идёт восстановление"],["PREREQUISITES-NOT-READY",3,"The router is not ready for installation: something required is missing","Роутер не готов к установке: не хватает нужного"],["PLAIN-OPENWRT-NOT-SUPPORTED",3,"This firmware cannot take the package","Эта версия прошивки не принимает пакет"],["LANES-PBR-CONFLICT",4,"The policy-routing package uses the lane marks","Пакет маршрутизации по политикам занимает метки полос"],["TELEGRAM-FORGET-UNCONFIRMED",5,"Token removal not confirmed","Удаление токена не подтверждено"],["TERMS-SAVE-FAILED",4,"Acceptance of the terms not saved","Принятие условий не сохранено"],["TERMS-SAVE-UNCONFIRMED",4,"Acceptance of the terms not confirmed","Принятие условий не подтверждено"],["CAUSE-UNKNOWN",7,"The cause of the failure is unknown","Причина сбоя неизвестна"],["UNKNOWN-FUTURE-TIMESTAMP",7,"A record with a time in the future","Запись со временем в будущем"],["EXPORT-KIND",7,"Unknown export","Неизвестный вид выгрузки"],["DEPENDENCY-IP",3,"Network system tool missing","Нет сетевой системной программы"],["DEPENDENCY-LUA",3,"Required runtime missing","Нет нужной среды выполнения"],["DEPENDENCY-UBUS",3,"Router management service missing","Нет службы управления роутером"],["DEPENDENCY-UCI",3,"Settings component missing","Нет компонента для чтения настроек"],["SPEED-COMPLETE",6,"Speed test finished","Тест скорости завершён"],["SPEED-NOT-RUNNING",6,"No speed test is running","Тест скорости сейчас не идёт"],["SPEED-NO-SAMPLE",6,"No usable measurement","Нет пригодного замера"],["SPEED-CPU-BUSY",6,"The router is busy","Роутер сейчас занят"],["SPEED-TRAFFIC-UNKNOWN",6,"VPN traffic is unknown","Загрузка VPN неизвестна"],["SPEED-SWITCH-IN-PROGRESS",6,"A channel switch is running: the speed test did not start","Идёт переключение канала: тест скорости не запущен"],["SPEED-PROFILES",6,"No server chosen","Не выбран ни один сервер"],["SPEED-PROFILES-CHANGED",6,"The server list changed","Список серверов изменился"],["SPEED-CONFIG-LIMIT",6,"The test would exceed your limit","Тест превысил бы ваш лимит"],["AUTO-OPTIONS-NOT-CLEARED",2,"Auto settings could not be reset","Настройки Auto не удалось сбросить"],["BOARD-OVERSIZE",3,"Router board data too big","Описание платы роутера слишком большое"],["CA-BUNDLE",3,"Certificates package missing","Нет пакета сертификатов"],["LUCI-CACHE-ROOT",3,"The router's page cache could not be cleared","Не удалось очистить кэш страниц роутера"],["PYTHON-39-MINIMUM",3,"Python is too old","Версия Python слишком старая"],["SPEED-WORKER-TIMEOUT",6,"The test took too long","Тест длился слишком долго"],["PAIR-WATCHING",9,"Auto is watching both channels","Auto следит за обоими каналами"],["PAIR-WAITING-PROBES",9,"Auto is collecting the first checks","Auto собирает первые проверки"],["PAIR-CONNECTING",9,"Connecting the second channel","Подключаю второй канал"],["PAIR-CLEANUP",9,"Putting the route back in order","Маршрут приводится в порядок"],["PAIR-WAITING-VENDOR",9,"Waiting for the router's VPN data","Ожидание данных VPN от роутера"],["PAIR-MANUAL-HOLD-RESERVE",9,"Reserve chosen manually; Auto keeps watching","Резерв выбран вручную; Auto продолжает следить"],["PAIR-MANUAL-HOLD-PRIMARY",9,"Primary chosen manually; Auto keeps watching","Основной канал выбран вручную; Auto продолжает следить"],["PAIR-MANUAL-HOLD-UNVERIFIED",2,"Manual channel choice could not be confirmed","Ручной выбор канала не подтвердился"],["PAIR-MANUAL-RECOVERED",2,"Interrupted manual switch cleared","Прерванное ручное переключение сброшено"],["PAIR-MANUAL-BUSY",2,"Another switch is in progress","Уже идёт другое переключение"],["PAIR-MANUAL-COOLDOWN",2,"Short pause between manual switches","Короткая пауза между ручными переключениями"],["PAIR-MANUAL-EXPIRED",2,"Manual request expired: waited too long to run","Ручной запрос устарел: слишком долго ждал выполнения"],["PAIR-MANUAL-FIELDS",2,"Manual request was incomplete","Ручной запрос пришёл неполным"],["PAIR-MANUAL-NOT-AVAILABLE",2,"Manual switch is not available now","Ручное переключение сейчас недоступно"],["PAIR-MANUAL-REQUEST-UNCONFIRMED",2,"Manual request not confirmed","Ручной запрос не подтверждён"],["PAIR-MANUAL-STALE",2,"Router data is too old for a manual switch","Данные роутера устарели для ручного переключения"],["PAIR-MANUAL-STATE-UNVERIFIED",2,"Could not check the state for a manual switch","Не удалось проверить состояние для ручного переключения"],["PAIR-MANUAL-TARGET-UNHEALTHY",2,"The chosen channel does not pass its checks","Выбранный канал не проходит проверки"],["PAIR-MANUAL-UNCONFIRMED",2,"Manual switch not confirmed: the result is unknown","Ручное переключение не подтверждено: результат неизвестен"],["PAIR-RATE-LIMIT",2,"Many switches: Auto holds the reserve longer","Частые переключения: Auto дольше держит резерв"],["PAIR-MODE-NOT-CONFIGURED",4,"The channel pair for Auto is not set up","Пара каналов для Auto не настроена"],["PAIR-PLATFORM-UNVERIFIED",2,"Router platform not confirmed for switching","Модель роутера не подтверждена для переключения"],["PAIR-READINESS-CHANGED",2,"Readiness changed while Auto was working","Готовность изменилась во время работы Auto"],["PAIR-STOPPED",9,"Auto stopped and the route restored","Auto остановлен, маршрут восстановлен"],["PAIR-SYSTEM-001",10,"Unexpected internal failure in Auto","Непредвиденный внутренний сбой Auto"],["PAIR-BUDGET-UNVERIFIED",10,"The count of recent switches cannot be read","Не читается счётчик недавних переключений"],["PAIR-CONFIG-UNVERIFIED",10,"Saved Auto settings not confirmed","Сохранённые настройки Auto не подтверждены"],["PAIR-INTENT-UNVERIFIED",10,"Record of an unfinished switch not confirmed","Запись о незавершённом переключении не подтверждена"],["PAIR-NETWORK-UNVERIFIED",10,"Channel network state not confirmed","Состояние сети каналов не подтверждено"],["PAIR-NETWORK-WRITE-FAILED",2,"Could not save the network settings","Не удалось записать сетевые настройки"],["PAIR-NETWORK-WRITE-UNVERIFIED",2,"Saving the network settings not confirmed","Запись сетевых настроек не подтверждена"],["PAIR-PROFILE-STOP-UNVERIFIED",2,"Could not confirm the extra VPN stopped","Не подтверждено, что лишний VPN выключен"],["RESPONSE-COMPARE-UNAVAILABLE",7,"The method comparison is unavailable","Сравнение методов недоступно"],["RESPONSE-COMPARE-WRITE-FAILED",7,"The method comparison was not saved","Сравнение методов не сохранилось"],["RESPONSE-COMPARE-SCHEMA",7,"The method comparison has the wrong form","Файл сравнения методов имеет неверный вид"],["RESPONSE-COMPARE-SIZE",7,"The method comparison is too large","Сравнение методов слишком большое"],["RESPONSE-COMPARE-VALUE",7,"The method comparison has a wrong value","В сравнении методов неверное значение"],["PING-HISTORY",7,"Ping history problem","Проблема с историей пингов"],["LATENCY-HISTORY-UNAVAILABLE",7,"Delay history is unavailable","История задержки недоступна"],["LATENCY-HISTORY-WRITE-FAILED",7,"Delay history was not saved","История задержки не сохранилась"],["LIFECYCLE-READY",3,"Upgrade readiness check passed","Проверка готовности к обновлению пройдена"],["LIFECYCLE-INSTALL-READY",3,"First installation checks passed","Проверки первой установки пройдены"],["LIFECYCLE-UPGRADE-READY",3,"Ready to upgrade","Готово к обновлению"],["LIFECYCLE-AUTO-DISABLED",3,"Auto was switched off for the upgrade","Auto выключен на время обновления"],["LIFECYCLE-AUTO-DISABLE-FAILED",3,"Could not switch Auto off","Не удалось выключить Auto"],["LIFECYCLE-ACTION",3,"Unknown service action","Неизвестное действие службы"],["LIFECYCLE-CONFIG-UNVERIFIED",3,"Settings not confirmed before the upgrade","Настройки не подтверждены перед обновлением"],["LIFECYCLE-CONTROL-BUSY",3,"Another control action is running","Уже выполняется другое действие"],["LIFECYCLE-CONTROL-UNVERIFIED",3,"Control state not confirmed","Состояние управления не подтверждено"],["LIFECYCLE-JOURNAL-ACTIVE",3,"A switch is still unfinished","Переключение ещё не завершено"],["LIFECYCLE-JOURNAL-UNVERIFIED",3,"Switch record not confirmed","Запись о переключениях не подтверждена"],["LIFECYCLE-PAIR-UNVERIFIED",3,"Channel pair record not confirmed","Запись о паре каналов не подтверждена"],["LIFECYCLE-REFUSED-AFTER-STOP",3,"Package operation cancelled after the stop","Операция с пакетом отменена после остановки"],["LIFECYCLE-RESTART-FAILED",3,"Service could not be started again","Службу не удалось запустить снова"],["LIFECYCLE-STOP-UNFINISHED",3,"Service did not stop in time","Служба не остановилась вовремя"],["LIFECYCLE-RECOVERY-UNFINISHED",3,"Recovery at stop not finished","Восстановление при остановке не завершено"],["LIFECYCLE-MAINTENANCE-FAILED",3,"Package operation mark not saved","Не удалось сохранить отметку операции с пакетом"],["LIFECYCLE-PENDING-UCI-CHANGES",3,"Unapplied router settings exist","Есть неприменённые настройки роутера"],["LIFECYCLE-STATE-UNVERIFIED",3,"Program state not confirmed","Состояние программы не подтверждено"],["PREPARATION-VERIFIED",4,"Router preparation confirmed","Подготовка роутера подтверждена"],["PREPARATION-UNVERIFIED",4,"Router preparation not confirmed","Подготовка роутера не подтверждена"],["PREPARATION-STOP-AUTO-FIRST",4,"Stop Auto before changing the preparation","Сначала остановите Auto: подготовка роутера"],["PREPARATION-STALE-REVIEW",4,"The review is out of date","Проверка устарела"],["PREPARATION-EXTERNAL-CHANGE",4,"Router settings were changed from outside","Настройки роутера изменены извне"],["PREPARATION-PENDING-OR-UNREADABLE",4,"Router settings are pending or unreadable","Настройки роутера не применены или не читаются"],["PREPARATION-WRITE-UNCONFIRMED",4,"Preparation write not confirmed","Запись подготовки не подтверждена"],["PREPARATION-AUTOLOAD-UNVERIFIED",4,"Loading at startup is not confirmed","Загрузка модуля при старте не подтверждена"],["PREPARATION-BACKUP-UNVERIFIED",4,"Backup copy not confirmed","Резервная копия не подтверждена"],["PREPARATION-BINDING-UNVERIFIED",4,"The preparation does not match this router","Подготовка не соответствует этому роутеру"],["PREPARATION-BOOT-UNVERIFIED",4,"Start at boot is not confirmed","Запуск при загрузке не подтверждён"],["PREPARATION-FIELDS",4,"The preparation request was malformed","Запрос подготовки составлен неверно"],["PREPARATION-FILE-UNVERIFIED",4,"A program file is not confirmed","Файл программы не подтверждён"],["PREPARATION-FIREWALL-UNVERIFIED",4,"Firewall rules are not confirmed","Правила межсетевого экрана не подтверждены"],["PREPARATION-HISTORY-LIMIT",4,"Too many preparation records","Слишком много записей подготовки"],["PREPARATION-HNAT-UNVERIFIED",4,"Hardware acceleration: the router could not confirm it is off","Не подтверждено, что аппаратное ускорение выключено"],["PREPARATION-PLATFORM-UNVERIFIED",4,"Router model not confirmed for the preparation","Модель роутера не подтверждена для подготовки"],["PREPARATION-VALUE-UNVERIFIED",4,"A setting value is not confirmed","Значение настройки не подтверждено"],["FAULT-CERTIFICATE-STALE",2,"Test approval expired","Разрешение на тест устарело"],["FAULT-CLAIM-STALE",2,"Test request expired","Запрос на тест устарел"],["FAULT-COMMAND-UNCONFIRMED",2,"Test command not confirmed","Команда теста не подтверждена"],["FAULT-CONTROL-CHANGED",2,"State changed during preparation","Состояние изменилось во время подготовки"],["FAULT-IDENTITY-GONE",2,"Tested VPN disappeared","Выбранный VPN пропал"],["FAULT-IDENTITY-UNVERIFIED",2,"Tested VPN not confirmed","Выбранный VPN не подтверждён"],["FAULT-START-UNCONFIRMED",2,"Test start not confirmed","Запуск теста не подтверждён"],["RPC-RATE-LIMIT",3,"Too many requests, wait a moment","Слишком много запросов, подождите"],["RPC-INPUT-INVALID",3,"The request has a wrong value","В запросе неверное значение"],["RPC-UNKNOWN-METHOD",3,"The router does not know this request","Роутер не знает такого запроса"],["RPC-UNEXPECTED-ARGS",3,"The request has extra data","В запросе лишние данные"],["RPC-CONFIRM-NO-PENDING",3,"Nothing is waiting for confirmation","Подтверждать нечего"],["RPC-CONFIRM-EXPIRED",3,"The confirmation came too late","Подтверждение опоздало"],["RPC-CONFIRM-ADDRESS",3,"The confirmation came from another computer","Подтверждение пришло не с того компьютера"],["RPC-CONFIRM-FIELDS",3,"The confirmation was malformed","Подтверждение пришло в неверном виде"],["RPC-CONFIRM-TRANSACTION",3,"The confirmation is for another switch","Подтверждение относится к другому переключению"],["RPC-CONFIRM-TRIAL",3,"The confirmation is for another test","Подтверждение относится к другой проверке"],["RPC-CONFIRM-UNVERIFIED",3,"The confirmation could not be verified","Подтверждение не проверено"],["SPEED-ADDRESS",6,"Speed test server address refused","Адрес сервера теста скорости отклонён"],["SPEED-AUTO-DISABLED",6,"The speed test waits for Auto","Тест скорости ждёт, пока Auto освободится"],["SPEED-CANCEL-UNVERIFIED",6,"Test cancellation not confirmed","Отмена теста не подтверждена"],["SPEED-CLOCK-BACKWARD",6,"The router clock went back: the speed test is unreliable","Часы роутера сдвинулись назад: тест скорости ненадёжен"],["SPEED-CLOCK-UNSET",6,"The router clock is not set yet","Часы роутера ещё не установлены"],["SPEED-CONFIG",6,"A speed test setting is out of range","Настройка теста скорости вне допустимых пределов"],["SPEED-CONFIG-FIELDS",6,"Speed test settings arrived in a wrong form","Настройки теста скорости пришли в неверном виде"],["SPEED-DNS",6,"Speed test server name not found","Имя сервера теста не найдено"],["SPEED-HISTORY-CORRUPT",6,"Speed history could not be read","История скорости не читается"],["SPEED-HTTP",6,"The speed test server answered with an error","Сервер теста ответил ошибкой"],["SPEED-MONITOR-UNAVAILABLE",6,"Monitoring is not available for the speed test","Мониторинг недоступен для теста скорости"],["SPEED-QUOTA-CORRUPT",6,"The speed test data counter cannot be read","Счётчик трафика тестов скорости не читается"],["SPEED-REQUEST",6,"The speed test request is wrong","Запрос теста скорости неверный"],["SPEED-RESPONSE-LIMIT",6,"The test reached its download limit","Тест достиг предела загрузки"],["SPEED-SHORT-RESPONSE",6,"The test server sent too little data","Сервер теста прислал слишком мало данных"],["SPEED-STATUS-UNAVAILABLE",6,"Speed test status unavailable","Состояние теста скорости недоступно"],["SPEED-SYSTEM",6,"A router failure during the test","Сбой на роутере во время теста"],["SPEED-WORKER-LOST",6,"The background part of the test stopped","Фоновая часть теста остановилась"],["SPEED-WORKER-START",6,"The test could not be started","Не удалось запустить тест"],["POLICY-CHANGED-DURING-PREFLIGHT",2,"VPN rules changed during the check","Правила VPN изменились во время проверки"],["RECOVERY-ACTION",3,"Unknown recovery action","Неизвестное действие восстановления"],["TELEGRAM-ITEMS",5,"The report items are not valid","Неверный выбор пунктов отчёта"],["ENDPOINT-ADDRESS",7,"Server address not usable","Адрес сервера непригоден"],["ENDPOINT-PROC",7,"Server address could not be read","Адрес сервера не удалось прочитать"],["ENDPOINT-PROCESS-EPOCH",7,"Server address changed while reading","Адрес сервера изменился во время чтения"],["ENDPOINT-READ-LIMIT",7,"Server address table too large","Таблица адресов серверов слишком большая"],["CONFIG-RECOVERY-PENDING",4,"Not saved: the recovery after a switch is not finished","Не сохранено: восстановление после переключения не завершено"],["EXPERIMENT-NO-DIFFERENCE",4,"Experiment: nothing to compare","Эксперимент: сравнивать не с чем"],["ADVISOR-APPLIED",4,"Slider position applied","Положение ползунка применено"],["ADVISOR-BUSY-DOWN",4,"Not now: both channels are failing","Не сейчас: оба канала с ошибкой"],["PREP-BOOT-RESTORED",8,"Preparation: stock client starts at boot again","Подготовка: штатный клиент снова запускается при загрузке"],["PREP-AUTOSTART-RESTORED",8,"Preparation: tunnel autostart given back to GL","Подготовка: автозапуск туннеля возвращён GL"],["PAIR-VERIFY-GAP",2,"Short re-check: the last confirmed state is kept","Короткая перепроверка: последнее подтверждённое состояние сохранено"],["SUPERVISOR-FORWARD-RESUMING",2,"Restart: continuing the switch forward","Перезапуск: переключение продолжается вперёд"],["SUPERVISOR-FORWARD-ROLLBACK",2,"Restart: switch rolled back instead","Перезапуск: переключение откачено"],["LUA-AUTO-LOAD-FAILED",10,"Fast controller did not load: Python controller runs","Быстрый контроллер не загрузился: работает контроллер Python"],["FLOW-RESET-MOVED",2,"Old connections ended: the temporary path moved","Старые соединения завершены: временный путь переехал"],["FLOW-RESET-DONE",2,"Old connections ended after the switch","Старые соединения завершены после переключения"],["FLOW-RESET-NONE",2,"No old connections to end","Старых соединений нет"],["FLOW-RESET-NO-ADDRESS",2,"Old connections kept: tunnel address unknown","Старые соединения оставлены: адрес туннеля неизвестен"],["FLOW-RESET-TIMEOUT",2,"Ending old connections took too long","Завершение старых соединений слишком долгое"],["FLOW-RESET-NO-TOOL",2,"Old connections kept: no connection-tracking program","Старые соединения оставлены: нет программы учёта соединений"],["FLOW-RESET-SAME-ADDRESS",2,"Old connections kept: both tunnels have one address","Старые соединения оставлены: у туннелей один адрес"],["FLOW-RESET-FAILED",2,"Ending old connections failed","Завершить старые соединения не удалось"],["FLOW-RESET-OFF",2,"Ending old connections is turned off","Завершение старых соединений выключено"],["FLOW-RESET-CARRIED",2,"Old connections kept: the start path still carries the network","Старые соединения оставлены: путь старта ещё ведёт сеть"],["GL-KEYPAIR-NUDGE",2,"Auto is stopped: the GL router was helped to mark the WireGuard tunnel connected","Auto остановлен: роутеру GL помогли отметить туннель WireGuard подключённым"],["BOOT-PREFIX-UNVERIFIED",2,"The fast start did not confirm its preparation","Быстрый старт не подтвердил подготовку"],["DIAG-BUNDLE-FAILED",3,"The diagnostics package was not created","Пакет диагностики не создан"],["STATE-READ-FAILED",10,"Saved state file unreadable","Файл сохранённого состояния не читается"],["WRITER-*",2,"Tracking of switching-settings writes","Учёт записи настроек переключения"],["EXPERIMENT-*",4,"Experiment page message","Сообщение страницы экспериментов"],["FLOW-RESET-*",2,"Ending old connections after a switch","Завершение старых соединений после переключения"],["AUTO-RESUME-*",2,"Auto resume after a reboot","Возобновление Auto после перезагрузки"],["BOOT-CARRY-*",2,"Early internet after power-on","Ранний интернет после включения"],["FAST-*",2,"Fast switch not used","Быстрое переключение не использовано"],["RESPONSE-COMPARE*",7,"Response method comparison code","Код сравнения методов отклика"],["PING-HISTORY*",7,"Ping history code","Код истории пингов"],["PREPARATION-*",4,"Router preparation action code","Код действия подготовки роутера"],["LATENCY-*",7,"Delay history code","Код истории задержки"],["ENDPOINT-*",7,"Current server address not known","Текущий адрес сервера неизвестен"],["STATISTICS-*",7,"Saved statistics code","Код сохранённой статистики"],["PREP-*",8,"Router preparation code","Код подготовки роутера"],["PAIR-*",10,"Two-channel Auto code","Код работы Auto с двумя каналами"],["CASCADE-*",10,"Internal check of the fallback plan","Внутренняя проверка плана резервных переходов"],["CANDIDATE-*",10,"Internal check of replacement server testing","Внутренняя проверка подбора замены серверов"],["MODEL-*",10,"Internal check of the switching model","Внутренняя проверка модели переключения"],["CHECKPOINT-*",7,"Saved statistics check","Проверка сохранённой статистики"],["MIGRATION-*",7,"Settings upgrade code","Код переноса настроек при обновлении"],["HISTORY-*",7,"Switch history check","Проверка истории переключений"],["LIFECYCLE-*",3,"Safety check before an upgrade","Проверка безопасности перед обновлением"],["SPEED-*",6,"Speed test code","Код теста скорости"],["FAULT-*",2,"Failure test code","Код теста отказа"],["TELEGRAM-*",5,"Telegram notification code","Код уведомлений Telegram"],["SETUP-*",4,"Settings message","Сообщение о настройках"],["ADVISOR-*",4,"Auto-adaptation code","Код автоподстройки"],["LAB-*",3,"A test switch is on (not at its default)","Испытательный выключатель включён (не по умолчанию)"],["PRIORITY-*",4,"Server priorities message","Сообщение о приоритетах серверов"],["RECOVERY-*",4,"Switching and return rules message","Сообщение о правилах переключения и возврата"],["RPC-*",3,"Router request code","Код запроса к роутеру"],["SCAN-*",6,"Code of the “Check now” request","Код запроса «Проверить сейчас»"],["DEPENDENCY-*",3,"A required program is missing","Не хватает программы на роутере"],["GUARD-*",2,"Safety block code","Код защитной блокировки"],["POLICY-*",2,"VPN rules message","Сообщение о правилах VPN"],["JOURNAL-*",2,"Switch record code","Код записи о переключении"],["UNSAFE-*",2,"Unsafe name on the router","Небезопасное имя на роутере"],["NOT-SUPPORTED",3,"This router is not suitable for the program","Роутер не подходит для программы"],["ONBOARDING-SAVE-FAILED",4,"Setup was not saved","Первая настройка не сохранена"],["PROBE-SETTINGS-FAILED",4,"Check level not saved","Уровень проверок не сохранён"],["UI-HELP-TOPIC-FAILED",3,"A Help section could not be shown","Раздел «Помощи» не отобразился"],["GUARD-DEVICE-UNVERIFIED",2,"VPN interface state unavailable","Состояние VPN-интерфейса недоступно"],["LAN-TRIAL-REQUIRED",2,"A check from a computer is required","Нужна проверка с компьютера"],["BOUNDED-DEADLINE-REQUIRED",2,"Test window missing","Нет окна проверки"],["SESSION-LOSS-NOT-ACCEPTED",2,"Short reconnection not accepted yet","Не подтверждено согласие на короткий обрыв"],["TRANSACTION-IN-PROGRESS",2,"A switch is in progress","Сейчас идёт переключение"],["TRIAL-ATTEMPT-LIMIT",2,"Trial attempt limit reached","Исчерпан лимит пробных попыток"],["UNSUPPORTED-BOARD",2,"This router model is not supported","Модель роутера не поддерживается"],["UNSUPPORTED-FIRMWARE",2,"This router firmware is not supported","Прошивка роутера не поддерживается"],["FIRMWARE-UNKNOWN",2,"Firmware unknown","Прошивка не определена"],["VENDOR-CODE-UNVERIFIED",2,"Router firmware scripts could not be checked","Скрипты прошивки не удалось проверить"],["VENDOR-WORKER-BUSY",2,"Router firmware is busy","Прошивка роутера занята"],["HARDWARE-ACCELERATOR-UNVERIFIED",2,"Hardware acceleration not verified","Аппаратное ускорение не проверено"],["SOFTWARE-ACCELERATOR-UNVERIFIED",2,"Software acceleration not checked","Программное ускорение не проверено"],["IPV6-NOT-EXPLICITLY-DISABLED",2,"IPv6 is not turned off","IPv6 не выключен"],["KILLSWITCH-NOT-ENABLED",2,"Kill Switch is off","Kill Switch выключен"],["DIRECT-WAN-FALLBACK",2,"Internet without VPN is possible","Возможен выход в интернет без VPN"],["VPN-POLICY-DISABLED",2,"The general VPN policy is off","Общая политика VPN выключена"],["TWO-TO-SIXTEEN-GENERIC-RULES-REQUIRED",2,"At least two general VPN rules are needed","Нужно хотя бы два общих правила VPN"],["GENERIC-RULES-NOT-ADJACENT",2,"VPN rules are not next to each other","Правила VPN идут не подряд"],["GENERIC-DUPLICATE-INTERFACE",2,"One VPN interface in two rules","Один VPN-интерфейс в двух правилах"],["SPECIAL-RULES-MUST-PRECEDE-GENERIC",2,"Special rules in the wrong order","Особые правила стоят не в том порядке"],["SOURCE-RESERVE-NOT-CONFIGURED",2,"Primary or reserve not set","Основной или резервный канал не выбран"],["PROFILE-INACTIVE",2,"VPN profile not connected","Профиль VPN не подключён"],["PROFILES-NOT-GENERIC-RULES",2,"Profiles are not general VPN rules","Профили не входят в общие правила VPN"],["SAME-INTERFACE",2,"Same interface used twice","Один и тот же интерфейс дважды"],["POLICY-ORDER-DIRECTION-UNVERIFIED",2,"VPN rule order not checked yet","Порядок правил VPN ещё не проверен"],["LAN-LAYOUT-UNSUPPORTED",2,"Unsupported home network layout","Неподдерживаемая схема локальной сети"],["PROFILE-NOT-MONITORED",2,"VPN profile not monitored","За профилем VPN нет наблюдения"],["NFT-GUARD-UNAVAILABLE",2,"Safety block unavailable","Защитная блокировка недоступна"],["POLICY-READ-FAILED",2,"Cannot read the VPN rules","Не удалось прочитать правила VPN"],["UPLINK-LINK-DOWN",2,"The link to your provider is down","Внешний канал к провайдеру отключён"],["LEASE-INTEGRITY-FAILED",2,"Test window record damaged","Запись окна проверки повреждена"],["LEASE-STORAGE-FAILED",2,"Test window could not be saved","Окно проверки не сохранилось"],["LEGACY-LEASE-RECOVERY",2,"Old test window being recovered","Восстановление старого окна проверки"],["EXTERNAL-POLICY-CHANGE-GUARD-RETAINED",2,"Outside change, block kept","Изменение извне, блокировка сохранена"],["ROLLBACK-UNVERIFIED-GUARD-RETAINED",2,"Return not confirmed, block kept","Возврат не подтверждён, блокировка оставлена"],["CLIENT-CONFIRMATION-TIMEOUT",2,"The computer did not confirm the switch in time","Компьютер не подтвердил переключение вовремя"],["TARGET-HTTPS-DNS-FAILED",2,"Reserve check failed","Проверка резерва не прошла"],["LAN-BASELINE-NOT-SOURCE",2,"The computer was not on the primary","Компьютер не на основном канале"],["RESERVE-EXIT-NOT-DISTINCT",2,"The reserve exits the same way as the primary","Резерв выходит в интернет так же, как основной"],["VENDOR-APPLY-FAILED",2,"The router did not apply the change","Роутер не применил изменение"],["POLICY-CHANGED-DURING-APPLY",2,"VPN rules changed during the switch","Правила VPN изменились во время переключения"],["NATIVE-SYSTEM-001",2,"System check failed","Системная проверка не удалась"],["TERMS-NOT-ACCEPTED",2,"Terms of use not accepted","Условия использования не приняты"],["RETURN-NOT-APPLICABLE",2,"Nothing to return from","Возвращать нечего"],["SOURCE-NOT-HEALTHY",2,"Primary not healthy yet","Основной канал ещё не исправен"],["JOURNAL-UNVERIFIED",2,"Switch record not verified","Запись о переключении не проверена"],["EXTERNAL-POLICY-CHANGE",2,"VPN rules changed from outside","Правила VPN изменены извне"],["EXTERNAL-POLICY-CHANGE-RELEASED",2,"Outside change, block removed","Изменение извне, блокировка снята"],["ROLLBACK-UNVERIFIED",2,"Return not confirmed","Возврат не подтверждён"],["ENVIRONMENT-EVIDENCE-UNAVAILABLE",2,"No data about the router","Нет данных о роутере"],["MONITOR-EVIDENCE-STALE",2,"Monitor data is old","Данные наблюдения устарели"],["NATIVE-START-CERTIFICATION-REQUIRED",2,"Checked again at Start","Будет проверено ещё раз при запуске"],["OPERATOR-RETURN",2,"Return to primary command","Команда возврата на основной канал"],["PRIMARY-RECOVERED",2,"Primary recovered","Основной канал восстановился"],["PAIR-STATE-UNVERIFIED",2,"Switch state could not be confirmed","Состояние переключения не подтверждено"],["PAIR-PROFILES-UNVERIFIED",2,"Review the current VPN pair","Проверьте текущую пару VPN"],["PAIR-PREPARATION-REQUIRED",2,"Complete the router preparation: Auto does not start","Завершите подготовку роутера: Auto не запускается"],["PREP-HNAT-CONFIG",2,"Turn off network acceleration: it is on in the router settings","Выключите ускорение сети: оно включено в настройках"],["PREP-WGCLIENT1-AUTOSTART",2,"Check the startup of the WireGuard connection","Проверьте автозапуск подключения WireGuard"],["PREP-OVPNCLIENT1-AUTOSTART",2,"Check the startup of the OpenVPN connection","Проверьте автозапуск подключения OpenVPN"],["PREP-STOCK-VPN-BOOT",2,"Turn off the start of the built-in VPN client","Отключите автозапуск встроенного VPN-клиента"],["PREP-SFE-BOOT",2,"Turn off network acceleration: it starts at router boot","Выключите ускорение сети: оно включается при загрузке"],["PREP-SFE-AUTOLOAD",2,"Turn off network acceleration: it loads automatically","Выключите ускорение сети: оно загружается автоматически"],["PREP-SFE-RUNTIME",2,"Turn off network acceleration: it is running now","Выключите ускорение сети: оно работает сейчас"],["PREPARATION-RESTART-REQUIRED",2,"Router restart required","Нужна перезагрузка роутера"],["PREPARATION-RECOVERY-REQUIRED",2,"Complete the router preparation: the last change was left unfinished","Завершите подготовку роутера: прошлое изменение не доведено до конца"],["PREP-SOURCE-AUTOSTART",2,"Turn off the boot start of the main VPN","Отключите автозапуск основного VPN"],["PREP-TARGET-AUTOSTART",2,"Turn off the boot start of the reserve VPN","Отключите автозапуск резервного VPN"],["GL-ADAPTER-UNVERIFIED",2,"GL.iNet VPN manager compatibility not verified","Совместимость с VPN-менеджером GL.iNet не проверена"],["WORKER-COORDINATION-UNVERIFIED",2,"GL.iNet background programs not verified","Фоновые программы GL.iNet не проверены"],["LAN-PATH-UNVERIFIED",2,"Path of a home computer not verified","Путь трафика компьютера не проверен"],["DNS-POLICY-UNVERIFIED",2,"Name lookups (DNS) not verified","DNS-запросы не проверены"],["KILLSWITCH-UNVERIFIED",2,"Kill Switch not verified","Kill Switch не проверен"],["IPV6-POLICY-UNVERIFIED",2,"IPv6 traffic not verified","Трафик IPv6 не проверен"],["WATCHDOG-UNVERIFIED",2,"The safety timer is not verified on this router","Страховочный таймер не проверен на этом роутере"],["SCOPED-CONNTRACK-UNVERIFIED",2,"Resetting only the needed connections not confirmed","Не подтверждён сброс только нужных соединений"],["EVENT-CHECK-OK",12,"Check passed","Проверка прошла"],["EVENT-CHECK-FAILED",12,"Channel check failed","Проверка канала не прошла"],["EVENT-CONNECTION-RECOVERED",12,"Channel available again","Канал снова доступен"],["EVENT-PROFILE-DISABLED",12,"VPN profile turned off","Профиль VPN выключен"],["EVENT-OBSERVATION-GAP",12,"Gap in observations","Перерыв в наблюдениях"],["EVENT-MONITORING",12,"Watching the channels","Наблюдение за каналами"],["EVENT-START-CONFIRMATION-PENDING",12,"Start awaiting confirmation","Запуск ждёт подтверждения"],["EVENT-CHANNEL-PREPARATION",12,"Preparing channels","Подготовка каналов"],["EVENT-ROUTE-APPLYING",12,"Applying route selection","Применяется выбор маршрута"],["EVENT-PATH-CONFIRMATION",12,"Checking the new route","Проверка нового маршрута"],["EVENT-RESERVE-SELECTED",12,"Reserve channel selected","Выбран резервный канал"],["EVENT-RESERVE-HELD",12,"Traffic stays on the reserve","Трафик остался на резервном канале"],["EVENT-RETURN-IN-PROGRESS",12,"Returning to the original route","Возврат на исходный маршрут"],["EVENT-ROLLBACK-RECORDED",12,"Rollback recorded","Записан откат"],["EVENT-ORIGINAL-RESTORED",12,"Original route restored","Исходный маршрут восстановлен"],["EVENT-OPERATION-STOPPED",12,"Operation stopped","Операция остановлена"],["EVENT-AUTO-RUNNING",12,"Auto is running","Auto работает"],["EVENT-AUTO-START-REQUESTED",12,"Auto start requested","Запрошен запуск Auto"],["EVENT-AUTO-STOP-REQUESTED",12,"Auto stop requested","Запрошена остановка Auto"],["EVENT-OPERATION-BLOCKED",12,"Action refused","Действие отклонено"],["EVENT-OPERATION-FAILED",12,"Operation failed","Операция не удалась"],["EVENT-WINDOW-EXPIRED",12,"Trial window ended","Время пробного окна истекло"],["EVENT-RECOVERY-PENDING",12,"Recovery awaiting confirmation","Ожидается подтверждение восстановления"],["EVENT-RESERVE-DEGRADED",12,"Reserve channel check failed","Проверка резервного канала не прошла"],["EVENT-TRIAL-PREREQUISITE",12,"Mode requirement missing","Режиму не хватает условия"],["EVENT-DETAILS-NOT-SAVED",12,"Record lacks details","В записи не хватает подробностей"],["EVENT-RECORD-CONFLICT",12,"Conflicting record","Противоречивая запись"],["EVENT-COMMAND-CANCELLED",12,"Command cancelled","Команда отменена"],["EVENT-COMMAND-ACCEPTED",12,"Command accepted","Команда принята"],["EVENT-COMMAND-QUEUED",12,"Command queued","Команда в очереди"],["EVENT-CONTROLLER-IDLE",12,"Waiting for a command","Ожидание команды"],["EVENT-RESULT-NEEDS-VERIFICATION",12,"Result not confirmed","Результат не подтверждён"],["EVENT-CHANNEL-SELECTION",12,"Channel selection recorded","Записан выбор канала"],["EVENT-POLICY-REAPPLY",12,"VPN rules applied again","Правила VPN применены заново"],["EVENT-ROUTER-OBSERVATION",12,"Auto state recorded","Состояние Auto записано"],["EVENT-DIRECTION-NOT-SAVED",12,"Switch direction not recorded","Направление переключения не записано"],["EVENT-VENDOR-WAIT",12,"Waiting for a router operation","Ожидание операции роутера"]].map(function(r){r[1]=g[r[1]];return r;});})(["helper","monitor","switch","service","setup","telegram","speed","data","platform","state","internal","manual","journal"]);
var HELP_TOPICS=[{"id":"telegram","steps":[{"t":["Open the official https://t.me/BotFather in Telegram and send /newbot there, not in a terminal. Follow its current instructions.","Откройте официальный https://t.me/BotFather в Telegram и отправьте /newbot именно в его чат, а не в терминал. Следуйте его текущим указаниям."],"c":"/newbot"},{"t":["BotFather asks for a name (shown in the chat, any text, e.g. “My Router VPN”) and then a username that must end in “bot” (e.g. my_router_vpn_bot).","BotFather спросит имя (показывается в чате, любой текст, например «Мой VPN роутер») и затем username, который должен заканчиваться на «bot» (например my_router_vpn_bot)."],"c":null},{"t":["BotFather provides the bot token. Treat it as a password and paste it only into the dedicated private token field. Do not put it into a browser URL, chat, Git or diagnostic output.","BotFather выдаёт токен бота. Храните его как пароль и вставляйте только в специальное приватное поле токена. Не помещайте его в адрес браузера, чат, Git или диагностический вывод."],"c":null},{"t":["Open your new bot (the link at the end of BotFather’s message, https://t.me/<your_bot_username>) and press Start or send /start. A bot cannot write to you first.","Откройте нового бота (ссылка в конце сообщения BotFather, https://t.me/<username_вашего_бота>) и нажмите Start или отправьте /start. Бот не может написать вам первым."],"c":null},{"t":["Way 1, the simplest: in Telegram open the bot @userinfobot (https://t.me/userinfobot) and press Start. The bot answers with your data; the line Id: 123456789 is your ID. Copy only the digits and paste them into the field Recipient. This is a third-party bot, not ours and not Telegram’s: never send it your token. Your own bot is still needed: open it and press Start once, otherwise Telegram will not let it write to you.","Способ 1, самый простой: в Telegram откройте бота @userinfobot (https://t.me/userinfobot) и нажмите Start. Бот ответит вашими данными; строка Id: 123456789 и есть ваш ID. Скопируйте только цифры и вставьте их в поле «Получатель». Это сторонний бот, не наш и не Telegram: токен ему никогда не отправляйте. Свой бот всё равно нужен: откройте его и один раз нажмите Start, иначе Telegram не позволит ему писать вам."],"c":null}]}];
function richText(text){return String(text).split('`').map(function(part,i){return i%2?E('code',{'class':'hv-code'},part):part;});}
function helpCommand(command){
var button=E('button',{'type':'button','class':'cbi-button','click':function(){
try{navigator.clipboard.writeText(command).then(function(){button.textContent=bi('Copied','Скопировано');}).catch(function(){});}catch(error){}
}},bi('Copy','Копировать'));
return E('div',{'class':'hv-cmd-row'},[E('pre',{'class':'hv-cmd'},command),button]);
}
function helpLink(id,label){return E('a',{'href':'#help','class':'hv-help-link','click':function(ev){ev.preventDefault();openHelpTopic(id);}},label);}
var LAZY_HELP_NAME='homensai-vpn.help321';
var LAZY_HELP={api:null,promise:null,failed:false,attempt:0,hosts:Object.create(null),inventory:null,pendingTopic:null,pendingCode:null};
var helpNode=null,learnNode=null,errorTable=null,ERROR_GROUP_OF={},ERROR_GROUPS=[],ERROR_TABLE_STATE={query:'',open:Object.create(null),selected:null};
ERROR_ROWS.forEach(function(row){ERROR_GROUP_OF[row[0]]=row[1];if(!ERROR_GROUPS.some(function(g){return g[0]===row[1];}))ERROR_GROUPS.push([row[1],[row[1],row[1]]]);});
function errorFamilyOf(code){if(typeof code!=='string')return null;var row=ERROR_ROWS.find(function(r){return r[0].endsWith('*')&&code.indexOf(r[0].slice(0,-1))===0;});return row?[row[0].slice(0,-1)].concat(row.slice(1)):null;}
function persistErrorTableState(){try{sessionStorage.setItem('homensai-vpn-error-table',JSON.stringify(ERROR_TABLE_STATE));}catch(error){}}
function lazyHelpDeepLink(key){
if(!LAZY_HELP.api||typeof document==='undefined')return;
if(typeof pageKeyNow==='function'&&pageKeyNow()!==key)return;
if(key==='help'&&LAZY_HELP.pendingTopic){var topic=document.getElementById('help-'+LAZY_HELP.pendingTopic);if(topic){LAZY_HELP.pendingTopic=null;topic.open=true;try{topic.scrollIntoView({block:'start'});}catch(error){}}}
if(key==='events'&&LAZY_HELP.pendingCode){var code=LAZY_HELP.pendingCode;LAZY_HELP.pendingCode=null;showErrorCode(code);}
}
function lazyHelpStatus(host,failed){
while(host.firstChild)host.removeChild(host.firstChild);
host.appendChild(E('p',{'role':failed?'alert':'status'},failed?['UI-HELP-LOAD-FAILED: ',bi('Help could not be loaded. Try again.','Не удалось загрузить справку. Повторите попытку.')]:bi('Loading…','Загрузка…')));
if(failed)host.appendChild(E('button',{'type':'button','class':'cbi-button','click':function(){return loadLazyHelp(true).then(function(){lazyHelpDeepLink(typeof pageKeyNow==='function'?pageKeyNow():'');});}},bi('Retry','Повторить')));
}
function mountLazyHelp(){
if(!LAZY_HELP.api)return;
Object.keys(LAZY_HELP.hosts).forEach(function(key){var item=LAZY_HELP.hosts[key];if(item.ready||!item.requested)return;
var node=key==='switches'?LAZY_HELP.api.renderSwitchPage(switchStatsModel(LAZY_HELP.switchStatus)):key==='collection'?LAZY_HELP.api.renderCollectionPage(collectionModel(LAZY_HELP.collectionStatus)):LAZY_HELP.api[{help:'renderHelp',learn:'renderLearn',events:'renderErrorTable'}[key]](LAZY_HELP.inventory);
while(item.node.firstChild)item.node.removeChild(item.node.firstChild);item.node.appendChild(node);item.ready=true;
});
}
function lazyHelpContext(){return {E:E,hvCss:hvCss,bi:bi,locale:locale,richText:richText,helpCommand:helpCommand,
READINESS_GUIDES:READINESS_GUIDES,READINESS_CHECKS:READINESS_CHECKS,renderReadinessHelp:renderReadinessHelp,
renderAutoRemedy:renderAutoRemedy,AUTO_BLOCKERS:AUTO_BLOCKERS,AUTO_REMEDIES:AUTO_REMEDIES,autoRemedyKey:autoRemedyKey,
PLAN_BLOCKERS:PLAN_BLOCKERS,errorCodeLink:errorCodeLink,page:function(){return typeof HVX!=='undefined'&&HVX?HVX.help:null;},spanText:spanText,ensureJournalDictionary:ensureJournalDictionary,extraHelpTopics:HELP_TOPICS,
installCatalogue:function(value){ERROR_ROWS=value.rows;ERROR_GROUPS=value.groups;ERROR_GROUP_OF=value.groupOf;ERROR_TABLE_STATE=value.state;persistErrorTableState=value.persist;}
};}
function lazyHelpRetryName(attempt){
var at=LAZY_HELP_NAME.lastIndexOf('.'),file=LAZY_HELP_NAME.slice(at+1),bits=(attempt-2)%(1<<file.length);
return LAZY_HELP_NAME.slice(0,at)+'/'+file.replace(/./g,function(ch,i){return bits>>i&1?'%'+ch.charCodeAt(0).toString(16):ch;});
}
function lazyHelpRequire(retry){return L.require(retry?lazyHelpRetryName(LAZY_HELP.attempt):LAZY_HELP_NAME);}
function loadLazyHelp(retry){
if(LAZY_HELP.api){mountLazyHelp();return Promise.resolve(LAZY_HELP.api);}
if(LAZY_HELP.promise)return LAZY_HELP.promise;
if(LAZY_HELP.failed&&!retry)return Promise.resolve(null);
LAZY_HELP.failed=false;LAZY_HELP.attempt++;
Object.keys(LAZY_HELP.hosts).forEach(function(key){lazyHelpStatus(LAZY_HELP.hosts[key].node,false);});
LAZY_HELP.promise=Promise.resolve().then(function(){return lazyHelpRequire(retry);}).then(function(module){
if(!module||typeof module.create!=='function')throw new Error('UI-HELP-LOAD-FAILED');
LAZY_HELP.api=module.create(lazyHelpContext());mountLazyHelp();return LAZY_HELP.api;
}).catch(function(){LAZY_HELP.api=null;LAZY_HELP.failed=true;Object.keys(LAZY_HELP.hosts).forEach(function(key){LAZY_HELP.hosts[key].ready=false;lazyHelpStatus(LAZY_HELP.hosts[key].node,true);});return null;
}).then(function(value){LAZY_HELP.promise=null;return value;});return LAZY_HELP.promise;
}
var TERMS_VERSION='2';
var TERMS_FULL_EN="# Experimental software: operational terms and licensing\n\n[Русский](DISCLAIMER.ru.md)\n\n**HomenS.AI Auto VPN is experimental software.** Read this before installation or use. A versioned acknowledgement is shown at first run; automatic switching cannot start until the current terms are accepted. These operational terms supplement, and do not replace, the [software LICENSE](LICENSE).\n\n1. **Experimental and device-specific.** This software is under development, and testing/qualification applies only to the exact configurations documented in the current test and readiness guides. Do not assume that every GL-MT6000, GL-MT3000, firmware revision, or operating mode is qualified.\n2. **Possible network interruption.** VPN switching may disconnect calls, downloads, devices or sessions. A bug or unexpected state may require manual recovery. Maintain an independent way to reach the router and internet; check your encrypted backup and recovery procedure before upgrading.\n3. **Changes to router settings.** The application can reorder existing VPN routing rules and temporarily adjust firewall rules. It is not GL.iNet firmware. Stop Auto and follow documented recovery/lifecycle steps before upgrading or uninstalling; removal may be refused while a transaction is active.\n4. **License and payment.** The current source distribution is governed, where applicable, by the **HomenSAI Personal & Commercial Source License v1.0**. Unmodified personal non-commercial use is free; use by or for any business or organization requires a separate **paid written license**. Code changes, redistribution, resale and integration need the rightsholder's **prior written consent**. Keep the developer notice **Serhii Khomenko — https://homensai.com**. See [LICENSE](LICENSE), [LICENSING.md](LICENSING.md), and [commercial licensing](COMMERCIAL-LICENSING.md). Earlier MIT grants remain valid for earlier covered copies.\n5. **No warranty and limitations.** The software is supplied \"AS IS\" to the maximum extent permitted by applicable law. Use it at your own risk; the license contains the applicable liability limitations and non-excludable exceptions.\n6. **User responsibility.** You are responsible for your network, VPN accounts, VPN provider rules, and applicable laws. Never rely on this experimental system where network interruption could threaten life, health or physical safety.\n7. **Optional reports.** Telegram reporting, if enabled, sends summaries through Telegram servers with a bot token stored locally. Nothing is sent through Telegram unless you configure this feature.\n8. **No guaranteed support.** Support, maintenance, uninterrupted operation and compatibility are not promised. Future releases and operational terms may change; updated terms may require another acknowledgement.\n\nThese operational terms do not replace third-party licenses or statutory rights. They are not legal advice.\n\n## How acknowledgement works\n\nOn first use, the LuCI screen presents these operational terms and two confirmations. The version/time are stored on the router. Until accepted, Auto switching is refused (`TERMS-NOT-ACCEPTED`). A changed terms version requires acknowledgement again.\n\nAcceptance here does **not** grant Commercial Use, modification or redistribution rights; obtain a separate agreement with the rightsholder first where applicable. If you disagree, do not start Auto, and use the normal documented safe uninstall procedure.\n\nOperational terms version: **2**. License text version: **1.0**.\n";
var TERMS_FULL_RU="# Экспериментальное ПО: условия эксплуатации и лицензирования\n\n[English](DISCLAIMER.md)\n\n**HomenS.AI Auto VPN — экспериментальная программа.** Прочитайте условия перед установкой и использованием. При первом запуске показывается соглашение; автоматическое переключение невозможно до подтверждения актуальной версии условий. Эти условия дополняют [лицензию](LICENSE), но не заменяют её.\n\n1. **Экспериментальность и совместимость.** Программа разрабатывается и проверена только в конфигурациях, указанных в актуальных документах и отчётах. Не считайте автоматически поддерживаемыми любые версии GL-MT6000, GL-MT3000, прошивки или режимы.\n2. **Возможный обрыв интернета.** Переключение VPN может прервать звонки, загрузки и соединения. Ошибка может потребовать ручного восстановления. До обновления подготовьте независимый доступ и проверенную зашифрованную резервную копию.\n3. **Изменения настроек роутера.** Приложение может менять порядок правил маршрутизации и временно настройки firewall. Это не прошивка GL.iNet. Перед обновлением или удалением выключите Auto и следуйте штатной процедуре восстановления; активная операция может блокировать удаление.\n4. **Лицензия и оплата.** Новые поставки исходников, на которые распространяется лицензия, регулируются **HomenSAI Personal & Commercial Source License v1.0**. Неизменённую программу можно бесплатно использовать лично и некоммерчески; компаниям, предпринимателям при работе и иным организациям требуется **отдельная платная письменная лицензия**. Изменение кода, распространение, перепродажа и интеграция требуют **предварительного письменного разрешения** автора. Сохраняйте указание **Serhii Khomenko — https://homensai.com**. См. [LICENSE](LICENSE), [LICENSING.md](LICENSING.md), [коммерческие условия](COMMERCIAL-LICENSING.md). Предыдущие разрешения MIT для старых версий остаются в силе.\n5. **Гарантии и ответственность.** ПО поставляется «КАК ЕСТЬ» в пределах, допускаемых законодательством. Использование — на ваш риск; ответственность и обязательные исключения описаны в тексте лицензии.\n6. **Ваша ответственность.** Вы отвечаете за роутер, сеть, VPN-аккаунты, условия провайдера и законность использования. Не полагайтесь на экспериментальную систему там, где обрыв связи угрожает жизни, здоровью или имуществу.\n7. **Необязательные отчёты.** При настройке Telegram отчёты отправляются через серверы Telegram; токен бота хранится на роутере. Без настройки функция не активна.\n8. **Поддержка не гарантируется.** Не обещаются поддержка, обновления, совместимость или бесперебойность. Новые версии и условия могут требовать повторного подтверждения.\n\nЭти эксплуатационные условия не отменяют лицензии сторонних компонентов и обязательные права по закону. Текст не является юридической консультацией.\n\n## Как работает подтверждение\n\nПри первом запуске в LuCI показываются условия и два флажка. Версия и время подтверждения сохраняются на роутере. Пока подтверждения нет, Auto не запускается (`TERMS-NOT-ACCEPTED`). При изменении версии подтверждение запрашивается снова.\n\nНажатие «Принять» **не даёт** права на коммерческое использование, изменение или распространение — для этого заранее нужен отдельный договор. Если вы не согласны, не запускайте Auto и следуйте процедуре безопасного удаления.\n\nВерсия эксплуатационных условий: **2**. Версия лицензии: **1.0**.\n";
var TERMS_POINTS=[
{h:["Experimental and device-specific","Экспериментальность и совместимость"],t:["This software is under development, and testing/qualification applies only to the exact configurations documented in the current test and readiness guides. Do not assume that every GL-MT6000, GL-MT3000, firmware revision, or operating mode is qualified.","Программа разрабатывается и проверена только в конфигурациях, указанных в актуальных документах и отчётах. Не считайте автоматически поддерживаемыми любые версии GL-MT6000, GL-MT3000, прошивки или режимы."]},
{h:["Possible network interruption","Возможный обрыв интернета"],t:["VPN switching may disconnect calls, downloads, devices or sessions. A bug or unexpected state may require manual recovery. Maintain an independent way to reach the router and internet; check your encrypted backup and recovery procedure before upgrading.","Переключение VPN может прервать звонки, загрузки и соединения. Ошибка может потребовать ручного восстановления. До обновления подготовьте независимый доступ и проверенную зашифрованную резервную копию."]},
{h:["Changes to router settings","Изменения настроек роутера"],t:["The application can reorder existing VPN routing rules and temporarily adjust firewall rules. It is not GL.iNet firmware. Stop Auto and follow documented recovery/lifecycle steps before upgrading or uninstalling; removal may be refused while a transaction is active.","Приложение может менять порядок правил маршрутизации и временно настройки firewall. Это не прошивка GL.iNet. Перед обновлением или удалением выключите Auto и следуйте штатной процедуре восстановления; активная операция может блокировать удаление."]},
{h:["License and payment","Лицензия и оплата"],t:["The current source distribution is governed, where applicable, by the HomenSAI Personal & Commercial Source License v1.0. Unmodified personal non-commercial use is free; use by or for any business or organization requires a separate paid written license. Code changes, redistribution, resale and integration need the rightsholder's prior written consent. Keep the developer notice Serhii Khomenko — https://homensai.com. See LICENSE, LICENSING.md, and commercial licensing. Earlier MIT grants remain valid for earlier covered copies.","Новые поставки исходников, на которые распространяется лицензия, регулируются HomenSAI Personal & Commercial Source License v1.0. Неизменённую программу можно бесплатно использовать лично и некоммерчески; компаниям, предпринимателям при работе и иным организациям требуется отдельная платная письменная лицензия. Изменение кода, распространение, перепродажа и интеграция требуют предварительного письменного разрешения автора. Сохраняйте указание Serhii Khomenko — https://homensai.com. См. LICENSE, LICENSING.md, коммерческие условия. Предыдущие разрешения MIT для старых версий остаются в силе."]},
{h:["No warranty and limitations","Гарантии и ответственность"],t:["The software is supplied \"AS IS\" to the maximum extent permitted by applicable law. Use it at your own risk; the license contains the applicable liability limitations and non-excludable exceptions.","ПО поставляется «КАК ЕСТЬ» в пределах, допускаемых законодательством. Использование — на ваш риск; ответственность и обязательные исключения описаны в тексте лицензии."]},
{h:["User responsibility","Ваша ответственность"],t:["You are responsible for your network, VPN accounts, VPN provider rules, and applicable laws. Never rely on this experimental system where network interruption could threaten life, health or physical safety.","Вы отвечаете за роутер, сеть, VPN-аккаунты, условия провайдера и законность использования. Не полагайтесь на экспериментальную систему там, где обрыв связи угрожает жизни, здоровью или имуществу."]},
{h:["Optional reports","Необязательные отчёты"],t:["Telegram reporting, if enabled, sends summaries through Telegram servers with a bot token stored locally. Nothing is sent through Telegram unless you configure this feature.","При настройке Telegram отчёты отправляются через серверы Telegram; токен бота хранится на роутере. Без настройки функция не активна."]},
{h:["No guaranteed support","Поддержка не гарантируется"],t:["Support, maintenance, uninterrupted operation and compatibility are not promised. Future releases and operational terms may change; updated terms may require another acknowledgement.","Не обещаются поддержка, обновления, совместимость или бесперебойность. Новые версии и условия могут требовать повторного подтверждения."]}
];
var TERMS_CHECKS=[
["I understand that this software is experimental and may interrupt my internet connection.","Я понимаю, что это ПО экспериментальное и может прервать моё подключение к интернету."],
["I have read the license and terms. I will use this only privately and non-commercially unless I hold a separate paid written license.","Я прочитал лицензию и условия. Я использую программу лично и некоммерчески либо имею отдельную платную письменную лицензию."]
];
function termsAccepted(inventory){
return !!inventory&&!inventory.error&&!!inventory.settings&&inventory.settings.terms_version===TERMS_VERSION;
}
var ONBOARDING_VERSION=1,ONBOARDING_SESSION=null,HV_ROUTER_DISPLAY=null;
function onboardingPairChannels(profiles,settings){
var ids=Object.create(null),logicals=Object.create(null),rows=[];
(Array.isArray(profiles)?profiles:[]).slice(0,400).forEach(function(p){
if(!p||typeof p.id!=='string')return;ids[p.id]=(ids[p.id]||0)+1;
if(['wireguard','openvpn'].indexOf(p.protocol)<0||!p.id.startsWith(p.protocol+':')||!/^[A-Za-z0-9_.:-]{1,96}$/.test(p.id)||typeof p.interface!=='string'||!/^[A-Za-z0-9_.-]{1,64}$/.test(p.interface)||p.vendor_tunnel_id!==p.protocol+':'+p.interface||p.section!==undefined&&p.id!==p.protocol+':'+p.section)return;
logicals[p.interface]=(logicals[p.interface]||0)+1;rows.push(p);
});
var mt3000=(settings||{}).detected_router_model==='mt3000'||(settings||{}).pair_auto_mode==='router-probed-ipv4';
return rows.filter(function(p){return ids[p.id]===1&&logicals[p.interface]===1&&(!mt3000||(p.protocol==='wireguard'&&/^wgclient[1-9][0-9]{0,3}$/.test(p.interface)||p.protocol==='openvpn'&&/^ovpnclient[1-9][0-9]{0,3}$/.test(p.interface)));});
}
function onboardingComplete(inventory){
var s=inventory&&inventory.settings;
return !!s&&!inventory.error&&s.onboarding_complete===true&&s.onboarding_version===ONBOARDING_VERSION;
}
var PLAN_BLOCKERS={
'GL-ADAPTER-UNVERIFIED':['GL.iNet VPN manager','Менеджер VPN GL.iNet','Not proven that this program’s way of switching works together with the VPN manager built into this exact GL.iNet firmware.','Не доказано, что способ переключения этой программы работает вместе со встроенным менеджером VPN именно этой прошивки GL.iNet.'],
'WORKER-COORDINATION-UNVERIFIED':['GL.iNet background programs','Фоновые программы GL.iNet','GL.iNet runs its own background programs that also connect and reconnect VPNs. Not tested that they do not fight with this program.','GL.iNet запускает свои фоновые программы, которые тоже подключают и переподключают VPN. Не проверено, что они не мешают этой программе.'],
'LAN-PATH-UNVERIFIED':['Path of a home computer','Путь домашнего компьютера','Not confirmed from a computer in your network that its traffic really goes through the chosen VPN. This is what the LAN helper checks.','Не подтверждено с компьютера в вашей сети, что его трафик действительно идёт через выбранный VPN. Это проверяет LAN-помощник.'],
'DNS-POLICY-UNVERIFIED':['Name lookups (DNS)','Поиск адресов (DNS)','Not confirmed that DNS requests of your devices follow the VPN and do not leak outside it during and after a switch.','Не подтверждено, что DNS-запросы ваших устройств идут через VPN и не утекают мимо него во время и после переключения.'],
'KILLSWITCH-UNVERIFIED':['Kill Switch','Kill Switch','Not confirmed that the GL.iNet Kill Switch blocks the internet, instead of leaking, when a VPN drops during a switch.','Не подтверждено, что Kill Switch GL.iNet блокирует интернет, а не пропускает трафик мимо VPN, когда VPN обрывается во время переключения.'],
'IPV6-POLICY-UNVERIFIED':['IPv6 traffic','Трафик IPv6','Not confirmed that IPv6 traffic cannot bypass the VPN.','Не подтверждено, что трафик IPv6 не может обойти VPN.'],
'WATCHDOG-UNVERIFIED':['Safety timer','Страхующий таймер','Not confirmed on this router that the independent timer, which releases the program’s traffic block and returns to a safe state if something hangs, always fires.','Не подтверждено на этом роутере, что независимый таймер, который снимает собственную блокировку трафика и возвращает безопасное состояние при зависании, всегда срабатывает.'],
'SCOPED-CONNTRACK-UNVERIFIED':['Open connections','Открытые соединения','Not confirmed that a switch resets only the connections it must (the router’s connection table), not all of them.','Не подтверждено, что при переключении сбрасываются только нужные соединения (таблица соединений роутера), а не все.']
};
function safeCode(code){return typeof code==='string'&&/^[A-Z][A-Z0-9-]{1,95}$/.test(code);}
function errorCodeLink(code){return E('a',{'href':'#events','class':'hv-errlink','click':function(ev){ev.preventDefault();showErrorCode(code);}},code);}
var SPEED_LIVE_CACHE=null,SPEED_LIVE_REQUESTED=null,SPEED_LIVE_HOSTS=[],SPEED_LIVE_BUSY=false;
function speedLiveRunning(data){return !!data&&['QUEUED','RUNNING'].indexOf(data.state)>=0;}
function speedLiveNumber(n,max){return Number.isFinite(n)&&n>=0&&n<=max;}
function speedLiveSnapshot(raw){
if(!raw||!['IDLE','QUEUED','RUNNING','DONE','FAILED','CANCELLED'].includes(raw.state)||!Array.isArray(raw.profiles)||raw.profiles.length>8||!speedLiveNumber(raw.server_time,4102444800))return null;
if(raw.state!=='IDLE'&&(typeof raw.run_id!=='string'||!/^[a-f0-9]{32}$/.test(raw.run_id)))return null;
var rows=[],seen={};
raw.profiles.forEach(function(r){
if(!r||typeof r.id!=='string'||!/^[A-Za-z0-9_.:-]{1,96}$/.test(r.id)||seen[r.id]||!Array.isArray(r.samples)||r.samples.length>128)return;
seen[r.id]=true;var last=-1,samples=[];
r.samples.forEach(function(p){if(!Array.isArray(p)||p.length!==3||!speedLiveNumber(p[0],300)||p[0]<last||p.slice(1).some(function(v){return v!==null&&!speedLiveNumber(v,10000000);})||p.slice(1).filter(function(v){return v!==null;}).length!==1)return;last=p[0];samples.push(p.slice());});
rows.push({id:r.id,phase:['waiting','resolving','latency','download','upload','done','failed','cancelled'].includes(r.phase)?r.phase:'failed',samples:samples,updated:r.updated,download_mbps:speedLiveNumber(r.download_mbps,10000000)?r.download_mbps:null,upload_mbps:speedLiveNumber(r.upload_mbps,10000000)?r.upload_mbps:null,code:typeof r.code==='string'&&/^SPEED-[A-Z0-9-]{1,64}$/.test(r.code)?r.code:null});
});
return {run_id:raw.run_id||null,state:raw.state,profiles:rows,server_time:raw.server_time,code:raw.code};
}
function speedLiveQueued(result,ids){
if(!result||result.accepted!==true||typeof result.run_id!=='string'||!/^[a-f0-9]{32}$/.test(result.run_id))return;
SPEED_LIVE_REQUESTED={run_id:result.run_id,state:'QUEUED',server_time:Date.now()/1000,profiles:ids.map(function(id){return {id:id,phase:'waiting',samples:[]};})};
SPEED_LIVE_CACHE=null;SPEED_LIVE_HOSTS.filter(function(h){return h.isConnected;}).forEach(function(h){h.updateSpeedLive(SPEED_LIVE_REQUESTED);});
}
function speedReason(code){
var messages={
'SPEED-BUSY':['A speed test is already running.','Тест скорости уже выполняется.'],
'SPEED-CPU-BUSY':['Router CPU is busy even after pausing Auto and monitoring; retry later.','Процессор роутера занят даже после паузы Auto и мониторинга; повторите позже.'],
'SPEED-TRAFFIC-BUSY':['VPN traffic is above the configured limit; retry when it is quieter.','VPN-трафик выше заданного порога; повторите, когда нагрузка снизится.'],
'SPEED-TRAFFIC-UNKNOWN':['Waiting for fresh traffic observations.','Ожидание свежих наблюдений за трафиком.'],
'SPEED-COOLDOWN':['Wait at least 60 seconds between manual tests.','Между ручными тестами нужно подождать не менее 60 секунд.'],
'SPEED-DAILY-LIMIT':['The daily test quota has been reached.','Достигнута суточная квота тестов.'],
'SPEED-SWITCH-IN-PROGRESS':['A channel switch is in progress; wait until it finishes.','Идёт переключение канала; дождитесь его завершения.']
};
return messages[code]?bi.apply(null,messages[code]):bi('Test not started. See diagnostic code: ','Тест не запущен. Код диагностики: ')+code;
}
function findErrorCodes(text){
var pattern=/\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*\b/g,match,found=[];
while((match=pattern.exec(text))){
var code=match[0];
if(code.length<5||!(Object.prototype.hasOwnProperty.call(ERROR_GROUP_OF,code)||(typeof errorFamilyOf==='function'&&errorFamilyOf(code))))continue;
found.push({code:code,index:match.index});
}
return found;
}
var JOURNAL_TYPES={
"OK": {
"code": "EVENT-CHECK-OK",
"label": [
"Check passed",
"Проверка прошла"
],
"message": [
"Channel availability threshold was met",
"Условие доступности канала выполнено"
],
"meaning": [
"The monitor received a result without a diagnostic error. This records channel availability at that observation; it does not mean traffic switched or that Auto was activated.",
"Монитор получил результат без диагностической ошибки. Это наблюдение доступности канала в тот момент; оно не означает переключение трафика или включение Auto."
],
"level": "ok"
},
"FAILURE": {
"code": "EVENT-CHECK-FAILED",
"label": [
"Check failed",
"Ошибка проверки"
],
"message": [
"Connection check failed",
"Ошибка проверки соединения"
],
"meaning": [
"A failed channel check was recorded. Open the saved diagnostic code for the observed failure. It does not by itself prove a route switch.",
"Зафиксирована неудачная проверка канала. Причину наблюдаемого отказа смотрите в сохранённом диагностическом коде. Сама запись не доказывает смену маршрута."
],
"level": "error"
},
"RECOVERY": {
"code": "EVENT-CONNECTION-RECOVERED",
"label": [
"Availability restored",
"Доступность восстановлена"
],
"message": [
"Connection availability recovered",
"Доступность соединения восстановлена"
],
"meaning": [
"A previously failed channel became available again in observations. This is recovery of availability, not proof that it became the traffic route.",
"Ранее отказавший канал снова стал доступен по наблюдениям. Это восстановление доступности, а не доказательство, что через него уже идёт трафик."
],
"level": "ok"
},
"DISABLED": {
"code": "EVENT-PROFILE-DISABLED",
"label": [
"Profile disabled",
"Профиль отключён"
],
"message": [
"VPN profile was disabled",
"VPN-профиль отключён"
],
"meaning": [
"The profile is administratively disabled or inactive. This is distinct from a failed Internet check.",
"Профиль административно отключён или неактивен. Это отличается от ошибки проверки Интернета."
],
"level": "warning"
},
"GAP": {
"code": "EVENT-OBSERVATION-GAP",
"label": [
"No observation interval",
"Перерыв наблюдений"
],
"message": [
"A gap in observations was recorded",
"Зафиксирован перерыв наблюдений"
],
"meaning": [
"There were no trusted measurements for an interval. Neither successful connectivity nor failure is invented for the missing period.",
"За интервал нет достоверных измерений. Пропуск не превращается ни в исправность, ни в выдуманный отказ."
],
"level": "warning"
},
"OBSERVING": {
"code": "EVENT-MONITORING",
"label": [
"Observing channels",
"Наблюдение за каналами"
],
"message": [
"The controller is observing the VPN channels",
"Контроллер наблюдает за VPN-каналами"
],
"meaning": [
"The controller is checking the channels. This state alone does not describe a newly completed traffic switch; channel selection has separate confirmation.",
"Контроллер проверяет каналы. Само это состояние не означает только что выполненное переключение трафика; выбор маршрута подтверждается отдельно."
],
"level": "ok"
},
"STARTING": {
"code": "EVENT-AUTO-STARTING",
"label": [
"Auto starting",
"Запуск Auto"
],
"message": [
"Auto startup is in progress",
"Выполняется запуск Auto"
],
"meaning": [
"Startup was accepted and is still being prepared. Wait for its actual completion or a specific refusal; a request is not a running session.",
"Запуск принят и ещё подготавливается. Дождитесь фактического завершения или конкретного отказа; запрос не равен работающему сеансу."
],
"level": "warning"
},
"ARMED": {
"code": "EVENT-CHANNEL-PREPARATION",
"label": [
"Preparing channels",
"Подготовка каналов"
],
"message": [
"Channel prerequisites are being prepared and checked",
"Подготавливаются и проверяются условия работы каналов"
],
"meaning": [
"A preparation stage was recorded. Connectivity and routing may still be checked; this is not a completed switch.",
"Зафиксирован подготовительный этап. Связность и маршрут ещё могут проверяться; это не завершённое переключение."
],
"level": "warning"
},
"APPLYING": {
"code": "EVENT-ROUTE-APPLYING",
"label": [
"Selecting route",
"Выбор маршрута"
],
"message": [
"A route-selection command is being applied",
"Выполняется команда выбора маршрута"
],
"meaning": [
"The operation is applying the planned traffic selection. Its final outcome must be confirmed by a later event.",
"Операция применяет запланированный выбор трафика. Итог должен быть подтверждён следующим событием."
],
"level": "warning"
},
"WAIT-CLIENT": {
"code": "EVENT-PATH-CONFIRMATION",
"label": [
"Verifying path",
"Подтверждение пути"
],
"message": [
"The selected path is awaiting verification",
"Ожидается подтверждение выбранного пути"
],
"meaning": [
"The change is not yet accepted as a confirmed route. The required evidence depends on the recorded operating mode: router observations or a separate client witness.",
"Изменение ещё не принято как подтверждённый маршрут. Требуемое доказательство зависит от сохранённого режима: наблюдения роутера либо отдельный клиентский тест."
],
"level": "warning"
},
"COMMITTED": {
"code": "EVENT-RESERVE-SELECTED",
"label": [
"Reserve selected",
"Резерв выбран"
],
"message": [
"Reserve traffic selection was confirmed",
"Выбор резервного маршрута подтверждён"
],
"meaning": [
"The recorded operation confirmed reserve selection. This does not imply that the primary is broken; its health is a separate observation.",
"Операция подтвердила выбор резерва. Это не означает неисправность основного: его состояние проверяется отдельно."
],
"level": "ok"
},
"STOPPED-ON-RESERVE": {
"code": "EVENT-RESERVE-HELD",
"label": [
"Reserve retained",
"Резерв удержан"
],
"message": [
"The operation ended while retaining the reserve",
"Операция завершилась с сохранением резерва"
],
"meaning": [
"The operation retained reserve routing. In a continuous session Auto may remain on; this transaction state is not proof of a global Auto shutdown.",
"Операция сохранила резервный маршрут. В непрерывном сеансе Auto может продолжать работать; это состояние транзакции не доказывает глобальное выключение Auto."
],
"level": "ok"
},
"RESTORING": {
"code": "EVENT-RETURN-IN-PROGRESS",
"label": [
"Returning route",
"Возврат маршрута"
],
"message": [
"The original route is being restored",
"Восстанавливается исходный маршрут"
],
"meaning": [
"Restoration is in progress. A later verified outcome is required before describing the original route as restored.",
"Восстановление выполняется. Прежде чем считать исходный маршрут восстановленным, требуется последующее подтверждение."
],
"level": "warning"
},
"ROLLED-BACK": {
"code": "EVENT-ROLLBACK-RECORDED",
"label": [
"Rollback recorded",
"Записан откат"
],
"message": [
"A rollback stage was recorded",
"Зафиксирован этап отката"
],
"meaning": [
"This old record names a rollback. If it lacks an original_restored confirmation, successful restoration must not be invented.",
"Старая запись содержит этап отката. Если подтверждение original_restored в ней отсутствует, успешное восстановление не приписывается."
],
"level": "warning"
},
"RETURNED": {
"code": "EVENT-ORIGINAL-RESTORED",
"label": [
"Original route restored",
"Исходный маршрут восстановлен"
],
"message": [
"Restoration of the original route was confirmed",
"Восстановление исходного маршрута подтверждено"
],
"meaning": [
"The event includes explicit verified restoration evidence. This is separate from a request to return or a restoration-in-progress stage.",
"В событии есть явное подтверждение восстановления. Это отличается от запроса возврата или незавершённого восстановления."
],
"level": "ok"
},
"STOPPED": {
"code": "EVENT-OPERATION-STOPPED",
"label": [
"Operation stopped",
"Операция остановлена"
],
"message": [
"The controller operation was stopped",
"Управляющая операция остановлена"
],
"meaning": [
"The operation ended. A global Auto state and the resulting route must be read from their own recorded confirmations, not inferred from this word alone.",
"Операция завершена. Общее состояние Auto и итоговый маршрут определяются по собственным подтверждениям, а не выводятся только из этого слова."
],
"level": "warning"
},
"RUNNING": {
"code": "EVENT-AUTO-RUNNING",
"label": [
"Auto running",
"Auto работает"
],
"message": [
"The Auto session is running",
"Сеанс Auto работает"
],
"meaning": [
"A running controller session was recorded. Each channel still needs fresh connectivity checks; it is not a guarantee of every client path.",
"Зафиксирован работающий сеанс контроллера. Каналам по-прежнему нужны свежие проверки; это не гарантия каждого клиентского пути."
],
"level": "ok"
},
"AUTO-START-REQUESTED": {
"code": "EVENT-AUTO-START-REQUESTED",
"label": [
"Start requested",
"Запрошен запуск"
],
"message": [
"Auto activation requested",
"Запрошено включение Auto"
],
"meaning": [
"This is the request, including its recorded initiator. Startup is not confirmed until a later completed state.",
"Это запрос с сохранённым инициатором. Запуск не подтверждён до последующего завершённого состояния."
],
"level": "warning"
},
"AUTO-STOP-REQUESTED": {
"code": "EVENT-AUTO-STOP-REQUESTED",
"label": [
"Stop requested",
"Запрошена остановка"
],
"message": [
"Auto deactivation requested",
"Запрошено выключение Auto"
],
"meaning": [
"This is a stop request, not proof that routing was restored or the controller finished stopping.",
"Это запрос остановки, а не доказательство восстановления маршрута или завершения остановки контроллера."
],
"level": "warning"
},
"BLOCKED": {
"code": "EVENT-OPERATION-BLOCKED",
"label": [
"Action refused",
"Действие отклонено"
],
"message": [
"A required prerequisite blocked the action",
"Действие отклонено из-за невыполненного условия"
],
"meaning": [
"No success is inferred. Read the saved reason code; do not bypass the gate or treat a queued request as applied routing.",
"Успех не предполагается. Прочитайте сохранённый код причины; не обходите условие и не считайте очередь выполненным выбором маршрута."
],
"level": "error"
},
"FAILED": {
"code": "EVENT-OPERATION-FAILED",
"label": [
"Operation failed",
"Операция не выполнена"
],
"message": [
"The operation ended with an error",
"Операция завершилась ошибкой"
],
"meaning": [
"Read the specific recorded reason and recovery outcome. Failed application or rollback is not reported as successful switching.",
"Прочитайте конкретную сохранённую причину и итог восстановления. Неудачное применение или откат не выдаётся за успешное переключение."
],
"level": "error"
},
"EXPIRED": {
"code": "EVENT-WINDOW-EXPIRED",
"label": [
"Test window ended",
"Окно теста завершено"
],
"message": [
"The bounded operation window expired",
"Закончилось ограниченное окно операции"
],
"meaning": [
"A configured time boundary ended. The final routing/recovery outcome is a separate confirmation.",
"Истёк заданный предел времени. Итог маршрутизации или восстановления подтверждается отдельно."
],
"level": "warning"
},
"RELEASE-PENDING": {
"code": "EVENT-RECOVERY-PENDING",
"label": [
"Recovery pending",
"Восстановление ожидается"
],
"message": [
"Traffic-block release is awaiting confirmation",
"Ожидается подтверждение снятия блокировки"
],
"meaning": [
"Recovery has not yet been verified complete. Read the saved recovery code; an attempted cleanup is not the final result.",
"Завершение восстановления ещё не проверено. Смотрите сохранённый код; попытка очистки не равна итоговому результату."
],
"level": "warning"
},
"DEGRADED-ON-RESERVE": {
"code": "EVENT-RESERVE-DEGRADED",
"label": [
"Reserve check failed",
"Проблема на резерве"
],
"message": [
"The selected reserve also has a connectivity problem",
"На выбранном резерве тоже выявлена проблема связи"
],
"meaning": [
"A problem was observed on the reserve. Returning to primary still requires current evidence and the applicable policy.",
"На резерве наблюдается проблема. Возврат на основной по-прежнему требует актуальных доказательств и применимой политики."
],
"level": "error"
},
"TRIAL-REQUIRED": {
"code": "EVENT-TRIAL-PREREQUISITE",
"label": [
"Mode prerequisite missing",
"Не выполнено условие режима"
],
"message": [
"The chosen mode needs an additional prerequisite",
"Для выбранного режима нужно дополнительное условие"
],
"meaning": [
"The saved reason describes the mode-specific prerequisite. A legacy LAN trial refusal does not imply every prepared router-probed session needs a client certificate.",
"Сохранённая причина описывает условие конкретного режима. Отказ прежнего LAN-теста не означает, что любой подготовленный router-probed сеанс требует клиентский сертификат."
],
"level": "warning"
},
"LEGACY": {
"code": "EVENT-DETAILS-NOT-SAVED",
"label": [
"Record lacks detail",
"Подробности не сохранены"
],
"message": [
"An older record did not retain a full event description",
"В старой записи не сохранено полное описание события"
],
"meaning": [
"Only the saved fields can be explained. A missing initiator, role or final outcome is not replaced with today's route or an invented successful switch.",
"Объясняются только сохранённые поля. Отсутствующие инициатор, роль или итог не заменяются сегодняшним маршрутом или выдуманным успешным переключением."
],
"level": "warning"
}
};
JOURNAL_TYPES.CONFLICT={code:'EVENT-RECORD-CONFLICT',label:['Record data conflict','Ошибка данных записи'],message:['The saved event contains conflicting results','В сохранённом событии противоречивые результаты'],meaning:['Success and failure were both recorded. Do not treat this as a successful channel or confirmed switch; inspect the saved diagnostic data.','Одновременно записаны успех и ошибка. Это не считается успешной проверкой или подтверждённым переходом; проверьте сохранённые диагностические данные.'],level:'error'};
JOURNAL_TYPES["HELD-ON-RESERVE"]=JOURNAL_TYPES["STOPPED-ON-RESERVE"];
JOURNAL_TYPES.CHANNEL_SELECTION={code:'EVENT-CHANNEL-SELECTION',label:['Channel selection record','Запись выбора канала'],message:['The router recorded a channel selection operation','Роутер сохранил операцию выбора канала'],meaning:['The saved direction and completion describe this operation. A controller phase alone does not prove the selected route or independent LAN availability.','Сохранённые направление и завершение описывают эту операцию. Сам этап контроллера не доказывает выбранный маршрут или доступность независимого клиента LAN.'],level:'warning'};
JOURNAL_TYPES.POLICY_REAPPLY={code:'EVENT-POLICY-REAPPLY',label:['VPN rules applied again','Повторное применение правил VPN'],message:['The router applied VPN rules without changing channel order','Роутер повторно применил правила VPN без изменения порядка каналов'],meaning:['This is a rule application, not a channel switch or an internet availability result. Completion and the saved policy reason are separate facts.','Это применение правил, а не переключение канала или результат проверки интернета. Завершение и сохранённая причина проверки правил указываются отдельно.'],level:'warning'};
JOURNAL_TYPES.ROUTER_OBSERVATION={code:'EVENT-ROUTER-OBSERVATION',label:['Auto state','Состояние Auto'],message:['Auto state was recorded; the channel did not change','Записано состояние Auto; канал не менялся'],meaning:['This observation did not record a channel-order change. Use the saved event-time selection evidence rather than interpreting the controller phase as a new switch.','В этом наблюдении смена порядка каналов не записана. Используйте сохранённое подтверждение выбора на момент события; этап контроллера не считается новым переключением.'],level:'ok'};
JOURNAL_TYPES.DIRECTION_NOT_SAVED={code:'EVENT-DIRECTION-NOT-SAVED',label:['Switch direction not recorded','Направление перехода не сохранено'],message:['The saved data does not establish the direction of this operation','Сохранённые данные не подтверждают направление этой операции'],meaning:['The event lacks valid explicit source or destination metadata. The current pair and controller phase are not used to invent the missing direction.','В событии нет корректно сохранённых исходного канала или назначения. Текущая пара и этап контроллера не используются для выдумывания направления.'],level:'warning'};
function journalCodeRow(code){
if(typeof ERROR_ROWS==='undefined'||typeof code!=='string')return null;
return ERROR_ROWS.find(function(r){return r[0]===code;})||ERROR_ROWS.find(function(r){return r[0].endsWith('*')&&code.indexOf(r[0].slice(0,-1))===0;})||null;
}
JOURNAL_TYPES.STARTING={code:'EVENT-START-CONFIRMATION-PENDING',label:['Start awaiting confirmation','Запуск ожидает подтверждения'],message:['Start accepted; waiting for the controller','Запрос включения принят; ожидается подтверждение контроллера'],meaning:['The Start request is recorded while the previous stopped state is still visible. This is not another Stop command.','Запрос Start сохранён, пока ещё видно прежнее остановленное состояние. Это ожидание запуска, а не новая команда Stop.'],level:'warning'};
JOURNAL_TYPES.VENDOR_WAIT={code:'EVENT-VENDOR-WAIT',label:['Waiting for router operation','Ожидание операции роутера'],message:['Waiting for the stock network operation or lock to clear','Ожидание завершения штатной сетевой операции или снятия её блокировки'],meaning:['A GL.iNet worker or lock was observed. The controller defers switching decisions until it clears; the record alone does not establish a VPN outage. The exact worker may not have been retained.','Обнаружен обработчик или блокировка GL.iNet. Контроллер временно откладывает решения о переключении; сама запись не подтверждает отказ VPN. Конкретный обработчик мог не сохраниться в истории.'],level:'warning'};
function journalDefinition(entry){
var transition=savedTransition(entry);
if(transition.present){
if(transition.outcome==='refused')return Object.assign({},JOURNAL_TYPES.CHANNEL_SELECTION,{level:'warning'});
if(transition.reapply)return JOURNAL_TYPES.POLICY_REAPPLY;
if(transition.unchanged)return JOURNAL_TYPES.ROUTER_OBSERVATION;
if(!transition.to)return JOURNAL_TYPES.DIRECTION_NOT_SAVED;
return Object.assign({},JOURNAL_TYPES.CHANNEL_SELECTION,{level:transition.completed&&['committed','restored'].indexOf(transition.outcome)>=0?'ok':'warning'});
}
if(entry.state==='BLOCKED'&&entry.code==='VENDOR-WORKER-BUSY')return JOURNAL_TYPES.VENDOR_WAIT;
if((entry.state==='OK'||entry.code==='OK')&&(entry.state==='FAILURE'||entry.kind==='FAILURE'||entry.state==='OK'&&entry.code&&entry.code!=='OK'&&entry.level==='error'))return JOURNAL_TYPES.CONFLICT;
if(entry.return_primary===true||entry.state==='ROLLED-BACK'&&entry.original_restored===true)return JOURNAL_TYPES.RETURNED;
if(JOURNAL_TYPES[entry.state])return JOURNAL_TYPES[entry.state];
if(JOURNAL_TYPES[entry.kind])return JOURNAL_TYPES[entry.kind];
if(entry.code==='OK')return JOURNAL_TYPES.OK;
var r=journalCodeRow(entry.code||entry.state);
return r?{code:r[0],label:[r[2],r[3]],message:[r[2],r[3]],meaning:[r[4]||'Open this code to load its detailed explanation.',r[5]||'Откройте этот код для загрузки подробного объяснения.'],level:entry.level}:JOURNAL_TYPES.LEGACY;
}
function ensureJournalDictionary(){
if(typeof ERROR_ROWS==='undefined'||typeof ERROR_GROUPS==='undefined'||typeof ERROR_GROUP_OF==='undefined')return;
if(!ERROR_GROUPS.some(function(g){return g[0]==='journal';}))ERROR_GROUPS.unshift(['journal',['Events and states','События и состояния']]);
Object.keys(JOURNAL_TYPES).forEach(function(key){var t=JOURNAL_TYPES[key];if(!ERROR_ROWS.some(function(r){return r[0]===t.code;}))ERROR_ROWS.push([t.code,'journal',t.label[0],t.label[1],t.meaning[0],t.meaning[1],t.message[0]+'. Read the separate saved reason code if present; observation and a confirmed route change are different.',t.message[1]+'. При наличии смотрите отдельный сохранённый код причины; наблюдение и подтверждённая смена маршрута различаются.']);ERROR_GROUP_OF[t.code]='journal';});
['OPERATOR-MANUAL','OPERATOR-RETURN'].forEach(function(code){var r=ERROR_ROWS.find(function(r){return r[0]===code;});if(r){r[2]=code==='OPERATOR-MANUAL'?'Manual-channel control command':'Return-control command';r[3]=code==='OPERATOR-MANUAL'?'Команда ручного выбора канала':'Команда возврата маршрута';r[4]='This is the manual-control command family, not proof that a human clicked. The recorded initiator distinguishes operator, automation, test or programmatic access.';r[5]='Это семейство команд ручного управления, а не доказательство нажатия человеком. Сохранённый инициатор различает оператора, автоматику, тест или программный доступ.';}});
if(typeof errorDbSync==='function')errorDbSync(ERROR_ROWS);
}
var EVENT_SEVERITY_CODES=(function(o){[['critical','ROLLBACK-GIVEN-UP PAIR-RECOVERY-REQUIRED RECOVERY-REQUIRED STATE-FILE-DAMAGED STORAGE-001 CONFIG-001 LUA-CORE-UNAVAILABLE EXTERNAL-POLICY-CHANGE-GUARD-RETAINED ROLLBACK-UNVERIFIED-GUARD-RETAINED FOREIGN-GUARD-TABLE NFT-GUARD-UNAVAILABLE KILLSWITCH-NOT-ENABLED AUTO-OPTIONS-NOT-CLEARED WATCHDOG-DID-NOT-ARM CONTROL-REVISION-STALE SYSTEM-001 NATIVE-SYSTEM-001 PAIR-SYSTEM-001 STOPPED-NO-HEALTHY-PATH MANUAL-SUPERVISOR-UNAVAILABLE UNSUPPORTED-BOARD UNSUPPORTED-FIRMWARE TERMS-NOT-ACCEPTED RESTART-INTERRUPTED-SWITCH FAILED'],
['medium','RESERVE-FAILED-PRIMARY-VERIFIED RELEASE-PENDING AUTO-RESUME-PENDING'],
['low','OK RECOVERY OBSERVING OBSERVATION RUNNING IDLE STARTING QUEUED CLAIMED CANCELLED STOPPED DISABLED ARMED APPLYING WAIT-CLIENT RESTORING RETURNED TRIAL-REQUIRED PAIR-WATCHING PRIMARY-RECOVERED-BEFORE-SWITCH PAIR-CONNECTING PAIR-WAITING-PROBES PAIR-WAITING-VENDOR PAIR-STOPPED PAIR-CLEANUP PAIR-READOPTED VENDOR-SETTLING VENDOR-FIRST-OBSERVATION CLIENT-STOP SERVICE-STOPPED RESTORE-PRIMARY TRIAL-PASSED TRIAL-ENDED OPERATOR-MANUAL OPERATOR-RETURN OPERATOR-TRIAL OPERATOR-HOLD-RESERVE SELECTED-BY-CONTROLLER LINK-UP EXTERNAL-POLICY-CHANGE-RELEASED RESTART-CLEAN RESTART-PLANNED-REBOOT RESTART-FIRST-START STOP-SUPERSEDED-START STOP-SUPERSEDED-MANUAL EVENT-ROUTER-OBSERVATION']].forEach(function(p){p[1].split(' ').forEach(function(c){o[c]=p[0];});});return o;})(Object.create(null));
function codeSeverity(code){
if(typeof code!=='string'||!code)return null;
if(EVENT_SEVERITY_CODES[code])return EVENT_SEVERITY_CODES[code];
if(/^(GUARD|JOURNAL|HISTORY|LUA-AUTO|HV-CORE|UNSAFE|DEPENDENCY|DEVICE-MODEL)-/.test(code))return 'critical';
if(/-(OK|SAVED|DELIVERED|COMPLETE|READY|VERIFIED|CONFIRMED|HEALTHY|RECOVERED|PENDING|WAITING|QUEUED|REQUESTED)$/.test(code))return 'low';
return /^(AUTO|PAIR|MANUAL|LIFECYCLE|LEASE|NATIVE|COMMAND)-.*FAILED$/.test(code)?'critical':null;
}
function journalHistoryDays(status){
var values=[((status.accounting||{}).reliability||{}).detail_days,(status.native_history||{}).detail_days].filter(function(n){return Number.isInteger(n)&&n>=1&&n<=7;});
return values.length?Math.min.apply(Math,values):7;
}
function journalSourceLabel(source){
return source==='manual'?bi('you, manually','вы, вручную'):source==='automatic'?bi('Auto, automatically','Auto, автоматически'):source==='test'?bi('programmatic test','тестовая программа — автоматически'):source==='programmatic'?bi('program command','команда программы'):bi('source not recorded','источник не указан');
}
function journalToken(value,fallback){return typeof value==='string'&&/^[A-Za-z][A-Za-z0-9_-]{0,95}$/.test(value)?value.toUpperCase():fallback;}
function journalLatencySample(raw,profile,eventTime){
if(typeof profile!=='string'||!/^(openvpn:[0-9]+_[0-9]+|wireguard:peer_[0-9]+)$/.test(profile)||!raw||typeof raw!=='object'||raw.profile!==profile||raw.metric!=='https-rtt-ms'||!Number.isFinite(eventTime)||!Number.isFinite(raw.time)||raw.time<eventTime-90||raw.time>eventTime+5||!Number.isFinite(raw.rtt_ms)||raw.rtt_ms<0||raw.rtt_ms>600000||typeof raw.interface!=='string'||!/^(wgclient|ovpnclient)[0-9]{1,4}$/.test(raw.interface)||(profile.indexOf('wireguard:')===0)!==(raw.interface.indexOf('wgclient')===0)||typeof raw.generation!=='string'||!/^[a-f0-9]{32}$/.test(raw.generation))return null;
return {profile:profile,metric:'https-rtt-ms',time:raw.time,rtt_ms:raw.rtt_ms,interface:raw.interface,generation:raw.generation};
}
function journalWebsiteSample(raw,profile,time){
if(typeof profile!=='string'||!/^(openvpn:[0-9]+_[0-9]+|wireguard:peer_[0-9]+)$/.test(profile)||!raw||raw.profile!==profile||raw.metric!==WEBSITE_METRIC||raw.target_set!==WEBSITE_TARGET_SET||['ok','partial','failed'].indexOf(raw.state)<0||!Number.isInteger(raw.successes)||raw.successes<0||raw.successes>3||raw.attempted!==3||!Number.isFinite(raw.time)||!Number.isFinite(time)||time-raw.time< -5||time-raw.time>45||typeof raw.interface!=='string'||!/^(wgclient|ovpnclient)[0-9]{1,4}$/.test(raw.interface)||(profile.indexOf('wireguard:')===0)!==(raw.interface.indexOf('wgclient')===0)||typeof raw.generation!=='string'||!/^[a-f0-9]{32}$/.test(raw.generation)||raw.vendor_tunnel_id!==(raw.interface.indexOf('wgclient')===0?'wireguard:':'openvpn:')+raw.interface||!Array.isArray(raw.site_ms)||raw.site_ms.length!==3||!raw.site_ms.every(function(v){return v===null||Number.isFinite(v)&&v>=0&&v<=6000;})||raw.site_ms.filter(function(v){return v!==null;}).length!==raw.successes)return null;
if(raw.successes===3){if(raw.state!=='ok'||!Number.isFinite(raw.avg_ms)||raw.avg_ms<0||raw.avg_ms>6000||Math.abs(raw.avg_ms-raw.site_ms.reduce(function(a,b){return a+b;},0)/3)>.051)return null;}
else if(raw.avg_ms!=null||raw.state!==(raw.successes?'partial':'failed'))return null;
return {rtt_ms:raw.successes===3?raw.avg_ms:null,time:raw.time,successes:raw.successes};
}
function journalLatencyText(entry){
var transition=savedTransition(entry),reverse=['RESTORING','ROLLED-BACK'].indexOf(entry.state)>=0||entry.return_primary===true,profile=transition.present?(transition.changed&&!transition.reapply&&transition.to?entry[transition.to]:null):reverse?entry.source:entry.target;
if(entry.website_response){var web=journalWebsiteSample(entry.website_response,profile,entry.time);return web&&web.rtt_ms!==null?bi('Three-site response: ','Ответ трёх сайтов: ')+websiteMs(web.rtt_ms)+' '+bi('ms','мс'):bi('Three-site response: —','Ответ трёх сайтов: —')+(web?' · '+web.successes+'/3':'');}
var sample=journalLatencySample(entry.latency,profile,entry.time);
return sample?bi('Technical health HTTPS: ','Техническая HTTPS-проверка: ')+sample.rtt_ms.toFixed(1)+' '+bi('ms HTTPS','мс HTTPS')+' · '+bi('measured ','замер ')+new Date(sample.time*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit'}):bi('Delay: no saved measurement at this event','Задержка: нет сохранённого замера на момент события');
}
function journalAutoStateText(entry,transition,names){
var codes=[entry.code].concat(Array.isArray(entry.codes)?entry.codes:[]).filter(function(c){return typeof c==='string'&&c;});
var where=transition.to&&names[transition.to]?bi(' · traffic on the ',' · трафик на ')+names[transition.to]+bi(' channel',' канале'):'';
if(codes.indexOf('PAIR-MANUAL-HOLD-PRIMARY')>=0)return bi('Auto works · primary channel chosen by you','Auto работает · основной канал выбран вручную');
if(codes.indexOf('PAIR-MANUAL-HOLD-RESERVE')>=0)return bi('Auto works · reserve channel chosen by you','Auto работает · резервный канал выбран вручную');
var waiting=codes.filter(function(c){return !/^(PAIR-WATCHING|EVENT-|OPERATOR-)/.test(c);})[0];
if(waiting){var row=typeof journalCodeRow==='function'?journalCodeRow(waiting):null;return bi('Auto works · waiting: ','Auto работает · ожидание: ')+(row?bi(row[2],row[3]):waiting)+where;}
return bi('Auto works · channel unchanged','Auto работает · канал не менялся')+where;
}
function journalMessage(entry,status,hideCode){
var t=journalDefinition(entry),text=bi(t.message[0],t.message[1]);
var profiles=Array.isArray(status.profiles)?status.profiles:[],p=profiles.find(function(p){return p.id===entry.profile;});
if(entry.code==='VPN-003'&&entry.probe)text=entry.probe.https_success>0?bi('HTTPS checks passed partially; some traffic is passing','HTTPS-проверки прошли частично; часть трафика проходит'):bi('HTTPS availability was not confirmed by this check','Эта проверка не подтвердила HTTPS-доступность');
if(entry.state==='RECOVERY'||entry.kind==='RECOVERY')text=entry.role==='source'?bi('Connection restored on the primary channel','Соединение восстановлено на основном канале'):entry.role==='target'?bi('Connection restored on the reserve channel','Соединение восстановлено на резервном канале'):bi('Connection restored · channel was not saved in this record','Соединение восстановлено · канал не сохранён в этой записи');
else if(entry.profile)text=(entry.role==='source'?bi('Primary channel','Основной канал'):entry.role==='target'?bi('Reserve channel','Резервный канал'):bi('VPN profile','VPN-профиль'))+' — '+text;
var transition=savedTransition(entry);
if(transition.present){
var names={source:bi('primary','основной'),target:bi('reserve','резервный')},direction=transition.to?(transition.changed&&transition.from?names[transition.from]+' → '+names[transition.to]:names[transition.to]):null;
if(transition.outcome==='refused')text=bi('Channel selection request was refused','Запрос выбора канала отклонён')+(transition.to?' · '+names[transition.to]:'');
else if(transition.reapply)text=transition.completed&&transition.outcome==='policy-verified'?bi('VPN rules verified; channel order unchanged','Правила VPN проверены; порядок каналов не изменился'):bi('Applying VPN rules again; no channel switch is claimed','Повторное применение правил VPN; переключение канала не заявлено');
else if(transition.unchanged)text=journalAutoStateText(entry,transition,names);
else if(!direction)text=bi('Switch direction was not saved; see the recorded reason','Направление перехода не сохранено; смотрите записанную причину');
else if(transition.completed&&transition.outcome==='restored')text=bi('Return confirmed: ','Возврат подтверждён: ')+direction;
else if(transition.completed&&transition.outcome==='committed')text=(transition.changed&&transition.from?bi('Switch confirmed: ','Переход подтверждён: '):bi('Channel selected: ','Выбран канал: '))+direction;
else text=(transition.changed&&transition.from?bi('Switch requested: ','Запрошен переход: '):bi('Channel selection requested: ','Запрошен выбор канала: '))+direction;
}else{
if(entry.state==='APPLYING')text=bi('Switch: primary → reserve','Переход: основной → резервный');
if(entry.state==='RESTORING')text=bi('Switch: reserve → primary','Переход: резервный → основной');
if(entry.return_primary)text=bi('Returned: reserve → primary','Возврат: резервный → основной');
}
var sourced=transition.present&&transition.changed||entry.origin==='control'||entry.action_source||['APPLYING','RESTORING','COMMITTED','ROLLED-BACK','STOPPED'].indexOf(entry.state)>=0;
var switching=transition.present?transition.changed&&!transition.reapply&&transition.outcome!=='refused':entry.return_primary===true||['APPLYING','WAIT-CLIENT','COMMITTED','STOPPED-ON-RESERVE','RESTORING','ROLLED-BACK'].indexOf(entry.state)>=0;
var code=!hideCode&&entry.code&&entry.code!=='OK'&&entry.code!==entry.state?' · '+entry.code:'';
if(entry.probe){
text+=' · HTTPS '+entry.probe.https_success+'/3 · '+(entry.probe.dns_ok===true?bi('DNS passed','DNS прошёл'):entry.probe.dns_ok===false?bi('DNS failed','DNS не прошёл'):bi('DNS result unavailable','Результат DNS не сохранён'));
entry.probe.checks.filter(function(c){return c.result==='http-unsupported';}).forEach(function(c){text+=' · '+bi('Check endpoint incompatible: ','Несовместимый проверочный адрес: ')+c.target+(c.http_status?' (HTTP '+c.http_status+')':'');});
}
return text+(entry.timing?' · ⏱ '+entry.timing:'')+(entry.profile?' · '+(p?serverTitle(p):entry.profile):'')+(sourced?' · '+journalSourceLabel(entry.action_source):'')+(switching?' · '+journalLatencyText(entry):'')+code;
}
function journalProbeSnapshot(e,profile,status,code){
if(!code&&(e.kind==='FAILURE'||e.state==='FAILURE'))return null;
if(!profile||['VPN-001','VPN-003','DNS-001','VPN-MTU','OK',null].indexOf(code)<0)return null;
var expected=code==='OK'?null:code;
function sameCode(r){return (r.code==='OK'?null:r.code||null)===expected;}
function count(r){return Number.isInteger(r.https_success)&&r.https_success>=0&&r.https_success<=3;}
var stamp=Number.isFinite(e.measurement_time)&&e.measurement_time>0&&e.measurement_time<=e.time+5?e.measurement_time:null;
var row=stamp!==null&&count(e)?e:null;
if(!row){
var snapshots=(status.events||[]).filter(function(r){return r.profile===profile&&sameCode(r)&&count(r)&&Number.isFinite(r.measurement_time)&&Math.abs(r.measurement_time-(stamp===null?e.time:stamp))<.001;});
if(snapshots.length===1){row=snapshots[0];stamp=row.measurement_time;}
}
if(!row){
var samples=(status.samples||[]).filter(function(r){return r.id===profile&&sameCode(r)&&count(r)&&Number.isFinite(r.time)&&(stamp!==null?Math.abs(r.time-stamp)<.001:r.time<=e.time+.001&&e.time-r.time<=10);});
var exact=samples.filter(function(r){return Math.abs(r.time-e.time)<.001;});if(exact.length===1)samples=exact;
if(samples.length===1){row=samples[0];stamp=row.time;}
}
if(!row)return null;
var checks=(Array.isArray(row.probe_checks)?row.probe_checks:[]).slice(0,3).filter(function(r){return r&&['one.one.one.one','dns.google','dns.quad9.net'].indexOf(r.target)>=0&&['ok','http-unsupported','http-error','timeout','tls-error','transport-error','invalid-response','unknown'].indexOf(r.result)>=0;}).map(function(r){return {target:r.target,result:r.result,http_status:Number.isInteger(r.http_status)&&r.http_status>=100&&r.http_status<=599?r.http_status:null};});
return {time:stamp,https_success:row.https_success,dns_ok:typeof row.dns_ok==='boolean'?row.dns_ok:null,checks:checks};
}
function journalRows(status,stored,now){
var retainedSeconds=journalHistoryDays(status)*86400;
var groups=[['controller',stored?stored.controller.events:(status.native_history||{}).events||[]],['failures',stored?stored.failures.events:((status.accounting||{}).reliability||{}).events||[]],['monitor',stored?[]:status.events||[]]],result=[],seen=Object.create(null);
function control(action,stamp,source){
if(['start','stop'].indexOf(action)<0||!Number.isFinite(stamp)||stamp<=0||stamp<now-retainedSeconds||stamp>now+5)return;
var key='control:'+action+':'+stamp;if(seen[key])return;seen[key]=true;
result.push({key:key,time:stamp,state:action==='start'?'AUTO-START-REQUESTED':'AUTO-STOP-REQUESTED',kind:'CONTROL',profile:null,code:null,level:'warning',origin:'control',action_source:['manual','automatic','test','programmatic'].indexOf(source)>=0?source:'unknown'});
}
groups.forEach(function(group){if(!Array.isArray(group[1]))return;
group[1].slice(-10000).forEach(function(e){
if(!e||!Number.isFinite(e.time)||e.time<now-retainedSeconds||e.time>now+5)return;
control(e.control_action,e.control_time,e.control_source);
var state=journalToken(e.state||e.kind||e.code,'OBSERVATION'),code=typeof e.code==='string'&&safeCode(e.code)?e.code:Array.isArray(e.codes)?e.codes.find(safeCode)||null:null;
var profile=typeof(e.profile||e.id)==='string'&&/^(openvpn|wireguard):[A-Za-z0-9_.:-]{1,80}$/.test(e.profile||e.id)?e.profile||e.id:null;
if(state==='STOPPED'&&e.control_action==='start'&&Number.isFinite(e.control_time)&&e.control_time<=e.time&&e.time-e.control_time<=30){state='STARTING';if(code==='CLIENT-STOP')code=Array.isArray(e.codes)?e.codes.find(function(c){return c!=='CLIENT-STOP'&&safeCode(c);})||null:null;}
var probe=journalProbeSnapshot(e,profile,status,code);
var family=state==='FAILURE'||['VPN-001','VPN-003','DNS-001','VPN-MTU'].indexOf(code)>=0?'failure':state==='RECOVERY'||code==='OK'?'recovery':null;
var key=probe&&family?'measurement:'+profile+':'+probe.time+':'+family:group[0]+':'+(Number.isSafeInteger(e.sequence)?e.sequence:[e.time,profile,state,code].join(':'));
if(seen[key])return;seen[key]=true;
var failed=/FAIL|REFUS|ERROR|DEGRADED/.test(state)||!!code&&/^(DNS-|VPN-|SYSTEM-|CHECK-)|FAILED|ERROR|REFUSED/.test(code),level=failed?'error':/GAP|UNKNOWN|UNCONFIRMED|UNAVAILABLE|UNVERIFIED|CANCEL|INACTIVE/.test(state+' '+(code||''))?'warning':'ok';
var pair={};['source','target'].forEach(function(k){pair[k]=typeof e[k]==='string'&&/^(openvpn|wireguard):[A-Za-z0-9_.:-]{1,80}$/.test(e[k])?e[k]:null;});
var actionSource=['manual','automatic','test','programmatic','unknown'].indexOf(e.transition_source)>=0?e.transition_source:e.manual===true?'unknown':e.trial===true?'test':null;
if(!actionSource&&Array.isArray(e.codes)){
if(e.codes.some(function(c){return c==='OPERATOR-MANUAL'||c==='OPERATOR-RETURN';}))actionSource='unknown';
else if(e.codes.some(function(c){return c==='OPERATOR-TRIAL'||c==='TRIAL-PASSED';}))actionSource='test';
else if(e.codes.some(function(c){return ['SOURCE-FAILED','PRIMARY-STABLY-RECOVERED','RESERVE-FAILED-PRIMARY-VERIFIED','PRIORITY-CHANNEL-HEALTHY'].indexOf(c)>=0;}))actionSource='automatic';
}
if(!actionSource&&state==='STOPPED'&&e.control_action==='stop')actionSource=['manual','test','programmatic'].indexOf(e.control_source)>=0?e.control_source:'unknown';
if(!actionSource&&state==='STARTING'&&e.control_action==='start')actionSource=['manual','test','programmatic'].indexOf(e.control_source)>=0?e.control_source:'unknown';
var returnPrimary=state==='STOPPED'&&Array.isArray(e.codes)&&e.codes.indexOf('OPERATOR-RETURN')>=0;
var transition=savedTransition(e),delayProfile=transition.present?(transition.changed&&!transition.reapply&&transition.to?pair[transition.to]:null):(returnPrimary||['RESTORING','ROLLED-BACK'].indexOf(state)>=0)?pair.source:pair.target;
var role=['source','target'].indexOf(e.role)>=0?e.role:null;
if(!role&&profile&&pair.source&&pair.target&&pair.source!==pair.target)role=profile===pair.source?'source':profile===pair.target?'target':null;
var record={key:key,time:e.time,state:state,kind:journalToken(e.kind,'OBSERVATION'),code:code,profile:profile,role:role,source:pair.source,target:pair.target,original_restored:e.original_restored===true,return_primary:returnPrimary,latency:journalLatencySample(e.latency,delayProfile,e.time),action_source:actionSource,level:level,origin:group[0],probe:probe,outage_seconds:Number.isFinite(e.observed_duration_seconds)&&e.observed_duration_seconds>=0?e.observed_duration_seconds:null,fault:[].concat(e.codes,e.code).find(function(c){return /^(SUPERVISOR-RECOVERY|ROLLBACK-(GIVEN-UP|UNVERIFIED)|JOURNAL-INTEGRITY-FAILED)$/.test(c);})||null};
if(Object.prototype.hasOwnProperty.call(e,'website_response')){
record.website_response={};if(journalWebsiteSample(e.website_response,delayProfile,e.time)){['profile','metric','target_set','state','time','avg_ms','successes','attempted','interface','generation','vendor_tunnel_id'].forEach(function(k){record.website_response[k]=e.website_response[k];});record.website_response.site_ms=e.website_response.site_ms.slice();}
}
if(transition.present){
record.transition_metadata_present=true;
['from_role','destination_role','before_policy_role'].forEach(function(key){if(e[key]==='source'||e[key]==='target')record[key]=e[key];});
['from_profile_id','destination_profile_id'].forEach(function(key){if(typeof e[key]==='string'&&/^(openvpn:[0-9]+_[0-9]+|wireguard:peer_[0-9]+)$/.test(e[key]))record[key]=e[key];});
['route_changed','transition_completed','activation_reapply'].forEach(function(key){if(typeof e[key]==='boolean')record[key]=e[key];});
if(['committed','restored','refused','policy-verified'].indexOf(e.transition_outcome)>=0)record.transition_outcome=e.transition_outcome;
record.return_primary=transition.completed&&transition.outcome==='restored'&&transition.to==='source';
}
var definition=journalDefinition(record);if(!(definition.code==='EVENT-DETAILS-NOT-SAVED'&&record.level==='error'))record.level=definition.level||record.level;result.push(record);
});
});
var request=status.auto_control||{};
if(request.requested==='on'||request.requested==='off')control(request.request_action,request.requested_at,request.request_source);
if(typeof switchTimeline==='function')switchTimeline(result);
return result.sort(function(a,b){return b.time-a.time||a.key.localeCompare(b.key);});
}
function spanText(s){
if(!Number.isFinite(s)||s<0)return '—';
if(s<10)return Math.round(s*1000)+bi(' ms',' мс');
if(s<60)return String(Math.round(s*10)/10).replace('.',locale==='ru'?',':'.')+bi(' s',' с');
s=Math.round(s);
var h=Math.floor(s/3600),m=Math.floor(s%3600/60),r=s%60,u=function(n,en,ru){return n+bi(' '+en,' '+ru);};
return h?u(h,'h','ч')+(m?' '+u(m,'min','мин'):''):m?u(m,'min','мин')+(r?' '+u(r,'s','с'):''):u(r,'s','с');
}
function switchKind(r){
if(r.action_source==='manual'||/^OPERATOR-(MANUAL|RETURN)$/.test(r.code||''))return 'manual';
return r.action_source==='test'?'test':r.action_source==='automatic'||/^(SOURCE-FAILED|PRIMARY-STABLY-RECOVERED|RESERVE-FAILED|PRIORITY-CHANNEL-HEALTHY)/.test(r.code||'')?'auto':'unknown';
}
function switchTimeline(records){
var list=(records||[]).slice().sort(function(a,b){var o={failures:0,monitor:1,controller:2};function n(r){var m=/:(\d+)$/.exec(r.key||'');return m?+m[1]:0;}
return a.time-b.time||(o[a.origin]||0)-(o[b.origin]||0)||n(a)-n(b);});
var episodes=[],cur=null,fails={},ups={},WEEK=7*86400;
list.forEach(function(r){delete r.timing;});
function d(a,b){var v=b-a;return a!=null&&b!=null&&Number.isFinite(v)&&v>=0&&v<=WEEK?v:null;}
function note(r,text){if(text)r.timing=r.timing?r.timing+' · '+text:text;}
function open(r,props){cur=Object.assign({key:r.key,source:r.source,target:r.target,kind:switchKind(r),failure:null,start:null,reserve:null,returnStart:null,back:null,rolledBack:null,recovery:null,down:null,returnKind:null},props);episodes.push(cur);return cur;}
list.forEach(function(r){
var failed=r.state==='FAILURE'||r.kind==='FAILURE',up=r.state==='RECOVERY'||r.kind==='RECOVERY';
if(failed&&r.profile){if(!fails[r.profile])fails[r.profile]=r;return;}
if(up&&r.profile){
var down=Number.isFinite(r.outage_seconds)&&r.outage_seconds>=0?r.outage_seconds:null;delete fails[r.profile];ups[r.profile]=r;
if(down!==null)note(r,(r.role==='source'?bi('primary channel was down ','основной канал не работал '):r.role==='target'?bi('reserve channel was down ','резервный канал не работал '):bi('channel was down ','канал не работал '))+spanText(down));
if(cur&&cur.source===r.profile&&cur.reserve!==null&&cur.back===null&&cur.recovery===null){cur.recovery=r.time;cur.down=down;}
return;
}
var g=r.fault,gu=/GIVEN|INTEGRITY/.test(g),rc=cur&&cur.kind==='recovery';
if(rc&&!cur.closed&&r.state==='AUTO-START-REQUESTED'){cur.closed=1;cur.outcome='restart';}
if(g&&!(rc&&cur.outcome==='gave-up'&&gu)){
if(rc&&cur.outcome==='gave-up'){cur.closed=0;cur.outcome=cur.end=null;}
else if(!rc||cur.closed){
var o=cur&&!cur.closed&&cur.back===null&&cur.rolledBack===null;
if(o&&cur.restore&&cur.reserve===null){delete cur.restore.timing;cur.kind='recovery';cur.rec=cur.start;cur.start=cur.failure=null;}
else{if(o){cur.closed=1;cur.cut=r.time;}open(r,{kind:'recovery',rec:r.time});}
note(r,bi('recovery after a fault or restart','восстановление после сбоя'));
}
if(gu){cur.closed=1;cur.outcome='gave-up';cur.code=g;cur.end=r.time;}
}
var t=savedTransition(r),s=r.state,dir=null,done=false;
if(t.present){if(t.changed&&!t.reapply&&!t.unchanged&&t.outcome!=='refused'&&!t.invalid){dir=t.to;done=t.completed&&(t.outcome==='committed'||t.outcome==='restored');}}
else{dir=['APPLYING','WAIT-CLIENT','COMMITTED','STOPPED-ON-RESERVE'].indexOf(s)>=0?'target':['RESTORING','ROLLED-BACK'].indexOf(s)>=0||r.return_primary?'source':null;done=s==='COMMITTED'||s==='ROLLED-BACK'||r.return_primary;}
if(!dir)return;
if(cur&&cur.kind==='recovery'&&!cur.closed){
if(done){cur.closed=1;cur.outcome=dir;cur.end=r.time;if(r.time>cur.rec)note(r,bi('recovery ','восстановление ')+spanText(r.time-cur.rec));return;}
if(s!=='APPLYING')return;cur.closed=1;
}
var starting=!done&&(s==='APPLYING'||s==='RESTORING'),c=cur&&!cur.closed?cur:null,shut=!c||c.back!==null||c.rolledBack!==null;
if(dir==='target'&&starting){
if(c&&c.start!==null&&c.reserve===null&&c.rolledBack===null)return;
var f=r.source&&fails[r.source];if(f&&d(f.time,r.time)===null)f=null;
open(r,{start:r.time,failure:f?f.time:null,restore:s==='RESTORING'&&r});
if(f)note(r,bi('failure confirmed ','сбой подтверждён за ')+spanText(r.time-f.time)+bi(' after the first failed check',' после первой неудачной проверки'));
}else if(dir==='target'&&done){
if(c&&c.reserve===null&&c.rolledBack===null&&c.returnStart===null&&c.back===null){cur.reserve=r.time;
if(cur.start!==null)note(r,bi('switch took ','переключение ')+spanText(r.time-cur.start)+bi(' (from switch start)',' (с начала перехода)'));
if(cur.failure!==null)note(r,bi('from the first failed check ','от первой неудачной проверки ')+spanText(r.time-cur.failure));
}else if(shut)open(r,{reserve:r.time});
}else if(dir==='source'&&starting){
if(c&&c.reserve!==null&&c.returnStart===null&&c.back===null){cur.returnStart=r.time;cur.returnKind=switchKind(r);
note(r,bi('on the reserve for ','на резерве ')+spanText(r.time-cur.reserve));
var u=cur.source&&ups[cur.source];if(u&&u.time>=cur.reserve&&u.time<=r.time)note(r,bi('primary working again for ','основной снова работает ')+spanText(r.time-u.time));
}else if(shut)open(r,{returnStart:r.time,returnKind:switchKind(r)});
}else if(dir==='source'&&done){
if(c&&c.start!==null&&c.reserve===null&&c.rolledBack===null){cur.rolledBack=r.time;note(r,bi('attempt ended without a switch after ','попытка завершилась без переключения через ')+spanText(r.time-cur.start));}
else if(c&&(c.reserve!==null||c.returnStart!==null)&&c.back===null){cur.back=r.time;if(!cur.returnKind)cur.returnKind=switchKind(r);
if(cur.returnStart!==null)note(r,bi('return took ','возврат ')+spanText(r.time-cur.returnStart)+bi(' (from return start)',' (с начала возврата)'));
if(cur.reserve!==null)note(r,bi('reserve used for ','на резерве ')+spanText(r.time-cur.reserve));
if(cur.failure!==null)note(r,bi('whole episode ','весь эпизод ')+spanText(r.time-cur.failure)+bi(' from the first failed check',' от первой неудачной проверки'));
}else if(shut)open(r,{back:r.time,returnKind:switchKind(r)});
}
});
episodes.forEach(function(e){
e.detect=d(e.failure,e.start);e.switching=d(e.start,e.reserve);e.total=d(e.failure,e.reserve);e.onReserve=d(e.reserve,e.returnStart);e.returning=d(e.returnStart,e.back);
e.time=[e.failure,e.start,e.reserve,e.returnStart,e.back,e.rec].find(Number.isFinite);
});
return episodes;
}
function switchStatsModel(status){
status=status||{};var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
return {now:now,episodes:switchTimeline(journalRows(status,null,now)),timing:status.switch_timing&&typeof status.switch_timing==='object'?status.switch_timing:null,history:!!(status.native_history&&Array.isArray(status.native_history.events))};
}
var LATENCY_HISTORY_SECONDS=7*86400;
function latencyHistoryRows(status,inventory,now){
var h=status.website_response_history||{},ids=rolePairIds(status,inventory,now);
if(h.version!==1||!responseHistoryKind(h)||h.row_encoding!=='sum-tenths'||!Array.isArray(h.pair)||h.pair.length!==2||h.pair[0]!==ids[0]||h.pair[1]!==ids[1])return [];
var rows=h.rows;
if(h.rows_json!==undefined){
if(typeof h.rows_json!=='string'||h.rows_json.length>850000)return [];
try{rows=JSON.parse(h.rows_json);}catch(error){return [];}
}
var served=h.served_rows_count!==undefined?h.served_rows_count:h.rows_count;
if(!Array.isArray(rows)||rows.length>10081||served!==undefined&&(!Number.isInteger(served)||served!==rows.length))return [];
return rows.filter(function(r){return Array.isArray(r)&&r.length===6&&Number.isFinite(r[0])&&r[0]>=now-LATENCY_HISTORY_SECONDS&&r[0]<=now+5&&[1,2].every(function(i){return Number.isInteger(r[i+2])&&r[i+2]>=0&&r[i+2]<=120&&(r[i+2]===0?r[i]===null:Number.isInteger(r[i])&&r[i]>=0&&r[i]<=60000*r[i+2]);})&&['source','target','unknown','off','switching','blocked','down'].indexOf(r[5])>=0;}).map(function(r){var decoded=r.slice();[1,2].forEach(function(i){decoded[i]=r[i+2]?r[i]/(10*r[i+2]):null;});return decoded;}).sort(function(a,b){return a[0]-b[0];});
}
function rolePairIds(status,inventory,now){
var settings=(inventory||{}).settings||{},rows=(status||{}).profiles||[];
function member(role,key){
var p=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,role,now):null;
return p&&p.id||settings[key]||(status.native_failover||{})[role]||null;
}
return [member('source','plan_source'),member('target','plan_target')];
}
function endpointText(p,now){
var e=p&&p.server_endpoint;
if(!e||typeof e!=='object'||e.source!=='live-kernel-peer'||p.vendor_state!=='SETTLED'||!observationFresh(p,now)||typeof p.interface!=='string'||!/^(wgclient|ovpnclient)[0-9]{1,4}$/.test(p.interface)||e.profile!==p.id||e.interface!==p.interface||!Number.isFinite(e.time)||now-e.time< -5||now-e.time>observationValidFor(p)||typeof e.host!=='string'||!/^[A-Fa-f0-9.:-]{1,100}$/.test(e.host)||!Number.isInteger(e.port)||e.port<1||e.port>65535||['tcp','udp'].indexOf(e.transport)<0)return bi('Server address: not observed','Адрес сервера: не получен');
var host=e.host.indexOf(':')>=0?'['+e.host+']':e.host;
return bi('Server: ','Сервер: ')+host+':'+e.port+' · '+e.transport.toUpperCase();
}
function simpleHomeEntry(evidence){
var e=evidence&&typeof evidence==='object'?evidence:{};
var fresh=e.statusFresh===true&&e.controllerFresh===true;
return {page:'home',showCard:true,
reason:!fresh?'CURRENT-STATUS-REQUIRED':e.autoRunning===true?'AUTO-READY-RUNNING':'AUTO-NOT-CONFIRMED-RUNNING',
statusFresh:e.statusFresh===true,controllerFresh:e.controllerFresh===true,
autoRunning:fresh&&e.autoRunning===true};
}
function simpleHomeAutoEnabled(status,now,light){return autoEnabled(light||autoLightModel(status,{},now));}
function simpleHomeHealth(profile,now,unavailable){
if(unavailable||!profile)return {state:'unknown',label:bi('No fresh data','Нет свежих данных')};
var health=profileHealth(profile,now);
return {state:health.state,label:health.state==='healthy'?bi('Available','Доступен'):health.state==='failed'?bi('Unavailable','Недоступен'):health.state==='inactive'?bi('Tunnel is off','Туннель отключён'):bi('No fresh data','Нет свежих данных')};
}
function simpleHomeModel(status,inventory,now){
status=status||{};inventory=inventory||{};
var ns=status.native_failover||{},control=autoControlModel(status,now),S=inventory.settings||{};
var source=vendorDisplayMember(status,inventory,'source',now,ns.source),target=vendorDisplayMember(status,inventory,'target',now,ns.target);
var waiting=ns.state==='BLOCKED'&&Array.isArray(ns.blockers)&&ns.blockers.length&&ns.blockers.every(function(code){return AUTO_TRANSIENT.indexOf(code)>=0;});
var path=(waiting?heldConfirmedPath:manualConfirmedPath)(status,source,target,now);
var lost=!!status.error||!!status.rpc_error,light=autoLightModel(status,inventory,now),unavailable=lost||!observationFresh(status,now);
var decision=simpleHomeEntry({statusFresh:!status.error&&!status.rpc_error&&observationFresh(status,now),controllerFresh:control.fresh,autoRunning:simpleHomeAutoEnabled(status,now,light)});
var operation=typeof autoCommandOperation==='function'?autoCommandOperation(status,now):null,manual=manualOperationModel(status,now);
var sourceHealth=simpleHomeHealth(source,now,unavailable),targetHealth=simpleHomeHealth(target,now,unavailable);
var selected=unavailable?null:path.selected,activeHealth=selected==='source'?sourceHealth:selected==='target'?targetHealth:null;
decision.source=source;decision.target=target;decision.selectedRole=selected;
decision.sourceHealth=sourceHealth;decision.targetHealth=targetHealth;
decision.activeHealthy=!!activeHealth&&activeHealth.state==='healthy';
decision.moving=!unavailable&&(!!path.moving||control.transitioning||manual.busy);
decision.dataUnavailable=unavailable;decision.connectionLost=lost;decision.control=control;decision.operation=operation;
decision.enabled=simpleHomeAutoEnabled(status,now,light);decision.actionStop=control.stop||operation==='starting'||operation==='unconfirmed'||!control.fresh;decision.light=light;decision.path=path;
decision.blockers=control.fresh&&Array.isArray(ns.blockers)?ns.blockers.slice(0,4):[];
if(path.code&&decision.blockers.indexOf(path.code)<0)decision.blockers.push(path.code);
decision.setupRequired=!unavailable&&control.off&&!decision.moving&&!operation&&(!source||!target||!source.id||!target.id||source.id===target.id)&&(!S.plan_source||!S.plan_target||S.plan_source===S.plan_target);
if(control.paused){decision.state='pending';decision.title=bi('Auto paused for speed test','Auto на паузе для теста скорости');decision.summary=bi('Monitoring resumes first, then Auto. Your VPNs stay connected.','Сначала возобновится мониторинг, затем Auto. VPN остаются подключёнными.');}
else if(unavailable&&(lost||!observationFresh(status,now))){decision.state='unknown';decision.title=bi('No fresh data','Нет свежих данных');decision.summary=lost?bi('Check the connection to the router.','Проверьте связь с роутером.'):bi('The router has not sent fresh measurements.','Роутер не присылает свежие измерения.');}
else if(!control.fresh){decision.state=light.key==='problem'?'error':'unknown';decision.title=light.title;decision.summary=light.hint;}
else if(operation==='stopping'){decision.state='pending';decision.title=bi('Turning Auto off…','Выключение Auto…');decision.summary=bi('The router is carrying out the command, wait a few seconds.','Роутер выполняет команду, подождите несколько секунд.');}
else if(operation==='starting'){decision.state='pending';decision.title=bi('Turning Auto on…','Включение Auto…');decision.summary=bi('The router is carrying out the command, wait a few seconds.','Роутер выполняет команду, подождите несколько секунд.');}
else if(operation==='unconfirmed'||manual.uncertain){decision.state=light.key==='problem'?'error':'unknown';decision.title=light.title;decision.summary=light.hint;}
else if(decision.moving){decision.state='pending';decision.title=manual.busy||light.key==='switching'?light.title:bi('Switching channel','Переключение канала');decision.summary=(manual.busy||light.key==='switching')&&light.hint?light.hint:bi('The active channel is being confirmed.','Рабочий канал уточняется.');}
else if(light.key==='problem'){decision.state='error';decision.title=light.title;decision.summary=light.hint;}
else if(light.key==='unknown'){decision.state='unknown';decision.title=light.title;decision.summary=light.hint;}
else if(light.hold){decision.state='pending';decision.title=light.title;decision.summary=light.hint;}
else if(control.on&&path.code){decision.state='unknown';decision.title=bi('The traffic channel is not verified','Канал трафика не подтверждён');decision.summary=bi('Waiting for verified router VPN rules.','Ждём подтверждения действующих правил VPN роутером.')+' ('+path.code+')';}
else if(control.on&&decision.activeHealthy){decision.state='on';decision.title=selected==='target'?bi('Reserve is working','Работает резерв'):bi('Auto works','Auto работает');decision.summary=selected==='target'?bi('Reserve channel is in use.','Задействован резервный канал.'):bi('Primary channel is in use.','Задействован основной канал.');}
else if(control.on){decision.state=activeHealth&&['failed','inactive'].indexOf(activeHealth.state)>=0?'error':'unknown';decision.title=bi('Internet through the VPN has not been checked recently','Давно не проверялось, есть ли интернет через VPN');decision.summary=bi('Press "Check connection".','Нажмите «Проверить соединение».');}
else if(ns.state==='BLOCKED'){decision.state='error';decision.title=bi('Auto is blocked','Auto заблокирован');decision.summary=decision.blockers.length?autoBlockerText(decision.blockers[0]):bi('Open diagnostics for the current reason.','Откройте диагностику для уточнения причины.');}
else if(decision.setupRequired){decision.state='setup';decision.title=bi('Finish setup','Завершите настройку');decision.summary=bi('Choose a primary and a different reserve profile.','Выберите основной и другой, резервный профиль.');}
else if(control.off){decision.state='off';decision.title=bi('Auto is off','Auto выключен');decision.summary=selected==='target'?bi('Automatic switching is stopped; reserve remains selected.','Автопереключение остановлено; выбран резерв.'):bi('Automatic switching is stopped.','Автоматическое переключение остановлено.');}
else{decision.state='error';decision.title=bi('Auto cannot run','Auto не может работать');decision.summary=bi('Press to see why.','Нажмите, чтобы узнать почему.');}
return decision;
}
var preparationPreviewCall=rpc.declare({object:'homensai-vpn',method:'preparation_preview',params:['action']});
var preparationApplyCall=rpc.declare({object:'homensai-vpn',method:'preparation_apply',params:['action','revision','control_revision']});
var preparationBusy=false,preparationDialog=0;
var PREPARATION_ACTIONS={
'source-autostart':['Disable primary VPN startup','Отключить автозапуск основного VPN','Disable Bring up on boot for the currently selected primary VPN. The running VPN stays connected.','Отключить «Поднимать при загрузке» для текущего выбранного основного VPN. Работающий VPN остаётся подключённым.'],
'target-autostart':['Disable reserve VPN startup','Отключить автозапуск резервного VPN','Disable Bring up on boot for the currently selected reserve VPN. The running VPN stays connected.','Отключить «Поднимать при загрузке» для текущего выбранного резервного VPN. Работающий VPN остаётся подключённым.'],
'wg-autostart':['Disable WireGuard startup','Отключить автозапуск WireGuard','Disable Bring up on boot for WireGuard (wgclient1). The running VPN stays connected.','Отключить «Поднимать при загрузке» для WireGuard (wgclient1). Работающий VPN остаётся подключённым.'],
'ovpn-autostart':['Disable OpenVPN startup','Отключить автозапуск OpenVPN','Disable Bring up on boot for OpenVPN (ovpnclient1). The running VPN stays connected.','Отключить «Поднимать при загрузке» для OpenVPN (ovpnclient1). Работающий VPN остаётся подключённым.'],
'vpn-boot':['Disable stock VPN startup','Отключить штатный автозапуск VPN','Disable vpn-client startup when the router boots. The running service is not stopped.','Отключить запуск службы vpn-client при включении роутера. Работающая служба не останавливается.'],
'sfe-boot':['Disable SFE startup','Отключить автозапуск SFE','Disable shortcut-fe startup when the router boots. Loaded acceleration remains until a deliberate router restart.','Отключить запуск shortcut-fe при включении роутера. Работающее ускорение сохранится до отдельной перезагрузки роутера.'],
'hnat':['Disable hardware acceleration','Отключить аппаратное ускорение','Disable hardware acceleration in the saved settings and the running system. No network/firewall restart or module removal.','Выключить аппаратное ускорение в сохранённых настройках и в работающей системе. Без перезапуска сети/firewall и удаления модулей.'],
'flow-offload':['Disable firewall offloading','Отключить ускорение firewall','Save both flow-offloading flags as 0. This does not reload the firewall. Auto remains blocked until a separate deliberate router restart applies the setting to live flows.','Сохранить оба флага flow offloading=0. Firewall не перезапускается. Auto останется заблокирован до отдельной перезагрузки роутера, которая применит настройку к действующим потокам.'],
'sfe-autoload':['Disable SFE module autoload','Отключить автозагрузку модулей SFE','Disable loading SFE modules when the router boots and preserve the verified original startup file. Loaded modules are not forcibly removed.','Отключить загрузку модулей SFE при включении роутера и сохранить проверенный исходный файл запуска. Загруженные модули принудительно не удаляются.']
};
var PREPARATION_REASONS={
'PREPARATION-STOP-AUTO-FIRST':['Stop Auto and wait for completed recovery before changing preparation.','Сначала остановите Auto и дождитесь завершения восстановления.'],
'PREPARATION-RECOVERY-REQUIRED':['The previous session or an unconfirmed preparation write needs recovery. Existing changes and backups are retained.','Предыдущая сессия или неподтверждённое изменение подготовки требует восстановления. Изменения и исходные значения сохранены.'],
'PREPARATION-STALE-REVIEW':['Settings or Auto controls changed after review. Review this action again.','Настройки или управление Auto изменились после просмотра. Проверьте действие заново.'],
'PREPARATION-PLATFORM-UNVERIFIED':['This button requires a verified GL-MT3000/GL-MT6000 with firmware 4.11.0.','Кнопке нужен проверенный GL-MT3000/GL-MT6000 с прошивкой 4.11.0.'],
'PREPARATION-HNAT-UNVERIFIED':['The hardware acceleration runtime hook cannot be safely verified. Use the linked GL.iNet settings.','Не удалось безопасно проверить работающий HNAT hook. Используйте ссылку на настройки GL.iNet.'],
'PREPARATION-PENDING-OR-UNREADABLE':['There are unsaved router changes or settings cannot be read. Resolve them in the router panel first.','Есть несохранённые изменения роутера или настройки не читаются. Сначала проверьте их в панели роутера.'],
'PREPARATION-WRITE-UNCONFIRMED':['The change could not be confirmed. Do not repeat it blindly; inspect recovery and the saved original values.','Изменение не подтверждено. Не повторяйте его вслепую; проверьте восстановление и сохранённые исходные значения.']
};
PREPARATION_REASONS['PREPARATION-RESTART-REQUIRED']=['The boot setting is saved. Restart this router deliberately before starting Auto; existing live flows/modules are not proof of the new state.','Настройка сохранена. Перед запуском Auto отдельно перезагрузите этот роутер: действующие потоки/модули ещё не подтверждают новое состояние.'];
function preparationReason(code){var row=PREPARATION_REASONS[code];return row?bi(row[0],row[1]):bi('The router refused this change; inspect the code and use the linked settings.','Роутер отказал в изменении; проверьте код и используйте ссылку на настройки.');}
function preparationActionsForCode(code){
if(code==='PREP-SOURCE-AUTOSTART')return ['source-autostart'];
if(code==='PREP-TARGET-AUTOSTART')return ['target-autostart'];
var single={'PREP-WGCLIENT1-AUTOSTART':'wg-autostart','PREP-OVPNCLIENT1-AUTOSTART':'ovpn-autostart','PREP-STOCK-VPN-BOOT':'vpn-boot','PREP-SFE-BOOT':'sfe-boot','PREP-SFE-AUTOLOAD':'sfe-autoload','PREP-HNAT-CONFIG':'hnat','HARDWARE-ACCELERATOR-UNVERIFIED':'hnat','FLOW-OFFLOAD-ENABLED':'flow-offload'};
if(code==='SOFTWARE-ACCELERATOR-UNVERIFIED'||code==='PREP-SFE-RUNTIME')return ['sfe-boot','sfe-autoload'];
return Object.prototype.hasOwnProperty.call(single,code)?[single[code]]:[];
}
function preparationNotice(code,uncertain){
ui.addNotification(null,E('p',{'role':'status'},[E('strong',{},code+' · '),preparationReason(code),uncertain?' '+bi('Some settings may already have changed; the durable recovery record is retained.','Часть настроек уже могла измениться; запись восстановления сохранена.'):'']));
}
function preparationReview(action,button){
if(preparationBusy)return Promise.resolve();
preparationBusy=true;button.disabled=true;button.setAttribute('aria-busy','true');
var token=++preparationDialog;
return preparationPreviewCall(action).then(function(plan){
if(token!==preparationDialog)return;
if(!plan||plan.accepted!==true){preparationNotice(plan&&plan.code||'PREPARATION-UNVERIFIED');return;}
if(plan.action!==action||typeof plan.revision!=='string'||typeof plan.control_revision!=='string'||typeof plan.already_done!=='boolean'||!/^([a-f0-9]{64})$/.test(plan.revision)||!/^([a-f0-9]{32})$/.test(plan.control_revision)||['mt3000','mt6000'].indexOf(plan.board)<0)throw Error('PREPARATION-REPLY-INVALID');
var description=PREPARATION_ACTIONS[action];
var cancel=E('button',{'type':'button','class':'cbi-button','click':function(){preparationDialog++;ui.hideModal();}},bi('Cancel','Отмена'));
var apply=E('button',{'type':'button','class':'cbi-button cbi-button-action','data-preparation-confirm':action,'click':function(){
if(preparationBusy||token!==preparationDialog)return;
preparationBusy=true;apply.disabled=true;cancel.disabled=true;apply.setAttribute('aria-busy','true');
return preparationApplyCall(action,plan.revision,plan.control_revision).then(function(reply){
if(!reply||reply.applied!==true||reply.verified!==true||reply.action!==action||reply.auto_started!==false){preparationNotice(reply&&reply.code||'PREPARATION-WRITE-UNCONFIRMED',reply&&reply.change_may_have_applied);return;}
ui.addNotification(null,E('p',{'role':'status'},bi('The setting was read back and verified. Auto has not been started. Other prerequisites remain separate.','Настройка прочитана заново и проверена. Auto не запускался. Остальные условия проверяются отдельно.')+(reply.restart_required?' '+bi('Loaded acceleration/active flows still need a separate deliberate restart or apply.','Загруженному ускорению/действующим потокам ещё нужно отдельное применение или перезагрузка.') :'')));
}).catch(function(){preparationNotice('PREPARATION-WRITE-UNCONFIRMED',true);}).finally(function(){preparationBusy=false;preparationDialog++;ui.hideModal();});
}},bi('Apply this change','Применить это изменение'));
ui.showModal(bi('Review router change','Проверьте изменение роутера'),[
E('p',{},bi('This router: GL-','Этот роутер: GL-')+plan.board.toUpperCase()),E('h3',{},bi(description[0],description[1])),E('p',{},bi(description[2],description[3])),plan.interface?E('p',{},bi('Interface: ','Интерфейс: ')+plan.interface):null,
E('p',{},bi('The original setting is saved privately on this router before writing. A changed review, active Auto or unfinished recovery refuses the write. Auto requires its own explicit Start.','Исходное значение сохраняется приватно в этом роутере до записи. Изменившиеся данные, активный Auto или незавершённое восстановление запрещают запись. Auto требует отдельного явного запуска.')),
plan.already_done?E('p',{},bi('Already disabled; verified by a fresh read.','Уже отключено; подтверждено свежим чтением.')):null,
E('div',{'class':'hv-wizard-actions'},[cancel,plan.already_done?null:apply].filter(Boolean))
].filter(Boolean));
}).catch(function(){preparationNotice('PREPARATION-UNVERIFIED');}).finally(function(){preparationBusy=false;button.disabled=false;button.setAttribute('aria-busy','false');});
}
function renderPreparationButtons(code){
var buttons=preparationActionsForCode(code).map(function(action){var text=PREPARATION_ACTIONS[action];var button=E('button',{'type':'button','class':'cbi-button','data-preparation-action':action,'click':function(){return preparationReview(action,button);}},bi(text[0],text[1]));return button;});
return buttons.length?E('div',{'class':'hv-preparation-actions'},buttons):null;
}
var HV_AGENT='2.1.0-alpha12',HV_STYLE='HomenS.AI Style 1.14.3',HV_STYLESHEET='ui287.css',HV_PACKAGE='2.1.0-alpha12-109',HV_UI_MODULE='dashboard321';
var OV_TITLES={"VPN-OWN-001":["005-015-001","i","Режим «Свой VPN» выключен (по умолчанию)","The «Own VPN» mode is off (the default)"],"VPN-OWN-002":["005-015-002","p","Текст настроек GL (uci show) пустой или не разобран","The GL settings text (uci show) is empty or unreadable"],"VPN-OWN-003":["005-015-003","p","У сервера WireGuard в GL нет ключа (личного или открытого)","A GL WireGuard server has no key (private or public)"],"VPN-OWN-004":["005-015-004","p","Ключ WireGuard в GL неверного вида","A GL WireGuard key has a wrong format"],"VPN-OWN-005":["005-015-005","p","Адрес сервера WireGuard (хост:порт) отсутствует или неверен","The WireGuard server address (host:port) is missing or wrong"],"VPN-OWN-006":["005-015-006","p","Адрес сервера — городской пул поставщика, а ключ — одного сервера","The server address is a provider city pool but the key belongs to one server"],"VPN-OWN-007":["005-015-007","p","Адрес туннеля (IPv4/маска) отсутствует или неверен","The tunnel address (IPv4/prefix) is missing or wrong"],"VPN-OWN-008":["005-015-008","p","Значение в настройках GL содержит перевод строки или запрещённый знак","A GL setting value carries a line break or a forbidden character"],"VPN-OWN-009":["005-015-009","i","Профиль OpenVPN записан, но этим этапом не ведётся","The OpenVPN profile is recorded but not driven in this phase"],"VPN-OWN-010":["005-015-010","p","У туннеля или канала нет ни одного годного сервера WireGuard","A tunnel or channel has no usable WireGuard server"],"VPN-OWN-011":["005-015-011","i","Сервер вне разрешённых стран канала (режим «та же страна»)","The server is outside the countries allowed for the channel («same country» mode)"],"VPN-OWN-012":["005-015-012","i","Смена сервера внутри канала","In-channel server change"],"VPN-OWN-013":["005-015-013","t","Другого разрешённого сервера сейчас нет (все заблокированы или вне стран)","No other allowed server right now (all blocked or outside the countries)"],"VPN-OWN-014":["005-015-014","i","Запрошенный сервер уже активен","The requested server is already active"],"VPN-OWN-015":["005-015-015","i","Желаемое состояние совпадает с текущим","The desired state equals the current one"],"VPN-OWN-016":["005-015-016","i","План команд построен (список argv, без выполнения)","The command plan is built (argv lists, not executed)"],"VPN-OWN-017":["005-015-017","p","Превышен предел (туннелей, каналов или серверов)","A limit (tunnels, channels or servers) is exceeded"],"VPN-OWN-018":["005-015-018","p","Имя устройства, набора или правила неверно","A device, set or rule name is wrong"],"VPN-OWN-019":["005-015-019","p","Внутренняя защита: ключ попал бы в строку команды","Internal guard: a key would be in a command line"],"VPN-OWN-020":["005-015-020","i","Журнал: начато применение плана","Journal: applying a plan has begun"],"VPN-OWN-021":["005-015-021","i","Журнал: шаг плана выполнен","Journal: a plan step is done"],"VPN-OWN-022":["005-015-022","i","Журнал: план применён полностью","Journal: the plan is fully applied"],"VPN-OWN-023":["005-015-023","t","Журнал: шаг плана не удался","Journal: a plan step failed"],"VPN-OWN-024":["005-015-024","i","Журнал: откат завершён, состояние как до плана","Journal: the rollback is complete, the state is as before the plan"],"VPN-OWN-025":["005-015-025","p","Журнал: шаг отката не удался","Journal: an undo step failed"],"VPN-OWN-026":["005-015-026","p","Журнал повреждён или шаги идут не по порядку","The journal is damaged or the steps are out of order"],"VPN-OWN-027":["005-015-027","i","План возврата управления GL","The plan to hand control back to GL"],"VPN-OWN-028":["005-015-028","p","Копия настроек GL отсутствует или неверна","The copy of the GL settings is missing or wrong"],"VPN-OWN-029":["005-015-029","i","Правило маршрута GL этого вида модуль пока не ведёт","A GL route rule of this shape is not driven yet"],"VPN-OWN-030":["005-015-030","i","Повтор того же сервера (ключ + адрес)","The same server again (key + address)"],"VPN-OWN-031":["005-015-031","i","Новый сервер с другим личным ключом/адресом туннеля","The new server uses another private key/tunnel address"],"VPN-OWN-032":["005-015-032","t","Применение плана прервано перезагрузкой/отключением питания","Applying a plan was cut by a reboot/power cut"],"VPN-OWN-033":["005-015-033","t","Текущее состояние не прочитано","The current state was not read"],"VPN-OWN-034":["005-015-034","i","Канал переходит на другой туннель","The channel moves to another tunnel"],"VPN-OWN-035":["005-015-035","p","Туннель не входит в этот канал","The tunnel is not a member of this channel"],"VPN-OWN-036":["005-015-036","p","Канал, туннель или сервер с таким именем не найден","No channel, tunnel or server with this id"],"VPN-OWN-037":["005-015-037","t","Процесс модуля перезапущен посреди плана в той же загрузке","The module process restarted mid-plan in the same boot"],"VPN-OWN-038":["005-015-038","p","Возврат к GL не завершён","The hand-back to GL is not finished"],"VPN-OWN-039":["005-015-039","i","Страна первого сервера туннеля не распознана","The country of the tunnel's first server is unknown"],"VPN-OWN-040":["005-015-040","i","Ожидание рукопожатия нового/целевого сервера","Wait for the handshake of the new/target server"],"VPN-OWN-041":["005-015-041","p","Ключ или текст для stdin шага не найден (нет в секретах импорта)","The key or text for a step's stdin is missing (not in the import secrets)"],"VPN-OWN-042":["005-015-042","t","Команда шага плана вернула ошибку","A plan step command failed"],"VPN-OWN-043":["005-015-043","p","Нет метки эксперимента «Свой VPN» (этапы Ф1–Ф3)","The «Own VPN» experiment mark is missing (phases F1-F3)"],"VPN-OWN-044":["005-015-044","p","Плата или версия прошивки не в проверенном списке модуля","The board or firmware version is not in the module's verified list"],"VPN-OWN-045":["005-015-045","p","Скрипт GL /etc/init.d/vpn-client изменён (хеш не совпадает с закреплённым)","GL's /etc/init.d/vpn-client changed (the hash differs from the pinned one)"],"VPN-OWN-046":["005-015-046","p","Нет нужного инструмента ядра (wg, nft или proto wireguard)","A needed kernel tool is missing (wg, nft or proto wireguard)"],"VPN-OWN-047":["005-015-047","t","Работает Auto продукта (путь GL)","The product Auto (GL path) is running"],"VPN-OWN-048":["005-015-048","t","Идёт незавершённая операция (журнал открыт или GL переключает)","An operation is still open (journal open or GL switching)"],"VPN-OWN-049":["005-015-049","p","Включено ускорение потоков (flow offloading)","Flow offloading is on"],"VPN-OWN-050":["005-015-050","i","Ворота пройдены: режим можно включить","The gate passed"],"VPN-OWN-051":["005-015-051","i","Режим включён: LAN идёт через туннели модуля, VPN-клиент GL выключен.","The mode is on: the LAN goes through the module tunnels, the GL VPN client is off."],"VPN-OWN-052":["005-015-052","i","Загрузка: kill switch модуля поставлен до появления WAN (LAN → WAN закрыт)","Boot: the module's kill switch is set before the WAN is up (LAN -> WAN closed)"],"VPN-OWN-053":["005-015-053","t","Ожидание WAN при загрузке ограничено","The boot wait for the WAN is bounded"],"VPN-OWN-054":["005-015-054","t","Проба трафика через туннель не прошла несколько раз подряд","The traffic probe through a tunnel failed several times in a row"],"VPN-OWN-055":["005-015-055","t","Не отвечает ни один сервер обоих туннелей пары","No server of either pair tunnel answers"],"VPN-OWN-056":["005-015-056","i","Сервер не дал рукопожатия/пробы","The server gave no handshake/probe"],"VPN-OWN-057":["005-015-057","t","Сторож: демон модуля молчит или пропал при включённом режиме — управление возвращается GL","Watchdog: the module daemon is silent or gone while the mode is on"],"VPN-OWN-058":["005-015-058","i","Управление возвращено GL полностью: настройки GL из копии, объекты модуля сняты.","Control is back with GL in full: GL settings from the copy, the module objects removed."],"VPN-OWN-059":["005-015-059","i","Туннель пары снова везёт трафик после отказа","A pair tunnel carries the traffic again after a failure"],"VPN-OWN-060":["005-015-060","t","Нет WAN (нет маршрута по умолчанию или проба мимо VPN не прошла)","No WAN (no default route or the probe outside the VPN failed)"],"VPN-OWN-061":["005-015-061","i","WAN снова есть","The WAN is back"],"VPN-OWN-062":["005-015-062","t","Рукопожатие с сервером свежее, но проба трафика через туннель не проходит","The handshake is fresh, but the traffic probe through the tunnel fails."],"VPN-OWN-063":["005-015-063","i","Возврат пары на основной туннель","The pair returns to its primary tunnel"],"VPN-OWN-064":["005-015-064","t","Бюджет необязательных переключений (возврат на основной, обслуживание резерва) исчерпан","The budget of optional switches (return to the primary, reserve maintenance) is used up"],"VPN-OWN-065":["005-015-065","i","Перезапуск зависшего туннеля","Restart of a stuck tunnel"],"VPN-OWN-066":["005-015-066","i","После перехода пары удалены записи conntrack со старым адресом NAT.","After a pair switch the conntrack entries with the old NAT address were removed."],"VPN-OWN-067":["005-015-067","i","Адрес сервера доказан по базе поставщика через работающий туннель (имя ↔ ключ ↔ адрес)","The server address is proven by the provider database through a working tunnel"],"VPN-OWN-068":["005-015-068","p","База поставщика не подтверждает сервер (нет такого имени, другой ключ или адрес не IPv4)","The provider database does not confirm the server"],"VPN-OWN-069":["005-015-069","t","База поставщика недоступна через туннель или ответ не разобран","The provider database is not reachable through the tunnel or the answer is unreadable"],"VPN-OWN-070":["005-015-070","t","Доказанный адрес сервера не дал рукопожатия","The proven server address gave no handshake"],"VPN-OWN-071":["005-015-071","i","Свой DNS-экземпляр модуля работает","The module DNS instance runs"],"VPN-OWN-072":["005-015-072","t","Свой DNS-экземпляр не запустился или пропал","The module DNS instance did not start or is gone"],"VPN-OWN-073":["005-015-073","t","Полоса без живого сервера (все разрешённые серверы мертвы или заблокированы)","The lane has no live server (every allowed server is dead or blocked)"],"VPN-OWN-074":["005-015-074","t","Серверы своей страны полосы мертвы","The servers of the lane's own country are dead"],"VPN-OWN-075":["005-015-075","i","Полоса вернулась на сервер своей страны","The lane returned to a server of its own country"],"VPN-OWN-076":["005-015-076","i","Новый сервер туннеля, поставленный без ожидания, ответил: действие засчитано.","The new server of a tunnel, set without waiting, answered: the action counts."],"VPN-OWN-077":["005-015-077","t","Новый сервер туннеля, поставленный без ожидания, не ответил и заблокирован.","The new server of a tunnel, set without waiting, did not answer and is blocked."],"VPN-OWN-078":["005-015-078","i","Адреса полосы загружены в набор nft одной транзакцией, DNS не перезапускался.","The lane addresses were loaded into the nft set in one transaction, DNS was not restarted."],"VPN-OWN-079":["005-015-079","p","Список целей полосы не читается или содержит отклонённые записи","The lane target list is unreadable or has refused entries"],"VPN-OWN-080":["005-015-080","i","Свой резолвер полос работает","The lane resolver runs"],"VPN-OWN-081":["005-015-081","t","Свой резолвер полос не запустился или пропал","The lane resolver did not start or is gone"],"VPN-OWN-082":["005-015-082","i","Браузер или устройство с DNS-over-HTTPS спрашивает имена мимо DNS роутера.","A device with DNS-over-HTTPS asks names around the router DNS."],"VPN-OWN-083":["005-015-083","i","Проба WAN по ICMP не прошла, но TCP-соединение мимо VPN установлено","The ICMP WAN probe failed but a TCP connection outside the VPN was established"],"VPN-OWN-084":["005-015-084","t","Рукопожатия нет за быстрое окно ожидания (handshake_wait, по умолчанию 10 с)","No handshake within the fast wait window (handshake_wait, 10 s by default)"],"VPN-OWN-085":["005-015-085","t","За ожидание рукопожатия от сервера не пришло ни одного UDP-пакета","Not one UDP packet came from the server during the handshake wait"],"VPN-OWN-086":["005-015-086","t","Сервер прислал только cookie (UDP 72 байта)","The server sent only a cookie (UDP 72 bytes)"],"VPN-OWN-087":["005-015-087","t","Сервер прислал ответ на рукопожатие (UDP 100 байт), но рукопожатие не состоялось","The server sent a handshake response (UDP 100 bytes) but no handshake came of it"],"VPN-OWN-088":["005-015-088","t","От сервера приходили только UDP-пакеты других длин (не cookie и не ответ)","Only UDP packets of other lengths came from the server (neither a cookie nor a response)"],"VPN-OWN-089":["005-015-089","i","Часы роутера ещё не синхронизированы","The router clock is not synchronised yet"],"VPN-OWN-090":["005-015-090","t","Стенные часы прыгнули назад больше чем на 5 с","The wall clock jumped back by more than 5 s"],"VPN-OWN-091":["005-015-091","i","Проба через туннель не прошла, но туннель принимает данные (счётчик приёма rx растёт)","The probe through the tunnel failed but the tunnel receives data (the rx counter grows)"],"VPN-OWN-092":["005-015-092","t","В туннель уходят данные, а обратно не приходит ничего уже 15 с и больше","Data goes into the tunnel but nothing comes back for 15 s or more"],"VPN-OWN-093":["005-015-093","t","Такт контроллера пришёл с опозданием 6 с и больше (роутер был занят или завис)","The controller tick came 6 s or more late (the router was busy or stalled)"],"VPN-OWN-094":["005-015-094","t","Три сервера подряд молчат","Three servers in a row are silent"],"VPN-OWN-095":["005-015-095","t","Молчит и последний рабочий сервер (или его нет)","The last working server is silent too (or there is none)"],"VPN-OWN-096":["005-015-096","i","Подключение снова удалось","A connection worked again"],"VPN-OWN-097":["005-015-097","t","Нет свободной сессии аккаунта","No free account session"],"VPN-OWN-098":["005-015-098","t","Слишком много попыток подключения за минуту (настройка)","Too many connection attempts within a minute (setting)"],"VPN-OWN-099":["005-015-099","t","Ответ базы серверов поставщика содержит битую запись","The provider server database answer has a broken record"],"VPN-OWN-100":["005-015-100","p","Сервер не пригоден по базе поставщика","The server is unsuitable according to the provider database"],"VPN-OWN-101":["005-015-101","p","Чужие правила маршрутизации используют метки в маске полос модуля 0x00ff0000","Foreign routing rules use marks inside the lane mask of the module 0x00ff0000"],"VPN-OWN-102":["005-015-102","p","В таблице маршрутов модуля есть чужой маршрут (не наш proto и не наше устройство)","A routing table of the module holds a foreign route (not our proto and not our device)"],"VPN-OWN-103":["005-015-103","p","Файл настроек модуля повреждён","The module settings file is damaged"],"VPN-OWN-104":["005-015-104","p","Адрес сервера - имя, которое модуль не смог разрешить в IPv4","The server address is a name the module could not resolve to IPv4"],"VPN-OWN-105":["005-015-105","i","Сервер после блокировки ответил два раза подряд","After its block the server answered twice in a row"],"VPN-OWN-106":["005-015-106","t","Последнее рукопожатие горячего резерва старше 150 с (норма при keepalive 25 — до ~150 с)","The last handshake of the hot reserve is older than 150 s"],"VPN-OWN-107":["005-015-107","t","Последнее рукопожатие горячего резерва старше 180 с","The last handshake of the hot reserve is older than 180 s"],"VPN-OWN-108":["005-015-108","i","MTU туннелей взят от WAN (кабель, репитер или PPPoE) минус 80 байт","The tunnel MTU follows the WAN (cable, repeater or PPPoE) minus 80 bytes"],"VPN-OWN-109":["005-015-109","i","Свой процесс OpenVPN подключился (CONNECTED, SUCCESS)","Our own OpenVPN process connected (CONNECTED, SUCCESS)"],"VPN-OWN-110":["005-015-110","t","Сервер OpenVPN отверг логин или пароль (AUTH_FAILED)","The OpenVPN server refused the login or password (AUTH_FAILED)"],"VPN-OWN-111":["005-015-111","t","После отказа входа OpenVPN новые входы аккаунта ждут всё дольше, до 30 минут.","After a refused OpenVPN login the new logins of the account wait longer, up to 30 minutes."],"VPN-OWN-112":["005-015-112","p","Недействителен, заменён на VPN-OWN-111 / VPN-OWN-113 (22.11.2026, урок 11, стенд X2)","Invalid, replaced by VPN-OWN-111 / VPN-OWN-113 (22.11.2026, lesson 11, stand X2)"],"VPN-OWN-113":["005-015-113","t","Вход ограничен аккаунтом или частотой входов","The login is limited by the account or by the login rate"],"VPN-OWN-114":["005-015-114","t","OpenVPN не договорился с сервером за время ожидания подключения","OpenVPN did not reach an agreement with the server within the connect wait"],"VPN-OWN-115":["005-015-115","i","Сервер OpenVPN сам объявил о своём выходе (перезапуск у провайдера)","The OpenVPN server announced its own exit (a restart at the provider)"],"VPN-OWN-116":["005-015-116","t","Сработала страховка ping-restart 180 с","The ping-restart insurance of 180 s fired"],"VPN-OWN-117":["005-015-117","t","Процесс OpenVPN не вышел за 3 с после SIGTERM и снят SIGKILL","The OpenVPN process did not exit within 3 s after SIGTERM and was removed with SIGKILL"],"VPN-OWN-118":["005-015-118","p","Описание сервера OpenVPN небезопасно или неполно","The OpenVPN server description is unsafe or incomplete"],"VPN-OWN-119":["005-015-119","p","Логин или пароль OpenVPN пустой, слишком длинный или содержит управляющий символ","The OpenVPN login or password is empty, too long or holds a control character"],"VPN-OWN-120":["005-015-120","t","Процесс OpenVPN завершился с фатальной ошибкой (>FATAL)","The OpenVPN process ended with a fatal error (>FATAL)"],"VPN-OWN-121":["005-015-121","t","В туннель OpenVPN уходят данные, а обратно не приходит ничего уже 20 с и больше","Data goes into the OpenVPN tunnel but nothing comes back for 20 s or more"],"VPN-OWN-122":["005-015-122","i","Клиент OpenVPN GL импортирован в описание модуля","A GL OpenVPN client is imported into the module description"],"VPN-OWN-123":["005-015-123","p","Профиль OpenVPN не принят модулем","The OpenVPN profile is not accepted by the module"],"VPN-OWN-124":["005-015-124","i","Сервер OpenVPN сменён без разрыва","The OpenVPN server was changed without a break"],"VPN-OWN-125":["005-015-125","t","OpenVPN сообщил CONNECTED, но проба через устройство ovoN не прошла","OpenVPN reported CONNECTED but the probe through the ovoN device failed"],"VPN-OWN-126":["005-015-126","t","Для туннеля OpenVPN не осталось разрешённого сервера","No allowed server is left for the OpenVPN tunnel"],"VPN-OWN-127":["005-015-127","t","Сервер OpenVPN не ответил не по паролю","The OpenVPN server failed for a non-password reason"],"VPN-OWN-128":["005-015-128","p","Исполнитель OpenVPN на Lua не нашёл ни nixio, ни luasocket с unix-сокетами","The Lua OpenVPN executor found neither nixio nor luasocket with unix sockets"],"VPN-OWN-129":["005-015-129","p","Настройка «Свой VPN» выключена (по умолчанию)","The «Own VPN» setting is off (the default)"],"VPN-OWN-130":["005-015-130","p","Предупреждение режима не подтверждено (или текст предупреждения обновился)","The mode warning is not confirmed (or its text was updated)"],"VPN-OWN-131":["005-015-131","t","Переход пары на OpenVPN отменён","The pair switch to OpenVPN was cancelled"],"VPN-OWN-132":["005-015-132","i","Найдены и остановлены процессы OpenVPN, оставшиеся от прежнего запуска модуля","OpenVPN processes left over from an earlier run of the module"],"VPN-OWN-133":["005-015-133","i","Владелец включил настройку «Свой VPN» и подтвердил текущий текст предупреждения","The owner turned the «Own VPN» setting on and confirmed the current warning text"],"VPN-OWN-134":["005-015-134","i","Владелец выключил настройку «Свой VPN»","The owner turned the «Own VPN» setting off"],"VPN-OWN-135":["005-015-135","i","Владелец нажал «Включить «Свой VPN»»","The owner pressed «Enable «Own VPN»»"],"VPN-OWN-136":["005-015-136","p","Ранний kill switch при загрузке не подтверждён","The early kill switch at boot is not proven"],"VPN-OWN-137":["005-015-137","p","После включения демон модуля не подтвердил работу","After the enable the module daemon did not prove it runs"],"VPN-OWN-138":["005-015-138","t","Ответ каталога серверов больше допустимого","The server catalogue answer is larger than allowed"],"VPN-OWN-139":["005-015-139","t","Возврат управления GL не подтверждён","The return of control to GL was not confirmed"],"VPN-OWN-140":["005-015-140","p","Сторож сети: зависание сетевого блока MT7981","Network watchdog: the MT7981 network block hung"],"VPN-OWN-141":["005-015-141","i","Сторож сети перезагружает роутер","The network watchdog reboots the router"],"VPN-OWN-142":["005-015-142","p","Сторож сети снова увидел зависание сетевого блока, но не перезагружает","The network watchdog saw the network block hang again but does not reboot"],"VPN-OWN-143":["005-015-143","t","Проверка допуска режима не смогла прочитать факт","The mode gate check could not read a fact"],"VPN-OWN-144":["005-015-144","t","Возврат в GL не удался три раза подряд (маршрут GL не подтверждён, GL снова выключен)","The return to GL failed three times in a row"],"VPN-OWN-145":["005-015-145","i","Возврат к GL завершён по маршруту по умолчанию, VPN-клиент GL не поднялся.","The return to GL ended on the default route, the GL VPN client did not come up."],"VPN-OWN-146":["005-015-146","t","Независимый блок загрузки снять не удалось, снятие будет повторено.","The independent boot block could not be lifted, the lift will be repeated."],"VPN-OWN-147":["005-015-147","p","Файл режима mode.json повреждён, пуст или содержит неизвестное значение","The mode file mode.json is damaged, empty or holds an unknown value"],"VPN-OWN-148":["005-015-148","i","Фоновая проверка: запасной сервер WireGuard ответил рукопожатием","Background check: a spare WireGuard server answered the handshake"],"VPN-OWN-149":["005-015-149","t","Фоновая проверка: запасной сервер WireGuard не ответил рукопожатием","Background check: a spare WireGuard server did not answer the handshake"],"VPN-OWN-150":["005-015-150","i","Настройка страницы сохранена в файл настроек модуля","A page setting was saved to the module settings file"],"VPN-OWN-151":["005-015-151","t","Настройку сохранить не удалось","The setting was not saved"],"VPN-OWN-152":["005-015-152","t","Пока режим включён, на роутере работают скрипты переключения VPN самого GL.","While the mode is on, the own VPN switching scripts of GL run on the router."],"VPN-OWN-153":["005-015-153","i","Выбран путь для NAT режима (маскарад в туннели и перехват DNS :53)","The NAT path of the mode (masquerade into the tunnels and the :53 DNS redirect) was chosen"],"VPN-OWN-154":["005-015-154","p","В прошивке нет рабочего NAT","The firmware has no working NAT"],"VPN-OWN-155":["005-015-155","i","Имена серверов WireGuard из GL разрешены в IPv4-адреса при импорте.","The WireGuard server names from GL were resolved to IPv4 addresses at the import."],"VPN-OWN-156":["005-015-156","i","Режим «Свой VPN» забрал у GL его VPN-механику и выключил её","The «Own VPN» mode took the VPN machinery away from GL and switched it off"],"VPN-OWN-157":["005-015-157","t","Пока режим включён, GL вернул часть VPN-механики, которую модуль у него забрал","While the mode is on, GL brought back a part of the VPN machinery the module took from it"],"VPN-OWN-158":["005-015-158","t","Управление возвращено GL, но состояние GL отличается от снятого при включении.","Control is back with GL, but the GL state differs from the one taken at enabling."],"VPN-OWN-159":["005-015-159","i","Перебор упавшего канала закончен: каждый сервер попробован, ни один не ответил.","The walk of the failed channel is over: every server was tried, none answered."],"VPN-OWN-160":["005-015-160","t","Сервер OpenVPN из списка серверов туннеля GL пропущен","An OpenVPN server of the GL tunnel server list was skipped"],"VPN-OWN-161":["005-015-161","i","Два правила GL с одинаковым списком целей","Two GL rules with the same target list"],"VPN-OWN-162":["005-015-162","i","Управление возвращено GL частично: часть VPN-клиентов GL не поднялась за 60 с.","Control is back with GL in part: some GL VPN clients did not come up within 60 s."],"VPN-OWN-163":["005-015-163","i","Кнопка «Вернуть управление GL» принята","The «Give control back to GL» button was accepted"],"VPN-OWN-164":["005-015-164","i","Список серверов туннеля WireGuard взят из списка этого туннеля в GL","The WireGuard tunnel server list was taken from the GL list of this tunnel"],"VPN-OWN-165":["005-015-165","i","Правило перебора (золотое правило владельца) отменило остановку","The walk rule (the owner golden rule) cancelled a stop"],"VPN-OWN-166":["005-015-166","i","Правило ограничений из строки rule выключено настройкой","The limit rule named in rule is switched off by the setting"],"VPN-OWN-167":["005-015-167","p","OpenVPN на этом роутере запустить нельзя","OpenVPN cannot run on this router"],"VPN-OWN-168":["005-015-168","i","Выбран способ запуска OpenVPN (проверяется один раз за загрузку и при каждом импорте)","The OpenVPN launch mode was chosen (checked once per boot and at every import)"],"VPN-OWN-169":["005-015-169","t","В GL сейчас другие данные VPN, чем в собственной копии модуля","GL now has other VPN data than the module own copy"],"VPN-OWN-170":["005-015-170","i","Модуль сохранил собственную копию данных VPN","The module saved its own copy of the VPN data"],"VPN-OWN-171":["005-015-171","t","В GL сейчас нет данных VPN, которые модуль может прочитать","GL has no VPN data the module can read now"],"VPN-OWN-172":["005-015-172","i","Правило маршрутизации GL выключено в GL, но модуль берёт его данные.","A GL routing rule is off in GL, but the module still takes its data."],"VPN-OWN-173":["005-015-173","i","Кнопка «Обновить из GL» или «Заменить копию из GL» принята (action - какая)","The «Update from GL» or «Replace the copy from GL» button was accepted (action - which)"],"VPN-OWN-174":["005-015-174","t","Темп входов OpenVPN","The OpenVPN login pace"],"VPN-OWN-175":["005-015-175","i","Мост (решение владельца 25.11)","The bridge (owner 25.11)"],"VPN-OWN-176":["005-015-176","t","Auto не запускается","Auto does not start"],"VPN-OWN-177":["005-015-177","i","Сервер добавлен в копию модуля со страницы «Серверы и линии» (форма или файл)","A server was added to the copy of the module from the page «Servers and lines»"],"VPN-OWN-178":["005-015-178","i","Сервер удалён из копии модуля по решению владельца (строка server)","A server was removed from the copy of the module by the owner (server in the line)"],"VPN-OWN-179":["005-015-179","i","Выключенный или удалённый из линии сервер ещё держит туннель, модуль его сменит.","A server switched off or removed from the line still holds a tunnel, it will be changed."],"VPN-OWN-180":["005-015-180","p","Правка отклонена: у линии не осталось бы ни одного включённого сервера.","The change was refused: the line would have no enabled server left."],"VPN-OWN-181":["005-015-181","p","Такой сервер в копии модуля уже есть (строка id)","The copy of the module already has this server (id in the line)"],"VPN-OWN-182":["005-015-182","p","Ключ не похож на ключ WireGuard, либо личный и открытый ключ совпали.","The key does not look like a WireGuard key, or the private and public keys are the same."],"VPN-OWN-183":["005-015-183","p","Загруженный файл не разобран","The uploaded file was not read"],"VPN-OWN-184":["005-015-184","i","Порядок перебора серверов сохранён (строка proto - протокол)","The order of the server walk was saved (proto in the line)"],"VPN-OWN-185":["005-015-185","i","Адрес сервера задан именем","The server address was given as a name"],"VPN-OWN-189":["005-015-189","t","Список адресов полосы со страницы не сохранён целиком","The lane address list from the page was not saved, as a whole"],"VPN-OWN-190":["005-015-190","t","Сохранённый на странице свой список адресов полосы не применён","The own address list of a lane saved on the page was not applied"],"VPN-OWN-191":["005-015-191","i","Полоса включена или выключена владельцем (строки lane и on)","The owner switched a lane on or off (lane and on in the line)"],"VPN-OWN-192":["005-015-192","i","Файлы разобраны, показан предпросмотр без ключей и паролей","The files were read and a preview without keys and passwords is shown"],"VPN-OWN-193":["005-015-193","p","Правка со страницы «Серверы и линии» отклонена целиком, ничего не записано","The change from the page «Servers and lines» was refused as a whole, nothing was saved"],"VPN-OWN-194":["005-015-194","t","Держим страну (настройка «Держать страну» линии из строки channel)","Holding the country (the setting «Hold the country» of the line named in channel)"],"VPN-OWN-195":["005-015-195","i","Линия долго была без живых серверов своей страны и по вашей настройке ушла в другие.","The line had no live server of its country for long and, by your setting, left to others."],"VPN-OWN-196":["005-015-196","i","Линия из строки channel снова идёт через сервер своей страны (country)","The line named in channel goes through a server of its own country (country) again"],"VPN-OWN-203":["005-015-203","i","Переход закончен (статистика переходов, решение владельца 26.11)","A transition finished (the transition statistics, owner 26.11)"],"VPN-OWN-213":["005-015-213","i","Правил маршрутизации модуля в ядре не хватало, они восстановлены сразу.","The routing rules of the module were missing in the kernel and were restored at once."],"VPN-OWN-214":["005-015-214","t","Состояние ядра не читается несколько тактов подряд","The kernel state has not been readable for several ticks in a row"],"VPN-OWN-215":["005-015-215","i","Сети роутера, которые владелец оставил «напрямую»","The networks of the router that the owner left «direct»"],"VPN-OWN-223":["005-015-223","p","Копию настроек GL не удалось записать на флеш, включение отменено.","The copy of the GL settings could not be written to flash, the enable is cancelled."],"VPN-OWN-224":["005-015-224","t","Основная копия настроек GL (gl-backup.json) повреждена или отсутствует","The main copy of the GL settings (gl-backup.json) is damaged or missing"],"VPN-OWN-225":["005-015-225","p","Аварийный возврат в GL по кнопке владельца","Emergency return to GL by the owner's button"],"VPN-OWN-226":["005-015-226","p","Автоматический возврат в GL не выполнен","The automatic return to GL did not run"],"VPN-OWN-227":["005-015-227","p","Файл режима mode.json отсутствует, но есть следы передачи управления модулю","The mode file mode.json is missing but the traces of the hand-off to the module exist"],"VPN-OWN-228":["005-015-228","t","Включение отменено: в те же секунды продукт принял Start Auto (или как раз его принимал)","The enable is cancelled"],"VPN-OWN-229":["005-015-229","t","Возврат в GL: блокировка сети модуля оставлена до подтверждения VPN GL.","Return to GL: the module network block stays until the GL VPN is confirmed."],"VPN-OWN-230":["005-015-230","i","VPN GL подтверждён","GL's VPN is confirmed"],"VPN-OWN-231":["005-015-231","i","Блокировка снята владельцем без подтверждённого VPN GL, сеть идёт как в GL.","The block was removed by the owner without a confirmed GL VPN, the network goes as in GL."],"VPN-OWN-232":["005-015-232","t","VPN GL ещё не подтверждён, блокировка модуля остаётся","GL's VPN is not confirmed yet, the module's block stays"],"VPN-OWN-233":["005-015-233","p","Удаление пакета отклонено","The package removal was refused"],"VPN-OWN-234":["005-015-234","i","При загрузке программы модуля нет","At boot the module program is absent"],"VPN-OWN-235":["005-015-235","p","При загрузке программы модуля нет, а настройки GL вернуть нельзя: сеть закрыта.","At boot the module program is absent and GL cannot be restored: the network stays closed."],"VPN-OWN-236":["005-015-236","t","После обновления пакета служба модуля не обновилась","After the package upgrade the module service was not updated"],"VPN-OWN-243":["005-015-243","t","Промежуток входов OpenVPN (решение владельца 26.11)","The OpenVPN login gap (owner 26.11)"],"VPN-OWN-244":["005-015-244","t","Сеанс OpenVPN закончился нечисто","An OpenVPN session ended uncleanly"],"VPN-OWN-245":["005-015-245","i","Перезапуск модуля без нового входа","A restart of the module without a new login"],"VPN-OWN-246":["005-015-246","t","Процесс OpenVPN прежнего запуска модуля не принят","An OpenVPN process of an earlier run of the module was not adopted"],"VPN-OWN-253":["005-015-253","i","Мост включён (настройка «Мост через резерв»), но не действует","The bridge is on (the setting «Bridge through the reserve») but not in effect"],"VPN-OWN-254":["005-015-254","i","Мост: сервер основного канала мигает, он получает обычный блок отказавшего.","The bridge: a server of the primary channel flaps and gets the usual block."],"VPN-OWN-255":["005-015-255","t","Бюджет моста исчерпан","The bridge budget is spent"],"VPN-OWN-260":["005-015-260","i","Держать страну: линия работает за границей, а дома нет подтверждённого сервера.","Hold the country: the line works abroad and no server at home is confirmed."],"VPN-OWN-261":["005-015-261","i","Возврат в GL без удержания блокировки (настройка «Держать блокировку до VPN GL» включена)","Return to GL without holding the block (the setting «Hold the block until GL's VPN» is on)"],"VPN-OWN-262":["005-015-262","i","Программы модуля нет, настройки GL возвращены, блок загрузки держится до VPN GL.","The module program is gone, GL is restored, the boot block holds until the GL VPN."],"VPN-OWN-280":["005-015-280","i","Остальная VPN-подсистема GL выключена, чтобы при нашем VPN она не оживала.","The rest of the GL VPN subsystem is switched off so that it does not revive."],"VPN-OWN-281":["005-015-281","i","Возврат управления GL","Control back to GL"],"VPN-OWN-282":["005-015-282","i","Служба удалённого доступа GL оставлена работать намеренно","A GL remote-access service is left running by design"],"VPN-OWN-283":["005-015-283","t","Перехваты VPN GL не проверены","The GL VPN hooks are not checked"],"VPN-OWN-290":["005-015-290","i","Попытка хоста OpenVPN","An OpenVPN host attempt"],"VPN-OWN-291":["005-015-291","i","Полный импорт из GL («Импорт» / «Обновить из GL» при выключенном режиме)","A full import from GL («Import» / «Update from GL» with the mode off)"],"VPN-OWN-300":["005-015-300","i","Защита DNS по исходному порту не поддерживается nft этой прошивки - запасной режим","The DNS original-port guard is not supported by the nft of this firmware - fallback"],"VPN-OWN-310":["005-015-310","t","Включение ждёт: GL ещё переключает туннель, режим включится сам.","Enabling is waiting: GL is still switching a tunnel, the mode turns on by itself."],"VPN-OWN-311":["005-015-311","t","Включение не выполнено","Enabling was not done"],"VPN-OWN-312":["005-015-312","i","Ожидающее включение отменено владельцем","The waiting enable was cancelled by the owner"],"VPN-OWN-313":["005-015-313","t","Ожидание или само включение оборвалось","The enable wait or the enable itself broke off"],"VPN-OWN-320":["005-015-320","i","«Обновить из GL» добавило в копию модуля полосу, которой в копии не было.","«Update from GL» added to the module copy a lane the copy had not."],"VPN-OWN-321":["005-015-321","i","Полоса удалена из копии модуля по команде владельца, в GL ничего не меняется.","The lane was removed from the module copy by the owner, nothing changes in GL."],"VPN-OWN-322":["005-015-322","p","«Заменить копию из GL» не выполнена, копия модуля не тронута","«Replace the copy from GL» was not done, the module copy is untouched"],"VPN-OWN-323":["005-015-323","i","Прежняя копия модуля сохранена в резервный файл перед заменой копии из GL.","The previous module copy was saved to a backup file before the copy is replaced from GL."],"VPN-OWN-324":["005-015-324","t","Вернуться на «Свой VPN» сейчас нельзя","Going back to «Own VPN» is not possible now"],"VPN-OWN-325":["005-015-325","i","Разрешение «Свой VPN» снимается","The «Own VPN» permission is being withdrawn"],"VPN-OWN-326":["005-015-326","t","Защита аккаунта выключена вашей настройкой","The account protection is switched off by your setting"],"VPN-OWN-327":["005-015-327","p","Запрос на чтение отклонён","The read request was refused"],"VPN-OWN-328":["005-015-328","i","Пока не поддерживается в режиме «Свой VPN»","Not supported yet in «Own VPN» mode"],"VPN-OWN-329":["005-015-329","t","Выключение не выполнено: возврат к GL не завершился, разрешение «Свой VPN» оставлено.","Not turned off: the return to GL did not finish, the «Own VPN» permission stays."],"VPN-OWN-330":["005-015-330","t","Возврат к GL закончился, но снять разрешение «Свой VPN» не удалось.","The return to GL finished, but the «Own VPN» permission could not be withdrawn."],"VPN-OWN-331":["005-015-331","p","Запрос к модулю не выполнен: такого действия нет или запрос не разобран.","The request was not done: no such action or the request could not be read."],"VPN-OWN-332":["005-015-332","p","Выключение защиты аккаунта отклонено: нет подтверждения риска.","Switching the account protection off was refused: no risk confirmation."],"VPN-OWN-333":["005-015-333","i","Память перебора восстановлена с флеша после перезагрузки или обрыва питания","The walk memory was restored from flash after a reboot or a power cut"],"VPN-OWN-334":["005-015-334","i","Сохранённая память перебора устарела и не продолжена","The saved walk memory is outdated and was not continued"],"VPN-OWN-335":["005-015-335","t","Файл памяти перебора на флеше повреждён и не использован","The walk memory file on flash is damaged and was not used"],"VPN-OWN-336":["005-015-336","t","Память перебора не записана на флеш (например, нет места)","The walk memory was not written to flash (for example, no space)"],"VPN-OWN-337":["005-015-337","i","Неудачи серверов перед обрывом WAN отменены","The server failures before the WAN outage were withdrawn"],"VPN-OWN-338":["005-015-338","i","Восстановленная память перебора состарена по настоящему перерыву питания","The restored walk memory was aged by the real power-off gap"],"VPN-OWN-354":["005-015-354","t","Демон модуля падает сразу после запуска","The module daemon crashes right after its start"],"VPN-OWN-355":["005-015-355","t","Сторож снова запустил службу модуля","The watchdog started the module service again"],"VPN-OWN-356":["005-015-356","t","Сервер OpenVPN выдал туннелю адрес внутри сети роутера","The OpenVPN server gave the tunnel an address inside a network of the router"],"VPN-OWN-357":["005-015-357","p","Устройство WAN не может быть локальным или прямым выходом","A WAN device cannot be a local or direct exit"],"VPN-OWN-360":["005-015-360","t","Вход OpenVPN на хост, где только что работал клиент GL, отложен.","An OpenVPN login to a host GL's client has just used is put off."],"VPN-OWN-361":["005-015-361","t","Отказ входа на хосте клиента GL - его живой сеанс, аккаунт без паузы.","A refused login at the host of GL's client - its live session, no account pause."],"VPN-OWN-362":["005-015-362","i","Оставшиеся туннели модуля удалены перед включением.","Tunnels of the module left from before were removed before the enable."],"VPN-OWN-363":["005-015-363","t","Блокировка установлена заново вслепую","The kill switch was installed again blindly"],"VPN-OWN-364":["005-015-364","i","Принятый процесс OpenVPN запущен с прежними параметрами","An adopted OpenVPN process runs with an older launch"],"VPN-OWN-365":["005-015-365","t","Процесс OpenVPN несущего туннеля исчез извне","The OpenVPN process of a carrying tunnel vanished from outside"],"VPN-OWN-366":["005-015-366","t","Включение «Свой VPN» отменено","Enabling «Own VPN» was cancelled"],"VPN-OWN-370":["005-015-370","t","Возврат в GL","Return to GL"],"VPN-OWN-371":["005-015-371","i","Возврат в GL ждал готовности сети роутера","The return to GL waited for the router's network"],"VPN-OWN-372":["005-015-372","i","Записи прежнего состояния семьи VPN GL","The records of the state before of GL's VPN family"],"VPN-OWN-373":["005-015-373","i","Подтолкнуто первое рукопожатие нового сервера WireGuard","The new WireGuard server's first handshake is kicked"],"VPN-OWN-374":["005-015-374","i","Включение «Свой VPN»","Enabling «Own VPN»"],"VPN-OWN-375":["005-015-375","i","Холодный WAN: интернет только что появился","Cold WAN: the internet has just come up"],"VPN-OWN-376":["005-015-376","i","Перезапуск туннеля WireGuard","A restart of a WireGuard tunnel"],"VPN-OWN-377":["005-015-377","i","После возврата в GL модуль следит за клиентами GL правил LAN.","After the return to GL the module watches the GL clients of the LAN rules."],"VPN-OWN-378":["005-015-378","i","Отказ входа OpenVPN после загрузки - старый сеанс: повтор хоста без паузы.","A refused OpenVPN login after the boot - the old session: the host again, no pause."],"VPN-OWN-380":["005-015-380","t","Переход прерван отключением питания; загрузка его обработала.","A transition was cut by a power loss; the boot handled it."],"VPN-OWN-381":["005-015-381","i","При загрузке убраны остатки недописанной записи на флеш.","At the boot the leftovers of an unfinished flash write were removed."],"VPN-OWN-382":["005-015-382","t","Журнал переходов на флеше не записан.","The transition journal on flash was not written."],"VPN-OWN-383":["005-015-383","p","Команда модуля отказана: аргумент нельзя передать оболочке; модуль работает дальше.","A module command was refused: an argument cannot go to the shell; the module goes on."],"VPN-OWN-384":["005-015-384","i","После передачи от GL ещё работал OpenVPN клиента GL - дождались или остановили.","After the hand-off from GL a GL OpenVPN client still ran - waited for or stopped."],"VPN-OWN-385":["005-015-385","i","Режим выключен: процесс модуля снял свою службу из procd (без ложного crash loop).","Mode off: the module process removed its service from procd (no false crash loop)."],"VPN-OWN-386":["005-015-386","i","Обрыв питания при включении до изменений в GL: GL поднимает свой VPN сам.","Power cut at the enable before GL was changed: GL brings its VPN up itself."],"VPN-OWN-387":["005-015-387","t","Блокировка загрузки не легла в nft - поставлена через iptables.","The boot block did not load in nft - set with iptables."],"VPN-OWN-388":["005-015-388","p","Флеш роутера только для чтения: модуль работает из памяти, настройки не сохраняются.","The router flash is read-only: the module runs from memory, settings are not saved."],"VPN-OWN-389":["005-015-389","p","Флеш только для чтения: возврат к GL, включение или сохранение не выполнены.","The flash is read-only: the return to GL, the enable or the save was not run."],"VPN-OWN-396":["005-015-396","i","Журналы модуля пишутся на USB-флешку роутера.","The module's logs are written to the router's USB stick."],"VPN-OWN-397":["005-015-397","t","USB-флешка с журналами пропала - запись как раньше.","The USB stick with the logs is gone - writing as before."],"VPN-OWN-398":["005-015-398","t","На USB-флешке мало места для журналов - запись как раньше.","Too little room on the USB stick - writing as before."],"VPN-OWN-399":["005-015-399","i","Выбрано «только флешка», но флешки нет - история только в RAM.","«Stick only» is set, but there is no stick - history in RAM only."],"VPN-OWN-400":["005-015-400","p","USB-накопитель не смонтирован или его файловая система не подходит.","The USB drive is not mounted or its file system does not fit."],"VPN-OWN-401":["005-015-401","t","USB-флешка смонтирована только для чтения - запись как раньше.","The USB stick is mounted read-only - writing as before."],"VPN-OWN-402":["005-015-402","t","Ошибки файловой системы USB-флешки (или она не была отключена).","File-system errors on the USB stick (or it was not unmounted)."],"VPN-OWN-403":["005-015-403","p","Ошибки ввода-вывода USB-флешки - флешка неисправна.","I/O errors of the USB stick - the stick is failing."],"VPN-OWN-404":["005-015-404","t","USB-порт сбрасывает флешку: не хватает питания или плохой контакт.","The USB port resets the stick: not enough power or a bad contact."],"VPN-OWN-405":["005-015-405","t","USB-флешка пишет слишком медленно - запись на неё остановлена.","The USB stick writes too slowly - writing to it stopped."],"VPN-OWN-406":["005-015-406","i","Вставлена другая USB-флешка - журналы продолжаются на ней.","Another USB stick is plugged in - the logs go on there."],"VPN-OWN-407":["005-015-407","i","Флешка NTFS через FUSE: медленно, лучше exFAT.","An NTFS stick through FUSE: slow, exFAT is better."],"VPN-OWN-408":["005-015-408","t","Внутренняя ошибка записи журналов на флешку - пропуск посчитан.","An internal error of the stick logs - the skip is counted."],"VPN-OWN-409":["005-015-409","t","Флешка для журналов выбрана, но не работает уже много часов.","The stick for the logs is chosen but has not worked for hours."],"VPN-OWN-410":["005-015-410","i","Сети роутера и путь каждой в режиме «Свой VPN»","The networks of the router and the path of each in «Own VPN» mode"],"VPN-OWN-411":["005-015-411","p","«Напрямую» для сети не сохранено","«Direct» for a network was not saved"],"VPN-OWN-412":["005-015-412","t","Настройки сетей GL не прочитаны","The GL network settings were not read"],"VPN-OWN-413":["005-015-413","p","Вставлена неизвестная USB-флешка - она не используется до решения владельца.","An unknown USB stick is plugged in - it is not used until the owner decides."],"VPN-OWN-414":["005-015-414","i","Выбор владельца о USB-флешке сохранён.","The owner's choice about the USB stick is saved."],"VPN-OWN-415":["005-015-415","p","Выбор о USB-флешке не сохранён.","The choice about the USB stick was not saved."],"VPN-OWN-426":["005-015-426","i","Аварийный комплект на флешке неполный или устарел.","The recovery kit on the stick is incomplete or old."],"VPN-OWN-427":["005-015-427","p","Аварийный комплект на флешке повреждён в обеих копиях.","The recovery kit on the stick is damaged in both copies."],"VPN-OWN-429":["005-015-429","p","Копия настроек не записана на флешку: в ней похожее на секрет.","A settings copy was not written to the stick: it looks secret."],"VPN-OWN-431":["005-015-431","i","Проверка USB-флешки после неправильного отключения (fsck).","A check of the USB stick after an improper unmount (fsck)."],"VPN-OWN-436":["005-015-436","i","Флешка подготовлена: разделы HSKIT (exFAT) и HSDATA (ext4).","The stick is prepared: partitions HSKIT (exFAT) and HSDATA (ext4)."],"VPN-OWN-437":["005-015-437","t","Подготовка флешки не удалась.","Preparing the stick failed."],"VPN-OWN-439":["005-015-439","i","Программа восстановления с флешки отработала.","The recovery program of the stick ran."],"VPN-OWN-440":["005-015-440","p","Восстановление с флешки отказано - ничего не изменено.","Recovery from the stick was refused - nothing was changed."],"VPN-OWN-442":["005-015-442","t","Одна из копий аварийного комплекта испорчена - вторая цела.","One copy of the recovery kit is damaged - the other is whole."],"VPN-OWN-460":["005-015-460","i","Возврат в GL","Return to GL"],"VPN-OWN-461":["005-015-461","p","Подготовка флешки не начата - на флешке ничего не изменено.","Preparing the stick did not start - nothing was changed."],"VPN-OWN-462":["005-015-462","i","Подготовка флешки начата.","Preparing the stick has started."],"VPN-OWN-463":["005-015-463","i","Создан ключ восстановления комплекта (закрытый - только под фразой).","The recovery key of the kit was created (private under the phrase)."],"VPN-OWN-464":["005-015-464","p","Значение входа OpenVPN без подтверждения риска не сохранено.","An OpenVPN login value without the risk confirmation was not saved."],"VPN-OWN-465":["005-015-465","i","Прошивка роутера изменилась и есть в списке совместимости.","The router firmware changed and is in the compatibility list."],"VPN-OWN-466":["005-015-466","p","Прошивка роутера не проверена для этой версии: «Свой VPN» не работает.","The router firmware is not verified for this version: «Own VPN» does not work."],"VPN-OWN-467":["005-015-467","i","Перед обновлением прошивки управление VPN вернулось GL.","Before the firmware upgrade VPN control went back to GL."],"VPN-OWN-468":["005-015-468","p","Перед обновлением прошивки возврат управления GL не завершился.","Before the firmware upgrade the return of control to GL did not finish."],"VPN-OWN-469":["005-015-469","i","Программы модуля нет: его сохранённая служба удалила себя.","The module program is gone: its kept service removed itself."],"VPN-OWN-480":["005-015-480","i","Прошивка роутера совместима с этой версией модуля «Свой VPN».","The router firmware is compatible with this «Own VPN» module version."],"VPN-OWN-491":["005-015-491","i","Интернет через «Свой VPN» после загрузки роутера восстановлен","The internet through «Own VPN» is back after the router boot"],"VPN-OWN-492":["005-015-492","i","USB-флешка с журналами снова работает.","The USB stick with the logs works again."],"VPN-OWN-493":["005-015-493","t","Сторож флешки отключил автосон USB у выбранной флешки.","The stick watchdog switched the USB autosuspend of the chosen stick off."],"VPN-OWN-494":["005-015-494","t","Сторож флешки: выбранная флешка перестала отвечать.","The stick watchdog: the chosen stick stopped answering."],"VPN-OWN-495":["005-015-495","i","Новости и сведения о версиях получены через VPN.","The news and the version information were fetched through the VPN."],"VPN-OWN-496":["005-015-496","t","Новости и проверка обновлений не получены.","The news and the update check were not fetched."],"VPN-OWN-497":["005-015-497","i","Вышла новая версия HomenS.AI Auto VPN.","A new version of HomenS.AI Auto VPN is out."],"VPN-OWN-520":["005-015-520","t","Качество туннеля плохое, но он жив (потери или задержка выше порога).","The tunnel quality is bad but it is alive (loss or latency above the threshold)."],"VPN-OWN-521":["005-015-521","i","Качество туннеля снова хорошее.","The tunnel quality is good again."],"VPN-OWN-522":["005-015-522","t","Плохое качество носителя засчитано как отказ: смена сервера по золотому правилу.","A bad carrier quality counted as a failure: a server change by the golden rule."],"VPN-OWN-523":["005-015-523","t","Туннель жив, но трафик почти не идёт (проверка скорости).","The tunnel is alive but almost no traffic passes (the speed check)."],"VPN-OWN-524":["005-015-524","i","Проверка скорости не дала вывода: виноват адрес проверки.","The speed check gave no verdict: the check address is to blame."],"VPN-OWN-525":["005-015-525","t","Сигнал отказа по качеству или скорости не засчитан: лимит в час.","A quality or speed failure signal was not counted: the hourly limit."],"VPN-OWN-526":["005-015-526","i","Сводка: уведомления Telegram, задержанные лимитом за час.","Summary: the Telegram notices held by the hourly limit."],"VPN-OWN-530":["005-015-530","i","Журнал состояний: писатель копии на флеш запущен.","The state journal: the writer of the flash copy started."],"VPN-OWN-531":["005-015-531","i","Журнал состояний: оборванный хвост после обрыва питания пропущен.","The state journal: a torn tail after a power cut was skipped."],"VPN-OWN-532":["005-015-532","t","Журнал состояний: бюджет записи на флеш за час исчерпан.","The state journal: the hourly flash write budget is reached."],"VPN-OWN-533":["005-015-533","t","Журнал состояний: копия отстала и пропустила записи.","The state journal: a copy fell behind and missed records."],"VPN-OWN-534":["005-015-534","t","Журнал состояний: запись на внутреннюю флеш не удалась.","The state journal: a write to the internal flash failed."],"VPN-OWN-535":["005-015-535","t","Журнал состояний: писатель копии на флеш завис и заменён.","The state journal: the flash copy writer hung and was replaced."],"VPN-OWN-536":["005-015-536","i","Износ флеш-памяти роутера достиг 70 % от оценочного ресурса.","The router flash wear reached 70 % of its estimated endurance."],"VPN-OWN-537":["005-015-537","p","Износ флеш-памяти роутера достиг 90 %: подготовьте замену.","The router flash wear reached 90 %: prepare a replacement."],"VPN-OWN-538":["005-015-538","i","На флеш-памяти роутера стало больше плохих блоков.","The router flash has more bad blocks."],"VPN-OWN-540":["005-015-540","i","Непрерывная проверка (решение владельца 30.11)","Continuous testing (the owner's decision 30.11)"],"VPN-OWN-541":["005-015-541","i","Непрерывная проверка остановлена (why)","The continuous testing stopped (why)"],"VPN-OWN-542":["005-015-542","i","Непрерывная проверка: сервер WireGuard ответил рукопожатием","Continuous testing: a WireGuard server answered the handshake"],"VPN-OWN-543":["005-015-543","i","Страж простоя (решение владельца 30.11, мост включён)","The outage guard (owner 30.11, the bridge on)"]},XS_FOLDED=11;
var activeTab='statistics';
function pageKeyNow(){return '';}
function showErrorCode(code){if(HVX&&HVX.showCode)HVX.showCode(code);}
function openHelpTopic(id){if(HVX&&HVX.help)HVX.help.open('t/'+id);}
var HVX=(function(){
var $=function(s,r){return (r||document).querySelector(s);},$$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));};
var store={get:function(k,d){try{var v=window.localStorage.getItem(k);return v===null?d:v;}catch(e){return d;}},set:function(k,v){try{window.localStorage.setItem(k,v);}catch(e){}}};
var LANG_KEY='homensai-vpn-language',THEME_KEY='homensai-vpn-theme',VIEW_KEY='homensai-vpn-view';
function t(ru,en){return locale==='en'?(en===undefined?ru:en):ru;}
var esc=function(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});};
var NODATA=function(){return t('нет данных','no data');};
var HV={inv:{settings:{},profiles:[],servers:[]},st:{},root:null,view:'simple',page:'home',tab:'ch',wiz:false,step:1,open:{},dirty:{},draft:null,
filters:{a:'all',d:'all'},all:false,evOpen:{},probeRows:null,speedRun:null,scan:null,busy:{},theme:'system',codeQ:'',codePage:0};
var V=null;
function VER(){
var st=HV.st||{},s=(HV.inv||{}).settings||{};
var okv=function(v){return typeof v==='string'&&/^[0-9A-Za-z.+~_-]{1,48}$/.test(v);};
var b=(st.system_readiness||{}).board||{},gl=s.platform!=='plain-openwrt'&&!(b.firmware==='unknown'&&b.board_name&&b.board_name!=='unknown');
var A='GL-MT3000 · Beryl AX',F='GL.iNet GL-MT6000 · Flint 2',model=s.detected_router_model==='mt3000'?'GL.iNet '+A:s.detected_router_model==='mt6000'?F:gl?
t('Роутер не сообщил свою модель','The router did not report its model')+((HV.inv||{}).error||!uiRouterAnswered(st)?t(' (нет ответа)',' (no answer)'):'')+'. '+t('Поддерживаются: ','Supported: ')+F+', GL.iNet '+A:'OpenWrt · '+(b.board_name||'…');
var okp=function(v){return typeof v==='string'&&/^[0-9]+\.[0-9]+\.[0-9]+-[0-9A-Za-z.]+-[0-9]{1,4}$/.test(v);};
return {app:okv(st.version)?st.version:HV_AGENT,pkg:okp(st.package)?st.package:HV_PACKAGE,pkgBuild:HV_PACKAGE,style:HV_STYLE,model:model,gl:gl,
detected:s.detected_router_model==='mt3000'||s.detected_router_model==='mt6000',plain:s.platform==='plain-openwrt',terms:TERMS_VERSION,mismatch:okv(st.version)&&st.version!==HV_AGENT};
}
function rpcBridgeLost(r){if(r&&r.code==='RPC-BRIDGE-UNCONFIRMED'){var e=new Error('RPC-BRIDGE-UNCONFIRMED');e.code='RPC-BRIDGE-UNCONFIRMED';throw e;}return r;}
var RPC_PATH={state:'auto'};
var RPC_READS={status:1,history:1,auto_live:1,statistics:1,inventory:1,events:1,priority_preview:1,preparation_preview:1,speed_live:1,advisor:1,
probe_targets:1,experiment:1,restore_info:1,boot_timeline:1,lane_stats:1,ownvpn_status:1,ownvpn_view:1};
function rpcAdminURL(){try{return typeof L!=='undefined'&&L&&typeof L.url==='function'?L.url('admin/ubus'):null;}catch(e){return null;}}
function rpcBaseNow(){try{return typeof rpc.getBaseURL==='function'?rpc.getBaseURL():null;}catch(e){return null;}}
function rpcErrText(e){return String((e&&(e.message||e))||'');}
function rpcPathError(e){var m=rpcErrText(e);
if(/failed with (error -?\d|ubus code)/i.test(m)&&!/SyntaxError|Unexpected token|JSON\.parse|not valid JSON/i.test(m))return false;
return /No related RPC reply|Unexpected token|SyntaxError|JSON\.parse|not valid JSON|HTTP error (30\d|404|405)/i.test(m);}
function rpcHtmlReply(e){return /Unexpected token '?<|<!DOCTYPE|<html|HTTP error 30\d/i.test(rpcErrText(e));}
function rpcUseAdmin(){var fb=rpcAdminURL();if(!fb||typeof rpc.setBaseURL!=='function')return false;
if(rpcBaseNow()===fb)return false;
rpc.setBaseURL(fb);RPC_PATH.state='switched';
try{var S=typeof L!=='undefined'&&L?(L.Session||L.session):null;if(S&&typeof S.setLocalData==='function')S.setLocalData('rpcBaseURL',fb);}catch(e){}
return true;}
function rpcCall(method,params){var f=rpc.declare({object:'homensai-vpn',reject:true,method:method,params:params||[],expect:{},nobatch:method==='advisor'});
function send(a){try{return Promise.resolve(f.apply(null,a));}catch(e){return Promise.reject(e);}}
return function(){var a=arguments,sent=rpcBaseNow();
return send(a).then(function(r){if(RPC_PATH.state==='closed')RPC_PATH.state=sent===rpcAdminURL()?'switched':'auto';return rpcBridgeLost(r);},function(e){
if(!rpcPathError(e))throw e;
var fb=rpcAdminURL();
if(!fb||typeof rpc.setBaseURL!=='function'){RPC_PATH.state='closed';throw e;}
if(sent===fb){RPC_PATH.state='closed';throw e;}
rpcUseAdmin();
if(!(RPC_READS[method]||rpcHtmlReply(e)))throw e;
var again=rpcBaseNow();
return send(a).then(rpcBridgeLost,function(e2){if(rpcPathError(e2)&&again===fb)RPC_PATH.state='closed';throw e2;});});};}
function codeOk(c){return typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c);}
var AUTO_RETIRED=true,AUTO_RETIRED_CODE='AUTO-RETIRED',AUTO_RETIRED_DB='VPN-INST-187',AUTO_RETIRED_NUM='005-003-187';
function autoRetiredText(){return t('Auto отключён в этой версии: VPN ведёт GL или «Свой VPN». Auto не запускается ни со страницы, ни по RPC, ни после возврата к GL.',
'Auto is off in this version: GL or «Own VPN» runs VPN. Auto is not started from the page, by RPC or after the return to GL.');}
function autoRetiredLine(){return AUTO_RETIRED_DB+' ('+AUTO_RETIRED_NUM+') — '+autoRetiredText();}
function autoRetiredHTML(cls){return '<p class="'+(cls||'small')+'" data-auto-retired="'+AUTO_RETIRED_DB+'"><a class="code" href="#" data-act="code" data-code="'+AUTO_RETIRED_CODE+'">'+AUTO_RETIRED_DB+'</a> (<span class="mono">'+AUTO_RETIRED_NUM+'</span>) — '+esc(autoRetiredText())+'</p>';}
function autoRetiredModal(){modal({title:t('Auto отключён','Auto is off'),body:autoRetiredHTML()+'<p class="small">'+t('VPN ведёт GL с его собственными настройками, либо включите «Свой VPN» переключателем режима. Остановить Auto, оставшийся от старой версии, по-прежнему можно.','GL runs VPN with its own settings, or enable «Own VPN» with the mode switch. An Auto left running by an older version can still be stopped.')+'</p>'});}
function snap(){
var st=HV.st||{},inv=HV.inv||{},now=statusNow(st);
var d=simpleHomeModel(st,inv,now),light=d.light;
var sel=manualSelectionModel(st,d.source,d.target,now);
var path=Object.assign({},d.path||{},{moving:!!d.moving});
return {st:st,inv:inv,s:inv.settings||{},now:now,d:d,light:light,control:d.control,op:d.operation,src:d.source,tgt:d.target,sel:sel,path:path,
manual:manualControlModel(st,now),runs:autoRuns(light),terms:termsAccepted(inv),monitor:monitorLightModel(st,inv,now,false)};
}
function roleProfile(role){return role==='primary'?V.src:V.tgt;}
function profileName(p){
if(!p)return NODATA();
var row=((HV.inv||{}).servers||[]).filter(function(r){return r&&r.profile===p.id;})[0];
return (row&&row.name)||p.name||p.router_name||p.id;
}
function chName(role){var p=roleProfile(role);return p?profileName(p):V.s.plan_source?NODATA():t('не выбран','not chosen');}
function roleName(role){return role==='primary'?t('Основной','Primary'):t('Резерв','Reserve');}
function ageText(sec){sec=Math.max(0,Math.round(sec));return sec<90?sec+' '+t('с','s'):sec<5400?Math.round(sec/60)+' '+t('мин','min'):Math.round(sec/3600)+' '+t('ч','h');}
function reading(role){
return readingOf(roleProfile(role),role==='primary'?'source':'target');
}
function readingOf(p,key){
if(!p)return V.s.plan_source?{lamp:'n',state:'stale',text:NODATA(),ms:null,ageText:NODATA(),why:''}:{lamp:'n',state:'none',text:t('канал не выбран','channel not chosen'),ms:null,ageText:t('выберите пару в Настройках','choose the pair in Settings'),why:''};
var h=profileHealth(p,V.now).state,tone=key?manualChannelTone(p,key,V.path,V.now,V.runs,V.st):{text:'',switching:false};
var stale=V.d.dataUnavailable||h==='unknown';
if(stale)return {lamp:'n',state:'stale',text:t('нет свежих данных','no fresh data'),ms:null,ageText:t('нет свежих данных','no fresh data'),why:tone.text};
var delay=channelDelayModel(p,V.st,V.now),ms=delay&&Number.isFinite(delay.rtt_ms)?Math.round(delay.rtt_ms):null;
var age=t('проверено '+ageText(V.now-p.time)+' назад','checked '+ageText(V.now-p.time)+' ago');
if(tone.switching&&V.d.moving)return {lamp:'y',state:'switching',text:t('переключение…','switching…'),ms:ms,ageText:age,why:tone.text};
if(h==='failed')return {lamp:'r',state:'bad',text:t('не отвечает','not responding')+(codeOk(p.code)?' · '+p.code:''),ms:null,ageText:age,why:tone.text,code:p.code};
if(h==='inactive')return {lamp:'r',state:'bad',text:t('туннель отключён','tunnel is off'),ms:null,ageText:age,why:tone.text};
if(h==='checking')return {lamp:'y',state:'checking',text:t('проверяется','checking'),ms:ms,ageText:age,why:tone.text};
return {lamp:'g',state:'ok',text:t('работает','works'),ms:ms,ageText:age,why:tone.text};
}
function statusProfileOf(p){
var rows=(V.st||{}).profiles||[];
return rows.filter(function(x){return x&&x.id===p.id;})[0]||(p.vendor_tunnel_id?rows.filter(function(x){return x&&x.vendor_tunnel_id===p.vendor_tunnel_id;})[0]:null)||null;
}
function joinedProfile(p){return Object.assign({},p,statusProfileOf(p)||{});}
function pairKeyOf(p){return V.src&&V.src.id===p.id?'source':V.tgt&&V.tgt.id===p.id?'target':null;}
function stateWord(x){return x.state==='bad'?t('не отвечает','not responding'):x.state==='stale'?t('нет свежих данных','no fresh data'):x.state==='checking'?t('проверяется','checking'):x.state==='switching'?t('переключается','switching'):t('не определён','not determined');}
function speedPauseNow(){
var p=V&&V.st&&V.st.speed_pause;
if(!p||p.active!==true||V.st.rpc_error||V.st.error)return null;
return {phase:p.phase,auto:p.auto_paused===true,monitor:p.monitor_paused===true};
}
function selectedRole(){var r=V.d.selectedRole;return r==='source'?'primary':r==='target'?'reserve':null;}
function autoOn(){return autoEnabled(V.light);}
function autoState(){
var l=V.light;return {lamp:{green:'g',yellow:'y',red:'r',off:'n'}[autoSignal(l)],text:autoStateText(l),sub:[l.title,l.hint,codeOk(l.code)?l.code:''].filter(Boolean).join(' · ')};
}
var FAIL_WINDOW=60;
function failAge(id){
var f=HV.failSeen;
if(!f||f.id!==id||!Number.isFinite(f.since)||V.now<f.since)f=HV.failSeen={id:id,since:V.now};
return V.now-f.since;
}
function routerSilence(){
var from=Math.max(HV.answerAt||0,HV.shownAt||0),wall=Date.now()/1000;
if(!from||wall-from<FAIL_WINDOW)return null;
return {age:wall-from,last:Number.isFinite(HV.answerAt)?t('последний ответ ','last answer ')+fmtTime(HV.answerAt):t('ответов роутера на этой странице ещё не было','no router answer on this page yet')};
}
function monitorDown(){var st=V.st||{};return !st.rpc_error&&typeof st.error==='string'&&monitorLightModel(st,V.inv,V.now,monitorStartedRecently(V.now)).key==='problem';}
function autoStopped(){
var l=V.light||{},ac=(V.st||{}).auto_control||{};
if(l.key==='off')return true;
return ac.requested==='off'&&ac.pair_phase==='STOPPED'&&!!(V.control&&V.control.fresh)&&!V.op&&l.key!=='switching';
}
function autoStuck(){
var l=V.light||{},st=V.st||{},ac=st.auto_control||{},ns=st.native_failover||{},ph=ac.pair_phase;
if(V.d.dataUnavailable||V.op||autoStopped()||!(V.control&&V.control.fresh)||V.control.paused||speedPauseNow()||ph==='STARTING'||ph==='STOPPING')return null;
var code=stuckReason()||(/^[A-Z][A-Z0-9-]{1,40}$/.test(ns.state||'')?ns.state:'');
if(l.stuck)return {why:t('ждёт дольше 3 мин','waiting for over 3 min'),code:code,hint:l.hint};
if(l.key!=='problem')return null;
var held=ph==='HELD'||['BLOCKED','STOPPED-ON-RESERVE','RELEASE-PENDING','TRIAL-REQUIRED','DEGRADED-ON-RESERVE'].indexOf(ns.state)>=0;
if(!held&&autoIndicator().key!=='stuck')return null;
var rec=typeof uiRecoveryModel==='function'&&uiRecoveryModel(st,V.now);
return {why:rec?t('нужно восстановление','recovery needed'):ns.state==='STOPPED-ON-RESERVE'?t('остановлен на резерве','stopped on the reserve'):ph==='HELD'||ns.state==='BLOCKED'?t('заблокирован','blocked'):t('нужно внимание','needs attention'),code:code,hint:l.hint};
}
function overall(){
var d=V.d,l=V.light||{},sr=selectedRole(),auto=autoOn()&&l.key!=='off',w=V.st.wan_diagnosis,sil=routerSilence();
var O=function(lamp,k,title,sub,icon){return {lamp:lamp,key:k,title:title,sub:sub,icon:icon||''};},CN=t('Текущий канал не отвечает','Current channel is not responding'),CK=t('Канал, по которому идёт трафик, проверяется.','The channel that carries traffic is being checked.');
if(monitorDown())return O('n','monitor-down',V.monitor.title,t('Роутер отвечает, но мониторинг не выдаёт данных ('+V.monitor.code+'), состояние каналов неизвестно. Нажмите «Восстановить мониторинг».','The router answers, but monitoring produces no data ('+V.monitor.code+'); channel state unknown. Press "Restore monitoring".'),'!');
if(sil)return O('n','silent',t('Роутер не отвечает','Router not answering'),sil.last+t(' · нет ответа уже '+ageText(sil.age)+', состояние каналов неизвестно. Проверьте питание и сеть роутера.',' · no answer for '+ageText(sil.age)+'; channel state unknown. Check the router power and network.'),'?');
if(speedPauseNow()&&!d.connectionLost)return O('g','speed',t('Интернет работает','Internet works'),t('Идёт тест скорости: Auto и фоновый мониторинг на паузе, VPN остаются подключёнными. Состояние вернётся само после теста.','Speed test running: Auto and background monitoring are paused; the VPNs stay connected. The state returns by itself after the test.'));
if(!d.dataUnavailable&&w&&typeof w==='object'&&w.code==='WAN-DOWN'&&observationFresh(w,V.now))return O('r','wan-down',t('Нет интернета','No internet'),t('Роутер сам проверил: у провайдера (WAN) нет интернета, VPN тут ни при чём. Auto не переключает каналы, пока WAN не вернётся.','The router checked itself: the provider (WAN) has no internet; this is not a VPN problem. Auto does not switch channels until the WAN is back.'),'✕');
if(d.dataUnavailable&&(d.connectionLost||!observationFresh(V.st,V.now)))return O('n','stale',t('Нет свежих данных','No fresh data'),d.connectionLost?t('Нет связи с роутером. Проверьте подключение и обновите страницу.','No connection to the router. Check the connection and reload the page.'):t('Роутер давно не присылал измерений, состояние каналов неизвестно. Нажмите «Проверить сейчас».','The router has not sent measurements for a while; channel state is unknown. Press "Check now".'),'?');
if(d.dataUnavailable)return O('n','stale',d.title||t('Нет свежих данных','No fresh data'),d.summary,'?');
var a=sr?reading(sr):null,o=sr?reading(sr==='primary'?'reserve':'primary'):null;
if(!a||a.state!=='bad')HV.failSeen=null;
var fb=V.st.fast_boot;
if(fb&&fb.state==='waiting-vpn'&&!autoStopped()&&autoIndicator().key!=='on'&&reading('primary').state!=='ok'&&reading('reserve').state!=='ok')return O('y','waiting-vpn',t('Ждём VPN','Waiting for the VPN'),t('Интернет только через VPN; пробуем все каналы','Internet only through the VPN; trying every channel'),'…');
var bothBad=a?a.state==='bad'&&o.state==='bad':!d.moving&&reading('primary').state==='bad'&&reading('reserve').state==='bad';
if(bothBad)return O('r','both-down',t('Нет интернета через VPN','No internet through the VPN'),t('Оба канала не отвечают. Откройте «Помощь → У меня пропал интернет».','Both channels fail. Open "Help → I have no internet".'),'✕');
var ph=autoPhase(),routeMove=d.moving||l.key==='switching'&&!(V.op==='starting'||V.op==='stopping'||ph==='STARTING'||ph==='STOPPING'||V.control&&V.control.paused);
if(routeMove)return O('y','moving',t('Переключение…','Switching…'),d.moving?d.summary:[l.title,l.hint].filter(Boolean).join(' · ')||d.summary);
if(d.state==='setup')return O('n','setup',d.title,d.summary,'?');
var other=sr?roleName(sr==='primary'?'reserve':'primary').toLowerCase():'';
var stuck=autoStuck();
if(a&&a.state==='bad'){
if(auto&&stuck)return O('r','current-down-stuck',CN,t('Auto не работает ('+stuck.why+(stuck.code?', '+stuck.code:'')+') и сам не переключит. Другой канал: '+stateWord(o)+'. Переключитесь вручную или откройте «Помощь → У меня пропал интернет».','Auto is not working ('+stuck.why+(stuck.code?', '+stuck.code:'')+') and will not switch by itself. The other channel: '+stateWord(o)+'. Switch manually or open "Help → I have no internet".'),'✕');
if(auto){
var age=failAge(roleProfile(sr).id);
if(age>=FAIL_WINDOW)return O('r','current-down-late',t('Нет интернета','No internet'),t('Текущий канал не отвечает уже '+ageText(age)+', Auto пока не переключил. Другой канал: '+stateWord(o)+'. Откройте «Помощь → У меня пропал интернет».','The current channel has not responded for '+ageText(age)+' and Auto has not switched yet. The other channel: '+stateWord(o)+'. Open "Help → I have no internet".'),'✕');
if(o.state==='ok')return O('y','current-down',CN,t('Auto переключит на '+other+' '+detectorPhrase(true)+'.','Auto will switch to the '+other+' '+detectorPhrase(false)+'.'));
return O('y','current-down',CN,t('Другой канал: '+stateWord(o)+'. Проверка не доказала, что интернета нет совсем. Нажмите «Проверить сейчас».','The other channel: '+stateWord(o)+'. The check has not proven that there is no internet at all. Press "Check now".'));
}
return O('r','current-down-off',CN,o.state==='ok'?t('Ручной режим (Auto выключен). Включите Auto или переключитесь вручную.','Manual mode (Auto is off). Turn Auto on or switch manually.'):t('Ручной режим (Auto выключен). Другой канал: '+stateWord(o)+'.','Manual mode (Auto is off). The other channel: '+stateWord(o)+'.'),'✕');
}
if(a&&a.state==='stale')return O('n','stale',t('Нет свежих данных','No fresh data'),t('Нет свежей проверки канала, по которому идёт трафик. Нажмите «Проверить сейчас».','No fresh check of the channel that carries traffic. Press "Check now".'),'?');
if(autoStopped()){
var via=a&&a.state==='ok'?sr:null,lp=l.key==='problem'&&l.title?' '+l.title+'.':'';
return O('n','auto-off',via?t('Auto выключен, интернет через '+(via==='primary'?'основной канал':'резерв'),'Auto is off, internet via the '+(via==='primary'?'primary':'reserve')):t('Auto выключен','Auto is off'),
(via?t('Трафик идёт через «'+chName(via)+'». ','Traffic uses "'+chName(via)+'". '):sr?CK+' ':t('Роутер ещё не сообщил, через какой канал идёт трафик. ','The router has not reported which channel carries traffic yet. '))+
t('Ручной режим: при сбое канала переключения не будет. Включите Auto, чтобы роутер переключал сам.','Manual mode: nothing switches if a channel fails. Turn Auto on to let the router switch by itself.')+lp,'○');
}
if(stuck){
var sv=a&&a.state==='ok'?sr:null,sh=stuck.hint?String(stuck.hint).replace(/\s*$/,'').replace(/([^.!?…])$/,'$1.')+' ':'';
return O('n','auto-stuck',t('Auto не работает: '+stuck.why+(sv?', интернет через '+(sv==='primary'?'основной канал':'резерв'):''),'Auto is not working: '+stuck.why+(sv?', internet via the '+(sv==='primary'?'primary':'reserve'):'')),
(sv?t('Трафик идёт через «'+chName(sv)+'». ','Traffic uses "'+chName(sv)+'". '):sr?CK+' ':t('Роутер не сообщил, через какой канал идёт трафик. ','The router has not reported which channel carries traffic. '))+sh+
t('Пока Auto не работает, при сбое канала переключения не будет.','While Auto is not working, nothing switches if a channel fails.')+(stuck.code?t(' Код: ',' Code: ')+stuck.code+'.':'')+
t(' Подробности — в строке Auto и в «События и ошибки».',' Details are in the Auto line and in "Events and errors".'),'⚠');
}
if(!sr||a.state!=='ok')return O('y','checking',t('Проверка канала','Checking the channel'),sr?CK:t('Рабочий канал уточняется.','The working channel is being confirmed.'));
var ai=autoIndicator(),autoWords=ai.key==='on'?t('Auto включён: при сбое переключит сам.','Auto is on: it switches by itself on a failure.'):ai.key==='off'?t('Ручной режим (Auto выключен): при сбое канала переключения не будет.','Manual mode (Auto is off): nothing switches if a channel fails.'):ai.key==='stuck'?t('Auto остановлен и сейчас не переключит: нужно восстановление.','Auto is stopped and will not switch now: recovery needed.'):ai.text+'.';
if(sr==='primary')return O('g','primary',t('Интернет работает','Internet works'),t('Трафик идёт через основной канал. ','Traffic uses the primary channel. ')+autoWords);
var back=V.s.recovery_return_policy==='healthy_primary'||V.s.recovery_return_policy==='priority_channel';
return O('g','reserve',t('Работает через резерв','Works via the reserve'),t('Интернет есть, но запаса нет, пока основной не вернётся. ','There is internet, but no spare channel until the primary is back. ')+(o.state==='ok'?t('Основной снова здоров — '+(back&&ai.key==='on'?'Auto вернёт трафик по правилам.':'вернуть можно вручную.'),'Primary is healthy again — '+(back&&ai.key==='on'?'Auto will return by the rules.':'return manually.')):o.state==='bad'?t('Основной не отвечает.','Primary is not responding.'):t('Основной: '+stateWord(o)+'.','Primary: '+stateWord(o)+'.'))+' '+autoWords);
}
function autoPhase(){return ((V.st||{}).auto_control||{}).pair_phase||null;}
function stuckReason(){
var ns=(V.st||{}).native_failover||{},l=V.light||{},out=[];
var add=function(x){if(typeof x==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(x)&&out.indexOf(x)<0)out.push(x);};
if(autoPhase()==='HELD')add('HELD');
if(['BLOCKED','RELEASE-PENDING','STOPPED-ON-RESERVE','DEGRADED-ON-RESERVE','TRIAL-REQUIRED','EXPIRED'].indexOf(ns.state)>=0)add(ns.state);
add(l.code);(Array.isArray(ns.blockers)?ns.blockers:[]).forEach(add);
return out.join(' · ');
}
function autoDetail(){
var ai=autoIndicator(),parts=[];
if(ai.key==='silent'||ai.key==='monitor-down')return ai.reason;
[ai.reason||''].concat(autoState().sub.split(' · ')).forEach(function(p){String(p).split(' · ').forEach(function(q){if(q&&parts.indexOf(q)<0)parts.push(q);});});
var br=(V.st||{}).boot_return;if(br&&typeof br.en==='string')parts.unshift(t(br.ru,br.en));
return parts.join(' · ');
}
function autoIndicator(){
var d=V.d,l=V.light||{},key=l.key,ph=autoPhase(),sr=selectedRole(),a=sr&&!d.dataUnavailable?reading(sr):null;
var A=function(lamp,k,text,icon){return {lamp:lamp,key:k,text:text,icon:icon||''};},sil=routerSilence();
if(monitorDown()){var m=A('r','monitor-down',t('Auto не работает: мониторинг остановлен','Auto not working: monitoring stopped'),'⚠');m.reason=V.monitor.title+' · '+V.monitor.code;return m;}
if(sil){var z=A('n','silent',t('Auto: роутер не отвечает','Auto: router not answering'),'?');z.reason=sil.last;return z;}
if(speedPauseNow()&&!d.connectionLost)return A('y','paused',t('Auto на паузе: тест скорости','Auto paused: speed test'));
if(l.stuck&&!d.dataUnavailable&&!V.op){var w=A('n','stuck-wait',t('Auto не работает: ждёт дольше 3 мин','Auto not working: waiting for over 3 min'),'⚠');w.reason=stuckReason();return w;}
if(d.dataUnavailable||l.stale||V.op==='unconfirmed')return A('n','stale',t('Auto: нет свежих данных','Auto: no fresh data'),'?');
if(V.op==='starting'||ph==='STARTING')return A('y','starting',t('Auto запускается','Auto is starting'));
if(V.op==='stopping'||ph==='STOPPING')return A('y','stopping',t('Auto выключается','Auto is stopping'));
if(V.control&&V.control.paused)return A('y','paused',t('Auto на паузе','Auto is paused'));
var on=autoOn();
if(key==='problem'&&l.code==='TUNNEL-DISCONNECTED'&&autoStopped()){var f=A('r','off',t('Ручной режим (Auto выключен)','Manual mode (Auto is off)'),'○');f.reason=[l.title,l.code].filter(Boolean).join(' · ');return f;}
if(key==='problem'&&!(on&&a&&a.state==='bad')){var x=A('r','stuck',t('Auto остановлен: нужно восстановление','Auto stopped: recovery needed'),'⚠');x.reason=stuckReason();return x;}
if(key==='off')return A('r','off',t('Ручной режим (Auto выключен)','Manual mode (Auto is off)'),'○');
if(on)return A('g','on',t('Auto включён','Auto is on'));
return A('n','pending',t('Состояние Auto подтверждается','Auto state is being confirmed'),'?');
}
function failureModel(){var m=(V&&V.s||{}).failure_model;return ['hmm','hmm-fast','consecutive'].indexOf(m)>=0?m:'hmm';}
function detectorPhrase(ru){
var m=failureModel(),s=(V&&V.s)||{},n=Number(s.recovery_failures)||3,or=Number.isInteger(s.hmm_or_failures)?s.hmm_or_failures:null;
if(m==='consecutive')return ru?'после '+n+' неудачных проверок подряд':'after '+n+' failed checks in a row';
var model=m==='hmm-fast'?(ru?'когда быстрая вероятностная модель (HMM) решит, что сбой не короткий':'when the fast probabilistic model (HMM) decides the outage is not a blip'):(ru?'когда вероятностная модель (HMM) решит, что сбой не короткий':'when the probabilistic model (HMM) decides the outage is not a blip');
return or?model+(ru?', или после '+or+' неудачных проверок подряд':', or after '+or+' failed checks in a row'):model;
}
function fmtTime(sec,withDay){
if(!Number.isFinite(sec))return '—';
var opt={timeZone:'Europe/Berlin',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false};
var day=function(x){return new Date(x*1000).toLocaleDateString('en-CA',{timeZone:'Europe/Berlin'});};
var dd=new Date(sec*1000).toLocaleDateString('ru-RU',{timeZone:'Europe/Berlin',day:'2-digit',month:'2-digit'});
return (withDay||day(sec)!==day(V?V.now:Date.now()/1000)?dd+' ':'')+new Date(sec*1000).toLocaleTimeString('ru-RU',opt);
}
var SWITCH_STATES=['APPLYING','WAIT-CLIENT','COMMITTED','RESTORING','ROLLED-BACK','RETURNED','STOPPED-ON-RESERVE','DEGRADED-ON-RESERVE'];
function eventRows(){
var rows=[];try{rows=journalRows(V.st,null,V.now)||[];}catch(e){rows=[];}
return rows.filter(function(r){return r&&Number.isFinite(r.time);}).sort(function(a,b){return b.time-a.time;});
}
function evKind(e){
var tr=savedTransition(e),def=journalDefinition(e);
var sw=tr.present?tr.changed&&!tr.reapply&&tr.outcome!=='refused':e.return_primary===true||SWITCH_STATES.indexOf(e.state)>=0;
var lvl=def.level||e.level;
if(!e.state&&!tr.present&&codeOk(e.code)&&typeof codeSeverity==='function'&&codeSeverity(e.code)==='low'&&e.level!=='error'&&e.level!=='warning')lvl=null;
return {sw:sw,done:tr.present?tr.completed&&['committed','restored'].indexOf(tr.outcome)>=0:['COMMITTED','ROLLED-BACK','RETURNED'].indexOf(e.state)>=0||e.return_primary===true,
problem:lvl==='error'||lvl==='warning'||e.level==='error'||e.level==='warning',mine:e.action_source==='manual',lamp:lvl==='error'||e.level==='error'?'r':lvl==='warning'||e.level==='warning'?'y':lvl==='ok'?'g':'n'};
}
var EVF={all:function(){return true;},switch:function(e){return evKind(e).sw;},problem:function(e){return evKind(e).problem;},mine:function(e){return evKind(e).mine;}};
function evKey(e){return e.key||e.time+':'+(e.state||'')+':'+(e.code||'');}
function evParts(e){var x='';try{x=journalMessage(e,V.st,true)||'';}catch(err){x=e.state||e.code||'';}return String(x).split(' · ');}
function evWhy(e){
var def=journalDefinition(e),m=def.meaning||def.message||['',''],rest=evParts(e).slice(1).filter(Boolean);
return t(m[1],m[0])+(rest.length?' '+rest.join(' · ')+'.':'');
}
function evText(e){return evParts(e)[0]+(e.action_source==='manual'?t(' (вы)',' (you)'):'');}
function fmtSpan(s){if(!Number.isFinite(s))return '—';if(s<60)return (Math.round(s*10)/10).toFixed(1).replace('.',locale==='en'?'.':',')+' '+t('с','s');var m=Math.round(s/60);return m<60?m+' '+t('мин','min'):Math.floor(m/60)+' '+t('ч','h')+' '+(m%60)+' '+t('мин','min');}
function lastSwitch(){return eventRows().filter(function(e){var k=evKind(e);return k.sw&&k.done;})[0]||null;}
function eventsHTML(n,filter,opts){
opts=opts||{};var list=eventRows().filter(EVF[filter||'all']).slice(0,n);
if(!list.length)return '<p class="mute">'+(V.d.dataUnavailable?t('Нет свежих данных','No fresh data'):t('Событий нет','No events'))+'</p>';
var op=function(e,i){var k=evKey(e);if(HV.evOpen[k]!==undefined)return HV.evOpen[k];return opts.open||(opts.openFirst&&i===0)||(opts.openSwitch&&evKind(e).sw);};
return '<ul class="evl">'+list.map(function(e,i){var k=evKind(e),code=codeOk(e.code)&&e.code!=='OK'?e.code:'';
return '<li><div class="ev-h" data-act="evx" data-k="'+esc(evKey(e))+'" role="button" tabindex="0" aria-expanded="'+(op(e,i)?'true':'false')+'"><span class="tm">'+fmtTime(e.time)+'</span><i class="lamp '+k.lamp+' mt4"></i><span class="tx">'+esc(evText(e))+(code?' <a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a>':'')+'</span></div><div class="ev-why"'+(op(e,i)?'':' hidden')+'>'+t('Почему: ','Why: ')+esc(evWhy(e))+'</div></li>';}).join('')+'</ul>';
}
function filtersHTML(cur,id){return '<div class="filters" role="group" data-filters="'+id+'">'+[['all',t('Все','All')],['switch',t('Переходы','Switches')],['problem',t('Проблемы','Problems')],['mine',t('Мои действия','My actions')]].map(function(f){return '<button data-act="filter" data-f="'+f[0]+'" data-id="'+id+'" aria-pressed="'+(cur===f[0])+'">'+f[1]+'</button>';}).join('')+'</div>';}
function routeSegments(){var r=((V.st.accounting||{}).reliability||{}).route_history||{};return Array.isArray(r.segments)?r.segments:[];}
function sumKinds(kinds,from,to){return segmentSeconds(routeSegments(),kinds,from,to);}
function segmentSeconds(segments,kinds,from,to){var s=0;segments.forEach(function(g){if(!g||kinds.indexOf(g.kind)<0||!Number.isFinite(g.start))return;var a=Math.max(g.start,from),b=Math.min(Number.isFinite(g.end)?g.end:to,to);if(b>a)s+=b-a;});return s;}
function routeShare(segments,from,to){
var selected=segmentSeconds(segments,['source','target'],from,to),known=segmentSeconds(segments,['source','target','switching','down','blocked'],from,to);
return {selected:selected,known:known,unknown:segmentSeconds(segments,['unknown'],from,to),window:to-from,share:known>0?selected/known:null,coverage:to>from?known/(to-from):null};
}
function episodes(){try{return switchTimeline(eventRows().slice().reverse());}catch(e){return [];}}
function stats(){
var now=V.now,from=now-86400,eps=episodes().filter(function(e){return e.kind!=='recovery';});
var share=routeShare(routeSegments(),from,now),known=share.known,pct=function(x,d){return num((Math.floor(x*Math.pow(10,d+2))/Math.pow(10,d)).toFixed(d));};
var det=eps.map(function(e){return e.detect;}).filter(Number.isFinite),avg=function(a){return a.length?a.reduce(function(x,y){return x+y;},0)/a.length:null;};
var timing=V.st.switch_timing||{},sw24=eps.filter(function(e){return Number.isFinite(e.reserve)&&e.reserve>=from;}).length;
var onRes=sumKinds(['target'],from,now),num=function(x){return String(x).replace('.',locale==='en'?'.':',');};
return {avail24:known>0?pct(share.share,1)+' %':NODATA(),cover24:known>0?pct(share.coverage,share.coverage<0.01?2:1)+' %':null,sw24:V.d.dataUnavailable&&!eps.length?NODATA():String(sw24),
swAvg:Number.isFinite(timing.avg_seconds)?fmtSpan(timing.avg_seconds):NODATA(),detect:avg(det)!=null?fmtSpan(avg(det)):NODATA(),
onRes:routeSegments().length?ageText(onRes):NODATA(),eps:eps};
}
function statsTiles(){var s=stats();return '<div class="tiles"><div class="tile" title="'+esc(t('Доля наблюдаемого времени, когда трафик шёл по выбранному VPN-маршруту. Это не здоровье канала: выбранный, но отказавший канал тоже считается. Ненаблюдаемое время не учитывается.','Share of the observed time in which traffic took the selected VPN route. This is not channel health: a selected but failing channel counts too. Unobserved time is not counted.'))+'"><b>'+esc(s.avail24)+'</b><span>'+t('маршрут через VPN выбран, 24 ч','VPN route selected, 24 h')+(s.cover24?' · '+t('наблюдалось ','observed ')+esc(s.cover24)+t(' суток',' of the day'):'')+'</span></div><div class="tile"><b>'+esc(s.sw24)+'</b><span>'+t('переходов за 24 ч','switches 24 h')+'</span></div><div class="tile"><b>'+esc(s.swAvg)+'</b><span>'+t('среднее переключение','avg switch time')+'</span></div><div class="tile"><b>'+esc(s.detect)+'</b><span>'+t('обнаружение сбоя','failure detection')+'</span></div><div class="tile"><b>'+esc(s.onRes)+'</b><span>'+t('на резерве за 24 ч','on reserve 24 h')+'</span></div></div>';}
function latencyChart(){
var W=640,H=170,P=28,now=V.now,start=now-6*3600,rows=[];
try{rows=latencyHistoryRows(V.st,V.inv,now).filter(function(r){return r[0]>=start;});}catch(e){rows=[];}
if(rows.length<2)return '<p class="mute">'+t('Данных пока нет: роутер ещё не накопил историю отклика за 6 часов.','No data yet: the router has no 6-hour response history.')+'</p>';
var max=0;rows.forEach(function(r){[1,2].forEach(function(i){if(r[i]!=null&&r[i]>max)max=r[i];});});max=Math.max(30,Math.ceil(max/30)*30);
var x=function(ts){return P+(ts-start)/(now-start)*(W-P-6);},y=function(v){return H-20-(v/max)*(H-34);};
var path=function(i){var d='',pen=false,prev=null;rows.forEach(function(r){var v=r[i];if(v==null||(prev!=null&&r[0]-prev>900)){pen=false;}if(v==null){prev=null;return;}d+=(pen?'L':'M')+x(r[0]).toFixed(1)+' '+y(v).toFixed(1)+' ';pen=true;prev=r[0];});return d;};
var gaps='',outage=null;rows.forEach(function(r){if(r[5]==='down'||r[5]==='blocked'){gaps+='<rect class="gap" x="'+(x(r[0])-4).toFixed(1)+'" y="10" width="8" height="'+(H-30)+'"/>';outage=outage||r[0];}});
var grid=[0,max/3,2*max/3,max].map(function(v){v=Math.round(v);return '<line class="axis" x1="'+P+'" x2="'+W+'" y1="'+y(v)+'" y2="'+y(v)+'"/><text x="2" y="'+(y(v)+3)+'">'+v+'</text>';}).join('');
var lab=['−6 '+t('ч','h'),'−4 '+t('ч','h'),'−2 '+t('ч','h'),t('сейчас','now')].map(function(l,i){return '<text x="'+(P+i*(W-P-30)/3)+'" y="'+(H-4)+'">'+l+'</text>';}).join('');
return '<svg class="chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+t('Отклик двух каналов за 6 часов, мс','Response of both channels over 6 hours, ms')+'">'+gaps+grid+lab+'<path class="lr" d="'+path(2)+'"/><path class="lp" d="'+path(1)+'"/></svg><div class="legend"><span><i></i>'+t('основной, мс','primary, ms')+'</span><span><i class="r"></i>'+t('резерв, мс','reserve, ms')+'</span>'+(outage?'<span>▮ '+t('провал','outage')+' '+fmtTime(outage).slice(-8,-3)+'</span>':'')+'</div>';
}
function trafficChart(){
var acc=V.st.accounting||{},days=acc.days||{},wan=(acc.wan||{}).days||{},keys=Object.keys(days).filter(function(k){return /^\d{4}-\d{2}-\d{2}$/.test(k);}).sort().slice(-3);
if(!keys.length)return '<p class="mute">'+t('Нет данных о трафике.','No traffic data.')+'</p>';
var gb=function(r){return r&&r.observed!==false&&Number.isFinite(r.rx)?((r.rx||0)+(r.tx||0))/1e9:null;};
var vals=keys.map(function(k){return [k,gb(days[k]),gb(wan[k])];}),max=Math.max.apply(null,vals.map(function(v){return Math.max(v[1]||0,v[2]||0);}).concat([0.1])),W=320,H=120,sc=(H-34)/max;
var month=function(m){var s=0,ok=false;Object.keys(days).forEach(function(k){if(k.slice(0,7)===m){var v=gb(days[k]);if(v!=null){s+=v;ok=true;}}});return ok?s:null;};
var cur=keys[keys.length-1].slice(0,7),f=function(v){return v==null?t('неизвестно','unknown'):(Math.round(v*10)/10).toFixed(1).replace('.',locale==='en'?'.':',')+' '+t('ГБ','GB');};
return '<svg class="chart mw420" viewBox="0 0 '+W+' '+H+'">'+vals.map(function(r,i){var h=(r[1]||0)*sc,h2=(r[2]||0)*sc;return '<rect class="bar" x="'+(30+i*90)+'" y="'+(H-20-h)+'" width="34" height="'+h+'"/><rect class="bar2" x="'+(66+i*90)+'" y="'+(H-20-h2)+'" width="14" height="'+h2+'"/><text x="'+(32+i*90)+'" y="'+(H-6)+'">'+esc(r[0].slice(8,10)+'.'+r[0].slice(5,7)+' · '+(r[1]==null?'—':f(r[1])))+'</text>';}).join('')+'</svg><div class="legend"><span>▮ VPN</span><span class="cwan">▮ '+t('напрямую через WAN','direct via WAN')+'</span><span>'+t('Этот месяц: ','This month: ')+f(month(cur))+'</span></div>';
}
function switchTimesTable(){
var eps=episodes().slice(-5).reverse(),s=stats();
if(!eps.length)return '<p class="mute">'+t('Переключений в сохранённой истории нет.','No switches in the retained history.')+'</p>';
var sp=fmtSpan,kind={auto:t('Сбой → резерв','Failure → reserve'),manual:t('Ручное','Manual'),test:t('Тест','Test'),unknown:t('Переход','Switch'),recovery:t('Восстановление','Recovery')};
return '<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl"><thead><tr><th>'+t('Когда','When')+'</th><th>'+t('Тип','Type')+'</th><th class="num">'+t('Обнаружение','Detection')+'</th><th class="num">'+t('Переключение','Switch')+'</th><th class="num">'+t('На резерве','On reserve')+'</th><th class="num">'+t('Возврат','Return')+'</th></tr></thead><tbody>'+
eps.map(function(e){return '<tr><td>'+fmtTime(e.time).slice(0,-3)+'</td><td>'+esc(kind[e.kind]||kind.unknown)+'</td><td class="num">'+sp(e.detect)+'</td><td class="num">'+sp(e.switching)+'</td><td class="num">'+sp(e.onReserve)+'</td><td class="num">'+sp(e.returning)+'</td></tr>';}).join('')+
'</tbody><tfoot><tr><td colspan="2"><b>'+t('Среднее роутера','Router average')+'</b></td><td class="num">'+esc(s.detect)+'</td><td class="num">'+esc(s.swAvg)+'</td><td></td><td class="num">—</td></tr></tfoot></table></div>';
}
var SRV={n:'homensai-vpn.srv321',m:0,p:0,f:0};
function srvMod(){if(!SRV.m&&!SRV.p&&Date.now()-SRV.f>3e4)SRV.p=L.require(SRV.n).then(function(m){SRV.m=m.create({t:t,esc:esc,V:function(){return V;},roleProfile:roleProfile,endpointText:endpointText,countryName:countryName,fmtTime:fmtTime,codeOk:codeOk});paintLive();},function(){SRV.p=0;SRV.f=Date.now();});return SRV.m;}
function serversHTML(r){var m=srvMod();return m?m.servers(r):'<p class="small mute">'+t('Загрузка…','Loading…')+'</p>';}
var READY_LABELS={'PYTHON-39-MINIMUM':'Python 3.9+','DEPENDENCY-UBUS':'ubus','DEPENDENCY-UCI':'uci','DEPENDENCY-LUA':'Lua','DEPENDENCY-IP':'ip','RPC-PLUGIN':['Модуль rpcd','rpcd plugin'],'CA-BUNDLE':['Сертификаты','Certificates'],'CONFIG-STORAGE-FREE':['Хранилище настроек','Settings storage']};
function readinessHTML(own){
var m=readinessModel(V.st,V.now),v=VER(),b=m.board||{},items=[];
items.push(v.gl?[v.detected?'g':'y',t('Модель','Model'),v.model+(b.firmware?' · '+t('прошивка GL.iNet ','GL.iNet firmware ')+b.firmware:'')+(v.detected?'':' · '+t('модель не определена роутером','model not detected by the router'))]:v.plain?['y',t('Модель','Model'),v.model+' · '+t('только мониторинг, не проверено на настоящем роутере','monitoring only, not tested on a real router'),['PLAIN-OPENWRT-MONITOR-ONLY']]:['r',t('Модель','Model'),v.model,['PLAIN-OPENWRT-NOT-SUPPORTED']]);
var GROUP=['DEPENDENCY-UBUS','DEPENDENCY-UCI','DEPENDENCY-IP','DEPENDENCY-LUA','RPC-PLUGIN'],rows=[],grp=null;
(m.checks||[]).forEach(function(c){if(GROUP.indexOf(c.code)>=0){if(!grp){grp={code:'',state:'pass',stale:false,codes:[]};rows.push(grp);}grp.codes.push(c);if(c.state!=='pass'&&grp.state==='pass'||c.state==='fail')grp.state=c.state;grp.stale=grp.stale||!!c.stale;}else rows.push(c);});
rows.forEach(function(c){var l=READY_LABELS[c.code],name=c.codes?'ubus · uci · ip · Lua · rpcd':Array.isArray(l)?t(l[0],l[1]):l||c.code,bad=c.codes?c.codes.filter(function(x){return x.state!=='pass';}).map(function(x){return x.code;}).join(', '):c.code;
items.push([c.state==='pass'?(c.stale?'y':'g'):c.state==='fail'?'r':'y',name,(c.state==='pass'?t('есть','present'):c.state==='fail'?t('нет или повреждено','missing or broken'):c.state)+(c.stale&&m.age!=null?' · '+t('отчёт ','report ')+ageText(m.age)+t(' назад',' ago'):''),c.state!=='pass'?bad.split(', ').filter(Boolean):[]]);});
if(!(m.checks||[]).length)items.push(['n',t('Проверки роутера','Router checks'),t('нет свежих данных','no fresh data')]);
var prep=(V.st.system_readiness||{}).preparation;
if(!own&&prep&&typeof prep==='object')items.push([prep.state==='ready'||prep.ready===true?'g':'y',t('Подготовка роутера для Auto (аппаратное ускорение сети)','Router preparation for Auto (network hardware acceleration)'),prep.ready===true||prep.state==='ready'?t('выполнена, исходные значения сохранены','done, original values saved'):
AUTO_RETIRED?t('не выполнена: нужна только для Auto, а Auto отключён в этой версии ('+AUTO_RETIRED_DB+')','not done: needed only for Auto, and Auto is off in this version ('+AUTO_RETIRED_DB+')'):t('требуется при запуске Auto (кнопка Auto выполнит её сама)','needed at Auto start (the Auto button does it itself)')]);
if(!own&&V.s.detected_router_model==='mt6000')items.push(['y',t('Непрерывный режим на этой модели','Continuous mode on this model'),t('GL-MT6000 ещё не прошёл отдельную приёмку непрерывного Auto; проверено на GL-MT3000 с прошивкой 4.11.0','GL-MT6000 has not yet passed the separate continuous-Auto acceptance; tested on GL-MT3000 with firmware 4.11.0')]);
var codeLinks=function(list){return (list||[]).map(function(c){return codeOk(c)?'<a class="code" href="#" data-act="code" data-code="'+esc(c)+'">'+esc(c)+'</a>':esc(c);}).join(' ');};
return '<ul class="evl">'+items.map(function(i){return '<li class="row nwtop"><i class="lamp '+i[0]+' mt4"></i><div><b>'+esc(i[1])+'</b><div class="small mute">'+esc(i[2])+(i[3]&&i[3].length?' · '+codeLinks(i[3]):'')+'</div></div></li>';}).join('')+'</ul>';
}
function liveLogHTML(){
var rows=eventRows().slice(0,Math.min(40,Number(V.s.live_log_limit)||40));
if(!rows.length)return '<div class="log" aria-label="'+t('Живой журнал','Live log')+'">'+esc(t('нет данных','no data'))+'</div>';
return '<div class="log" aria-label="'+t('Живой журнал','Live log')+'">'+rows.map(function(e){var k=evKind(e);return '<span class="'+(k.lamp==='r'?'e':k.lamp==='y'?'w':'o')+'">'+esc(fmtTime(e.time,true)+' '+(e.state||'')+'  '+evText(e))+'</span>';}).join('\n')+'</div>';
}
function monText(){var m=V.monitor;return m.title+(m.key==='ok'?' · '+t('проверка каждые ','check every ')+(Number(((V.st.probe_policy||{}).effective_interval))||Number(V.s.interval)||10)+' '+t('с','s'):(m.code?' · '+m.code:''));}
function monLamp(){return {green:'g',yellow:'y',red:'r'}[V.monitor.lamp]||'n';}
function toast(msg){if(HV.testToast)return HV.testToast(msg);var old=$('.toast',HV.root);if(old)old.remove();var d=document.createElement('div');d.className='toast';d.setAttribute('role','status');d.textContent=msg;HV.root.appendChild(d);setTimeout(function(){d.remove();},4200);}
function modal(o){
if(HV.testModal)return HV.testModal(o);
var bg=document.createElement('div');bg.className='modal-bg';
bg.innerHTML='<div class="modal'+(o.wide?' wide':'')+'" role="dialog" aria-modal="true" aria-labelledby="mt"><h2 id="mt">'+o.title+'</h2><div class="mb">'+(o.body||'')+'</div><div class="acts"></div></div>';
if(o.node)$('.mb',bg).appendChild(o.node);
var acts=$('.acts',bg);
function close(){bg.remove();document.removeEventListener('keydown',key);if(o.onClose)o.onClose();}
bg._drop=function(){bg.remove();document.removeEventListener('keydown',key);};
function key(e){if(e.key==='Escape')close();}
(o.buttons||[{t:t('Закрыть','Close')}]).forEach(function(b){var x=document.createElement('button');x.className='btn '+(b.cls||'');x.innerHTML=b.t;if(b.id)x.id=b.id;if(b.disabled)x.disabled=true;
x.onclick=function(){if(b.keep&&b.fn){b.fn(bg);return;}close();if(b.fn)b.fn(bg);};acts.appendChild(x);});
bg.addEventListener('click',function(e){if(e.target===bg)close();});
document.addEventListener('keydown',key);
HV.root.appendChild(bg);var f=$('button:not([disabled]),input',bg);if(f)f.focus();if(o.onOpen)o.onOpen(bg);return bg;
}
function codeNotice(code,extra){
return '<p>'+(codeOk(code)?codeFull(code):'<a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a>')+(extra?' · '+esc(extra):'')+'</p><div class="small" data-code-hint="'+esc(code)+'">'+codeHint(code)+'</div>';
}
function codeHint(code){var r=errorRow(code);return r&&r[6]?esc(t(r[7],r[6])):'';}
function failModal(title,code,extra){modal({title:title,body:codeNotice(code,extra)});}
function errorRow(code){if(typeof ERROR_ROWS==='undefined'||typeof code!=='string')return null;var r=ERROR_ROWS.filter(function(x){return x[0]===code;})[0];if(r)return r;if(!codeOk(code))return null;if(typeof errorFamilyOf==='function'){var f=errorFamilyOf(code);if(f)r=[code].concat(f.slice(1));}return r||null;}
function refreshSoon(){if(HV.refresh)HV.refresh();}
function termsText(){
var pts=(typeof TERMS_POINTS!=='undefined'?TERMS_POINTS:[]).map(function(p){return '<p><b>'+esc(t(p.h[1],p.h[0]))+'</b> '+esc(t(p.t[1],p.t[0]))+'</p>';}).join('');
return '<p><b>'+t('HomenS.AI Auto VPN — экспериментальное ПО.','HomenS.AI Auto VPN is experimental software.')+'</b> '+t('Версия условий ','Terms version ')+esc(TERMS_VERSION)+'.</p>'+pts+
'<details><summary>'+t('Полный текст условий и лицензии','Full terms and licence text')+'</summary><pre class="prewrap">'+esc(t(TERMS_FULL_RU,TERMS_FULL_EN))+'</pre></details>';
}
function termsChecks(prefix){return (typeof TERMS_CHECKS!=='undefined'?TERMS_CHECKS:[]).map(function(c,i){return '<label class="row rowtop10"><input type="checkbox" class="'+prefix+'acc mt4" id="'+prefix+'acc'+i+'"> <span>'+esc(t(c[1],c[0]))+'</span></label>';}).join('');}
function acceptTerms(){
if(HV.busy.terms)return Promise.reject(new Error('busy'));HV.busy.terms=true;
return rpcCall('terms_accept',['version'])(TERMS_VERSION).then(function(r){
if(!(r&&r.saved===true)){failModal(t('Условия не сохранены','Terms not saved'),codeOk(r&&r.code)?r.code:'TERMS-SAVE-FAILED');throw new Error('refused');}
return reloadInventory();
},function(e){failModal(t('Условия не сохранены','Terms not saved'),'TERMS-SAVE-UNCONFIRMED');throw e;}).finally(function(){HV.busy.terms=false;});
}
function termsModal(onAccept,btnLabel){
modal({title:t('Условия использования','Terms of use'),
body:'<div class="terms-box">'+termsText()+'</div>'+termsChecks('t')+'<p class="tiny mute">'+t('Галочки не ставятся автоматически. Принятие сохраняется на роутере.','The boxes are never pre-ticked. Acceptance is stored on the router.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:btnLabel||(AUTO_RETIRED?t('Принять условия','Accept the terms'):t('Принять и включить Auto','Accept and turn Auto on')),cls:'pri',id:'tbtn',disabled:true,fn:function(){acceptTerms().then(function(){if(onAccept)onAccept();}).catch(function(){});}}],
onOpen:function(bg){var b=$('#tbtn',bg),cs=$$('.tacc',bg);cs.forEach(function(c){c.onchange=function(){b.disabled=!cs.every(function(x){return x.checked;});};});}});
}
function toggleAuto(){
V=snap();var op=V.op,stop=V.d.actionStop||autoStartPending;
if(autoStopBusy||op==='stopping')return;
if(stop)return stopAuto();
if(ovAutoOff())return;
if(AUTO_RETIRED)return autoRetiredModal();
if(op||autoRequestBusy)return;
if(HV.inv.error)return failModal(t('Настройки роутера не прочитаны','Router settings were not read'),'RPC-INVENTORY-UNAVAILABLE');
if(V.monitor.key!=='ok')return modal({title:t('Сначала нужен работающий мониторинг','Monitoring must run first'),body:'<p><b>'+esc(V.monitor.title)+'</b></p><p class="small">'+esc(V.monitor.hint||'')+'</p>'+(V.monitor.code?codeNotice(V.monitor.code):''),
buttons:[{t:t('Закрыть','Close'),cls:'ghost'}].concat(V.monitor.maintenance?[]:[{t:t('Восстановить мониторинг','Restore monitoring'),cls:'pri',fn:restoreMonitor}])});
if(V.monitor.serviceOff)return modal({title:t('Служба Auto выключена','The Auto service is switched off'),body:'<p class="small">'+esc(monitorServiceOffText())+'</p>'+codeNotice('SERVICE-AUTO-OFF'),
buttons:[{t:t('Закрыть','Close'),cls:'ghost'},{t:t('Включить службу Auto','Switch the Auto service on'),cls:'pri',fn:restoreMonitor}]});
if(!V.terms)return termsModal(function(){refreshNow().then(function(){autoCommand(false);});});
autoCommand(false);
}
function stopAuto(){
var where=selectedRole();
modal({title:t('Выключить Auto?','Turn Auto off?'),body:'<p>'+(where?t('Трафик останется на текущем канале ('+esc(chName(where))+'). ','Traffic stays on the current channel ('+esc(chName(where))+'). '):'')+t('При сбое автоматического перехода не будет. Включить снова можно в любой момент.','There will be no automatic switch on a failure. You can turn it on again at any time.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Выключить Auto','Turn Auto off'),cls:'danger',fn:function(){autoCommand(true);}}]});
}
function autoCommand(stop){
V=snap();var st=HV.st,intent=st.auto_control||{},rev=intent.control_revision,op=V.op;
if(autoStopBusy||op==='stopping')return;
if(!stop&&AUTO_RETIRED){autoRetiredModal();return;}
if(!stop&&(op||autoRequestBusy))return;
if(!stop&&(typeof rev!=='string'||!/^[0-9a-f]{32}$/.test(rev))){failModal(t('Auto не запущен','Auto did not start'),'CONTROL-REVISION-STALE');refreshNow();return;}
var command={sequence:++autoCommandSequence,stop:stop,baseline:intent.requested_at||0,acknowledged:false,t0:Date.now(),tick:autoClockTick()};
autoCommandPending=command;autoCommandUnconfirmed=null;autoObservedOperation=null;
if(stop){autoStopBusy=true;autoRequestBusy=false;autoStartPending=false;}else{autoRequestBusy=true;autoStartPending=true;}
paintLive();toast(t('Запрос отправлен. Ждём подтверждения роутера…','Request sent. Waiting for the router…'));
var call=stop?rpcCall('native_stop',['request_source']):rpcCall('native_start',['control_revision','request_source']);
return (stop?call('manual'):call(rev,'manual')).then(function(result){
if(autoCommandSequence!==command.sequence)return;
if(autoCommandPending===command){if(autoRequestAcknowledged(result,stop))command.acknowledged=true;else autoCommandPending=null;}
if(!stop&&result&&result.accepted===false&&(result.code==='CONTROL-REVISION-STALE'||Array.isArray(result.blockers)&&result.blockers.indexOf('CONTROL-REVISION-STALE')>=0)){failModal(t('Auto не запущен','Auto did not start'),'CONTROL-REVISION-STALE',t('состояние роутера обновилось, нажмите ещё раз','the router state changed, press again'));return;}
if(result&&typeof result.code==='string'&&/^[A-Z][A-Z0-9-]{2,95}$/.test(result.code)&&(result.accepted===false||result.queued===false))failModal(stop?t('Auto не выключен','Auto not turned off'):t('Auto не запущен','Auto did not start'),result.code,result.settings_unverified?t('настройки роутера не прочитаны','router settings could not be read'):'');
else if(result&&result.accepted===false)startRefused(result.blockers);
else if(!autoRequestAcknowledged(result,stop))failModal(t('Команда не подтверждена','Command not confirmed'),'AUTO-CONTROL-UNVERIFIED');
}).catch(function(){if(autoCommandSequence!==command.sequence)return;if(autoCommandPending===command)autoCommandPending=null;command.lost=true;
}).finally(function(){if(autoCommandSequence!==command.sequence)return;if(stop)autoStopBusy=false;else{autoRequestBusy=false;autoStartPending=false;}var r=refreshNow();if(command.lost)Promise.resolve(r).then(function(){autoLost(command);});});
}
function startRefused(b){modal({title:t('Auto не запустился','Auto did not start'),body:codeNotice('AUTO-START-REFUSED')+'<ul class="small">'+(b||[]).filter(codeOk).map(function(c){return '<li><a class="code" href="#" data-act="code" data-code="'+esc(c)+'">'+esc(c)+'</a> · '+esc(autoBlockerText(c))+'</li>';}).join('')+'</ul>'});}
function autoLost(c){
if(autoCommandSequence!==c.sequence)return;V=snap();
var intent=HV.st.auto_control||{},m=autoControlModel(HV.st,V.now),B=((HV.st.native_failover||{}).blockers||[]).filter(codeOk);
if(m.fresh&&intent.requested_at>c.baseline&&intent.requested===(c.stop?'off':'on')){
c.acknowledged=true;if(!autoCommandPending)autoCommandPending=c;paintLive();
toast((c.stop?m.off:m.on)?t('Готово: Auto '+(c.stop?'выключен':'включён')+'. Ответ роутера потерялся, команда не повторялась.','Done: Auto is '+(c.stop?'off':'on')+'. The answer was lost; nothing was sent again.'):t('Роутер получил команду. Ждём подтверждения…','The router received the command. Waiting for confirmation…'));return;}
if(!c.stop&&m.fresh&&B.length)return startRefused(B);
modal({title:t('Команда не дошла до роутера','The command did not reach the router'),body:codeNotice('AUTO-CONTROL-FAILED')+'<p class="small">'+(m.fresh?t('Состояние перечитано: ничего не изменилось.','The state was re-read: nothing changed.'):t('Состояние роутера не прочитано.','The router state could not be read.'))+' '+t('Повторно не отправлялось.','Nothing was sent again.')+'</p>',
buttons:[{t:t('Закрыть','Close'),cls:'ghost'},{t:t('Повторить','Retry'),cls:'pri',fn:function(){autoCommand(c.stop);}}]});
}
function restoreMonitor(){
if(HV.busy.monitor)return;HV.busy.monitor=true;
var serviceOn=V.monitor&&V.monitor.serviceOff&&V.monitor.key!=='problem';
rpcCall('monitor_control',['enabled'])(true).then(function(r){if(r&&r.accepted===true){toast(serviceOn?t('Служба Auto включается… Auto сам не запустится.','The Auto service is switching on… Auto does not start by itself.'):t('Мониторинг запускается…','Monitoring is starting…'));reloadInventory();}else failModal(t('Мониторинг не запущен','Monitoring not started'),codeOk(r&&r.code)?r.code:'MONITOR-UNKNOWN');})
.catch(function(){failModal(t('Мониторинг не запущен','Monitoring not started'),'MONITOR-RPC-UNCONFIRMED');}).finally(function(){refreshNow().then(function(){HV.busy.monitor=false;paintLive();});});
}
function switchAllowed(role){
var p=roleProfile(role),m=V.manual[role],sel=V.sel;
return !!(!speedPauseNow()&&m&&m.allowed&&p&&sel.selected&&sel.selected!==role&&!sel.code&&!sel.moving&&profileHealth(p,V.now).state==='healthy');
}
function switchTo(role){
V=snap();if(MANUAL_SWITCH_PENDING)return;
if(V.sel.selected===role){toast(t('Этот канал уже выбран (MANUAL-ALREADY-SELECTED)','This channel is already selected (MANUAL-ALREADY-SELECTED)'));return;}
if(!switchAllowed(role)){
var x=reading(role),m=V.manual[role]||{blockers:[]};
var why=x.state==='stale'?t('не имеет свежей проверки','has no fresh check'):x.state!=='ok'?t('не прошёл последнюю проверку','failed its last check'):!V.sel.selected?t('роутер ещё не подтвердил, какой канал везёт трафик','the router has not yet confirmed which channel carries traffic'):'';
var sp=speedPauseNow();
modal({title:t('Переключение сейчас недоступно','Switching unavailable now'),body:(sp?'<p>'+t('Идёт тест скорости: Auto и мониторинг на паузе. Переключиться можно после его окончания (SPEED-BUSY).','A speed test is running: Auto and monitoring are paused. You can switch when it ends (SPEED-BUSY).')+'</p>':'')+(why&&!sp?'<p>'+t('Канал «'+esc(chName(role))+'» '+why+'.','Channel "'+esc(chName(role))+'" '+why+'.')+'</p>':'')+'<p class="small">'+esc(manualReason(m.blockers||[]))+'</p><p class="small mute">'+t('Нажмите «Проверить сейчас» и попробуйте снова.','Press "Check now" and try again.')+'</p>'});return;
}
modal({title:t('Переключить на «'+esc(chName(role))+'»?','Switch to "'+esc(chName(role))+'"?'),
body:'<p>'+t('Звонки и загрузки могут коротко прерваться (обычно 1–4 с).','Calls and downloads may drop briefly (usually 1–4 s).')+'</p>'+(autoOn()?'<p class="small mute">'+t('Auto продолжит следить. Если этот канал откажет, Auto переключит по правилам.','Auto keeps watching. If this channel fails, Auto switches by the rules.')+'</p>':''),
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Переключить','Switch'),cls:'pri',fn:function(){manualRequest(role);}}]});
}
function manualClientId(){
var bytes=[],i,c=typeof crypto!=='undefined'&&crypto&&typeof crypto.getRandomValues==='function'?crypto:null;
if(c){var a=new Uint8Array(16);c.getRandomValues(a);for(i=0;i<16;i++)bytes.push(a[i]);}
else for(i=0;i<16;i++)bytes.push(Math.floor(Math.random()*256));
return bytes.map(function(b){return (b<16?'0':'')+b.toString(16);}).join('');
}
function manualRequest(direction,retryId){
V=snap();var st=HV.st,model=V.manual;
if(MANUAL_SWITCH_PENDING||!switchAllowed(direction))return;
var operation={direction:direction,request_id:null,previous:(st.manual_switch||{}).request_id,baseline:Number.isFinite(st.server_time)?st.server_time:(st.manual_switch_control||{}).time||st.time,t0:Date.now(),tick:manualClockTick(),acknowledged:false,uncertain:false};
MANUAL_SWITCH_OPERATION=operation;MANUAL_SWITCH_FEEDBACK=null;MANUAL_SWITCH_PENDING=true;MANUAL_SWITCH_DIRECTION=direction;paintLive();
var pairMode=model.mode==='continuous-pair',clientId=pairMode?retryId||manualClientId():null;
var call=pairMode?rpcCall('pair_manual',['direction','control_revision','request_source','client_request_id']):rpcCall('manual_switch',['direction','control_revision','request_source']);
function send(){try{return Promise.resolve(pairMode?call(direction,model.revision,'manual',clientId):call(direction,model.revision,'manual'));}catch(e){return Promise.reject(e);}}
send().then(function(result){
if(MANUAL_SWITCH_OPERATION!==operation)return;
if(result&&result.accepted===true&&result.queued===true&&result.completed===false&&typeof result.request_id==='string'&&/^[a-f0-9]{32}$/.test(result.request_id)){operation.request_id=result.request_id;operation.acknowledged=true;toast(t('Запрос принят. Роутер переключает канал…','Request accepted. The router is switching…'));}
else if(result&&result.accepted===false&&result.queued!==true){
var codes=Array.isArray(result.blockers)?result.blockers.filter(codeOk):[],running=['PAIR-MANUAL-BUSY','TRANSACTION-IN-PROGRESS'].indexOf(codes[0])>=0;
MANUAL_SWITCH_FEEDBACK=running?null:{state:'REFUSED',completed:false,updated_at:statusNow(st),code:codes[0]||'MANUAL-REQUEST-UNCONFIRMED'};
MANUAL_SWITCH_OPERATION=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;
if(result.replayed===true&&!running)modal({title:t('Прежний ответ на это нажатие','Earlier answer to this click'),body:(codes[0]?codeNotice(codes[0]):'')+'<p class="small">'+esc(manualReason(codes))+' '+t('Роутер уже отклонил это нажатие раньше; новое нажатие проверит всё заново.','The router refused this click earlier; a new click checks everything again.')+'</p>',
buttons:[{t:t('Закрыть','Close'),cls:'ghost'},{t:t('Нажать заново','Click again'),cls:'pri',fn:function(){MANUAL_SWITCH_FEEDBACK=null;manualRequest(direction);}}]});
else modal({title:running?t('Повторно не отправлено','Not sent again'):t('Переключение отклонено','Switch refused'),body:(codes[0]?codeNotice(codes[0]):'')+'<p class="small">'+esc(running?t('Операция уже выполняется.','An operation is already running.'):manualReason(codes))+'</p>'});
}else operation.uncertain=true;
return refreshNow();
},function(){if(MANUAL_SWITCH_OPERATION!==operation)return;operation.uncertain=true;return Promise.resolve(refreshNow()).then(function(){manualLost(operation,clientId);});});
}
function manualLost(op,clientId){
if(MANUAL_SWITCH_OPERATION!==op)return;V=snap();
var st=V.st,row=st.manual_switch||{},fresh=!st.rpc_error&&observationFresh(st,V.now);
var seen=fresh&&typeof row.request_id==='string'&&row.request_id!==op.previous&&row.direction===op.direction&&Number.isFinite(row.requested_at)&&row.requested_at>=op.baseline-5;
if(fresh&&V.sel.selected===op.direction&&!(seen&&MANUAL_TERMINAL_STATES.indexOf(row.state)<0)){
MANUAL_SWITCH_OPERATION=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;paintLive();
toast(t('Готово: трафик на канале «'+chName(op.direction)+'». Ответ роутера потерялся, команда не повторялась.','Done: traffic is on "'+chName(op.direction)+'". The answer was lost; nothing was sent again.'));return;}
if(seen){op.request_id=row.request_id;op.acknowledged=true;op.uncertain=false;paintLive();toast(t('Роутер получил запрос и переключает канал…','The router received the request and is switching…'));return;}
MANUAL_SWITCH_OPERATION=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;
MANUAL_SWITCH_FEEDBACK={state:'LOST',direction:op.direction,client:clientId,code:'MANUAL-REQUEST-UNCONFIRMED',completed:false};paintLive();
modal({title:t('Ответ роутера не получен','No answer from the router'),body:codeNotice('MANUAL-REQUEST-UNCONFIRMED')+'<p class="small">'+(fresh?t('Состояние перечитано: переключения не было.','The state was re-read: no switch happened.'):t('Состояние роутера не прочитано.','The router state could not be read.'))+' '+t('Повторно не отправлялось.','Nothing was sent again.')+'</p>',
buttons:[{t:t('Закрыть','Close'),cls:'ghost'},{t:t('Повторить','Retry'),cls:'pri',fn:manualRetry}]});
}
function manualRetry(){var f=MANUAL_SWITCH_FEEDBACK;if(!f||f.state!=='LOST')return;V=snap();if(!switchAllowed(f.direction))return switchTo(f.direction);MANUAL_SWITCH_FEEDBACK=null;manualRequest(f.direction,f.client);}
function manualFeedback(){
var now=V.now,row=V.st.manual_switch||{},lost=MANUAL_SWITCH_FEEDBACK&&MANUAL_SWITCH_FEEDBACK.state==='LOST'?MANUAL_SWITCH_FEEDBACK:null;
if(lost&&V.sel.selected===lost.direction)MANUAL_SWITCH_FEEDBACK=lost=null;
if(lost)return '<p class="note warn small mt10">'+t('Ответ роутера не получен, переключения не было: ','No answer from the router, no switch happened: ')+'<a class="code" href="#" data-act="code" data-code="MANUAL-REQUEST-UNCONFIRMED">MANUAL-REQUEST-UNCONFIRMED</a> <button class="btn sm" data-act="manualretry">'+t('Повторить','Retry')+'</button></p>';
var fail=MANUAL_SWITCH_FEEDBACK&&['REFUSED','CANCELLED','UNCONFIRMED'].indexOf(MANUAL_SWITCH_FEEDBACK.state)>=0?MANUAL_SWITCH_FEEDBACK:null;
if(!fail&&['REFUSED','CANCELLED','UNCONFIRMED'].indexOf(row.state)>=0&&row.completed===false&&manualResultFresh(row,now))fail=row;
if(fail){var code=codeOk(fail.code)?fail.code:'MANUAL-REQUEST-UNCONFIRMED';return '<p class="note warn small mt10">'+(fail.state==='CANCELLED'?t('Переключение отменено: ','Switch cancelled: '):fail.state==='UNCONFIRMED'?t('Результат переключения не подтверждён: ','Switch result not confirmed: '):t('Переключение отклонено: ','Switch refused: '))+'<a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a> '+esc(manualReason([code]))+'</p>';}
var op=manualOperationModel(V.st,now);
if(op.busy)return '<p class="note small mt10">'+t('Переключение: ','Switching: ')+esc(uiOperationTimerText(V.st,now)||t('ждём роутер','waiting for the router'))+(op.uncertain?' · '+t('результат пока не подтверждён','result not confirmed yet'):'')+'</p>';
return '';
}
function checkNow(btn){
if(connectivityBusy)return;connectivityBusy=true;connectivityFailure=false;paintLive();
rpcCall('scan')().then(function(r){
if(!r||r.queued!==true||typeof r.request_id!=='string'||!/^[a-f0-9]{32}$/.test(r.request_id)||!Number.isFinite(r.requested_at))throw new Error('SCAN-UNCONFIRMED');
connectivityRequest={request_id:r.request_id,requested_at:r.requested_at};HV.scanSeen=null;
}).catch(function(){connectivityFailure=true;failModal(t('Проверка не запущена','Check not started'),'SCAN-MEASUREMENT-FAILED',t('Запрос не подтверждён. Убедитесь, что мониторинг запущен.','Request not confirmed. Make sure the monitor is running.'));})
.finally(function(){connectivityBusy=false;refreshNow();});
}
function scanModel(){return connectivityRequest?connectivityModel(V.st,connectivityRequest,V.now):{state:'IDLE',busy:false};}
function scanFollow(){
var m=scanModel();if(!connectivityRequest)return;
if(m.busy)return;
var id=connectivityRequest.request_id;if(HV.scanSeen===id)return;HV.scanSeen=id;
if(m.state==='COMPLETED')toast(t('Свежая проверка получена: ','Fresh check received: ')+(m.checked-m.failed)+' '+t('из','of')+' '+m.checked+' '+t('VPN работают','VPNs work'));
else if(m.state==='EMPTY')toast(t('Сейчас ни один VPN не подключён, проверять нечего.','No VPN is connected right now, nothing to check.'));
else if(m.code)failModal(t('Проверка не завершилась','The check did not finish'),m.code);
connectivityRequest=null;
}
function checkBtnHTML(cls){var busy=connectivityBusy||scanModel().busy;return '<button class="btn sm'+(cls||'')+'" data-act="check"'+(busy?' disabled aria-busy="true"':'')+'>'+(busy?t('Идёт проверка…','Checking…'):'↻ '+t('Проверить сейчас','Check now'))+'</button>';}
function speedTest(role){
V=snap();var s=V.s;
if(HV.speedRun||HV.busy.speed)return;
if(speedPauseNow())return failModal(t('Тест скорости уже идёт','A speed test is already running'),'SPEED-BUSY',t('запущен из другой сессии или роутером; кнопка «Остановить» отменит его','started from another session or by the router; the Stop button cancels it'));
var r=role||selectedRole()||'primary',p=roleProfile(r);
if(!p||!p.interface)return failModal(t('Тест скорости недоступен','Speed test unavailable'),'SPEED-PROFILE-UNAVAILABLE',t('канал не подключён','the channel is not connected'));
var mib=Number(s.speed_budget_mib)||8,dur=Number(s.speed_duration)||5,streams=Number(s.speed_streams)||2,off=s.speed_enabled!==true;
modal({title:t('Проверьте запуск теста','Review speed test'),body:'<p>'+t('Канал: ','Channel: ')+'<b>'+esc(chName(r))+'</b> · '+t('до ','up to ')+mib+' '+t('МиБ трафика','MiB of traffic')+' · '+dur+' '+t('с на направление','s per direction')+'</p><p class="small">'+t('На время теста Auto и фоновый мониторинг приостанавливаются. VPN остаются подключёнными. Затем возобновляется мониторинг и после него Auto; ручной Stop учитывается.','Auto and background monitoring pause for the test. VPN connections remain up. Afterwards monitoring resumes before Auto; a manual Stop is respected.')+'</p>'+(off?'<p class="note warn small">'+t('Тесты скорости выключены в настройках; эта кнопка включит их с текущими параметрами.','Speed tests are off in Settings; this button turns them on with the current parameters.')+'</p>':''),
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:off?t('Включить и запустить','Enable and run'):t('Запустить тест','Run test'),cls:'pri',fn:function(){
HV.busy.speed=true;paintLive();
var start=function(){return rpcCall('speed_start',['profiles','budget_mib','duration','streams'])([p.id],mib,dur,streams);};
(off?rpcCall('setup_speed',['enabled','auto_new','budget_mib','duration','streams','daily_mib','busy_mbps'])(true,false,mib,dur,streams,Number(s.speed_daily_mib)||128,Number(s.speed_busy_mbps)||2).then(function(x){if(!(x&&x.saved===true))throw {code:codeOk(x&&x.code)?x.code:'SPEED-CONFIG-FAILED'};s.speed_enabled=true;return start();}):start())
.then(function(res){if(res&&res.accepted===true&&typeof res.run_id==='string'){HV.speedRun={run_id:res.run_id,role:r,id:p.id,t0:Date.now(),dur:dur,snap:null};speedLiveQueued(res,[p.id]);toast(t('Тест поставлен в очередь…','Test queued…'));speedPoll();}
else failModal(t('Тест скорости не запущен','Speed test not started'),codeOk(res&&res.code)?res.code:'SPEED-START-FAILED',res&&res.code?speedReason(res.code):'');})
.catch(function(e){failModal(t('Тест скорости не запущен','Speed test not started'),e&&codeOk(e.code)?e.code:'SPEED-START-FAILED');})
.finally(function(){HV.busy.speed=false;paintLive();});
}}]});
}
function speedPoll(){
if(!HV.speedRun)return;
rpcCall('speed_live')().then(function(raw){var d=speedLiveSnapshot(raw);if(d&&HV.speedRun&&d.run_id===HV.speedRun.run_id){HV.speedRun.snap=d;if(!speedLiveRunning(d)){var done=HV.speedRun;HV.speedRun=null;HV.speedDone={role:done.role,data:d};refreshNow();}}})
.catch(function(){}).finally(function(){paintLive();if(HV.speedRun){if(Date.now()-HV.speedRun.t0>300000){HV.speedRun=null;paintLive();return;}setTimeout(speedPoll,1000);}});
}
function speedCancel(){if(HV.busy.speedCancel)return;HV.busy.speedCancel=true;rpcCall('speed_cancel')().then(function(r){toast(r&&r.queued?t('Отмена запрошена.','Cancel requested.'):t('Тест не идёт.','No test is running.'));}).catch(function(){failModal(t('Отмена не подтверждена','Cancel not confirmed'),'SPEED-CANCEL-UNVERIFIED');}).finally(function(){refreshNow().then(function(){HV.busy.speedCancel=false;paintLive();});});}
function speedHTML(){
var run=HV.speedRun;
if(run){var d=run.snap,row=d&&d.profiles.filter(function(x){return x.id===run.id;})[0],ph=row?row.phase:'waiting';
var phase={waiting:t('Auto ставится на паузу…','Pausing Auto…'),resolving:t('Подготовка…','Preparing…'),latency:t('Отклик: измеряем…','Latency: measuring…'),download:t('Загрузка: измеряем…','Download: measuring…'),upload:t('Отдача: измеряем…','Upload: measuring…'),done:t('Завершение, Auto продолжает…','Finishing, Auto resumes…')}[ph]||ph;
var pct=Math.min(95,Math.round((Date.now()-run.t0)/1000/(run.dur*2+8)*100));
return '<div class="small">'+esc(phase)+' <button class="btn sm ghost" data-act="speedcancel">'+t('Остановить','Stop')+'</button></div><div class="prog"><i data-pct="'+pct+'"></i></div>';}
var pause=speedPauseNow();
if(pause){var word={PAUSING:t('Auto и мониторинг ставятся на паузу…','Pausing Auto and monitoring…'),PAUSED:t('Тест идёт, Auto и мониторинг на паузе','The test is running; Auto and monitoring are paused'),RESUMING:t('Тест завершён, Auto и мониторинг возобновляются…','The test has finished; Auto and monitoring are resuming…')}[pause.phase]||t('Тест скорости идёт','A speed test is running');
return '<div class="small">'+esc(word)+' <span class="mute">('+t('запущен из другой сессии или роутером','started from another session or by the router')+')</span> <button class="btn sm ghost" data-act="speedcancel">'+t('Остановить','Stop')+'</button></div>';}
var res=((V.st.speed_tests||{}).results||[]).filter(function(x){return x&&Number.isFinite(x.time);}).sort(function(a,b){return b.time-a.time;})[0];
if(!res)return '<span class="mute small">'+t('Тест ещё не запускали. Тест расходует трафик, Auto на это время ставится на паузу.','No test yet. A test uses traffic; Auto pauses during it.')+'</span>';
var down=res.download&&Number.isFinite(res.download.mbps)?Math.round(res.download.mbps):'—',up=res.upload&&Number.isFinite(res.upload.mbps)?Math.round(res.upload.mbps):'—';
var who=V.src&&res.id===V.src.id?roleName('primary'):V.tgt&&res.id===V.tgt.id?roleName('reserve'):(res.name||res.id);
if(codeOk(res.code)&&down==='—')return '<span class="small">'+t('Последний тест ','Last test ')+fmtTime(res.time)+': <a class="code" href="#" data-act="code" data-code="'+esc(res.code)+'">'+esc(res.code)+'</a></span>';
return '<div><b class="fs125">'+down+' / '+up+'</b> '+t('Мбит/с (загрузка / отдача)','Mbit/s (down / up)')+' · '+esc(who)+'<div class="tiny mute">'+fmtTime(res.time)+'</div></div>';
}
function faultActive(){var f=V.st.operator_fault||{};return ['PREPARING','ARMED','ACTIVE','TIMEOUT-ELAPSED','UNKNOWN'].indexOf(f.state)>=0||f.cleaned===false;}
function faultTest(){
V=snap();if(faultActive()||HV.busy.fault)return;
if(ovAutoOff())return;
if(AUTO_RETIRED&&!ovAutoRunning()&&!(faultCurrentBinding(HV.st,HV.inv)||{}).ready)return autoRetiredModal();
var b=faultCurrentBinding(HV.st,HV.inv);
if(!b.ready){var list=[];try{list=faultBlockers(HV.st,HV.inv,b.source)||[];}catch(e){list=[];}
return modal({title:t('Нужен работающий Auto','Auto must be running'),body:'<p>'+t('Тест сбоя проверяет, что Auto сам уйдёт на резерв и вернётся. Сначала включите Auto и дождитесь двух здоровых каналов.','The failure test checks that Auto moves to the reserve and back by itself. Turn Auto on first and wait for two healthy channels.')+'</p>'+codeNotice('FAULT-CERTIFIED-AUTO-REQUIRED')+(list.length?'<ul class="small">'+list.slice(0,8).map(function(x){return '<li>'+esc(typeof x==='string'?x:x&&(x.ru||x.en)?t(x.ru,x.en):(x&&(x.text||x.code))||'')+'</li>';}).join('')+'</ul>':'')});}
var name=profileName(b.source);
modal({title:t('Запустить тест сбоя?','Run the failure test?'),body:'<p>'+t('Роутер на выбранное время перекроет трафик канала «'+esc(name)+'». Auto должен заметить сбой, перейти на другой канал и вернуться. Звонки прервутся на несколько секунд. Тест можно остановить в любой момент.','For the chosen time the router blocks the traffic of "'+esc(name)+'". Auto should notice, move to the other channel and come back. Calls drop for a few seconds. You can stop the test at any time.')+'</p><div class="f"><label for="fdur">'+t('Длительность сбоя','Fault duration')+'</label><select id="fdur">'+[30,60,120,150,180].map(function(s){return '<option value="'+s+'"'+(s===150?' selected':'')+'>'+s+' '+t('с','s')+'</option>';}).join('')+'</select></div>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Запустить тест','Run test'),cls:'pri',fn:function(bg){
V=snap();if(HV.busy.fault||faultActive())return;
var dur=Number(($('#fdur',bg)||{}).value)||150,now=faultCurrentBinding(HV.st,HV.inv);
if(!now.ready||!now.source||now.source.id!==b.source.id||now.certificate!==b.certificate)return failModal(t('Тест не запущен','Test not started'),'FAULT-NOT-CURRENT-SOURCE',t('VPN изменился, пока окно было открыто','the VPN changed while this window was open'));
HV.busy.fault=true;rpcCall('fault_start',['profile','scope','duration'])(now.source.id,'channel',dur).then(function(r){if(r&&codeOk(r.code)&&r.code!=='FAULT-ACTIVE')failModal(t('Тест сбоя','Failure test'),r.code);else toast(t('Тест сбоя запущен','Failure test started'));})
.catch(function(){failModal(t('Тест сбоя','Failure test'),'FAULT-RPC-UNCONFIRMED');}).finally(function(){refreshNow().then(function(){HV.busy.fault=false;paintLive();});});
}}]});
}
function stopFault(){if(HV.busy.faultStop)return;HV.busy.faultStop=true;rpcCall('fault_cancel')().then(function(r){toast(codeOk(r&&r.code)?r.code:t('Запрос отправлен','Request sent'));}).catch(function(){failModal(t('Тест сбоя','Failure test'),'FAULT-CANCEL-UNKNOWN');}).finally(function(){refreshNow().then(function(){HV.busy.faultStop=false;});});}
function faultHTML(){
var f=V.st.operator_fault||{},hist=Array.isArray(f.history)?f.history.filter(function(h){return h&&Number.isFinite(h.time);}).sort(function(a,b){return b.time-a.time;}):[];
if(faultActive())return '<div class="row"><span class="chip warn"><i class="lamp y"></i>'+t('Идёт · ','Running · ')+(Number.isFinite(f.remaining_seconds)?f.remaining_seconds+' '+t('с','s'):esc(f.state||''))+'</span> <button class="btn sm danger" data-act="stopfault">'+t('Остановить и снять сбой','Stop and remove fault')+'</button></div>';
if(!hist.length)return '<span class="mute small">'+t('Тест сбоя ещё не запускали.','No failure test yet.')+'</span>';
var h=hist[0];return '<span class="small">'+t('Последний тест: ','Last test: ')+fmtTime(h.time,true)+(codeOk(h.code)?' — <a class="code" href="#" data-act="code" data-code="'+esc(h.code)+'">'+esc(h.code)+'</a>':'')+'</span>';
}
function resetStats(){
modal({title:t('Сбросить статистику?','Reset statistics?'),body:'<p>'+t('Обнулятся счётчики доступности, переходов и графики. Старые данные архивируются на роутере. Настройки останутся.','Availability and switch counters and the charts are cleared. Old data is archived on the router. Settings stay.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Сбросить','Reset'),cls:'danger',fn:function(){
rpcCall('stats_reset',['scope'])('all').then(function(r){
if(!(r&&r.queued===true))return failModal(t('Сброс не выполнен','Reset not done'),codeOk(r&&r.code)?r.code:'STATS-RESET-UNCONFIRMED');
var nonce=r.nonce,until=Date.now()+45000;
(function wait(){infoAutoRead().then(function(st){var x=st&&st.stats_reset;if(x&&x.nonce===nonce){if(x.done===true){toast(t('Статистика сброшена','Statistics reset'));refreshNow();}else failModal(t('Сброс не завершился','Reset did not complete'),codeOk(x.code)?x.code:'STATS-RESET-UNCONFIRMED');return;}
if(Date.now()<until)setTimeout(wait,3000);else failModal(t('Сброс не подтверждён','Reset not confirmed'),'STATS-RESET-UNCONFIRMED');}).catch(function(){if(Date.now()<until)setTimeout(wait,3000);});})();
}).catch(function(){failModal(t('Сброс не выполнен','Reset not done'),'STATS-RESET-UNCONFIRMED');});
}}]});
}
function helpApi(r){
if(LAZY_HELP.api)return Promise.resolve(LAZY_HELP.api);
LAZY_HELP.inventory=HV.inv;
return loadLazyHelp(r).then(function(){if(!LAZY_HELP.api)throw new Error('UI-HELP-LOAD-FAILED');return LAZY_HELP.api;});
}
function helpFail(){return 'UI-HELP-LOAD-FAILED · '+t('справка не загрузилась','help did not load')+' <button class="btn sm" data-act="helpretry">'+t('Повторить','Retry')+'</button>';}
function helpListHTML(){
if(!LAZY_HELP.api)return '<p class="small mute" data-help-list>'+(LAZY_HELP.failed?helpFail():t('Загрузка тем…','Loading topics…'))+'</p>';
var topics=LAZY_HELP.api.helpTopics();
return '<ul class="evl" data-help-list>'+topics.map(function(h){return '<li class="row sbnw"><a href="#" data-act="help" data-h="'+esc(h.id)+'">'+esc(t(h.title[1],h.title[0]))+'</a>'+(h.id!=='diagnose-all'&&h.id!=='ai-prompt'&&h.id!=='ai-lan-prompt'?'<button class="btn sm ghost" data-act="prompt" data-h="'+esc(h.id)+'" title="'+t('Скопировать промпт для ИИ-помощника','Copy a prompt for an AI assistant')+'">'+t('Промпт для ИИ','AI prompt')+'</button>':'')+'</li>';}).join('')+'</ul>';
}
function helpCount(){return LAZY_HELP.api?LAZY_HELP.api.helpTopics().length:null;}
function fillHelpLists(r){helpApi(r).catch(function(){}).then(function(){$$('[data-help-list]',HV.root).forEach(function(n){n.outerHTML=helpListHTML();});$$('[data-cb]',HV.root).forEach(function(n){n.outerHTML=codeBody(n.dataset.cb);});$$('[data-help-count]',HV.root).forEach(function(n){var c=helpCount();if(c)n.textContent=c+' '+t('тем','topics')+' · '+n.getAttribute('data-sub');});refreshCodePanels();if(r&&LAZY_HELP.api&&!$('.modal-bg',HV.root))render();});}
var HELP_LAYOUT_KEY='homensai-vpn-help-layout';
function helpLayout(){return HV.hlay||(HV.hlay=store.get(HELP_LAYOUT_KEY,'c')==='a'?'a':'c');}
function helpHost(){return '<main><div class="wrap hp-host" data-help-host tabindex="-1">'+(LAZY_HELP.failed?'<p role="alert">'+helpFail()+' <button class="btn sm ghost" data-act="helpold">'+t('Краткий список тем','Short topic list')+'</button></p>':'<p role="status">'+t('Загрузка помощи…','Loading Help…')+'</p>')+'</div></main>';}
function hq(id,l){return id?'<button type="button" class="hq" data-act="hq" data-h="'+id+'" aria-label="'+t('Помощь','Help')+(l?': '+esc(l):'')+'" aria-expanded="false" aria-controls="hp-panel">?</button>':'';}
function openHelp(r){if(!HV.help)HV.hfrom=HV.view==='console'?HV.tab:HV.page;go(function(){HV.help={r:r||''};});setHash();helpApi().then(render,render);}
function helpDo(k,id,el){if(LAZY_HELP.api)return LAZY_HELP.api.page.open(k,id,el);if(!LAZY_HELP.failed)toast(t('Загрузка помощи…','Loading Help…'));
helpApi().then(function(api){api.page.open(k,id,el);},function(){if(k==='code')modal({title:esc(id),body:codeBody(id)});else openTopic(id);});}
function openTopic(id){
helpApi().then(function(api){var topic=api.helpTopics().filter(function(x){return x.id===id;})[0];if(!topic)return failModal(t('Помощь','Help'),'UI-HELP-LOAD-FAILED');
modal({title:esc(t(topic.title[1],topic.title[0])),node:api.topicNode(id),wide:true});})
.catch(function(){failModal(t('Помощь','Help'),'UI-HELP-LOAD-FAILED');});
}
function copyText(text,done){
function fallback(){var a=document.createElement('textarea');a.value=text;a.setAttribute('readonly','');a.style.position='fixed';a.style.opacity='0';HV.root.appendChild(a);a.select();var ok=false;try{ok=document.execCommand('copy');}catch(e){}a.remove();done(ok);}
if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(text).then(function(){done(true);},fallback);else fallback();
}
function copyPrompt(id){
helpApi().then(function(api){var text=id?api.topicPrompt(id):api.generalPrompt();if(!text)return;
copyText(text,function(ok){if(ok)toast(t('Промпт для ИИ скопирован','AI prompt copied'));else modal({title:t('Промпт для ИИ','AI prompt'),body:'<textarea rows="10" readonly>'+esc(text)+'</textarea>'});});})
.catch(function(){failModal(t('Промпт для ИИ','AI prompt'),'UI-HELP-LOAD-FAILED');});
}
function openLearn(){helpApi().then(function(api){modal({title:t('Обучение','Training'),node:api.renderLearn(),wide:true});}).catch(function(){failModal(t('Обучение','Training'),'UI-HELP-LOAD-FAILED');});}
function codesHTML(q){
return LAZY_HELP.api&&LAZY_HELP.api.codeCatalogueHTML?LAZY_HELP.api.codeCatalogueHTML(ERROR_ROWS,q,HV.codePage||0,locale):'<p role="status">'+(LAZY_HELP.failed?helpFail():t('Загрузка справочника…','Loading the code reference…'))+'</p>';
}
function codesPanelHTML(){return '<div data-code-panel>'+(LAZY_HELP.api&&LAZY_HELP.api.codeCataloguePanel?LAZY_HELP.api.codeCataloguePanel(ERROR_ROWS,HV.codeQ,HV.codePage||0,locale):codesHTML(HV.codeQ))+'</div>';}
function refreshCodePanels(){
$$('[data-code-panel]',HV.root).forEach(function(p){var input=$('[data-act="codeq"]',p);
if(!input&&LAZY_HELP.api&&LAZY_HELP.api.codeCataloguePanel){p.innerHTML=LAZY_HELP.api.codeCataloguePanel(ERROR_ROWS,HV.codeQ,HV.codePage||0,locale);return;}
var box=$('[data-codes]',p);if(box)box.innerHTML=codesHTML(HV.codeQ);if(input&&input.value!==HV.codeQ)input.value=HV.codeQ;
});
}
function moveCodes(value,node){var panel=node.closest('[data-code-panel]');HV.codePage=value==='all'?'all':Math.max(0,Number(value)||0);refreshCodePanels();var count=panel&&$('[data-code-count]',panel);if(count)count.focus();}
function codeBody(code){return LAZY_HELP.api&&LAZY_HELP.api.codeBody?LAZY_HELP.api.codeBody(errorRow(code),code,locale):'<div data-cb="'+esc(code)+'"><p role="status">'+(LAZY_HELP.failed?helpFail():t('Загрузка объяснения…','Loading the explanation…'))+'</p></div>';}
function showCode(code,el){if(codeOk(code.replace(/\*$/,'')))helpDo('code',code,el);}
function helpModal(){
modal({title:t('Помощь','Help'),body:helpListHTML()+'<p class="small"><a href="#" data-act="gohelp">'+t('Коды, обучение и условия — в Настройках → Справка','Codes, training and terms — Settings → Reference')+'</a></p>',onOpen:function(){fillHelpLists();}});
}
function incidentReport(){
var rows=eventRows().filter(function(e){return evKind(e).sw;}).slice(0,100).map(function(e){return {id:e.key||String(e.time),source:e.source||'',target:e.target||'',outcome:e.state||'',codes:(e.codes||[e.code]).filter(Boolean),phases:[{state:e.state,time:e.time}]};});
lazyMod(RST).then(function(m){m.report(rows);},function(){RST.p=0;failModal(t('Отчёт для печати','Printable report'),'UI-HELP-LOAD-FAILED');});
}
function lanHelperHTML(){return '<a class="btn sm" href="'+esc(L.resource('view/homensai-vpn/client-test.ps1'))+'" download="homensai-vpn-client-test.ps1">'+t('Скачать LAN-помощник','Download LAN helper')+'</a><a class="btn sm ghost" href="'+esc(L.resource('view/homensai-vpn/start-lan-helper.ps1'))+'" download="start-lan-helper.ps1">'+t('Скрипт запуска','Launcher script')+'</a>';}
function glVpnUrl(){var u=null;try{u=resolveRouterVpnUrl(window.location.href,window.HOMENSAI_PREVIEW_ROUTER_ORIGIN);}catch(e){}return u;}

var ERRDB=null,ERRDB_SITE='https://homensai.github.io/ERROR-DATABASE/errors/',ERRDB_LOAD=null;
function errorDbParse(text){
var t={x:{},f:[],s:{}},ns='',pre='';
String(text||'').split('\n').forEach(function(l){var p=l.split(' ');
if(p[0]==='n'){ns=p[1];pre=p[2];}
else if(p[0]==='s'&&p[2]){var r=p.slice(3).join(' ').split('|');t.s[p[1]]={by:p[2],ru:r[0]||'',en:r[1]||''};}
else if(p[0]==='a'&&p[3])p[3].split('|').forEach(function(e,i){var n=('00'+(i+1)).slice(-3),hit=[ns+'-'+p[1]+'-'+n,pre+'-'+p[2]+'-'+n];
e.split(',').forEach(function(a){if(a.slice(-1)==='*')t.f.push([a.slice(0,-1),hit]);else if(a)t.x[a]=hit;});});});
t.f.sort(function(a,b){return b[0].length-a[0].length;});return t;
}
function errorDbOf(code){
if(!ERRDB||typeof code!=='string'||!code)return null;
if(Object.prototype.hasOwnProperty.call(ERRDB.x,code))return ERRDB.x[code];
var c=code.replace(/\*$/,'');
for(var i=0;i<ERRDB.f.length;i++)if(c.indexOf(ERRDB.f[i][0])===0)return ERRDB.f[i][1];
return null;
}
function errorDbSuperseded(code){
if(!ERRDB||!ERRDB.s||typeof code!=='string'||!Object.prototype.hasOwnProperty.call(ERRDB.s,code))return null;
var s=ERRDB.s[code];return {by:s.by,hit:errorDbOf(s.by),ru:s.ru,en:s.en};
}
function errorDbHTML(code,lang){
var hit=errorDbOf(code),en=lang==='en';if(!hit)return '';
var sp=errorDbSuperseded(code);
if(sp)return '<s><a class="mono" href="'+ERRDB_SITE+hit[0]+'" target="_blank" rel="noopener">'+hit[0]+'</a></s> · '+(en?'Numeric code ':'Цифровой код ')+hit[1]+' ('+(en?'former code ':'прежний код ')+'<s>'+catalogueEscape(code)+'</s>)'
+'<br><strong>'+(en?'The code is invalid, replaced by ':'Код недействителен, заменён на ')+(sp.hit?'<a class="mono" href="'+ERRDB_SITE+sp.hit[0]+'" target="_blank" rel="noopener">'+sp.hit[0]+'</a> ('+catalogueEscape(sp.by)+')':catalogueEscape(sp.by))+'</strong> — '+catalogueEscape(en?sp.en:sp.ru);
return '<a class="mono" href="'+ERRDB_SITE+hit[0]+'" target="_blank" rel="noopener">'+hit[0]+'</a> · '+(en?'Numeric code ':'Цифровой код ')+hit[1]+' ('+(en?'former code ':'прежний код ')+catalogueEscape(code)+')';
}
function errorDbFill(root){
if(typeof document==='undefined')return;
[].forEach.call((root||document).querySelectorAll('[data-errdb]'),function(n){var h=errorDbHTML(n.getAttribute('data-errdb'),n.getAttribute('data-lang'));if(h){n.innerHTML=h;n.hidden=false;}});
}
function errorDbLoad(){
if(ERRDB_LOAD||typeof fetch!=='function')return ERRDB_LOAD;
var url=typeof L!=='undefined'&&L.resource?L.resource('homensai-vpn/errdb.txt'):'/luci-static/resources/homensai-vpn/errdb.txt';
ERRDB_LOAD=fetch(url).then(function(r){return r.ok?r.text():'';}).then(function(t){ERRDB=errorDbParse(t);errorDbFill();},function(){});
return ERRDB_LOAD;
}
function errorDbSlot(code,lang){
errorDbLoad();var h=errorDbHTML(code,lang);
return '<p class="small code-db" data-errdb="'+catalogueEscape(code)+'" data-lang="'+(lang==='en'?'en':'ru')+'"'+(h?'':' hidden')+'>'+h+'</p>';
}
var LEVELS=function(){return [[t('Экономно','Economy'),60],[t('Лёгкий','Light'),30],[t('Сбалансировано','Balanced'),20],[t('Надёжно','Reliable'),15],[t('Максимальная надёжность','Max reliability'),10]];};
var REC_KEYS=['interval','fails','resOk','cooldown','dwell','attempts','window','retOk','stab','rescue'];
var REC_MAP={fails:'failures',resOk:'successes',cooldown:'cooldown',dwell:'min_dwell',attempts:'attempt_limit',window:'attempt_window',retOk:'primary_successes',stab:'primary_stable',rescue:'rescue_stable'};
var REC_DEFAULTS={failures:3,successes:2,cooldown:60,min_dwell:60,return_policy:'hold_reserve',primary_successes:2,primary_stable:120,attempt_limit:3,attempt_window:15,rescue_stable:10};
function presetValues(id){return id==='calm'?Object.assign({},REC_DEFAULTS,RECOVERY_PRESETS.stability):id==='fast'?Object.assign({},REC_DEFAULTS,RECOVERY_PRESETS.fast_recovery):Object.assign({},REC_DEFAULTS);}
function presetOf(D){var keys=Object.keys(REC_MAP);return ['balanced','calm','fast'].filter(function(id){var v=presetValues(id);return keys.every(function(k){return Number(D[k])===v[REC_MAP[k]];});})[0]||'custom';}
function needTwo(){return modal({title:t('Нужны два разных канала','Two different channels needed'),body:'<p>'+t('Основной и резерв должны быть разными VPN-клиентами.','Primary and reserve must be different VPN clients.')+'</p>'});}
function pairChoices(){var s=(HV.inv||{}).settings||{};try{return onboardingPairChannels((HV.inv||{}).profiles||[],s)||[];}catch(e){return [];}}
function currentPairId(role){var s=HV.inv.settings||{},anchor=s['plan_'+role+'_tunnel'],rows=pairChoices();if(anchor){var m=rows.filter(function(p){return p.vendor_tunnel_id===anchor;});if(m.length===1)return m[0].id;}return s['plan_'+role]||'';}
function pairIdForSave(r,c){var s=HV.inv.settings||{},v=s['plan_'+r],a=s['plan_'+r+'_tunnel'],p=(HV.inv.profiles||[]).filter(function(x){return x&&x.id===v;})[0];return typeof v==='string'&&v&&c!==v&&c===currentPairId(r)&&p&&(!a||p.vendor_tunnel_id===a)?v:c;}
function draftFromInventory(){
var s=(HV.inv||{}).settings||{},n=function(v,d){return Number.isFinite(Number(v))&&v!==''&&v!=null?Number(v):d;},pp=(HV.st||{}).probe_policy||{};
var tgItems=s.telegram_items==='none'?'none':!s.telegram_items?'maximum':(['minimum','standard','maximum','brief'].filter(function(k){return TG_PRESETS[k].join(',')===s.telegram_items;})[0]||'custom');
var D={pairP:currentPairId('source'),pairR:currentPairId('target'),pick:s.server_pick===true,geo:s.server_country_lookup!==false,wgfix:s.wg_endpoint_fix!==false,fwzone:s.fw_zone_restore===true,lsrep:s.lane_server_repair!==false,deadK:Math.min(10,Math.max(1,Math.round(n(s.dead_server_after,3)))),authK:numSetting(s.server_auth_fails,NUM_SAVE.authK),accLim:numSetting(s.account_sessions_limit,NUM_SAVE.accLim),extMode:extModeOf(s.provider_check),accOther:numSetting(s.account_sessions_other,NUM_SAVE.accOther),lrebind:s.lanes_rebind!==false,nfreeze:s.net_freeze_reboot===true,allowDrop:s.native_session_loss===true,
interval:n(s.interval,10),fails:n(s.recovery_failures,3),resOk:n(s.recovery_successes,2),cooldown:n(s.recovery_cooldown,60),dwell:n(s.recovery_min_dwell,60),
attempts:n(s.recovery_attempt_limit,3),window:n(s.recovery_attempt_window,15),retOk:n(s.recovery_primary_successes,2),stab:n(s.recovery_primary_stable,120),rescue:n(s.recovery_rescue_stable,10),
failModel:['hmm','hmm-fast','consecutive'].indexOf(s.failure_model)>=0?s.failure_model:'hmm',pickModel:s.server_pick_model==='bayes'?'bayes':'simple',
returnPolicy:['healthy_primary','priority_channel'].indexOf(s.recovery_return_policy)>=0?s.recovery_return_policy:'hold_reserve',priorityMember:s.recovery_priority_member==='reserve'?'reserve':'primary',fast:s.fast_switch!==false,nowait:s.switch_nowait!==false,bootMode:s.boot_mode==='same'?'same':'fast',
level:Number.isInteger(pp.level)&&pp.level>=1&&pp.level<=5?pp.level:(Number.isInteger(s.probe_level)&&s.probe_level>=1?s.probe_level:3),boost:pp.boost_enabled!==undefined?pp.boost_enabled!==false:s.probe_boost!==false,
method:['icmp-1.1.1.1','icmp-8.8.8.8','icmp-9.9.9.9','websites'].indexOf(s.response_metric)>=0?s.response_metric:'icmp-1.1.1.1',pingInt:n(s.ping_interval,60),compare:s.response_compare===true,
tg:s.telegram_enabled===true,tgToken:'',tgChat:s.telegram_destination||'',tgSchedule:s.telegram_schedule==='daily'?'daily':'interval',tgInterval:n(s.telegram_interval,60),tgHour:n(s.telegram_hour,7),
tgWeekly:s.telegram_weekly!==false&&s.telegram_monthly!==false,tgItems:tgItems,tgLayout:['compact','lamps','timeline'].indexOf(s.telegram_layout)>=0?s.telegram_layout:'compact',
speedOn:s.speed_enabled===true,speedNew:s.speed_auto_new===true,speedMib:n(s.speed_budget_mib,8),speedSec:n(s.speed_duration,5),speedStreams:n(s.speed_streams,2),speedDaily:n(s.speed_daily_mib,128),speedBusy:n(s.speed_busy_mbps,2),
mode:(((HV.st||{}).stats_mode||{}).mode||s.stats_mode)==='diagnostic'?'diagnostic':'work',diagHours:24,days:n(s.history_days,7),live:n(s.live_log_limit,2000),
monInterval:n(s.interval,10),checkpoint:n(s.checkpoint,900),probeLimit:Math.max(1,Math.min(32,n(s.probe_limit,16))),planning:s.plan_enabled===true,theme:HV.theme};
D.preset=presetOf(D);return D;
}
function D(){if(!HV.draft)HV.draft=draftFromInventory();return HV.draft;}
function snapshotDraft(){HV.draft=draftFromInventory();HV.dirty={};XD.ed={};}
var SEC_KEYS={pair:['pairP','pairR','pick','deadK','authK','accLim','accOther','geo','wgfix','fwzone','lsrep','lrebind','nfreeze'],
rules:['preset','fails','resOk','cooldown','dwell','attempts','window','retOk','stab','rescue','returnPolicy','priorityMember','allowDrop'],
load:['level','boost','method','pingInt','compare','fast','nowait'],tg:['tg','tgToken','tgChat','tgSchedule','tgInterval','tgHour','tgWeekly','tgItems','tgLayout'],
speed:['speedOn','speedNew','speedMib','speedSec','speedStreams','speedDaily','speedBusy'],history:['mode','diagHours','days','live'],
monitor:['checkpoint','probeLimit','planning'],detect:['failModel','pickModel'],ui:['theme']};
function restoreSections(ids){
var fresh=draftFromInventory(),d=D();
ids.forEach(function(sid){(SEC_KEYS[sid]||[]).forEach(function(k){d[k]=fresh[k];});HV.dirty[sid]=false;if(sid==='xdet')XD.ed={};});
d.preset=presetOf(d);
}
function syncDraft(savedId){
var ids=Object.keys(SEC_KEYS).filter(function(sid){return sid===savedId||!HV.dirty[sid];});
restoreSections(ids);HV.dirty[savedId]=false;if(savedId==='xdet'||!HV.dirty.xdet)XD.ed={};
}
function levelText(l){var x=LEVELS()[(l||D().level)-1]||LEVELS()[2];return x[0]+' · '+t('проверка раз в '+x[1]+' с','check every '+x[1]+' s');}
function presetName(){return {calm:t('Спокойно','Calm'),balanced:t('Обычно','Normal'),fast:t('Быстро','Fast'),custom:t('Свои значения','Custom')}[D().preset];}
function presetHint(id){var v=presetValues(id);return t(v.failures+' ошибки · пауза '+v.cooldown+' с · возврат после '+v.primary_successes+' проверок за '+v.primary_stable+' с',v.failures+' failures · pause '+v.cooldown+' s · return after '+v.primary_successes+' checks over '+v.primary_stable+' s');}
function hintCodes(h){return String(h).replace(/\(([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\)/g,function(all,k){return codeOk(k)&&(typeof codeTitle==='function'&&codeTitle(k))?'('+codeFull(k)+')':all;});}
function fNum(k,label,min,max,unit,hint){return '<div class="f"><label for="s-'+k+'">'+label+'</label><span><input type="number" id="s-'+k+'" data-set="'+k+'" min="'+min+'" max="'+max+'" value="'+esc(D()[k])+'"> <span class="small mute">'+(unit||'')+'</span></span>'+(hint?'<div class="h">'+hintCodes(hint)+' · '+min+'–'+max+'</div>':'<div class="h">'+min+'–'+max+'</div>')+'</div>';}
function fSel(k,label,opts,hint,disabled){return '<div class="f"><label for="s-'+k+'">'+label+'</label><select id="s-'+k+'" data-set="'+k+'"'+(disabled?' disabled':'')+'>'+opts.map(function(o){return '<option value="'+esc(o[0])+'"'+(String(D()[k])===String(o[0])?' selected':'')+'>'+esc(o[1])+'</option>';}).join('')+'</select>'+(hint?'<div class="h">'+hintCodes(hint)+'</div>':'')+'</div>';}
function fTog(k,label,hint,disabled,id){id=id||'s-'+k;return '<div class="f"><label for="'+id+'">'+label+'</label><input class="tg" type="checkbox" id="'+id+'" data-set="'+k+'"'+(D()[k]?' checked':'')+(disabled?' disabled':'')+'>'+(hint?'<div class="h">'+hintCodes(hint)+'</div>':'')+'</div>';}
function fTxt(k,label,ph,hint,type){return '<div class="f"><label for="s-'+k+'">'+label+'</label><input type="'+(type||'text')+'" id="s-'+k+'" data-set="'+k+'" value="'+esc(D()[k]||'')+'" placeholder="'+esc(ph||'')+'" autocomplete="off">'+(hint?'<div class="h">'+hint+'</div>':'')+'</div>';}
function saveBar(id,note){return '<div class="savebar"><button class="btn pri sm" data-act="save" data-sec="'+id+'">'+t('Сохранить','Save')+'</button><button class="btn sm ghost" data-act="discard" data-sec="'+id+'">'+t('Отменить','Discard')+'</button><span class="dirty" data-dirty="'+id+'" '+(HV.dirty[id]?'':'hidden')+'>'+t('есть несохранённые изменения','unsaved changes')+'</span>'+(note?'<span class="tiny mute fb100">'+note+'</span>':'')+'</div>';}
function pairOptions(){var rows=pairChoices();if(!rows.length)return [['',t('нет подходящих VPN-клиентов','no suitable VPN clients')]];return [['','—']].concat(rows.map(function(p){return [p.id,profileName(p)+' · '+(p.protocol==='wireguard'?'WireGuard':'OpenVPN')+(p.interface?' · '+p.interface:'')];}));}
var TG_ITEM_NAMES=function(){return [['brief',t('Кратко по-русски','Brief in Russian')],['minimum',t('Минимум: только серверы','Minimum: servers only')],['standard',t('Стандарт: серверы, события, трафик, контроллер','Standard: servers, events, traffic, controller')],['maximum',t('Всё','Everything')],['none',t('Ничего, кроме теста','Nothing but the test')]].concat(D().tgItems==='custom'?[['custom',t('Свой набор (как сохранён)','Custom set (as saved)')]]:[]);};
function rpSvg(kind){
var P=24,R=60,x0=78,x1=330,xf=130,xh=190,fail=t('сбой основного','primary fails'),back=t('основной снова в порядке','primary healthy again'),line;
if(kind==='hold_reserve')line='M'+x0+' '+P+'H'+xf+'L'+(xf+8)+' '+R+'H'+x1;
else if(kind==='healthy_primary')line='M'+x0+' '+P+'H'+xf+'L'+(xf+8)+' '+R+'H260L268 '+P+'H'+x1;
else line='M'+x0+' '+P+'H'+xf+'L'+(xf+8)+' '+R+'H'+(xh+10)+'L'+(xh+18)+' '+P+'H'+x1;
var mark=kind==='healthy_primary'?'<path class="rp-br" d="M'+xh+' 80V84H260V80"/><text class="rp-tx rp-mid" x="225" y="96">'+esc(t('защитное время','guard time'))+'</text>':
kind==='priority_channel'?'<path class="rp-br" d="M'+xh+' 80V84H'+(xh+10)+'V80"/><text class="rp-tx" x="'+(xh+14)+'" y="88">'+esc(t('~10 с проверки','~10 s check'))+'</text>':'';
var label=kind==='hold_reserve'?t('Схема: основной сбоит, интернет уходит на запасной и остаётся там.','Diagram: the primary fails, internet moves to the reserve and stays there.'):
kind==='healthy_primary'?t('Схема: интернет уходит на запасной, после защитного времени возвращается на основной.','Diagram: internet moves to the reserve and returns to the primary after a guard time.'):
t('Схема: после «основной снова в порядке» интернет возвращается на основной примерно через 10 секунд проверки.','Diagram: after "primary healthy again" internet returns to the primary after about 10 seconds of checking.');
return '<svg class="rp-svg" viewBox="0 0 340 100" role="img" aria-label="'+esc(label)+'" data-rp-svg="'+kind+'">'+
'<line class="rp-lane" x1="'+x0+'" y1="'+P+'" x2="'+x1+'" y2="'+P+'"/><line class="rp-lane" x1="'+x0+'" y1="'+R+'" x2="'+x1+'" y2="'+R+'"/>'+
'<text class="rp-tx" x="4" y="'+(P+3)+'">'+esc(t('Основной','Primary'))+'</text><text class="rp-tx" x="4" y="'+(R+3)+'">'+esc(t('Запасной','Reserve'))+'</text>'+
'<line class="rp-ev rp-bad" x1="'+xf+'" y1="12" x2="'+xf+'" y2="74"/><text class="rp-tx rp-mid" x="'+xf+'" y="9">'+esc(fail)+'</text>'+
'<line class="rp-ev rp-ok" x1="'+xh+'" y1="12" x2="'+xh+'" y2="74"/><text class="rp-tx rp-mid" x="'+(xh+50)+'" y="9">'+esc(back)+'</text>'+
'<path class="rp-path" d="'+line+'"/>'+mark+'</svg>';
}
function returnPolicyBlock(){
var d=D(),cur=d.returnPolicy,opts=[
['hold_reserve',t('Держать рабочий канал','Hold the working channel'),t('Интернет сразу и без лишних переключений: Auto остаётся на том канале, который работает. На другой канал — только если текущий перестал работать.','Internet at once and without needless switching: Auto stays on the channel that works. It moves to the other channel only if the current one stops working.'),t('Время перехода: переход только при сбое, за секунды','Switch time: only on a failure, within seconds')],
['healthy_primary',t('Возвращаться на основной, когда он стабилен','Return to the primary when it is stable'),t('Если работаем через запасной, Auto вернётся на основной, когда тот проработает без сбоев защитное время. После частых сбоев время растёт, чтобы не прыгать туда-обратно.','When running on the reserve, Auto returns to the primary once it has worked without failures for the guard time. After frequent failures the time grows, so it does not jump back and forth.'),t('Время: обычно 2,5–3 мин, после частых сбоев до ~11 мин (оценка, уточняется замером)','Time: usually 2.5–3 min, up to ~11 min after frequent failures (an estimate, to be refined by measurement)')],
['priority_channel',t('Приоритетный канал — как можно быстрее','Priority channel — as fast as possible'),t('Auto переходит на выбранный канал, как только он здоров (короткая проверка ~10 с), даже если текущий работает. Не больше 3 переходов за 15 минут — дальше пауза.','Auto moves to the chosen channel as soon as it is healthy (a short check of ~10 s), even if the current one works. At most 3 switches per 15 minutes, then a pause.'),t('Время: ~15–40 с (оценка)','Time: ~15–40 s (an estimate)')]];
return '<div class="f wide rp" data-rp="1"><div id="s-returnPolicy-l" class="rp-h">'+t('Политика возврата','Return policy')+'</div><div class="rp-g" role="radiogroup" aria-labelledby="s-returnPolicy-l">'+opts.map(function(o){
return '<div class="rp-o"><label><input type="radio" name="returnPolicy" value="'+o[0]+'" data-set="returnPolicy"'+(cur===o[0]?' checked':'')+'><b>'+esc(o[1])+'</b><span class="rp-d">'+esc(o[2])+'</span><span class="rp-t">'+esc(o[3])+'</span></label>'+rpSvg(o[0])+
(o[0]==='priority_channel'?'<div class="rp-pick"><label for="s-priorityMember">'+t('Приоритетный канал','Priority channel')+'</label><select id="s-priorityMember" data-set="priorityMember"'+(cur==='priority_channel'?'':' disabled')+'><option value="primary"'+(d.priorityMember==='reserve'?'':' selected')+'>'+t('основной','primary')+'</option><option value="reserve"'+(d.priorityMember==='reserve'?' selected':'')+'>'+t('запасной','reserve')+'</option></select></div>':'')+'</div>';}).join('')+'</div>'+
'<div class="h">'+t('В любом режиме: если текущий канал перестал работать, Auto сначала перебирает все живые серверы внутри этого канала и переходит на другой протокол, только когда живых серверов не осталось','In any mode: if the current channel stops working, Auto first tries every live server inside that channel and moves to the other protocol only when no live server is left')+'</div></div>';
}

var SECTIONS={
adv:{lvl:'x',title:function(){return t('Автоподстройка: реакция на сбои','Auto-adaptation: failure reaction');},sum:function(){var a=advSt();if(!a)return NODATA();var c=a.current;return advModeName(a.mode)+' · '+(c.failure_model==='consecutive'?t('ползунок не действует','slider inactive'):c.attached?'t = '+advNum(c.slider_t,2):c.label==='preset'?t('по умолчанию','default'):t('пользовательская','custom'))+' · '+a.window_days+' '+t('дн.','d');},
body:function(){return advSectionBody();}},
pair:{lvl:'s',title:function(){return t('Каналы: основной и резерв','Channels: primary and reserve');},sum:function(){return chName('primary')+' + '+chName('reserve');},
body:function(){return fSel('pairP',t('Основной VPN-клиент','Primary VPN client'),pairOptions())+fSel('pairR',t('Резервный VPN-клиент','Reserve VPN client'),pairOptions())+
fTog('pick',t('Подбирать лучший сервер (основной)','Pick the best server (primary)'),t('Роутер меряет серверы канала и переходит на самый быстрый, пока канал простаивает. Один выключатель на оба канала; сохраняется сразу.','The router measures the channel servers and moves to the fastest while the channel is idle. One switch for both channels; saved at once.'))+fTog('pick',t('Подбирать лучший сервер (резерв)','Pick the best server (reserve)'),'',false,'s-pickR')+fSel('deadK',t('Считать, что сервер не проходит проверку, после неудач подряд','Mark a server as failing checks after failures in a row'),[1,2,3,4,5,6,7,8,9,10].map(function(x){return [x,String(x)+(x===3?t(' (по умолчанию)',' (default)'):'')];}),t('Неудача — сервер не ответил на пробное рукопожатие, не подключился после смены или отказал во входе. Такие серверы видны в «Серверы» и в «Как Auto справлялся» с уликами и кодами; причина не установлена — это не доказательство, что сервер мёртв. Auto их не удаляет — только советует заменить. Сохраняется сразу.','A failure: the server did not answer a test handshake, did not connect after a change or refused the sign-in. Such servers are shown in «Servers» and «How Auto performed» with the evidence and codes; the cause is not established - this does not prove the server is dead. Auto never deletes them, it only recommends replacing them. Saved at once.'))+accountFields()+fTog('geo',t('Определять страну серверов через интернет','Find server countries online'),t('Если страну не видно по имени сервера, роутер спросит официальные реестры IP-адресов (RDAP). Уходит только IP сервера; ответ хранится на роутере и помечается «по реестру». Сохраняется сразу.','When the server name does not show the country, the router asks the official IP address registries (RDAP). Only the server IP is sent; the answer is kept on the router and marked "by registry". Saved at once.'))+fTog('wgfix',t('Автоисправление адресов серверов','Auto-correct server addresses'),t('GL записывает у WireGuard-серверов NordVPN общий адрес города вместо адреса самого сервера, и туннель молча не подключается. Если база NordVPN подтверждает ключ, роутер подставит адрес сервера (копия сохраняется); выключено: только предупреждение, адрес правится вручную.','GL writes a shared city address instead of the server address for NordVPN WireGuard servers, and the tunnel silently does not connect. When the NordVPN database confirms the key, the router sets the server address (a copy is kept); off: only a warning, fix the address by hand.'))+fTog('fwzone',t('Восстанавливать недостающую зону брандмауэра GL','Restore a missing GL firewall zone'),t('Если GL потерял зону брандмауэра туннеля вашей пары (например, после повторного входа в VPN-провайдера), Auto блокируется (VPN-SRV-048). Включено: роутер скопирует зону другого туннеля того же вида, сохранит копию настроек и один раз перезагрузит брандмауэр. Выключено (по умолчанию): только сообщение, туннель пересоздаётся в GL.','If GL lost the firewall zone of a tunnel of your pair (for example after you signed in to the VPN provider again), Auto is blocked (VPN-SRV-048). On: the router copies the zone of another tunnel of the same kind, keeps a copy of the settings and reloads the firewall once. Off (default): only a message, re-create the tunnel in GL.'))+fTog('lsrep',t('Заменять сервер полосы, который не проходит проверку','Replace a lane server that fails its checks'),t('Только при включённых полосах и Auto. Если проверка полосы через её туннель дважды не проходит, Auto ставит другой живой сервер того же туннеля из списка GL и проверяет его; не заработал за 60 с — возвращает прежний. Не больше 4 смен в час; каналы основной/резерв не трогаются. Сохраняется сразу.','Only with lanes and Auto on. If the lane check through its tunnel fails twice, Auto puts another live server of the same GL tunnel in and checks it; if it does not work within 60 s the previous one comes back. At most 4 changes per hour; the primary/reserve channels are never touched. Saved at once.'))+fTog('lrebind',t('Перепривязывать полосу при смене номера правила GL','Re-bind a lane when GL renumbers its rule'),t('GL может сменить номер правила полосы (например, после правки в панели). Включено (по умолчанию): роутер находит полосу по её признакам и перепривязывает настройки Auto; не нашёл однозначно — ничего не угадывает и сообщает LANE-AUTO-NOT-FOUND. Сохраняется сразу.','GL can change the number of a lane rule (for example after an edit in its panel). On (default): the router finds the lane by its signature and re-binds the Auto settings; if it is not unambiguous it guesses nothing and reports LANE-AUTO-NOT-FOUND. Saved at once.'))+fTog('nfreeze',t('Перезагрузка при зависании роутера','Reboot when the router freezes'),t('Внимание: включено — роутер перезагрузится примерно через 70 с после зависания ядра (по умолчанию выключено). Нужно, чтобы сеть вернулась без вашего участия; перезагрузка на несколько минут прерывает интернет. Если ядро прошивки не умеет это определять, ничего не меняется (NET-FREEZE-UNSUPPORTED). Сохраняется сразу.','Warning: when on, the router reboots about 70 s after a kernel freeze (off by default). Use it when the network must come back without you; the reboot interrupts the internet for a few minutes. If the firmware kernel cannot detect this, nothing changes (NET-FREEZE-UNSUPPORTED). Saved at once.'))+
'<p class="small"><a href="'+esc(glVpnUrl()||'#')+'" target="_blank" rel="noopener noreferrer" data-act="glvpn">'+t('Профили VPN в панели GL.iNet ↗','VPN profiles in the GL.iNet panel ↗')+'</a> · '+t('новые серверы добавляются там','add new servers there')+'</p>'+saveBar('pair',t('Сохранение не включает Auto. Перед следующим запуском готовность проверяется заново.','Saving does not start Auto. Readiness is checked again before the next start.'));}},
rules:{lvl:'s',title:function(){return t('Как быстро переключать','How fast to switch');},sum:function(){var d=D();return presetName()+' · '+t(d.fails+' ошибки по '+d.interval+' с, лимит '+d.attempts+' за '+d.window+' мин',d.fails+' failures × '+d.interval+' s, limit '+d.attempts+' per '+d.window+' min');},
body:function(){var d=D(),mt3000=V&&V.s.detected_router_model==='mt3000';return '<div class="presets" role="radiogroup">'+[['calm',t('Спокойно','Calm')],['balanced',t('Обычно (по умолчанию)','Normal (default)')],['fast',t('Быстро','Fast')]].map(function(p){return '<label><input type="radio" name="preset" value="'+p[0]+'" data-set="preset"'+(d.preset===p[0]?' checked':'')+'><b>'+p[1]+'</b><small>'+esc(presetHint(p[0]))+'</small></label>';}).join('')+'</div>'+
returnPolicyBlock()+
fSel('bootMode',t('После сбоя питания','After a power cut'),[['fast',t('Быстро','Fast')],['same',t('Прежний канал','Previous channel')]],t('Только через VPN.','Only via the VPN.'))+
fTog('allowDrop',t('Разрешить короткий обрыв звонков и загрузок','Allow a brief drop of calls and downloads'),t('Без этого согласия Auto не запустится: любое переключение может оборвать соединения.','Without this consent Auto will not start: any switch can interrupt connections.'))+
'<details class="more"'+(HV.open.rulesMore?' open':'')+' data-open="rulesMore"><summary>'+t('Свои значения (10 параметров)','Custom values (10 parameters)')+'</summary>'+fInterval()+fNum('fails',t('Ошибок основного до перехода','Primary failures before switching'),2,10)+fNum('resOk',t('Успешных проверок резерва','Reserve successes required'),2,10)+fNum('cooldown',t('Пауза между попытками','Pause between attempts'),60,1800,t('с','s'))+fNum('dwell',t('Минимум на резерве','Minimum time on reserve'),60,3600,t('с','s'))+fNum('attempts',t('Лимит попыток','Attempt limit'),1,10,'',t('защищает от «качелей»','prevents flapping'))+fNum('window',t('…за окно','…per window'),1,15,t('мин','min'))+fNum('retOk',t('Проверок основного для возврата','Primary checks before return'),2,10)+fNum('stab',t('Стабильность основного','Primary stability'),30,600,t('с','s'))+fNum('rescue',t('Стабильность основного, если резерв отказал','Primary stability when the reserve failed'),0,60,t('с','s'),t('0 — вся «стабильность основного»','0 = the whole primary stability'))+
fTog('fast',t('Быстрое переключение (без перестройки GL)','Fast switch (no GL rebuild)'),mt3000?t('Проверено на GL-MT3000. Сохраняется сразу.','Verified on GL-MT3000. Saved at once.'):t('Проверено только на GL-MT3000. На этой модели недоступно, пока не пройдёт проверку.','Verified only on GL-MT3000. Unavailable on this model until it passes verification.'),!mt3000)+fTog('nowait',t('Быстрый переход без ожидания GL','Fast switch without waiting for GL'),t('Переход пары (и при полосах) пишет два правила пары прямо в ядро и не ждёт пересборки GL; доказательство — проверка ядра и живая проба нового канала. Защита «только через VPN» не снимается. Выключено — как раньше: ждать GL до 50 с. Сохраняется сразу.','The pair switch (with lanes too) writes the two pair rules directly to the kernel and does not wait for the GL rebuild; the proof is the kernel check and a live probe of the new channel. The VPN-only protection stays. Off: as before, waiting for GL up to 50 s. Saved at once.'),!mt3000||!d.fast)+'<button class="btn sm" data-act="defaults">'+t('Значения по умолчанию','Default values')+'</button></details>'+
saveBar('rules',t('Правила меняются при выключенном Auto: при сохранении программа предложит остановить Auto. Сама Auto не включит.','Rules change with Auto off: saving offers to stop Auto. It never starts Auto by itself.'));}},
load:{lvl:'s',title:function(){return t('Нагрузка на роутер','Router load');},sum:function(){return levelText()+(D().boost?t(' · ускорение проверок вкл.',' · check boost on'):'');},
body:function(){var d=D();return '<div class="f wide"><label for="s-level">'+t('Уровень опроса: нагрузка ↔ надёжность','Probe level: load ↔ reliability')+' — <span data-lvl>'+esc(levelText())+'</span></label><input class="slider" type="range" id="s-level" min="1" max="5" step="1" value="'+d.level+'" data-set="level"><div class="ticks">'+LEVELS().map(function(l){return '<span>'+l[0]+'</span>';}).join('')+'</div><div class="h">'+t('Каналы падают редко; частые проверки грузят CPU. На уровнях 1–2 автоматическое ускорение включено всегда.','Channels fail rarely; frequent checks load the CPU. On levels 1–2 automatic boost is always on.')+' '+t('Больше — проверки чаще: сбой замечается раньше, но выше нагрузка на роутер и трафик. Меньше — роутер отдыхает, но сбой замечается позже. Слабый или горячий роутер — уменьшите; важны звонки и игры — увеличьте.','Bigger - more frequent checks: a failure is noticed sooner, but more router load and traffic. Smaller - the router rests, but a failure is noticed later. A weak or hot router - lower it; calls and games matter - raise it.')+'</div></div>'+
fTog('boost',t('Автоматическое ускорение','Automatic boost'),t('При первой же неудачной проверке роутер временно проверяет чаще, потом возвращается к уровню.','After the first failed check the router temporarily checks more often, then returns to the level.'),d.level<=2)+
'<details class="more"'+(HV.open.loadMore?' open':'')+' data-open="loadMore"><summary>'+t('Как измеряется отклик','How response is measured')+'</summary>'+fSel('method',t('Способ','Method'),[['icmp-1.1.1.1',t('Пинг 1.1.1.1 через каждый VPN (рекомендуется)','Ping 1.1.1.1 through each VPN (recommended)')],['icmp-8.8.8.8',t('Пинг 8.8.8.8','Ping 8.8.8.8')],['icmp-9.9.9.9',t('Пинг 9.9.9.9','Ping 9.9.9.9')],['websites',t('Три сайта по HTTPS','Three websites over HTTPS')]],t('Только для показа скорости отклика. Решения Auto принимает по своим проверкам здоровья.','Display only. Auto decides by its own health checks.'))+fSel('pingInt',t('Интервал пинга','Ping interval'),[10,20,30,60,120,300].map(function(s){return [s,s<60?s+' '+t('с','s'):s/60+' '+t('мин','min')];}))+fTog('compare',t('Мерить все способы (сравнение)','Measure all methods (comparison)'),t('Чуть больше нагрузки и трафика.','A little more load and traffic.'))+'<p class="small"><a href="#" data-act="decisions">'+t('Журнал решений: уровни и ускорение','Decision log: levels and boost')+'</a></p></details>'+
saveBar('load',t('Применяется сразу, со следующей проверки. Auto не перезапускается.','Applies from the next check. Auto is not restarted.'));}},
tg:{lvl:'s',title:function(){return t('Уведомления в Telegram','Telegram notifications');},sum:function(){var d=D();return d.tg?t('включены · '+(d.tgSchedule==='daily'?'раз в день':'каждые '+d.tgInterval+' мин'),'on · '+(d.tgSchedule==='daily'?'daily':'every '+d.tgInterval+' min')):t('выключены','off');},
body:function(){var d=D(),conf=(HV.inv.settings||{}).telegram_configured===true;return fTog('tg',t('Присылать отчёты','Send reports'))+fTxt('tgToken',t('Токен бота','Bot token'),conf?'••••••••':'123456:ABC…',t('Хранится только на роутере, на странице не показывается.','Stored on the router only, never shown on the page.')+(conf?' '+t('Пусто — оставить сохранённый.','Empty keeps the stored one.'):''),'password')+fTxt('tgChat',t('Получатель','Recipient'),t('@channel или Chat ID','@channel or Chat ID'))+(/…/.test(d.tgChat||'')?'<button class="btn sm ghost" data-act="tgshow">'+t('Показать получателя','Show recipient')+'</button>':'')+
fSel('tgSchedule',t('Когда присылать','When to send'),[['interval',t('Регулярно, через интервал','Regularly, at an interval')],['daily',t('Сводка раз в день','Daily summary')]])+(d.tgSchedule==='daily'?fSel('tgHour',t('Время сводки','Summary time'),Array.from({length:24},function(_,h){return [h,('0'+h).slice(-2)+':00'];}),t('Время Европа/Берлин','Europe/Berlin time')):fNum('tgInterval',t('Интервал отчётов','Report interval'),5,10080,t('мин','min')))+fTog('tgWeekly',t('Недельная и месячная сводка','Weekly and monthly summary'))+fSel('tgItems',t('Что присылать','What to send'),TG_ITEM_NAMES())+fSel('tgLayout',t('Вид сообщений','Message layout'),[['compact',t('Компактный (по умолчанию)','Compact (default)')],['lamps',t('Лампы и блоки','Lamps and blocks')],['timeline',t('Хронология','Timeline')]])+
'<button class="btn sm" data-act="tgtest">'+t('Отправить тестовое сообщение','Send a test message')+'</button> '+(conf?'<button class="btn sm danger" data-act="tgforget">'+t('Удалить токен','Delete the token')+'</button> ':'')+'<a class="small" href="#" data-act="help" data-h="telegram">'+t('Как получить токен и Chat ID','How to get a token and Chat ID')+'</a>'+saveBar('tg');}},
speed:{lvl:'x',title:function(){return t('Тест скорости: параметры','Speed test: parameters');},sum:function(){var d=D();return t('сервер: '+NODATA()+' · '+d.speedStreams+' потока · '+d.speedSec+' с','server: '+NODATA()+' · '+d.speedStreams+' streams · '+d.speedSec+' s');},
body:function(){return fTog('speedOn',t('Разрешить тесты скорости','Allow speed tests'),t('Во время теста Auto ставится на паузу и сам продолжает. Есть суточная квота.','Auto pauses during a test and resumes by itself. Daily quota applies.'))+'<div class="f"><label for="s-speedSrv">'+t('Сервер для теста','Test server')+'</label><select id="s-speedSrv" disabled><option>'+NODATA()+'</option></select><div class="h">'+t('Роутер выбирает сервер теста сам; выбора нет.','The router picks the test server itself; there is no choice.')+'</div></div>'+fNum('speedStreams',t('Параллельные потоки','Parallel streams'),1,4)+fNum('speedSec',t('Секунд на направление','Seconds per direction'),2,15,t('с','s'))+
'<details class="more"'+(HV.open.speedMore?' open':'')+' data-open="speedMore"><summary>'+t('Квоты','Quotas')+'</summary>'+fNum('speedMib',t('Трафик на один тест','Traffic per test'),1,32,t('МиБ','MiB'))+fNum('speedDaily',t('Суточная квота','Daily quota'),1,1024,t('МиБ','MiB'))+fNum('speedBusy',t('Не тестировать, если трафик VPN выше','Skip while VPN traffic is above'),1,1000,t('Мбит/с','Mbit/s'))+fTog('speedNew',t('Тестировать новый сервер после подключения','Test a new server after it connects'))+'</details>'+saveBar('speed');}},
history:{lvl:'x',title:function(){return t('История и память','History and memory');},sum:function(){var d=D();return (d.mode==='work'?t('режим «Работа»','"Work" mode'):t('режим «Диагностика»','"Diagnostics" mode'))+' · '+t(d.days+' дн. · '+d.live+' записей',d.days+' days · '+d.live+' entries');},
body:function(){var sm=(HV.st||{}).stats_mode||{},stg=sm.storage||{},cap=sm.capacity||{},sum=function(prefix){var n=0,seen=false;Object.keys(stg).forEach(function(k){if(k.indexOf(prefix)===0&&Number.isFinite(stg[k])){n+=stg[k];seen=true;}});return seen?n:NaN;},mb=function(b){return Number.isFinite(b)?(Math.round(b/104857.6)/10).toFixed(1).replace('.',locale==='en'?'.':',')+' '+t('МБ','MB'):NODATA();};
return fSel('mode',t('Сбор статистики','Statistics collection'),[['work',t('Работа — только нужное, бережёт флеш','Work — essentials, saves flash')],['diagnostic',t('Диагностика — подробно, на время','Diagnostics — detailed, for a while')]],t('Диагностика сама вернётся в «Работу» по окончании срока.','Diagnostics returns to "Work" by itself at the end of the period.'))+(D().mode==='diagnostic'?fSel('diagHours',t('Срок диагностики','Diagnostics period'),[[24,'24 '+t('ч','h')],[72,'72 '+t('ч','h')],[168,'7 '+t('дн.','days')],[336,'14 '+t('дн.','days')]]):'')+fNum('days',t('Хранить подробную историю','Keep detailed history'),1,7,t('дн.','days'))+fNum('live',t('Записей в живом журнале','Live log entries'),1,2000)+
'<p class="small mute">'+t('Сейчас занято: ','In use: ')+t('ОЗУ ','RAM ')+mb(sum('ram:'))+' · '+t('флеш ','flash ')+mb(sum('flash:'))+(Number.isFinite(cap.flash_free)?' · '+t('свободно на флеш ','flash free ')+mb(cap.flash_free):'')+'.</p><button class="btn sm danger" data-act="reset">'+t('Сбросить статистику…','Reset statistics…')+'</button>'+saveBar('history',t('Срок истории и живой журнал меняются при выключенном Auto.','History period and live log change with Auto off.'));}},
ui:{lvl:'s',title:function(){return t('Язык и вид','Language and look');},sum:function(){return (locale==='ru'?'Русский':'English')+' · '+{system:t('тема как в системе','system theme'),light:t('светлая','light'),dark:t('тёмная','dark')}[HV.theme]+' · '+viewName();},
body:function(){return '<div class="f"><label>'+t('Язык','Language')+'</label><span><button class="btn sm" data-act="lang">'+(locale==='ru'?'English':'Русский')+'</button></span></div>'+fSel('theme',t('Тема','Theme'),[['system',t('Как в системе','System')],['light',t('Светлая','Light')],['dark',t('Тёмная','Dark')]])+
'<div class="f"><label>'+t('Вид','View')+'</label><span><button class="btn sm" data-act="view" data-v="'+(HV.view==='simple'?'console':'simple')+'">'+(HV.view==='simple'?t('Вид: Пульт','View: Console'):t('Вид: Простой','View: Simple'))+'</button></span><div class="h">'+t('Переключатель вида есть и в шапке, рядом с языком. Выбор хранится в этом браузере.','The view switch is also in the header next to the language. The choice is kept in this browser.')+'</div></div><p class="tiny mute">'+t('Оформления A/B/C заменены одним; меняются только язык, тема и вид.','Designs A/B/C are replaced by one; only language, theme and view change.')+'</p><button class="btn sm" data-act="rewiz">'+t('Пройти мастер заново','Run the wizard again')+'</button>';}},
system:{lvl:'x',title:function(){return t('Система и диагностика','System and diagnostics');},sum:function(){var m=readinessModel(V.st,V.now),bad=(m.checks||[]).filter(function(c){return c.state!=='pass';}).length;return (m.reported?(bad?t('готовность: '+bad+' проблем','readiness: '+bad+' problems'):t('готовность: всё на месте','readiness: all present')):t('готовность: нет свежих данных','readiness: no fresh data'))+' · '+V.monitor.title.toLowerCase();},
body:function(){return '<h3>'+t('Готовность роутера','Router readiness')+'</h3><div data-b="ready">'+readinessHTML()+'</div><div class="row mv8"><button class="btn sm" data-act="prompt" data-h="">'+t('Промпт исправления для ИИ','AI fix prompt')+'</button>'+lanHelperHTML()+'<button class="btn sm" data-act="incident">'+t('Отчёт об инцидентах (печать)','Incident report (print)')+'</button>'+(typeof vpnAddBtn==='function'?vpnAddBtn():'<button class="btn sm" data-act="vpnadd">'+t('Добавить VPN-канал','Add a VPN channel')+'</button>')+'<button class="btn sm" data-act="ownvpn">'+t('Свой VPN','Own VPN')+'</button>'+(VER().plain?'<button class="btn sm" data-act="vpnch">'+t('Каналы OpenWrt: поднять / опустить','OpenWrt channels: up / down')+'</button>':'')+'<button class="btn sm danger" data-act="restore">'+t('Вернуть как было…','Restore as it was…')+'</button></div>'+
'<h3>'+t('Служба мониторинга','Monitoring service')+'</h3><p class="row small"><i class="lamp" data-lamp="mon"></i><span data-b="mon.text"></span></p><h3 id="sensors">'+t('Датчики: WAN и ключи серверов','Sensors: WAN and server keys')+'</h3><div data-b="sensors"></div>'+monitorExtra()+expertExtra()+
'<h3 class="mt8">'+t('Живой журнал','Live log')+'</h3><div data-b="live">'+liveLogHTML()+'</div>';}},
xdet:{lvl:'x',title:function(){return t('Для эксперта → Детектор и датчики','For experts → Detector and sensors');},sum:function(){return xdSum();},
body:function(){return '<div data-secid="xdet" data-xd-host>'+(HV.open['sec-xdet']?xdBody():'')+'</div>';}},
about:{lvl:'s',title:function(){return t('О программе, условия, лицензия','About, terms, licence');},sum:function(){return 'v'+VER().app+' · '+(V&&V.terms?t('условия приняты','terms accepted'):t('условия не приняты','terms not accepted'));},
body:function(){var v=VER();return '<dl class="kv"><dt>'+t('Программа','Program')+'</dt><dd>HomenS.AI Auto VPN '+esc(v.app)+'</dd><dt>'+t('Стиль','Style')+'</dt><dd>'+esc(v.style)+'</dd><dt>'+t('Устройство','Device')+'</dt><dd>'+esc(v.model)+'</dd><dt>'+t('Разработчик','Developer')+'</dt><dd><a href="https://homensai.com" target="_blank" rel="noopener noreferrer">Serhii Khomenko · homensai.com</a></dd><dt>'+t('Условия','Terms')+'</dt><dd>'+(V&&V.terms?t('приняты вами, версия '+v.terms,'accepted by you, version '+v.terms):t('не приняты — будут предложены при включении Auto','not accepted — offered when Auto is turned on'))+'</dd></dl><p class="row mt8"><button class="btn sm" data-act="terms">'+t('Прочитать условия','Read the terms')+'</button><button class="btn sm ghost" data-act="help" data-h="backup">'+t('Обновление, откат, удаление','Update, rollback, removal')+'</button><button class="btn sm ghost" data-act="help" data-h="about-project">'+t('О проекте и откуда идея','About the project and where the idea comes from')+'</button></p><p class="small">'+t('Почему в проекте столько математики, физики и биологии. Эти эксперименты появились потому, что автор проекта, Serhii Khomenko, всегда любил эти науки, хотя они всегда давались ему непросто. Поэтому каждая идея проверяется честно: сравнением со старым способом на симуляторе и на роутере, и остаётся только то, что действительно лучше.','Why this project has so much mathematics, physics and biology. These experiments exist because the author, Serhii Khomenko, has always loved these sciences, even though they never came easily to him. That is why every idea is tested honestly: compared with the previous method in the simulator and on the router, and only what is really better is kept.')+'</p>';}}
};
function monitorExtra(){
var s=V.s,sqm=V.st.sqm,feat=[];
feat.push(t('Сброс соединений при переходе (flow_reset): ','Connection reset on switch (flow_reset): ')+(s.flow_reset===false||s.flow_reset==='0'?t('выключен','off'):s.flow_reset===true||s.flow_reset==='1'?t('включён','on'):NODATA()));
feat.push(t('Двойной DNS (dns_dual): ','Dual DNS (dns_dual): ')+(s.dns_dual===true||s.dns_dual==='1'?t('включён','on'):s.dns_dual===false||s.dns_dual==='0'?t('выключен','off'):NODATA()));
feat.push('SQM: '+(s.sqm_enabled===true?t('включён','on')+(s.sqm_upload_kbit?' · '+s.sqm_upload_kbit+' '+t('кбит/с','kbit/s'):''):s.sqm_enabled===false?t('выключен','off'):NODATA())+(sqm&&codeOk(sqm.code)?' · '+sqm.code:''));
return '<div class="row mv6" data-b="monrestore">'+B.monrestore()+'</div>'+
'<details class="more"'+(HV.open.monMore?' open':'')+' data-open="monMore"><summary>'+t('Параметры службы и функции роутера','Service parameters and router features')+'</summary>'+fInterval()+fNum('checkpoint',t('Сохранение статистики на флеш (checkpoint)','Statistics checkpoint to flash'),300,3600,t('с','s'))+fNum('probeLimit',t('Лимит профилей за раунд','Profile limit per round'),1,Math.max(16,Number(D().probeLimit)||16),'',D().probeLimit>16?t('больше 16: сохраняется как есть','above 16: kept as is'):'')+fTog('planning',t('Режим прогноза: показывать, переключил бы Auto сейчас','Forecast mode: show whether Auto would switch now'),t('Ничего не переключается.','Nothing is switched.'))+saveBar('monitor',t('Меняется при выключенном Auto.','Changes with Auto off.'))+
'<ul class="small ulsm">'+feat.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul><p class="tiny mute">'+t('Эти три функции меняются только в /etc/config/homensai_vpn (на странице их нет, как и раньше).','These three features change only in /etc/config/homensai_vpn (not on the page, as before).')+'</p></details>';
}
function expertExtra(){
return '<details class="more"'+(HV.open.detectMore?' open':'')+' data-open="detectMore"><summary>'+t('Эксперт: детектор сбоя и выбор сервера','Expert: failure detector and server pick')+'</summary><div data-secid="detect">'+
fSel('failModel',t('Детектор сбоя канала','Channel failure detector'),[['hmm',t('Стандартный — модель HMM (по умолчанию)','Standard — HMM model (default)')],['hmm-fast',t('Быстрый — модель HMM, уходит раньше','Fast — HMM model, leaves earlier')],['consecutive',t('Прежнее правило: ошибки подряд','Previous rule: failures in a row')]],
t('Модель HMM решает по вероятности, что сбой не короткий: стандартная обычно не уходит ради сбоев короче 20 с (это склонность, не гарантия); быстрая уходит примерно на 4 с раньше, но и на большинстве сбоев по 20 с. «Ошибок основного до перехода» действует только для прежнего правила. Добавка к модели HMM «или N ошибок подряд» — отдельная настройка hmm_or_failures (её выставляет быстрый край общего ползунка); это поле её не меняет. Меняется при выключенном Auto.','The HMM model decides by the probability that the outage is not a blip: Standard usually does not leave for blips shorter than 20 s (a tendency, not a guarantee); Fast leaves about 4 s earlier but also on most 20 s blips. "Primary failures before switching" applies to the previous rule only. The extra "or N failures in a row" rule of the HMM model is a separate setting, hmm_or_failures (set by the fast end of the master slider); this field does not change it. Changes with Auto off.'))+
fSel('pickModel',t('Подбор лучшего сервера','Best-server pick'),[['simple',t('Простой — правило 20 % (по умолчанию)','Simple — the 20 % rule (default)')],['bayes',t('Байесовский — реже лишние смены и пробы','Bayesian — fewer useless changes and probes')]],
t('Действует, когда включено «Подбирать лучший сервер». Байесовский находит лучший сервер медленнее.','Applies when "Pick the best server" is on. Bayesian finds a better server more slowly.'))+
saveBar('detect',t('Детектор меняется при выключенном Auto: при сохранении программа предложит остановить Auto. Сама Auto не включит.','The detector changes with Auto off: saving offers to stop Auto. It never starts Auto by itself.'))+'</div></details>';
}
function xsLink(a){return '<p><a href="#exp" data-act="'+a+'" data-p="exp" data-t="exp">'+t('Экспериментальные настройки','Experimental settings')+' →</a></p>';}
var XD={ed:{},u:null,wait:false};
function xEnv(){return {t:t,esc:esc,HV:HV,XD:XD,ADV:ADV,saveBar:saveBar,needsStop:needsStop,rpcCall:rpcCall,draft:draftFromInventory,modal:modal,toast:toast,codeNotice:codeNotice,$$:$$,advNum:advNum,advRpc:advRpc,fill:xdFill,advChart:advChart,advLegend:advLegend,VER:VER,P95_MIN_N:P95_MIN_N,p95Text:p95Text,p95UpperText:p95UpperText,p95MaxText:p95MaxText,p95MaxClaim:p95MaxClaim};}
function xdU(){var a=LAZY_HELP.api;if(!XD.u&&a&&a.expertUI)XD.u=a.expertUI(xEnv());return XD.u;}
function xdLoad(){if(xdU()){xdFill();return;}if(XD.wait||XD.none||LAZY_HELP.failed)return;XD.wait=true;helpApi().catch(function(){}).then(function(){XD.wait=false;if(!xdU())XD.none=true;if(HV.root)render();});}
function xdBody(){var u=xdU();if(u)return xdOwnWrap(u.body());xdLoad();return '<p class="small mute" data-xd-wait>'+(LAZY_HELP.failed||XD.none?helpFail():t('Загрузка…','Loading…'))+'</p>';}
function xdOwnWrap(h){if(typeof ssetGl!=='function'||ssetGl())return h;
return '<p class="note" data-xd-own>'+t('Эти 19 настроек — детектор сбоя и датчики Auto режима «GL». Сейчас VPN ведёт «Свой VPN»: сбой определяет модуль, его правила — «Настройки › Свой VPN › Остановки». Значения ниже можно менять заранее: они заработают после переключения на «GL».',
'These 19 settings are the failure detector and the sensors of Auto in the «GL» mode. «Own VPN» runs the VPN now: the module decides on a failure, its rules are in Settings › Own VPN › Stops. The values below can be changed in advance: they apply after switching to «GL».')+' <a href="#" data-act="sset" data-v="stops">'+t('Остановки','Stops')+' ›</a></p>'+
'<details class="more" data-open="xdOwnAll"'+(HV.open.xdOwnAll?' open':'')+'><summary>'+t('Показать 19 настроек режима «GL»','Show the 19 settings of the «GL» mode')+'</summary>'+h+'</details>';}
function xdFill(){var h=$('[data-xd-host]',HV.root);if(h&&HV.open['sec-xdet'])h.innerHTML=xdBody();}
function xdSum(){var u=xdU();return u?u.sum():t('19 настроек','19 settings');}
function xdInput(el,ev){if(!el.dataset||!el.dataset.xd)return false;var u=xdU();if(u)u.input(el,ev);return true;}
var SEC_HELP={pair:'setup-guide',rules:'planner-wait',load:'probe-boost',tg:'telegram',adv:'auto-adaptation',xdet:'auto-logic',speed:'website-response',history:'history-retention',system:'router-preparation',about:'about-project'};
function secHTML(id,o){o=o||{};var s=SECTIONS[id];
return '<details class="sec" id="sec-'+id+'" data-open="sec-'+id+'"'+(HV.open['sec-'+id]||o.open?' open':'')+'><summary><span class="t"><b>'+s.title()+hq(SEC_HELP[id],s.title())+'</b><span>'+esc(secSum(id))+'</span></span></summary><div class="body"><div class="h8"></div>'+s.body()+'</div></details>';}
function secBody(id){return SECTIONS[id].body();}
function secSum(id){return SECTIONS[id].sum()+(HV.dirty[id]?' · '+t('не сохранено','not saved'):'');}
function tgChatClean(v){var s=String(v||'').trim(),m=s.match(/(?:^|\s)id\s*[:=]?\s*(-?\d{1,20})[ \t]*(?:\r?\n|$)/i);return m?m[1]:s;}
function saveFail(code){failModal(t('Не сохранено','Not saved'),codeOk(code)?code:'SETUP-SAVE-FAILED');if(!LAZY_HELP.api)helpApi().catch(function(){}).then(function(){$$('[data-code-hint]').forEach(function(n){n.innerHTML=codeHint(n.dataset.codeHint);});});}
function saved(id,msg){HV.dirty[id]=false;return reloadInventory().then(function(){syncDraft(id);render();toast(msg||t('Сохранено. Роутер подтвердил.','Saved. Confirmed by the router.'));});}
function needsStop(){V=snap();return V.d.actionStop||V.control.on||V.control.transitioning;}
function withAutoOff(id,run){
if(!needsStop())return run();
modal({title:t('Сначала остановить Auto','Stop Auto first'),body:'<p>'+t('Эти настройки меняются только при выключенном Auto (CONFIG-STOP-AUTO-FIRST). Остановить Auto и сохранить? После сохранения Auto останется выключенным — включите его сами.','These settings change only with Auto off (CONFIG-STOP-AUTO-FIRST). Stop Auto and save? Auto stays off afterwards — turn it on yourself.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Остановить Auto и сохранить','Stop Auto and save'),cls:'pri',fn:function(){
if(HV.busy.save)return;HV.busy.save=true;
autoCommand(true);var until=Date.now()+150000,release=function(){HV.busy.save=false;};
(function wait(){refreshNow().then(function(){V=snap();if(!needsStop()&&!V.op){release();return run();}if(Date.now()<until)setTimeout(wait,3000);else{release();failModal(t('Не сохранено','Not saved'),'CONFIG-STOP-AUTO-FIRST',t('роутер не подтвердил остановку Auto','the router did not confirm that Auto stopped'));}}).catch(release);})();
}}]});
}
function serversRows(){
var rows=(HV.inv.servers||[]);
return (HV.inv.profiles||[]).map(function(p){var r=rows.filter(function(x){return x.profile===p.id;})[0]||{};return {profile:p.id,name:r.name!=null?r.name:(p.name||p.id),channel:r.channel!=null?r.channel:'default',priority:Number(r.priority!=null?r.priority:100),enabled:r.enabled!==false};});
}
function fInterval(){return '<div class="f"><label>'+t('Интервал проверки','Check interval')+'</label><b>'+(Number(HV.inv.settings.interval)||10)+' '+t('с','s')+'</b><div class="h">'+t('См. «Нагрузка на роутер»','See «Router load»')+'</div></div>';}
function batchCall(parts){return rpcCall('setup_batch',['parts'])(parts);}
function recoveryArgs(d,model){var N=Number,a={failures:N(d.fails),successes:N(d.resOk),cooldown:N(d.cooldown),min_dwell:N(d.dwell),return_policy:d.returnPolicy,primary_successes:N(d.retOk),primary_stable:N(d.stab),attempt_limit:N(d.attempts),attempt_window:N(d.window),rescue_stable:N(d.rescue),priority_member:d.priorityMember==='reserve'?'reserve':'primary'};if(model)a.failure_model=model;return a;}
function callObj(m,o){var k=Object.keys(o);return rpcCall(m,k).apply(null,k.map(function(x){return o[x];}));}
function systemArgs(pairP,pairR,allowDrop){var s=HV.inv.settings||{};return {source:pairP,target:pairR,interval:Number(s.interval)||10,duration:Number(s.native_duration)||10,session_loss:allowDrop===true,servers:serversRows()};}
function okSaved(r,c){if(!(r&&r.saved===true))throw {code:c?(r&&r.code)||c:r&&r.code};}
function savePair(d,done){
if(!d.pairP||!d.pairR||d.pairP===d.pairR)return needTwo();
return rpcCall('setup_check')().then(function(c){if(!(c&&c.passed===true))throw {code:'SETUP-CHECK-FAILED'};
var s=HV.inv.settings||{};return rpcCall('setup_system',['source','target','interval','duration','session_loss','servers'])(pairIdForSave('source',d.pairP),pairIdForSave('target',d.pairR),Number(s.interval)||10,Number(s.native_duration)||10,d.allowDrop===true,serversRows());})
.then(function(r){okSaved(r);return done();});
}
function saveSection(id){
var d=D();if(HV.busy.save){toast(t('Сохранение уже идёт. Дождитесь ответа роутера.','A save is already in progress. Wait for the router.'));return;}
var run=function(p){HV.busy.save=true;return Promise.resolve().then(p).catch(function(e){saveFail(e&&e.code?e.code:e&&e.message&&codeOk(e.message)?e.message:'SETUP-SAVE-UNCONFIRMED');}).finally(function(){HV.busy.save=false;});};
if(id==='pair')return withAutoOff(id,function(){return run(function(){return savePair({pairP:d.pairP,pairR:d.pairR,allowDrop:((HV.inv||{}).settings||{}).native_session_loss===true},function(){return saved('pair');});});});
if(id==='rules')return withAutoOff(id,function(){return run(function(){
var s=HV.inv.settings||{},rec=recoveryArgs(d);
if((s.native_session_loss===true)===(d.allowDrop===true))return callObj('setup_recovery',rec).then(function(r){okSaved(r,'RECOVERY-SAVE-FAILED');return saved('rules');});
var pP=currentPairId('source'),pR=currentPairId('target');if(!pP||!pR||pP===pR)return needTwo();
return rpcCall('setup_check')().then(function(c){if(!(c&&c.passed===true))throw {code:'SETUP-CHECK-FAILED'};
return batchCall([{method:'setup_recovery',args:rec},{method:'setup_system',args:systemArgs(pairIdForSave('source',pP),pairIdForSave('target',pR),d.allowDrop)}]);})
.then(function(r){okSaved(r,'RECOVERY-SAVE-FAILED');return saved('rules');});});});
if(id==='detect'){
var s0=HV.inv.settings||{},cur=draftFromInventory(),modelChanged=d.failModel!==cur.failModel,pickChanged=d.pickModel!==cur.pickModel;
var pickArgs={metric:s0.response_metric||'icmp-1.1.1.1',server_pick_model:d.pickModel};
if(modelChanged&&pickChanged)return withAutoOff(id,function(){return run(function(){return batchCall([{method:'setup_recovery',args:recoveryArgs(cur,d.failModel)},{method:'setup_response',args:pickArgs}])
.then(function(r){okSaved(r,'RECOVERY-SAVE-FAILED');return saved('detect');});});});
var pick=function(){return pickChanged?rpcCall('setup_response',['metric','server_pick_model'])(pickArgs.metric,d.pickModel).then(okSaved):Promise.resolve();};
var model=function(){return callObj('setup_recovery',recoveryArgs(cur,d.failModel)).then(function(r){okSaved(r,'RECOVERY-SAVE-FAILED');});};
if(modelChanged)return withAutoOff(id,function(){return run(function(){return model().then(pick).then(function(){return saved('detect');});});});
return run(function(){return pick().then(function(){return saved('detect');});});
}
if(id==='xdet'){var u=xdU(),ch=u&&u.prep();if(!ch)return;
var job=function(){return run(function(){return u.send(ch).then(function(){return saved('xdet');},function(e){return reloadInventory().then(function(){render();throw e;});});});};
return ch.some(function(f){return f.stop;})?withAutoOff(id,job):job();}
if(id==='load')return run(function(){
return batchCall([{method:'setup_probe',args:{level:Number(d.level),boost:d.level<=2?true:d.boost===true}},
{method:'setup_response',args:{metric:d.method,compare:d.compare===true,fast_switch:d.fast===true,ping_interval:Number(d.pingInt)}}])
.then(function(r){okSaved(r,'PROBE-SETTINGS-FAILED');return saved('load');});});
if(id==='tg')return run(function(){
var items=d.tgItems==='custom'?(HV.inv.settings||{}).telegram_items||'':d.tgItems==='none'?'none':TG_PRESETS[d.tgItems].join(',');
return rpcCall('setup_telegram',['token','chat','enabled','interval','schedule','hour','weekly','monthly','items','layout'])(String(d.tgToken||'').trim(),tgChatClean(d.tgChat),d.tg===true,Number(d.tgInterval),d.tgSchedule,Number(d.tgHour),d.tgWeekly===true,d.tgWeekly===true,items,['compact','lamps','timeline'].indexOf(d.tgLayout)>=0?d.tgLayout:'compact')
.then(function(r){okSaved(r);return saved('tg');});});
if(id==='speed')return run(function(){
if(Number(d.speedMib)>Number(d.speedDaily))throw {code:'SPEED-DAILY-LIMIT'};
return rpcCall('setup_speed',['enabled','auto_new','budget_mib','duration','streams','daily_mib','busy_mbps'])(d.speedOn===true,d.speedNew===true,Number(d.speedMib),Number(d.speedSec),Number(d.speedStreams),Number(d.speedDaily),Number(d.speedBusy))
.then(function(r){okSaved(r);return saved('speed');});});
if(id==='history'||id==='monitor')return withAutoOff(id,function(){return run(function(){
var s=HV.inv.settings||{},own=function(v,x){return Number.isFinite(Number(v))&&v!==''&&v!=null?Number(v):x;};
var mon={interval:Number(s.interval)||10,checkpoint:Number(id==='monitor'?d.checkpoint:Number(s.checkpoint)||900),probe_limit:Number(id==='monitor'?d.probeLimit:Number(s.probe_limit)||16),
planning_enabled:id==='monitor'?d.planning===true:s.plan_enabled===true,live_log_limit:id==='history'?Number(d.live):own(s.live_log_limit,2000),history_days:id==='history'?Number(d.days):own(s.history_days,7)};
var job=id==='history'?batchCall([{method:'setup_stats',args:d.mode==='diagnostic'?{mode:'diagnostic',hours:Number(d.diagHours)}:{mode:'work'}},{method:'setup_monitor',args:mon}])
:callObj('setup_monitor',mon);
return job.then(function(r){okSaved(r);return saved(id);});});});
}
var NUM_SAVE={deadK:[3,1,10],authK:[3,1,10],accLim:[10,1,50],accOther:[0,0,50]};
function numSetting(v,r){var x=Math.round(Number(v));return v!==''&&v!=null&&Number.isFinite(x)?Math.min(r[2],Math.max(r[1],x)):r[0];}
function numOpts(r){var o=[];for(var x=r[1];x<=r[2];x++)o.push([x,String(x)+(x===r[0]?t(' (по умолчанию)',' (default)'):'')]);return o;}
function accountFields(){
return fSel('authK',t('Исключать сервер после отказов во входе подряд (AUTH_FAILED)','Exclude a server after sign-in refusals in a row (AUTH_FAILED)'),numOpts(NUM_SAVE.authK),t('Как клиент NordVPN: на первые отказы сервер не исключается — пауза 120 с и повтор (OVPN-AUTH-RETRY-PAUSED); на этом числе отказов подряд сервер исключается на 30 мин. Отказы с двух разных серверов за 10 мин или при занятых подключениях аккаунта — это аккаунт, а не сервер: никого не исключаем (ACCOUNT-SESSION-LIMIT-SUSPECTED). Действует и для пары, и для полос. Сохраняется сразу.','Like the NordVPN client: the first refusals do not exclude the server - a 120 s pause and a retry (OVPN-AUTH-RETRY-PAUSED); at this number of refusals in a row the server is excluded for 30 min. Refusals from two different servers within 10 min, or while the account connections are taken, are the account, not the server: nothing is excluded (ACCOUNT-SESSION-LIMIT-SUSPECTED). Applies to the pair and to the lanes. Saved at once.'))+
fSel('accLim',t('Лимит подключений аккаунта','Account connection limit'),numOpts(NUM_SAVE.accLim),t('Сколько одновременных подключений разрешает ваш аккаунт VPN (у NordVPN — 10 устройств). Auto не открывает пробное подключение сверх лимита (ACCOUNT-SESSION-BUDGET-FULL): смена сервера тогда идёт без пробы. Сохраняется сразу.','How many simultaneous connections your VPN account allows (NordVPN: 10 devices). Auto never opens a test connection beyond the limit (ACCOUNT-SESSION-BUDGET-FULL): a server change then goes without a probe. Saved at once.'))+
fSel('accOther',t('Занято другими устройствами','Used by other devices'),numOpts(NUM_SAVE.accOther),t('Сколько подключений этого же аккаунта держат ваши другие устройства (второй роутер, телефон, ноутбук). Роутер их не видит — укажите сами. Занято = наши туннели + это число. Сохраняется сразу.','How many connections of the same account your other devices hold (another router, a phone, a laptop). The router cannot see them - set the number yourself. Used = our tunnels + this number. Saved at once.'))+
'<div data-b="acct"></div>';
}
function catalogueEscape(v){return esc(v);}
function accountCodeHTML(code,extra){return codeNotice(code,extra)+errorDbSlot(code,locale);}
function accountSessionsHTML(){
var pick=(V.st||{}).server_pick,s=(HV.inv||{}).settings||{},rows=pick&&Array.isArray(pick.accounts)?pick.accounts.filter(function(a){return a&&typeof a.account==='string';}):[];
var lim=numSetting(s.account_sessions_limit,NUM_SAVE.accLim),oth=numSetting(s.account_sessions_other,NUM_SAVE.accOther),full=false,near=false,out='';
var num=function(v){return Number.isInteger(v)&&v>=0;};
if(!rows.length)out='<p class="small"><b>'+t('Подключения аккаунта: ','Account connections: ')+'</b>'+t('наших — нет данных от роутера','ours - no data from the router yet')+'; '+t('другие устройства ','other devices ')+oth+'; '+t('лимит ','limit ')+lim+'</p>';
rows.forEach(function(a){
var ours=num(a.sessions)?a.sessions:0,o=num(a.other)?a.other:oth,m=num(a.limit)&&a.limit>0?a.limit:lim,used=num(a.used)?a.used:ours+o;
var cls=used>=m?'bad':used>=m-1?'warn':'ok';if(used>=m)full=true;else if(used>=m-1)near=true;
out+='<p class="small"><b>'+t('Подключения аккаунта','Account connections')+(rows.length>1||a.account.indexOf(':')<0?' '+esc(a.account):'')+': </b><span class="chip '+cls+'">'+t('занято ','used ')+used+t(' из ',' of ')+m+'</span></p>'+
'<p class="tiny mute">'+t('наши: ','ours: ')+ours+' (WireGuard '+(num(a.wireguard)?a.wireguard:0)+', OpenVPN '+(num(a.openvpn)?a.openvpn:0)+') · '+t('другие устройства: ','other devices: ')+o+t(' (настройка)',' (setting)')+'</p>';
});
if(full)out+=accountCodeHTML('ACCOUNT-SESSION-BUDGET-FULL');
else if(near)out+='<p class="tiny mute">'+t('Свободно одно подключение: отказ во входе (AUTH_FAILED) сейчас считается проблемой аккаунта, а не сервера.','One connection free: a sign-in refusal (AUTH_FAILED) now counts as the account, not the server.')+'</p>';
var al=pick&&pick.account_limit;
if(al&&al.code==='ACCOUNT-SESSION-LIMIT-SUSPECTED'){var hosts=Array.isArray(al.hosts)?al.hosts.filter(function(h){return typeof h==='string';}).join(', '):'';
out+=accountCodeHTML(al.code,(hosts?t('хосты: ','hosts: ')+hosts:'')+(Number.isFinite(al.until)?(hosts?'; ':'')+t('новых сессий OpenVPN нет до ','no new OpenVPN sessions until ')+fmtTime(al.until):''));}
return '<div class="acct">'+out+'</div>';
}
var SIQ={q:[],busy:false,last:-1e9,timer:null},SIQ_GAP=2100,SIQ_RETRY=3;
function saveQueued(k){return SIQ.q.some(function(x){return x.k===k;});}
function siqQueuedToast(){toast(t('В очереди: сохранится автоматически через пару секунд.','Queued: it is saved automatically in a couple of seconds.'));}
function saveImmediate(k,v){
return new Promise(function(res){
var x=SIQ.q.filter(function(y){return y.k===k;})[0];
if(x){x.v=v;x.done.push(res);}else SIQ.q.push({k:k,v:v,n:0,done:[res]});
if(SIQ.busy||Date.now()-SIQ.last<SIQ_GAP){siqQueuedToast();siqMark();}
siqPump();
});
}
function siqMark(){if(!HV.root)return;$$('[data-set]',HV.root).forEach(function(el){var k=el.dataset.set,row=el.closest&&el.closest('label,.row,tr,div'),m=row&&row.querySelector('[data-siq]');
if(saveQueued(k)){if(row&&!m){m=document.createElement('span');m.className='chip warn small';m.setAttribute('data-siq',k);m.textContent=t('в очереди','queued');row.appendChild(m);}}
else if(m)m.parentNode.removeChild(m);});}
function siqPump(){
if(SIQ.busy||!SIQ.q.length)return;
var gap=SIQ_GAP-(Date.now()-SIQ.last);
if(gap>0){if(!SIQ.timer)SIQ.timer=setTimeout(function(){SIQ.timer=null;SIQ.last=-1e9;siqPump();},gap);return;}
var x=SIQ.q.shift();SIQ.busy=true;SIQ.last=Date.now();
var requeue=function(){if(x.n>=SIQ_RETRY)return false;x.n++;var y=SIQ.q.filter(function(z){return z.k===x.k;})[0];
if(y)y.done=x.done.concat(y.done);else SIQ.q.unshift(x);return true;};
var fin=function(again){SIQ.busy=false;if(!again)x.done.forEach(function(f){f();});siqMark();siqPump();};
saveImmediateNow(x.k,x.v,requeue).then(fin,function(){fin(false);});
}
function saveImmediateNow(k,v,requeue){
var s=HV.inv.settings||{},key={pick:'server_pick',fast:'fast_switch',nowait:'switch_nowait',bootMode:'boot_mode',geo:'server_country_lookup',wgfix:'wg_endpoint_fix',fwzone:'fw_zone_restore',lsrep:'lane_server_repair',lrebind:'lanes_rebind',nfreeze:'net_freeze_reboot',deadK:'dead_server_after',authK:'server_auth_fails',accLim:'account_sessions_limit',accOther:'account_sessions_other',extMode:'provider_check'}[k],b=k==='bootMode'||k==='extMode',num=Object.prototype.hasOwnProperty.call(NUM_SAVE,k),val=b?v:num?Number(v):v===true,back=function(src,inv){D()[k]=k==='extMode'?extModeOf(src.provider_check):b?src.boot_mode||'fast':num?numSetting(src[key],NUM_SAVE[k]):inv;render();},no=function(c){if(c==='RPC-RATE-LIMIT'&&requeue&&requeue()){siqQueuedToast();return true;}saveFail(c);if(c==='SETUP-SAVE-UNCONFIRMED'||c==='RPC-BRIDGE-UNCONFIRMED'){return reloadInventory().then(function(){var s2=HV.inv.settings||{};back(s2,typeof s2[key]==='boolean'?s2[key]:!v);},function(){back(s,!v);});}back(s,!v);};
return rpcCall('setup_response',['metric',key])(s.response_metric||'icmp-1.1.1.1',val).then(function(r){if(r&&r.saved===true){s[key]=D()[k]=val;toast(k==='pick'||k==='geo'||k==='wgfix'||k==='lsrep'||k==='lrebind'||num?t('Сохранено. Роутер применит со следующей проверки серверов.','Saved. The router applies it at the next server check.'):t('Сохранено.','Saved.'));render();}else return no(r&&r.code);}).catch(function(){no('SETUP-SAVE-UNCONFIRMED');});
}
function discardSection(id){if(!HV.draft)HV.draft=draftFromInventory();restoreSections([id]);render();}
function secOf(el){var x=el.closest('[data-secid]');if(x)return x.dataset.secid;var s=el.closest('details.sec');if(s)return s.id.replace('sec-','');var b=el.closest('.savebar');return b?null:null;}
function tgShow(){if(HV.busy.tgshow)return;HV.busy.tgshow=true;rpcCall('telegram_destination')().then(function(r){var v=r&&typeof r.destination==='string'?r.destination:'';if(!v)throw 0;D().tgChat=v;var el=$('#s-tgChat',HV.root);if(el)el.value=v;$$('[data-act="tgshow"]',HV.root).forEach(function(b){b.hidden=true;});}).catch(function(){failModal('Telegram','RPC-UNAVAILABLE');}).finally(function(){HV.busy.tgshow=false;});}
function tgTest(force){if(HV.busy.tg)return;if(HV.dirty.tg&&force!==true)return modal({title:'Telegram',body:'<p data-tg-dirty>'+t('В форме есть несохранённые изменения. Тест уйдёт по СОХРАНЁННЫМ на роутере токену и получателю, а не по набранным. Сначала нажмите «Сохранить», чтобы проверить новые.','The form has unsaved changes. The test goes with the token and recipient SAVED on the router, not the typed ones. Press «Save» first to test the new ones.')+'</p>',buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Отправить по сохранённым','Send with the saved ones'),cls:'pri',fn:function(){tgTest(true);}}]});HV.busy.tg=true;rpcCall('telegram_test')().then(function(r){var c=codeOk(r&&r.code)?r.code:'TELEGRAM-TEST-UNKNOWN';if(c==='TELEGRAM-TEST-DELIVERED')toast(t('Тестовое сообщение доставлено','Test message delivered'));else failModal('Telegram',c);}).catch(function(){failModal('Telegram','TELEGRAM-TEST-UNKNOWN');}).finally(function(){setTimeout(function(){HV.busy.tg=false;},10000);});}
function tgForget(){modal({title:t('Удалить сохранённый токен?','Delete the stored token?'),body:'<p>'+t('Отчёты в Telegram будут выключены.','Telegram reports will be turned off.')+'</p>',buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Удалить токен','Delete token'),cls:'danger',fn:function(){rpcCall('telegram_forget')().then(function(r){if(r&&r.saved===true)saved('tg',t('Токен удалён','Token deleted'));else saveFail(r&&r.code);}).catch(function(){saveFail('SETUP-SAVE-UNCONFIRMED');});}}]});}

var EXT_MODES=['manual','week','day','6h','1h','inf'];
function extModeOf(v){return EXT_MODES.indexOf(v)>=0?v:'manual';}
function extStepName(m){return {manual:t('Вручную','Manual'),week:t('раз в неделю','weekly'),day:t('раз в день','daily'),'6h':t('раз в 6 ч','every 6 h'),'1h':t('раз в час','hourly'),inf:'∞'}[extModeOf(m)];}
var EXT_HINTS={
manual:['Только по кнопке «Проверить провайдера сейчас»: 0 лишних входов (кроме ваших запусков). Для случая, когда всё работает и вы проверяете сами при подозрении.','Only by the button «Check the provider now»: 0 extra logins (except your own runs). For when everything works and you check yourself on suspicion.'],
week:['Активная разовая проверка раз в 7 дней — «на всякий случай», минимум нагрузки.','An active one-shot check every 7 days - «just in case», the least load.'],
day:['Активная разовая проверка раз в сутки, ночью, когда вы меньше пользуетесь сетью (до 6 лишних входов в сутки).','An active one-shot check once a day, at night when you use the network least (up to 6 extra logins a day).'],
'6h':['Активная разовая проверка 4 раза в сутки (до 24 лишних входов) — когда идут перебои и надо понять, когда именно.','An active one-shot check 4 times a day (up to 24 extra logins) - when there are outages and you want to know exactly when.'],
'1h':['Активная разовая проверка 24 раза в сутки (до 144 лишних входов) — короткое расследование; через 48 ч сама вернётся к «Раз в день»: частые входы сами могут вызвать ограничение у провайдера.','An active one-shot check 24 times a day (up to 144 extra logins) - a short investigation; after 48 h it returns to «Once a day» by itself: frequent logins can trigger the provider limit themselves.'],
inf:['Постоянное пассивное наблюдение (без лишних входов) + активная проверка раз в день — самый бережный к провайдеру режим (рекомендуем).','Continuous passive watching (no extra logins) + an active check once a day - the gentlest mode towards the provider (recommended).']};
var EXT_COMMON=['Каждая проверка: 2–5 мин, до 6 попыток входа, не больше одного лишнего подключения; пропускается, если лимит аккаунта занят или идёт пауза после AUTH_FAILED, или нет интернета.','Every check: 2-5 min, up to 6 login attempts, at most one extra connection; skipped when the account limit is full or a pause after AUTH_FAILED is running, or there is no Internet.'];
function extHint(m){
m=extModeOf(m);var h=EXT_HINTS[m],out=t(h[0],h[1]);
if(m==='manual')return t('Только по кнопке. ','Only by the button. ')+out;
if(m!=='inf')out+=' '+t(EXT_COMMON[0],EXT_COMMON[1]);
var r=Number(((HV.st||{}).external_causes||{}).revert_at),now=Date.now()/1000;
if(m==='1h'&&Number.isFinite(r)&&r>now){var hrs=Math.ceil((r-now)/3600);out+=' '+t('Ещё '+hrs+' ч, потом раз в день.',''+hrs+' h left, then once a day.');}
return out;
}
function extCauses(){var e=(HV.st||{}).external_causes;return e&&typeof e==='object'&&!Array.isArray(e)?e:{};}
function extList(v){return Array.isArray(v)?v.filter(function(x){return x&&typeof x==='object';}):[];}
function extText(o){return o&&typeof o==='object'?String(o[locale==='en'?'en':'ru']||''):'';}
function extConf(c){return {low:t('низкая уверенность','low confidence'),medium:t('средняя уверенность','medium confidence'),high:t('высокая уверенность','high confidence')}[c]||'';}
function extVerdict(v){return {ok:t('вход прошёл','login accepted'),precheck_ok:t('локальная предпроверка прошла (без входа на сервер)','local pre-check passed (no server login)'),silent:t('сервер молчит','server silent'),loaded:t('сервер перегружен','server overloaded'),auth_failed:t('отказ во входе','login refused'),no_connect:t('нет соединения','no connection')}[v]||String(v==null?'—':v);}
function extWhen(sec){return Number.isFinite(sec)&&sec>0?fmtTime(sec,true):'—';}
function extEvidence(ev){
if(!ev||typeof ev!=='object'||Array.isArray(ev))return '';
var parts=Object.keys(ev).slice(0,12).map(function(k){var v=ev[k];return esc(k)+'='+esc(v==null?'—':String(v));});
return parts.length?'<span class="mono">'+parts.join(' · ')+'</span>':'';
}
function extCodeLine(code,db,num){
var row=errorRow(code),ids=[];
if(typeof db==='string'&&db)ids.push(esc(db));
if(typeof num==='string'&&num)ids.push(t('Цифровой код ','Numeric code ')+esc(num));
return '<a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a>'+(row?' <b>'+esc(t(row[3],row[2]))+'</b>':'')+(ids.length?' · <span class="small mono">'+ids.join(' · ')+'</span>':'');
}
function extFindingHTML(f){
var code=String(f.pattern||f.code||''),srv=Array.isArray(f.servers)?f.servers.filter(function(s){return typeof s==='string';}).slice(0,8):[];
var cls=f.confidence==='high'?'bad':f.confidence==='medium'?'warn':'';
return '<div class="extf"><p>'+extCodeLine(code,f.db,f.numeric)+'</p>'+
'<p class="small">'+(typeof f.subject==='string'&&f.subject?t('Провайдер: ','Provider: ')+esc(f.subject)+' · ':'')+(extConf(f.confidence)?'<span class="chip '+cls+'">'+esc(extConf(f.confidence))+'</span> · ':'')+t('с ','since ')+esc(extWhen(f.since))+'</p>'+
(extEvidence(f.evidence)?'<p class="tiny mute">'+t('Цифры: ','Evidence: ')+extEvidence(f.evidence)+'</p>':'')+
(srv.length?'<p class="tiny mute">'+t('Серверы: ','Servers: ')+srv.map(esc).join(', ')+'</p>':'')+
(extText(f.explain)?'<p class="small">'+esc(extText(f.explain))+'</p>':'')+
(extText(f.advice)?'<p class="small"><b>'+t('Что делать: ','What to do: ')+'</b>'+esc(extText(f.advice))+'</p>':'')+'</div>';
}
function extReportHTML(r){
var res=extList(r.results).slice(0,12),act=extList(r.active).slice(0,8),sk=r.skipped,skTxt=Array.isArray(sk)?sk.filter(function(x){return typeof x==='string';}).join(', '):typeof sk==='string'?sk:sk===true?t('да','yes'):'';
return '<p class="small"><b>'+t('Последняя проверка: ','Last check: ')+'</b>'+esc(extWhen(r.started))+(Number.isFinite(r.finished)&&r.finished>0?' → '+esc(extWhen(r.finished)):'')+' · '+t('попыток: ','attempts: ')+esc(Number.isFinite(r.attempts)?String(r.attempts):'—')+'</p>'+
(skTxt?'<p class="tiny mute">'+t('Пропущено: ','Skipped: ')+esc(skTxt)+'</p>':'')+
(r.failed&&typeof r.failed==='object'?'<p class="small">'+t('Проверка не завершилась: ','The check did not complete: ')+extCodeLine(String(r.failed.code||'EXT-CHECK-CHILD-FAILED'),r.failed.db,r.failed.numeric)+(r.failed.kind?' · '+esc(String(r.failed.kind)):'')+'</p>':'')+
(r.wan_lost&&typeof r.wan_lost==='object'?'<p class="small">'+t('WAN пропал во время проверки: ','The WAN was lost during the check: ')+extCodeLine(String(r.wan_lost.code||'EXT-CHECK-WAN-LOST'),r.wan_lost.db,r.wan_lost.numeric)+'</p>':'')+
(res.length?'<ul class="small">'+res.map(function(x){return '<li>'+esc(x.n==null?'':String(x.n))+'. '+esc(x.kind==='wireguard'?'WireGuard':x.kind==='openvpn'?'OpenVPN':String(x.kind||''))+' · '+esc(String(x.profile||''))+(x.host?' · '+esc(String(x.host)):'')+' → <b>'+esc(extVerdict(x.verdict))+'</b></li>';}).join('')+'</ul>':'')+
(act.length?'<p class="small">'+t('По итогам проверки вероятно: ','The check suggests: ')+act.map(function(a){return extCodeLine(String(a.pattern||''),a.db,a.numeric)+(extConf(a.confidence)?' ('+esc(extConf(a.confidence))+')':'');}).join('; ')+'</p>':'<p class="small mute">'+t('По итогам проверки внешних причин не найдено.','The check found no external cause.')+'</p>');
}
function extCausesHTML(){
var e=extCauses(),s=(HV.inv||{}).settings||{},mode=extModeOf(D().extMode||s.provider_check),idx=EXT_MODES.indexOf(mode),running=e.running===true||HV.busy.extcheck===true;
var names=EXT_MODES.map(function(m,i){return '<span'+(i===idx?' class="on"':'')+'>'+esc(extStepName(m))+'</span>';}).join(' → ');
var out='<div class="f wide"><label for="s-extMode">'+t('Проверка провайдера','Provider check')+' — <span data-ext-name>'+esc(extStepName(mode))+'</span></label>'+
'<span class="row"><input class="slider" type="range" id="s-extMode" data-set="extMode" min="0" max="5" step="1" value="'+idx+'" aria-valuetext="'+esc(extStepName(mode))+'"> '+
'<button class="btn sm" data-act="extcheck"'+(running?' disabled aria-disabled="true"':'')+'>'+(running?t('Проверка идёт…','Check running…'):t('Проверить провайдера сейчас','Check the provider now'))+'</button></span>'+
'<div class="tiny mute">'+names+'</div><div class="h" data-ext-hint>'+esc(extHint(mode))+'</div></div>';
if(Number.isFinite(e.next_check)&&e.next_check>0&&mode!=='manual')out+='<p class="tiny mute">'+t('Следующая плановая проверка: ','Next scheduled check: ')+esc(extWhen(e.next_check))+'</p>';
var act=extList(e.active),checks=extList(e.checks),last=checks.length?checks[checks.length-1]:null,hist=extList(e.history);
out+='<h3>'+t('Проблемы на стороне VPN-провайдера','Problems on the VPN provider side')+'</h3>';
if(act.length)out+=act.slice(0,8).map(extFindingHTML).join('');
else out+='<p class="small">'+t('Не найдено. ','Nothing found. ')+(last&&Number.isFinite(last.finished||last.started)?t('Последняя проверка: ','Last check: ')+esc(extWhen(last.finished||last.started)):t('Проверок ещё не было.','No check has run yet.'))+'</p>';
out+='<p class="tiny mute">'+t('Это вероятные причины по косвенным признакам; роутер только сообщает о них и ничего не переключает.','These are likely causes judged from indirect signs; the router only reports them and switches nothing.')+'</p>';
if(last)out+='<details><summary>'+t('Отчёт последней проверки','Report of the last check')+'</summary>'+extReportHTML(last)+'</details>';
if(hist.length)out+='<details><summary>'+t('История','History')+'</summary><ul class="small">'+hist.slice(0,8).map(function(h){return '<li>'+extCodeLine(String(h.pattern||''))+(typeof h.subject==='string'&&h.subject?' · '+esc(h.subject):'')+' · '+esc(extWhen(h.since))+' → '+esc(extWhen(h.until))+'</li>';}).join('')+'</ul></details>';
return '<div class="extc">'+out+'</div>';
}
function extCheckNow(){
if(HV.busy.extcheck||extCauses().running===true)return;
HV.busy.extcheck=true;
rpcCall('ext_check_start')().then(function(r){
var m=r&&r.message&&typeof r.message==='object'?t(String(r.message.ru||''),String(r.message.en||'')):'';
toast(r&&r.ok===true?(r.pending===true?t('Проверка уже запрошена и ждёт роутер.','A check is already requested and waits for the router.'):t('Проверка запрошена: роутер начнёт её в ближайшие секунды.','Check requested: the router starts it within seconds.'))
:(m||(r&&r.code?String(r.code)+': ':'')+t('Запрос не принят роутером.','The router did not accept the request.')));})
.catch(function(){toast(t('Запрос не подтверждён.','The request was not confirmed.'));})
.then(function(){HV.busy.extcheck=false;refreshSoon();});
}

var ADV={curve:null,load:null,err:null,t:null,fine:null,per:'week'};
var ADV_TOUR_KEY='homensai-vpn-advisor-tour';
var ADV_SAFE={theta:[0.5,0.99,0.01],dur_b:[1,15,0.5],pg:[0.5,0.99,0.01]};
var ADV_STEPS={theta:0.01,dur_b:0.5,losses:1,pg:0.01,primary_stable:5,rescue_stable:1};
function advSt(){var a=V&&V.st&&V.st.network_advisor;return a&&typeof a==='object'&&a.current&&typeof a.current==='object'?a:null;}
function advCurveOk(c){return !!(c&&Array.isArray(c.anchors)&&c.anchors.length>=2&&Array.isArray(c.params)&&Array.isArray(c.metrics)&&c.anchors.every(function(a){return a&&Number.isFinite(a.t)&&Array.isArray(a.p)&&Array.isArray(a.m);})&&
(c.fast_anchors===undefined||Array.isArray(c.fast_anchors)&&c.fast_anchors.every(function(a){return a&&Number.isFinite(a.t)&&Array.isArray(a.p)&&Array.isArray(a.m);})));}
function advSafeNum(k,v){var s=ADV_SAFE[k],d=advDefault(),n=typeof v==='number'?v:NaN;if(!Number.isFinite(n))n=d&&d.p&&Number.isFinite(d.p[k])?d.p[k]:s[0];return Math.min(s[1],Math.max(s[0],advStep(n,s[2])));}
function advLoad(){
if(ADV.curve||ADV.load||ADV.err)return;
ADV.load=rpcCall('advisor')().then(function(r){if(advCurveOk(r&&r.curve))ADV.curve=r.curve;else ADV.err=r&&codeOk(r.code)?r.code:'ADVISOR-CURVE-INVALID';},function(){ADV.err='ADVISOR-UNAVAILABLE';})
.then(function(){ADV.load=null;if(HV.root)render();});
}
function advStep(x,s){var v=Math.floor(x/s+0.5)*s;return s>=1?Math.floor(v+0.5):Math.floor(v*100+0.5)/100;}
function advAt(t){
var c=ADV.curve,A=c.anchors,i=0;
if(t<-1e-9){
var q=null,p0={},m0={};(c.fast_anchors||[]).forEach(function(a){if(t<=a.t+1e-9)q=a;});
if(q){c.params.concat(c.fast_params||[]).forEach(function(k,j){p0[k]=j<q.p.length?q.p[j]:q.x[j-q.p.length];});c.metrics.forEach(function(k,j){m0[k]=q.m[j];});return {t:q.t,p:p0,m:m0};}
t=0;}
t=Math.min(1,Math.max(0,t));
while(i<A.length-2&&A[i+1].t<=t)i++;
var a=A[i],b=A[i+1],f=(t-a.t)/(b.t-a.t),p={},m={};
c.params.forEach(function(k,j){p[k]=advStep(a.p[j]+f*(b.p[j]-a.p[j]),(c.steps||ADV_STEPS)[k]||0.01);});
c.metrics.forEach(function(k,j){var u=a.m[j],v=b.m[j];m[k]=u==null||v==null?null:u+f*(v-u);});
return {t:Math.floor(t*100+0.5)/100,p:p,m:m};
}
function advDefault(){var c=ADV.curve,a=c&&c.alpha8,p={},m={};if(!a||!Array.isArray(a.p)||!Array.isArray(a.m))return null;c.params.forEach(function(k,j){p[k]=a.p[j];});c.metrics.forEach(function(k,j){m[k]=a.m[j];});return {p:p,m:m};}
function advNum(v,d){if(v==null||!Number.isFinite(Number(v)))return '—';var s=(Math.round(Number(v)*Math.pow(10,d||0))/Math.pow(10,d||0)).toFixed(d||0);return locale==='en'?s:s.replace('.',',');}
function advModeName(m){return {auto:t('Авто','Auto'),advice:t('Совет + «Применить»','Advice + "Apply"'),manual:t('Вручную','Manual')}[m]||m;}
function advWhere(a){var c=a.current;if(c.failure_model==='consecutive')return '<span class="chip">'+t('ползунок не действует','slider inactive')+'</span>';
if(c.attached&&Number.isFinite(c.slider_t))return '<span class="chip acc">t = '+advNum(c.slider_t,2)+' · '+advZone(c.slider_t)+'</span>';
if(c.label==='preset')return '<span class="chip warn">'+t('По умолчанию','Default')+'</span>';
return '<span class="chip vio">'+t('Пользовательская','Custom')+'</span>';}
function advZone(x){return x<0?t('быстрый сегмент','fast segment'):x<0.2?t('быстрая реакция','fast reaction'):x>0.8?t('без лишних переключений','no unnecessary switches'):t('баланс','balance');}
function advReason(o){return o?(locale==='en'?o.reason_en:o.reason_ru)||'':'';}
function advFew(r){return !r||r.state==='no-data'||r.state==='few-data';}
function advChart(tNow,tDraft,small,custom){
var c=ADV.curve;if(!c)return '<p class="small mute">'+(ADV.err?codeNotice(ADV.err):t('Кривая загружается…','Loading the curve…'))+'</p>';
var xi=c.metrics.indexOf('unnecessary_per_day'),yi=c.metrics.indexOf('downtime_s_day'),def=advDefault(),pts=c.anchors.map(function(a){return [a.m[xi],a.m[yi]];});
if(def)pts.push([def.m.unnecessary_per_day,def.m.downtime_s_day]);
[tNow,tDraft].forEach(function(v){if(Number.isFinite(v)){var m=advAt(v).m;pts.push([m.unnecessary_per_day,m.downtime_s_day]);}});
var cc=(advSt()||{}).current||{},FA=(c.fast_anchors||[]).filter(function(a){return a.t>=(cc.turbo?-0.7:cc.fast?-0.2:0)-1e-9;});
pts=pts.filter(function(p){return Number.isFinite(p[0])&&Number.isFinite(p[1]);});
var x0=Math.min.apply(null,pts.map(function(p){return p[0];})),x1=Math.max.apply(null,pts.map(function(p){return p[0];})),y0=Math.min.apply(null,pts.map(function(p){return p[1];})),y1=Math.max.apply(null,pts.map(function(p){return p[1];}));
var dx=(x1-x0)||Math.max(0.1,Math.abs(x1)*0.2),dy=(y1-y0)||Math.max(1,Math.abs(y1)*0.2);x0=Math.max(0,x0-dx*0.1);x1+=dx*0.1;y0=Math.max(0,y0-dy*0.1);y1+=dy*0.1;
var W=small?320:640,H=small?190:300,PL=small?36:48,PR=small?10:16,PT=12,PB=small?30:40;
var X=function(v){return (PL+(Math.min(x1,Math.max(x0,v))-x0)/(x1-x0)*(W-PL-PR)).toFixed(1);},Y=function(v){return (PT+(y1-Math.min(y1,Math.max(y0,v)))/(y1-y0)*(H-PT-PB)).toFixed(1);},s='';
var outOf=function(m){return m[xi]<x0||m[xi]>x1||m[yi]<y0||m[yi]>y1;},nOut=0;
for(var i=0;i<=3;i++){var yv=y0+(y1-y0)*i/3,xv=x0+(x1-x0)*i/3;
s+='<line class="ax" x1="'+PL+'" x2="'+(W-PR)+'" y1="'+Y(yv)+'" y2="'+Y(yv)+'"/><text x="'+(PL-4)+'" y="'+(Number(Y(yv))+3)+'" text-anchor="end">'+advNum(yv,0)+'</text>';
s+='<line class="ax" y1="'+PT+'" y2="'+(H-PB)+'" x1="'+X(xv)+'" x2="'+X(xv)+'"/><text x="'+X(xv)+'" y="'+(H-PB+12)+'" text-anchor="middle">'+advNum(xv,2)+'</text>';}
s+='<text x="'+((PL+W-PR)/2)+'" y="'+(H-4)+'" text-anchor="middle">'+t('лишних переключений в сутки →','unnecessary switches per day →')+'</text>';
s+='<text transform="translate(10 '+((PT+H-PB)/2)+') rotate(-90)" text-anchor="middle">'+t('простой, с/сутки ↑','downtime, s/day ↑')+'</text>';
s+='<polyline class="curve" points="'+c.anchors.map(function(a){return X(a.m[xi])+','+Y(a.m[yi]);}).join(' ')+'"/>';
c.anchors.forEach(function(a){s+='<circle class="anc" cx="'+X(a.m[xi])+'" cy="'+Y(a.m[yi])+'" r="3"/>';});
FA.forEach(function(a){var o=outOf(a.m);if(o)nOut++;s+='<circle class="anc fast'+(o?' out':'')+'" cx="'+X(a.m[xi])+'" cy="'+Y(a.m[yi])+'" r="'+(o?4:3)+'"><title>t = '+advNum(a.t,1)+' · '+advNum(a.m[xi],2)+t(' лишних в сутки · простой ',' unnecessary a day · downtime ')+advNum(a.m[yi],0)+t(' с',' s')+(o?' · '+t('вне шкалы: показана у края','outside the scale: drawn at the edge'):'')+'</title></circle>';});
if(nOut&&!small)s+='<text class="outlbl" x="'+(W-PR-2)+'" y="'+(PT+10)+'" text-anchor="end">'+t('вне шкалы: ','outside the scale: ')+nOut+' →</text>';
var PRO=small?[]:[[0,t('«Быстрая реакция»','"Fast reaction"')],[0.5,t('«Баланс»','"Balance"')],[1,t('«Без лишних»','"No unnecessary"')]].map(function(q){var m=advAt(q[0]).m;return {t:q[0],n:q[1],x:Number(X(m.unnecessary_per_day)),y:Number(Y(m.downtime_s_day))};});
if(def){var dxp=X(def.m.unnecessary_per_day),dyp=Y(def.m.downtime_s_day);s+='<rect class="mk def" x="'+(dxp-5)+'" y="'+(dyp-5)+'" width="10" height="10" transform="rotate(45 '+dxp+' '+dyp+')"><title>'+t('По умолчанию (alpha8)','Default (alpha8)')+'</title></rect>';PRO.unshift({x:Number(dxp),y:Number(dyp),k:1});}
PRO.forEach(function(p){if(!p.k)s+='<path class="mk pro" d="M'+p.x+' '+(p.y-12)+'L'+(p.x+5)+' '+(p.y-3)+'L'+(p.x-5)+' '+(p.y-3)+'Z"><title>'+esc(p.n)+' t = '+p.t+'</title></path>';});
if(!small&&xdU())s+=xdU().chartLabels(PRO,W);
if(Number.isFinite(tNow)){var n=advAt(tNow).m;s+='<circle class="now'+(custom?' custom':'')+'" cx="'+X(n.unnecessary_per_day)+'" cy="'+Y(n.downtime_s_day)+'" r="'+(small?7:9)+'"><title>'+t('Сейчас на роутере','Now on the router')+'</title></circle>';}
if(Number.isFinite(tDraft)){var d=advAt(tDraft).m;s+='<circle class="halo" cx="'+X(d.unnecessary_per_day)+'" cy="'+Y(d.downtime_s_day)+'" r="13"/><circle class="pt" cx="'+X(d.unnecessary_per_day)+'" cy="'+Y(d.downtime_s_day)+'" r="6"/>';}
return '<svg class="advchart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+t('Кривая ползунка: простой в сутки против лишних переключений в сутки; точка — положение','Slider curve: downtime per day against unnecessary switches per day; the dot is the position')+'">'+s+'</svg>';
}
function advLegend(){return '<div class="legend"><span><i class="lg-curve"></i>'+t('кривая ползунка (11 опорных точек)','slider curve (11 anchors)')+'</span><span><i class="lg-now"></i>'+t('сейчас на роутере','now on the router')+'</span><span><i class="lg-pt"></i>'+t('положение ползунка','slider position')+'</span><span><i class="lg-def"></i>'+t('по умолчанию (alpha8)','default (alpha8)')+'</span><span><i class="lg-pro"></i>'+t('готовые положения','named positions')+'</span></div><p class="tiny mute">'+t('Прогноз офлайн-модели (откалиброван по MT3000), не измерения этого роутера. Простой — секунды без интернета в сутки.','Forecast of the offline model (calibrated on the MT3000), not measurements of this router. Downtime is seconds without internet per day.')+'</p>';}
function advExpect(m,approx,p){return '<div class="expect" data-adv="expect"><b>'+t('Ожидаемо','Expected')+(approx?' ≈':'')+':</b> '+t('уход на резерв через ~','switch to the reserve after ~')+'<b>'+advNum(m.switch_after_s,0)+' '+t('с','s')+'</b> · '+t('пережидает обрывы до ~','rides out outages up to ~')+'<b>'+advNum(m.rides_out_s,0)+' '+t('с','s')+'</b> · '+t('лишних переключений ≈ ','unnecessary switches ≈ ')+'<b>'+advNum(m.unnecessary_per_day,2)+'</b> '+t('в сутки','per day')+' · '+t('простой ≈ ','downtime ≈ ')+'<b>'+advNum(m.downtime_s_day,0)+' '+t('с','s')+'</b> '+t('в сутки','per day')+'</div>'+(p&&xdU()?xdU().note(p):'');}
function advCardHTML(){
if(AUTO_RETIRED)return '<div class="hline"><i class="lamp l n"></i><h2>'+t('Автоподстройка','Auto-adaptation')+'</h2></div><p class="small mute" data-adv-retired>'+
t('Автоподстройка настраивает только Auto; пока Auto отключён, её советы и кнопки скрыты.','The auto-adaptation tunes Auto only; while Auto is off its advice and buttons are hidden.')+'</p>'+autoRetiredHTML();
var a=advSt();
if(!a)return '<div class="hline"><i class="lamp l n"></i><h2>'+t('Автоподстройка','Auto-adaptation')+'</h2></div><p class="small mute">'+t('Роутер пока не сообщает её состояние (служба мониторинга старой версии или остановлена).','The router does not report its state yet (an older or stopped monitoring service).')+'</p>';
advLoad();
var c=a.current,r=a.recommendation,few=advFew(r),off=c.failure_model==='consecutive',lamp=off?'n':few?'y':'g',lc=a.last_change,out='';
out+='<div class="hline"><i class="lamp l '+lamp+'" role="img" aria-label="'+(lamp==='g'?t('зелёный','green'):lamp==='y'?t('жёлтый','yellow'):t('серый','grey'))+'"></i><h2>'+t('Автоподстройка','Auto-adaptation')+': '+esc(advModeName(a.mode))+'</h2></div>';
out+='<p class="row small">'+advWhere(a)+'<span class="mute">'+t('окно данных ','data window ')+advNum(a.window_days,0)+' '+t(a.window_days===1?'день':'дней',a.window_days===1?'day':'days')+'</span></p>';
if(off)out+='<p class="note">'+t('Детектор «ошибки подряд»: ползунок и автоподстройка на него не действуют.','Detector "failures in a row": the slider and the adaptation do not apply to it.')+'</p>';
else if(few)out+='<p class="note warn">'+esc(advReason(r)||t('Мало данных — действуют текущие настройки.','Not enough data — the current settings stay.'))+'</p>';
else if(r)out+='<p class="small">'+esc(advReason(r))+'</p>';
out+='<dl class="kv"><dt>'+t('Последнее изменение','Last change')+'</dt><dd>'+(lc&&Number.isFinite(lc.time)?esc(fmtTime(lc.time,true))+' · '+(lc.to==null?t('свои значения','own values'):'t '+(lc.from==null?'—':advNum(lc.from,2))+' → '+advNum(lc.to,2))+' · '+esc({auto:t('автоматически','automatically'),owner:t('владелец','owner'),'owner-manual':t('владелец, вручную','owner, manual')}[lc.source]||lc.source||'')+'<br><span class="small mute">'+esc(advReason(lc))+'</span>':t('ещё не было','none yet'))+'</dd>'+advPairHTML(a)+'</dl>';
if(!off&&ADV.curve){var tn=Number.isFinite(c.t_ref)?c.t_ref:c.nearest_t;out+='<div class="advmini">'+advChart(tn,null,true,!c.attached)+'</div>'+advExpect(advAt(tn).m,!c.attached);}
else if(!off)out+=advChart(null,null,true);
out+='<p class="row mt8"><button class="btn sm" data-act="advopen">'+t('Настроить (для эксперта)','Adjust (expert)')+'</button>'+advOfferHTML()+'</p>';
return out;
}
function advPairHTML(a){var p=(a.journal||{}).pair,n=function(v){return Number.isFinite(v)?v:0;};if(!p)return '';
return '<dt>'+t('Переключения за окно','Switches in the window')+'</dt><dd data-adv="pair">Auto: '+n(p.switches)+' / '+n(p.returns)+' '+t('(уход / возврат), лишних ','(away / back), unnecessary ')+n(p.unnecessary)+' · '+t('вы: ','you: ')+n(p.owner_switches)+' / '+n(p.owner_returns)+'</dd>';}
function advOfferHTML(){return store.get(ADV_TOUR_KEY,null)===null?'<button class="btn sm pri" data-act="advtour" data-i="0">🎓 '+t('Как это работает (5 шагов)','How it works (5 steps)')+'</button><button class="btn sm ghost" data-act="advnotour">'+t('Не сейчас','Not now')+'</button>':'';}
function advCurParams(c){return {theta:c.theta,dur_b:c.dur_b,pg:c.pg,primary_stable:c.primary_stable,rescue_stable:c.rescue_stable};}
function advRows(a,draft,fine){
var c=a.current,cur=advCurParams(c),def=advDefault()||{p:{},m:{}},tn=Number.isFinite(c.t_ref)?c.t_ref:c.nearest_t,mNow=advAt(tn).m,h='';
var P=[['theta',t('Порог ухода θ','Leave threshold θ'),'',2,''],
['dur_b',t('Длина «короткого обрыва» в модели','Short-outage length of the model'),'',1,' '+t('с','s')],
['pg',t('Порог возврата P(здоров)','Return threshold P(healthy)'),'',2,''],
['primary_stable',t('Стабильность основного перед возвратом','Primary stability before the return'),'',0,' '+t('с','s')],
['rescue_stable',t('Возврат с упавшего резерва через','Return from a failed reserve after'),'',0,' '+t('с','s')]];
P.forEach(function(d){var v=fine&&fine[d[0]]!=null?fine[d[0]]:draft.p[d[0]],n=cur[d[0]],ch=Number.isFinite(v)&&Number.isFinite(n)&&Math.abs(v-n)>1e-9,ar=ch?(v>n?'↑':'↓'):'';
var hint=xdU()?xdU().hint(d[0]):'';
h+='<tr><td>'+esc(d[1])+(hint?'<div class="tiny mute">'+esc(hint)+'</div>':'')+'</td><td class="num'+(ch?' chg':'')+'">'+advNum(v,d[3])+d[4]+(ar?'<span class="ar" aria-label="'+t('изменится','will change')+'">'+ar+'</span>':'')+'</td><td class="num">'+advNum(n,d[3])+d[4]+'</td><td class="num mute">'+advNum(def.p[d[0]],d[3])+d[4]+'</td></tr>';});
var M=[['switch_after_s',t('Уход после долгого обрыва через','Leaves a long outage after'),0,' '+t('с','s')],['rides_out_s',t('Пережидает обрывы до','Rides out outages up to'),0,' '+t('с','s')],['unnecessary_per_day',t('Лишних переключений в сутки','Unnecessary switches per day'),2,''],['downtime_s_day',t('Простой в сутки','Downtime per day'),0,' '+t('с','s')],['return_after_40s_blackout_s',t('Возврат после обрыва 40 с через','Return after a 40 s outage in'),0,' '+t('с','s')],['reserve_failure_worst_downtime_s',t('Худший случай: упал и резерв (простой)','Worst case: the reserve fails too (downtime)'),0,' '+t('с','s')]];
M.forEach(function(d){var v=fine?null:draft.m[d[0]],n=mNow[d[0]],ch=v!=null&&n!=null&&Math.abs(v-n)>1e-6;h+='<tr class="sub"><td>'+esc(d[1])+'</td><td class="num'+(ch?' chg':'')+'">'+(fine?'≈':'')+advNum(fine?n:v,d[2])+d[3]+'</td><td class="num">'+advNum(n,d[2])+d[3]+'</td><td class="num mute">'+(def.m[d[0]]==null?'—':advNum(def.m[d[0]],d[2])+d[3])+'</td></tr>';});
[[t('Быстрое обнаружение: пингов подряд','Fast detection: pings in a row'),'2'],[t('Интервал и частота проверок','Check interval and boost'),t('ползунок «нагрузка ↔ надёжность»','the slider "load ↔ reliability"')],[t('Возврат без уверенности модели','Return without model confidence'),t('после 300 с без ошибок','after 300 s without errors')]].forEach(function(f){h+='<tr class="sub fixed"><td>'+esc(f[0])+'<div class="tiny mute">'+t('не меняется этим ползунком','not changed by this slider')+'</div></td><td class="num" colspan="3">'+esc(f[1])+'</td></tr>';});
return '<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl advtbl" data-adv="table"><thead><tr><th>'+t('Переменная','Variable')+'</th><th class="num">'+(fine?t('Свои значения','Own values'):t('Положение ползунка','Slider position'))+'</th><th class="num">'+t('Сейчас на роутере','Now on the router')+'</th><th class="num">'+t('По умолчанию','Default')+'</th></tr></thead><tbody>'+h+'</tbody></table></div><p class="tiny mute">'+t('Жёлтым — что изменится при применении (стрелка — куда). Нижние строки — прогноз модели, серые — не зависят от ползунка.','Yellow: what changes when applied (the arrow shows where). The lower rows are the model forecast, grey rows do not depend on the slider.')+'</p>';
}
function advDraftT(a){var c=a.current;return ADV.t!=null?ADV.t:c.attached&&Number.isFinite(c.slider_t)?c.slider_t:Number.isFinite(c.nearest_t)?c.nearest_t:0.5;}
function xdFast(c){var o=function(v){return v?t('вкл','on'):t('выкл','off');};return '<p class="note">'+t('Быстрый сегмент: ','Fast segment: ')+o(c.fast)+' · '+t('Турбо: ','Turbo: ')+o(c.turbo)+(LAZY_HELP.failed?' · '+helpFail():'')+'</p>';}
function advSectionBody(){
var a=advSt();
if(!a)return '<p class="small mute">'+t('Роутер пока не сообщает состояние автоподстройки (служба мониторинга старой версии или остановлена). Настройки недоступны.','The router does not report the auto-adaptation state yet (an older or stopped monitoring service). Settings unavailable.')+'</p>';
advLoad();if(HV.open['sec-adv'])xdLoad();
var c=a.current,r=a.recommendation,off=c.failure_model==='consecutive',auto=a.mode==='auto',fine=ADV.fine,custom=!!fine||c.label==='custom',out='';
out+=advOfferHTML()?'<p class="note row">'+t('Новое: ползунок реакции на сбои и автоподстройка.','New: the failure-reaction slider and auto-adaptation.')+' '+advOfferHTML()+'</p>':'';
out+='<div class="row advhead"><span>'+advWhere(a)+'</span><span class="small mute">'+t('режим: ','mode: ')+esc(advModeName(a.mode))+'</span></div>';
out+='<div class="advseg" role="group" aria-label="'+t('Режим','Mode')+'">'+['auto','advice','manual'].map(function(m){return '<button class="btn sm" data-act="advmode" data-m="'+m+'" aria-pressed="'+(a.mode===m)+'">'+esc(advModeName(m))+(m==='auto'?' <span class="tiny">'+t('(система двигает сама)','(the system moves it)')+'</span>':'')+'</button>';}).join('')+'</div>';
out+='<div class="advseg" role="group" aria-label="'+t('Окно данных','Data window')+'"><span class="small mute">'+t('Окно данных:','Data window:')+'</span>'+[1,7,30].map(function(w){return '<button class="btn sm" data-act="advwin" data-w="'+w+'" aria-pressed="'+(a.window_days===w)+'">'+w+' '+t(w===1?'день':'дней',w===1?'day':'days')+'</button>';}).join('')+'</div>';
if(off)out+='<p class="note warn">'+t('Детектор сбоя — «ошибки подряд»: ползунок на него не действует. Выберите детектор HMM в «Эксперт: детектор сбоя», чтобы пользоваться ползунком.','The failure detector is "failures in a row": the slider does not apply to it. Choose the HMM detector in "Expert: failure detector" to use the slider.')+' <a class="code" href="#" data-act="code" data-code="ADVISOR-MODEL-CONSECUTIVE">ADVISOR-MODEL-CONSECUTIVE</a></p>';
else if(advFew(r))out+='<p class="note warn">'+(/^(Мало данных|Not enough data)/i.test(advReason(r))?'':t('Мало данных: ','Not enough data: '))+esc(advReason(r)||t('расчёт ещё не выполнялся (ночью в 03:30).','no calculation yet (nightly at 03:30).'))+'</p>';
else if(r&&r.state==='shift'&&!auto)out+='<p class="note">'+t('Совет: ','Advice: ')+esc(advReason(r))+' <button class="btn sm pri" data-act="advrec">'+t('Применить','Apply')+' t = '+advNum(r.t,2)+'</button></p>';
else if(r)out+='<p class="note">'+(auto?t('Автоматически: ','Automatically: '):'')+esc(advReason(r))+'</p>';
if(auto&&!off)out+='<p class="small mute">'+t('«Авто»: ползунок двигает система — не больше 0,1 в сутки, при ≥ 5 событиях и экономии ≥ 5 %. Двигать самому — «Вручную» или «Совет».','Auto: the system moves the slider — at most 0.1 a day, with ≥ 5 events and a saving ≥ 5 %. To move it yourself: Manual or Advice.')+'</p>';
var td=advDraftT(a),draft=ADV.curve?advAt(td):null,dis=auto||off||custom;
out+='<div class="advslider"><div class="ends"><span>'+t('Быстрая реакция','Fast reaction')+'</span><span>'+t('Без лишних переключений','No unnecessary switches')+'</span></div>'+
'<p class="small fineh" data-adv="slhow">'+t('Влево — быстрее уходит на резерв при сбое: короче простой, но больше лишних переключений. Вправо — переключается реже: меньше лишних, но дольше без интернета при настоящем сбое. Не уверены — «Баланс» (0,5); интернет часто «мигает» — сдвиньте вправо; рвутся звонки — влево. ',
'Left - it leaves for the reserve sooner on a failure: shorter downtime, but more needless switches. Right - it switches less often: fewer needless ones, but longer without internet on a real outage. Unsure - «Balance» (0.5); the internet often «blinks» - move it right; calls drop - left. ')+'<a href="#" data-act="help" data-h="auto-adaptation">'+t('Подробнее','More')+' ›</a></p>'+
'<input class="slider" type="range" id="adv-t" min="0" max="1" step="0.01" value="'+Math.max(0,td)+'" aria-label="'+t('Быстрая реакция — без лишних переключений','Fast reaction — no unnecessary switches')+'"'+(dis||!ADV.curve?' disabled':'')+'>'+
'<div class="ticks"><span>0</span><span>'+advNum(0.25,2)+'</span><span>'+advNum(0.5,1)+'</span><span>'+advNum(0.75,2)+'</span><span>1</span></div>'+
'<p class="row"><output data-adv="tval">t = '+advNum(td,2)+' · '+esc(advZone(td))+'</output>'+(!dis&&ADV.curve?'<button class="btn sm pri" data-act="advapply"'+(c.attached&&Math.abs(td-c.slider_t)<0.005?' disabled':'')+'>'+t('Применить положение','Apply the position')+'</button>':'')+(ADV.t!=null?'<button class="btn sm ghost" data-act="advreset">'+t('Вернуть как на роутере','Back to the router value')+'</button>':'')+'</p>'+(xdU()?xdU().fastRow(c,dis,td):xdFast(c))+
(custom?'<p class="note warn">'+t('Ползунок отвязан: значения заданы вручную («Пользовательская»).','The slider is detached: values set by hand ("Custom").')+' <button class="btn sm" data-act="advrebind">'+t('Привязать к ползунку','Attach to the slider')+' (t = '+advNum(c.nearest_t,2)+')</button></p>':'')+'</div>';
if(xdU()&&!off)out+=xdU().fastAdmin(c);
if(draft){out+='<div data-adv="expectbox">'+advExpect(fine?advAt(c.nearest_t).m:draft.m,!!fine||custom,fine?null:draft.p)+'</div><div class="advchartbox" data-adv="chart">'+advChart(Number.isFinite(c.t_ref)?c.t_ref:c.nearest_t,custom?null:td,false,custom)+'</div>'+advLegend();}
else out+=advChart(null,null,false);
if(draft)out+='<h3>'+t('Все переменные','All variables')+'</h3><div data-adv="tablebox">'+advRows(a,draft,fine)+'</div>';
out+='<div class="row mt8"><button class="tgl" role="switch" data-act="advfine" aria-checked="'+(!!fine)+'"'+(off||!ADV.curve?' disabled':'')+'><span class="trk"></span>'+t('Тонкая настройка','Fine tuning')+'</button></div>'+(fine?advFineHTML(c):'');
out+=more('advSafe',t('Правила безопасности (роутер проверяет при каждом изменении; код — объяснение)','Safety rules (checked by the router at every change; the code explains)'),'<ul class="small">'+[['ADVISOR-OUT-OF-BOUNDS',t('θ и P(G) 0,50–0,99; «короткий обрыв» 1–15 с; стабильность 30–600 с; возврат после отказа резерва 0–60 с','θ and P(G) 0.50–0.99; short outage 1–15 s; stability 30–600 s; return after a failed reserve 0–60 s')],['ADVISOR-PG-BELOW-THETA',t('P(G) не ниже θ','P(G) not below θ')],['ADVISOR-RIDE-NOT-BELOW-LEAVE',t('пережидаемый обрыв короче времени ухода','the ridden-out outage is shorter than the leave time')],['ADVISOR-RESCUE-ABOVE-STABLE',t('возврат после отказа резерва не дольше стабильности основного','the rescue return is not longer than the primary stability')],['ADVISOR-BUSY-SWITCH',t('ничего не меняется во время обрыва или переключения; Auto не включается','nothing changes during an outage or a switch; Auto is not started')]].map(function(r){return '<li>'+esc(r[1])+' '+codeFull(r[0])+'</li>';}).join('')+'</ul>');
if(a.last_change)out+='<p class="small mute">'+t('Последнее изменение: ','Last change: ')+esc(fmtTime(a.last_change.time,true))+' · '+esc(advReason(a.last_change))+'</p>';
return out;
}
var ADV_FINE_TXT={
theta:[['Насколько модель должна быть уверена, чтобы уйти на резерв','How sure the model must be before it leaves for the reserve'],
['Больше — уходит позже, только когда почти уверена, что обрыв длинный: меньше лишних переключений, но дольше без интернета при настоящем сбое. Меньше — уходит раньше: короче простой, но чаще уходит из-за мелких сбоев.','Bigger - it leaves later, only when it is almost sure the outage is long: fewer needless switches, but longer without internet on a real outage. Smaller - it leaves sooner: shorter downtime, but it leaves more often for small glitches.'],
'Порог ухода θ','Leave threshold θ'],
dur_b:[['Сколько секунд обрыва считать коротким и пережидать на месте','How many seconds of an outage count as short and are ridden out in place'],
['Больше — обрывы такой длины модуль пережидает, не переключаясь (меньше переключений, но такой обрыв вы почувствуете). Меньше — короткие обрывы не пережидаются: уход начинается раньше.','Bigger - outages of this length are ridden out without a switch (fewer switches, but you will feel such an outage). Smaller - short outages are not ridden out: the leave starts sooner.'],
'Длина «короткого обрыва» (dur_b)','Short-outage length (dur_b)'],
pg:[['Насколько модель должна быть уверена, чтобы вернуться на основной канал','How sure the model must be before it returns to the primary channel'],
['Больше — возвращается, только когда почти уверена, что основной снова здоров: реже «туда-обратно», но дольше на резерве. Меньше — возвращается быстрее, но основной может снова упасть.','Bigger - it returns only when it is almost sure the primary is healthy again: less back-and-forth, but longer on the reserve. Smaller - it returns sooner, but the primary may fail again.'],
'Порог возврата P(G)','Return threshold P(G)']};
function advFineEx(f){var d=Number(f&&f.dur_b),s=5;if(!Number.isFinite(d))return '';
return t('Живой пример: обрыв на ','Live example: an outage of ')+s+t(' с при этих значениях — ',' s with these values - ')+(s<=d?t('модуль переждёт его на месте (он короче «короткого обрыва» ','the module rides it out in place (it is shorter than the «short outage» of ')+advNum(d,1)+t(' с).',' s).'):t('модуль начнёт уход, когда уверенность в длинном обрыве дойдёт до ','the module starts to leave once its confidence in a long outage reaches ')+advNum((f.theta||0)*100,0)+' % '+t('(он длиннее «короткого обрыва» ','(it is longer than the «short outage» of ')+advNum(d,1)+t(' с).',' s).'));}
function advFineTeach(){
return '<div class="fineteach small" data-adv="fineteach"><p><b>'+t('Как это работает.','How it works.')+'</b> '+t('Модуль непрерывно оценивает, насколько вероятно, что текущий сбой — длинный (тогда выгодно уйти на резерв), а не короткий (тогда лучше переждать). Три ручки ниже задают: при какой уверенности уходить, какие обрывы считать короткими и при какой уверенности возвращаться.',
'The module keeps estimating how likely the current outage is a long one (then leaving for the reserve pays off) rather than a short one (then waiting is better). The three knobs below set: at what confidence to leave, which outages count as short and at what confidence to return.')+'</p>'+
'<ul class="finetips"><li>'+t('Интернет «мигает» на секунды, а переключения скачут туда-обратно → увеличьте «короткий обрыв» (6–8 с) или уверенность для ухода (0,85–0,90).','The internet «blinks» for seconds and switches jump back and forth → raise the «short outage» (6–8 s) or the confidence to leave (0.85–0.90).')+'</li><li>'+
t('Звонки и игры рвутся, а переключение запаздывает → уменьшите уверенность для ухода (около 0,70) и «короткий обрыв» (2–3 с).','Calls and games drop and the switch comes late → lower the confidence to leave (about 0.70) and the «short outage» (2–3 s).')+'</li><li>'+
t('После возврата основной канал вскоре снова падает → увеличьте уверенность для возврата (0,95).','After the return the primary soon fails again → raise the confidence to return (0.95).')+'</li></ul>'+
'<p class="mute" data-adv="fineex">'+esc(advFineEx(ADV.fine))+'</p>'+
'<details class="evdev"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><p class="tiny mono">θ = '+t('порог апостериорной вероятности «обрыв длинный» для ухода','the posterior probability threshold of «the outage is long» to leave')+' · dur_b = '+t('граница короткого обрыва, с (модель HMM: короткий / длинный)','the short-outage bound, s (HMM model: short / long)')+' · P(G) = '+t('вероятность «основной здоров» для возврата; правило: P(G) ≥ θ','the probability «primary is good» to return; rule: P(G) ≥ θ')+'</p></details>'+
'<p><a href="#" data-act="help" data-h="fine-tuning">'+t('Подробнее в помощи: «Тонкая настройка»','More in Help: «Fine tuning»')+' ›</a></p></div>';}
function advFineHTML(c){
var f=ADV.fine,rows=[['theta',2],['dur_b',1],['pg',2]];
var note=xdU()?xdU().hint('fine'):'';
return '<div class="advfine">'+(note?'<p class="note">'+esc(note)+'</p>':'')+advFineTeach()+
rows.map(function(r){var s=ADV_SAFE[r[0]],x=ADV_FINE_TXT[r[0]];return '<div class="fine"><label for="advf-'+r[0]+'" title="'+esc(t(x[2],x[3]))+'">'+esc(t(x[0][0],x[0][1]))+'</label><output data-adv="o-'+r[0]+'">'+advNum(f[r[0]],r[1])+(r[0]==='dur_b'?' '+t('с','s'):'')+'</output><input class="slider" type="range" id="advf-'+r[0]+'" data-advf="'+r[0]+'" min="'+s[0]+'" max="'+s[1]+'" step="'+s[2]+'" value="'+esc(String(advSafeNum(r[0],f[r[0]])))+'"><div class="h">'+advNum(s[0],r[1])+'–'+advNum(s[1],r[1])+' · <span class="mute">'+esc(t(x[2],x[3]))+'</span></div><p class="small fineh">'+esc(t(x[1][0],x[1][1]))+'</p></div>';}).join('')+
'<p class="small" data-adv="finewhy">'+esc(ADV.fineWhy||'')+'</p><div class="savebar"><button class="btn pri sm" data-act="advsave">'+t('Сохранить свои значения','Save own values')+'</button><button class="btn sm ghost" data-act="advfine">'+t('Отменить','Discard')+'</button></div></div>';
}
function advPaint(){
var a=advSt();if(!a||!ADV.curve||!HV.root)return;var c=a.current,td=advDraftT(a),d=advAt(td),custom=!!ADV.fine||c.label==='custom';
var set=function(k,h){$$('[data-adv="'+k+'"]',HV.root).forEach(function(el){el.innerHTML=h;});};
set('chart',advChart(Number.isFinite(c.t_ref)?c.t_ref:c.nearest_t,custom?null:td,false,custom));
set('expectbox',advExpect(ADV.fine?advAt(c.nearest_t).m:d.m,custom,ADV.fine?null:d.p));set('tablebox',advRows(a,d,ADV.fine));set('tval','t = '+advNum(td,2)+' · '+esc(advZone(td)));
if(ADV.fine){['theta','dur_b','pg'].forEach(function(k){set('o-'+k,advNum(ADV.fine[k],k==='dur_b'?1:2)+(k==='dur_b'?' '+t('с','s'):''));var i=$('#advf-'+k,HV.root);if(i&&Number(i.value)!==ADV.fine[k])i.value=ADV.fine[k];});set('finewhy',esc(ADV.fineWhy||''));set('fineex',esc(advFineEx(ADV.fine)));}
var ap=$('[data-act="advapply"]',HV.root);if(ap)ap.disabled=c.attached&&Math.abs(td-c.slider_t)<0.005;
}
function advInput(el){
if(el.id==='adv-ack'){var g=$('#adv-ackgo',HV.root),u=xdU();if(g&&u)g.disabled=!u.ackOk(el.value);return true;}
if(el.id==='adv-t'){ADV.t=Math.round(Number(el.value)*100)/100;advPaint();return true;}
var k=el.dataset&&el.dataset.advf;if(!k||!ADV.fine)return false;
var s=ADV_SAFE[k],v=Math.min(s[1],Math.max(s[0],advStep(Number(el.value),s[2])));ADV.fine[k]=v;ADV.fineWhy='';
if(k==='theta'&&ADV.fine.pg<v){ADV.fine.pg=v;ADV.fineWhy=t('Уверенность для возврата поднята до уверенности для ухода (P(G) поднят до θ): возврат не может требовать меньше уверенности, чем уход.','The confidence to return is raised to the confidence to leave (P(G) raised to θ): the return cannot need less confidence than leaving.');}
if(k==='pg'&&v<ADV.fine.theta){ADV.fine.pg=ADV.fine.theta;ADV.fineWhy=t('Уверенность для возврата не ниже уверенности для ухода (P(G) ≥ θ, правило безопасности).','The confidence to return is not below the confidence to leave (P(G) ≥ θ, a safety rule).');}
advPaint();return true;
}
function advRpc(p,ok){
if(HV.busy.adv)return;HV.busy.adv=true;
var sent;try{sent=Promise.resolve(typeof p==='function'?p():p);}catch(e){sent=Promise.reject(e);}
return sent.then(function(r){okSaved(r);toast(ok);ADV.t=null;ADV.fine=null;
return Promise.all([refreshNow(),reloadInventory()]).then(function(){if(!HV.dirty.rules&&typeof syncDraft==='function')syncDraft('rules');});})
.catch(function(e){failModal(t('Не применено','Not applied'),e&&codeOk(e.code)?e.code:'ADVISOR-APPLY-UNCONFIRMED');})
.finally(function(){HV.busy.adv=false;render();});
}
function advClick(act,a){
var s=advSt();
if(act==='advopen'){go(function(){HV.open['sec-adv']=true;if(HV.view==='console')HV.tab='auto';else{HV.page='settings';if(typeof ssetOpen==='function')ssetOpen('sec-adv');}});setHash();return;}
if(act==='advtour'){advTour(Number(a.dataset.i)||0);return;}
if(act==='advnotour'){store.set(ADV_TOUR_KEY,'later');render();toast(t('Обучение есть в «Помощь и обучение».','The training is in "Help and training".'));return;}
if(!s)return;var c=s.current;
if(act==='advmode'){var m=a.dataset.m;if(m===s.mode)return;return advRpc(function(){return rpcCall('advisor_settings',['mode','window'])(m,s.window_days);},t('Режим сохранён: ','Mode saved: ')+advModeName(m));}
if(act==='advwin'){var w=Number(a.dataset.w);if(w===s.window_days)return;return advRpc(function(){return rpcCall('advisor_settings',['mode','window'])(s.mode,w);},t('Окно данных сохранено. Пересчёт — в течение 10 минут.','Data window saved. Recalculated within 10 minutes.'));}
if(act==='advrec')return advRpc(function(){return rpcCall('advisor_apply')();},t('Совет применён. Роутер подтвердил.','Advice applied. Confirmed by the router.'));
if(act==='advapply')return advRpc(function(){return rpcCall('advisor_apply',['t'])(advDraftT(s));},t('Положение применено. Роутер подтвердил.','Position applied. Confirmed by the router.'));
if(act==='advrebind')return advRpc(function(){return rpcCall('advisor_apply',['t'])(c.nearest_t);},t('Значения снова на ползунке.','Values are on the slider again.'));
if(act==='advreset'){ADV.t=null;render();return;}
if(act==='advpos'){ADV.t=Number(a.dataset.t);render();return;}
if(/^adv(lock|fast|turbo)/.test(act)){var u=xdU();if(u)u.act(act,a,s);return;}
if(act==='advfine'){ADV.fine=ADV.fine?null:{theta:advSafeNum('theta',c.theta),dur_b:advSafeNum('dur_b',c.dur_b),pg:advSafeNum('pg',c.pg)};ADV.fineWhy='';render();return;}
if(act==='advsave'){var f=ADV.fine;if(!f)return;if(f.pg<f.theta){failModal(t('Не сохранено','Not saved'),'ADVISOR-PG-BELOW-THETA');return;}
return advRpc(function(){return rpcCall('advisor_settings',['mode','window','theta','dur_b','pg'])('manual',s.window_days,f.theta,f.dur_b,f.pg);},t('Свои значения сохранены. Роутер подтвердил.','Own values saved. Confirmed by the router.'));}
}
function advTour(i){
store.set(ADV_TOUR_KEY,'seen');
helpApi().then(function(){xdU().tour(i);}).catch(function(){failModal(t('Обучение','Training'),'UI-HELP-LOAD-FAILED');});
}
function recStatsHTML(){
var u=xdU();if(!u){xdLoad();return '<p class="small mute">'+(LAZY_HELP.failed?helpFail():t('Загрузка…','Loading…'))+'</p>';}
var h=V.st.native_history||{},rows=[],s=null,w=null;
try{rows=retainedTransitions(h).filter(function(r){return !recoveryPreparation(r);});w=recoveryWindow(ADV.per,V.now,h.timezone||'Europe/Berlin');s=recoverySummary(rows,w.start,w.end);}
catch(e){return '<p class="small mute">'+codeNotice('RECOVERY-TIMEZONE-UNKNOWN')+'</p>';}
return u.recoveryStats(s);
}
function sensorWan(){
var w=V.st.wan_diagnosis;
if(!w||typeof w!=='object')return {lamp:'n',text:t('WAN-диагностика: нет данных (старая служба мониторинга)','WAN diagnosis: no data (older monitoring service)'),code:null};
if(!observationFresh(w,V.now))return {lamp:'n',text:t('WAN-диагностика: нет свежих данных','WAN diagnosis: no fresh data')+(Number.isFinite(w.time)?' · '+t('последний диагноз ','last diagnosis ')+ageText(V.now-w.time)+t(' назад',' ago'):''),code:null};
if(w.code==='WAN-DOWN')return {lamp:'r',text:t('Нет интернета у провайдера (WAN) — VPN тут ни при чём. Auto не переключает каналы, пока WAN не вернётся','No internet from the provider (WAN) — not a VPN problem. Auto does not switch channels until the WAN is back')+(Number.isFinite(w.down_since)?' · '+t('с ','since ')+fmtTime(w.down_since):''),code:'WAN-DOWN'};
if(w.code==='WAN-RECOVERING')return {lamp:'y',text:t('Интернет провайдера вернулся; Auto ждёт, пока основной канал подтвердит связь, прежде чем решать','The provider internet is back; Auto waits for the primary channel to confirm before deciding'),code:'WAN-RECOVERING'};
if(w.enabled===false)return {lamp:'n',text:t('WAN-диагностика выключена (option wan_sensor)','WAN diagnosis is off (option wan_sensor)'),code:null};
if(codeOk(w.code))return {lamp:'y',text:t('Диагноз: ','Diagnosis: ')+(errorRow(w.code)?t(errorRow(w.code)[3],errorRow(w.code)[2]):w.code)+(Number.isFinite(w.confidence)?' · '+t('уверенность ','confidence ')+Math.round(w.confidence/10)+' %':''),code:w.code};
var ev=w.evidence||{};
if(ev.underlay==='ok'||ev.kmwan==='online')return {lamp:'g',text:t('WAN в порядке: интернет провайдера есть','WAN is fine: the provider internet works'),code:null};
return {lamp:'n',text:t('WAN: датчики не подтвердили интернет провайдера (признаков сбоя нет, но и доказательства нет)','WAN: the sensors did not confirm the provider internet (no sign of a fault, but no proof either)'),code:null};
}
function sensorKeys(){var k=V.st.server_keys;return k&&typeof k==='object'?k:null;}
function sensorsHTML(){
var w=sensorWan(),k=sensorKeys(),out='<p class="row small"><i class="lamp '+w.lamp+'"></i><span>'+esc(w.text)+(w.code?' <a class="code" href="#" data-act="code" data-code="'+esc(w.code)+'">'+esc(w.code)+'</a>':'')+'</span></p>';
if(!k)out+='<p class="row small"><i class="lamp n"></i><span>'+t('Ключи серверов: нет данных','Server keys: no data')+'</span></p>';
else if(k.mode==='off')out+='<p class="row small"><i class="lamp n"></i><span>'+t('Проверка ключей серверов выключена (server_key_pin off)','Server key check is off (server_key_pin off)')+'</span></p>';
else{var ch=Array.isArray(k.changed)?k.changed:[],checked=Array.isArray(k.changed)&&Number(k.pinned)>0;
out+='<p class="row small"><i class="lamp '+(ch.length?'r':checked?'g':'n')+'"></i><span>'+(ch.length?t('Ключ сервера изменился: ','Server key changed: ')+ch.length:checked?t('Ключи серверов совпадают с запомненными','Server keys match the remembered ones'):t('Ключи серверов: пока нечего сравнивать (ничего не запомнено)','Server keys: nothing to compare yet (none remembered)'))+' · '+t('запомнено ','remembered ')+(Number(k.pinned)||0)+' · '+t('режим ','mode ')+esc(k.mode)+(ch.length?' <a class="code" href="#" data-act="code" data-code="SERVER-KEY-CHANGED">SERVER-KEY-CHANGED</a>':'')+'</span></p>';
ch.forEach(function(r){var p=((HV.inv||{}).profiles||[]).filter(function(x){return x.id===r.profile;})[0];
out+='<div class="keychg"><b>'+esc(p?profileName(p):r.profile)+'</b> · '+esc(r.host)+(Number.isFinite(r.changed_at)?' · '+esc(fmtTime(r.changed_at,true)):'')+'<dl class="kv small"><dt>'+t('Был','Was')+'</dt><dd class="mono">'+esc(r.pinned)+'</dd><dt>'+t('Сейчас','Now')+'</dt><dd class="mono">'+esc(r.observed)+'</dd></dl><button class="btn sm" data-act="keyaccept" data-profile="'+esc(r.profile)+'" data-observed="'+esc(r.observed)+'">'+t('Принять новый ключ','Accept the new key')+'</button></div>';});}
return out;
}
function sensorBanner(){
var w=sensorWan(),k=sensorKeys(),out='';
if(w.code==='WAN-DOWN'||w.code==='WAN-RECOVERING')out+='<p class="note '+(w.lamp==='r'?'bad':'warn')+' warnbar">'+esc(w.text)+' <a class="code" href="#" data-act="code" data-code="'+w.code+'">'+w.code+'</a></p>';
if(k&&Array.isArray(k.changed)&&k.changed.length)out+='<p class="note bad warnbar">'+t('Ключ VPN-сервера изменился — проверьте его у провайдера. ','A VPN server key changed — check it with the provider. ')+'<a class="code" href="#" data-act="code" data-code="SERVER-KEY-CHANGED">SERVER-KEY-CHANGED</a> · <a href="#" data-act="gokeys">'+t('подробнее','details')+'</a></p>';
return out;
}
function keyAccept(a){
var profile=a.dataset.profile,observed=a.dataset.observed;
modal({title:t('Принять новый ключ сервера?','Accept the new server key?'),body:'<p>'+t('Сменившийся ключ бывает при ротации ключей провайдером, но так же выглядит подменённый сервер. Принимайте только после сверки с провайдером (список серверов или заново скачанный конфиг).','A changed key happens when the provider rotates keys, but a substituted server looks the same. Accept only after checking it with the provider (server list or a freshly downloaded config).')+'</p><p class="mono small">'+esc(observed)+'</p>',
buttons:[{t:t('Отмена','Cancel')},{t:t('Ключ сверен — принять','Key checked — accept'),cls:'pri',fn:function(){
rpcCall('server_key_accept',['profile','observed'])(profile,observed).then(function(r){if(!(r&&r.queued===true))throw {code:r&&r.code};toast(t('Принято. Монитор применит при следующей проверке.','Accepted. The monitor applies it at its next check.'));refreshSoon();})
.catch(function(e){failModal(t('Ключ не принят','Key not accepted'),e&&codeOk(e.code)?e.code:'SERVER-KEY-NOT-CHANGED');});}}]});
}
function viewName(){var d=UI_DESIGN[HV.view==='f1'?'f1':'f5'];return t(d[0],d[1]);}
function headLampsHTML(){var own=typeof ovShown==='function'&&ovShown()==='own';
return '<div class="hlamps" role="group" aria-label="'+t('Состояние','Status')+'">'+[['ov',t('Интернет','Internet')],own?['own',t('Свой VPN','Own VPN')]:['auto','Auto']].map(function(x){return '<span class="hlamp"><i class="lamp" data-lamp="'+x[0]+'" data-hl="'+esc(x[1])+'"></i><span class="hll" aria-hidden="true">'+esc(x[1])+'</span></span>';}).join('')+'</div>';}
function buildLine(){var v=VER();return esc(t('Программа','Program')+' '+v.app);}
function noticesHTML(){
var v=VER(),out='';
if(v.mismatch)out+='<p class="note warn warnbar">'+t('Версии страницы и роутера различаются: нажмите Ctrl+F5.','The page and router versions differ: press Ctrl+F5.')+' ('+esc(HV_AGENT)+' / '+esc(v.app)+')</p>';
if(HV.inv.error&&RPC_PATH.state==='closed')out+='<p class="note bad warnbar" data-rpc-path>'+esc(codeText('RPC-PATH-CLOSED'))+'. '+t('Страница пробовала путь RPC роутера /ubus/ и путь LuCI admin/ubus: оба вернули не ответ службы, а другую страницу (обычно вход в панель GL). Войдите в панель GL (или в LuCI заново) и обновите страницу.','The page tried the router RPC path /ubus/ and the LuCI path admin/ubus: both returned another page (usually the GL panel login) instead of the service answer. Sign in to the GL panel (or to LuCI again) and reload the page.')+'</p>';
else if(HV.inv.error)out+='<p class="note bad warnbar" data-first-run-wait>'+t('Служба роутера пока не отвечает, поэтому настройки не прочитаны. Сразу после установки первый запуск может занять минуту-две: страница повторяет запрос сама и откроет мастер первой настройки, как только роутер ответит. Если ничего не меняется несколько минут — ','The router service is not answering yet, so the settings were not read. Right after an installation the first start can take a minute or two: the page asks again by itself and opens the first-run wizard as soon as the router answers. If nothing changes for a few minutes, see ')+'<a href="#" data-act="help" data-h="install-guide">'+t('Помощь → Установка','Help → Install')+'</a>'+t(' (раздел «Страница без данных или без мастера»).',' (section «The page shows no data or no wizard»).')+' '+codeFull('RPC-INVENTORY-UNAVAILABLE')+'</p>';
return out;
}
function integrityBanner(){
var st=V.st||{},u=st.upgrade_result,g=st.integrity,out=[],ok=function(v){return typeof v==='string'&&/^[0-9A-Za-z.+~_-]{1,48}$/.test(v);};
if(u&&/^UPGRADE-ROLL(ED-BACK|BACK-UNAVAILABLE|BACK-FAILED)$/.test(u.code))out.push([u.code,ok(u.from)&&ok(u.to)?' ('+u.from+' → '+u.to+')':'']);
var m=st.maintenance;
if(m&&m.state==='active'&&m.code==='MAINTENANCE-IN-PROGRESS')out.push([m.code,'']);
else if(m&&m.state==='stale'&&m.code==='MAINTENANCE-INTERRUPTED'||u&&u.code==='MAINTENANCE-INTERRUPTED')out.push(['MAINTENANCE-INTERRUPTED','']);
if(g&&(g.mode==='no-auto'||g.mode==='stopped')&&codeOk(g.code))out.push([g.code,'']);
else if(g&&g.code==='INTEGRITY-UNVERIFIED')out.push([g.code,'','grey']);
var ld=st.lua_dependency;
if(ld&&ld.code==='LUA-MODULE-MISSING')out.push([ld.code,/^[a-z0-9.+-]{1,40}$/.test(ld.package||'')?' (opkg install '+ld.package+')':'','warn']);
return out.map(function(x){var r=(typeof ERROR_ROWS!=='undefined'?ERROR_ROWS:[]).filter(function(r){return r[0]===x[0];})[0];
if(x[2]==='grey')return '<p class="note row warnbar" data-install-reason="'+x[0]+'" data-lamp-state="n"><i class="lamp n" role="img" aria-label="'+t('серый','grey')+'"></i><span>'+esc((r?t(r[3],r[2]):x[0])+' — '+t('Переустановите пакет, чтобы включить самопроверку; Auto работает как обычно.','Reinstall the package to switch the self-check on; Auto works as usual.'))+' <a class="code" href="#" data-act="code" data-code="'+x[0]+'">'+x[0]+'</a></span></p>';
return '<p class="note '+(x[2]||'bad')+' warnbar" data-install-reason="'+x[0]+'">'+esc((r?t(r[3],r[2]):x[0])+x[1])+' '+codeFull(x[0])+'</p>';}).join('');
}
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
B.deadsrv=function(){var m=srvMod();return m?m.dead():'<p class="small mute">'+t('Загрузка…','Loading…')+'</p>';};
B.ext=function(){return extCausesHTML();};
B.acct=function(){return accountSessionsHTML();};
B[k+'.ms']=function(){var x=reading(r);return x.ms==null?'—':x.ms+' <small>'+t('мс','ms')+'</small>';};
B[k+'.text']=function(){var x=reading(r);return '<span title="'+esc(x.why||'')+'">'+esc(x.code?x.text.replace(' · '+x.code,''):x.text)+'</span>'+(x.code?' <a class="code" href="#" data-act="code" data-code="'+esc(x.code)+'">'+esc(x.code)+'</a>':'');};B[k+'.age']=function(){return esc(reading(r).ageText);};
B[k+'.tag']=function(){var s=selectedRole();if(V.d.dataUnavailable||!roleProfile(r))return '';return s===r?'<span class="chip ok">'+t('Трафик здесь','Traffic here')+'</span>':s?'<span class="chip">'+t('Ждёт в резерве','Standing by')+'</span>':'<span class="chip warn">'+t('уточняется','being confirmed')+'</span>';};
B[k+'.pick']=function(){return V.s.server_pick===true?t('Подбор лучшего сервера: вкл.','Best server pick: on'):'';};
B[k+'.sw']=function(){var s=selectedRole();if(s===r||!roleProfile(r))return '';var ok=switchAllowed(r)&&!MANUAL_SWITCH_PENDING,sp=speedPauseNow();return '<button class="btn sm" data-act="switch" data-role="'+r+'"'+(ok?'':' aria-disabled="true"')+(sp?' title="'+esc(t('Идёт тест скорости: переключение после его окончания','A speed test is running: switching after it ends'))+'"':'')+'>'+t('Переключить сюда','Switch here')+'</button>';};
B[k+'.active']=function(){return selectedRole()===r&&!V.d.dataUnavailable?'ch active':'ch';};
B[k+'.srv']=function(){return selectedRole()===r&&!V.d.dataUnavailable?'card srv active':'card srv';};
});
function paintLive(){
if(!HV.root)return;if(typeof ovRefresh==='function')ovRefresh();
V=snap();if(typeof infoSnap==='function'){SNAP=null;SNAP=infoSnap();}
$$('[data-b]',HV.root).forEach(function(el){var f=B[el.dataset.b];if(f){var v;try{v=f();}catch(e){v=esc(NODATA());}if(el.__hv!==v){el.__hv=v;el.innerHTML=v;}}});
$$('[data-b-class]',HV.root).forEach(function(el){var f=B[el.dataset.bClass];if(f){var v=f();if(el.className!==v)el.className=v;}});
$$('[data-lamp]',HV.root).forEach(function(el){var f=LAMP[el.dataset.lamp];if(!f)return;var c;try{c=f();}catch(e){c='n';}['g','y','r','n'].forEach(function(k){el.classList.toggle(k,k===c);});el.setAttribute('role','img');var word={g:t('зелёный','green'),y:t('жёлтый','yellow'),r:t('красный','red'),n:t('серый','grey')}[c];var tip='';if(el.dataset.lamp==='ov'){try{var o=ovLeads()?{title:ovStripText(),sub:''}:overall();word+=' — '+o.title;tip=o.title+(o.sub?' · '+o.sub:'');}catch(e){}}if(el.dataset.lamp==='auto'){try{var ai=autoIndicator(),dt=autoDetail();word+=' — '+ai.text;tip=ai.text+(dt?' · '+dt:'');}catch(e){}}if(el.dataset.hl){word=el.dataset.hl+': '+word;if(tip)el.setAttribute('title',tip);}el.setAttribute('aria-label',word);});
var on=autoEnabled(V.light),busy=V.op==='starting'||V.op==='stopping'||V.op==='unconfirmed'||V.control.paused;
var sig;try{sig=autoIndicator().lamp;}catch(e){sig='n';}
$$('[data-auto-switch]',HV.root).forEach(function(el){el.setAttribute('aria-checked',String(!!on));el.setAttribute('data-sig',sig);el.classList.toggle('busy',!!busy);el.setAttribute('aria-busy',busy?'true':'false');});
var spBusy=!!(HV.speedRun||HV.busy.speed||speedPauseNow());
$$('[data-act="speed"]',HV.root).forEach(function(el){if(spBusy){el.setAttribute('aria-disabled','true');el.setAttribute('title',t('Тест скорости уже идёт','A speed test is already running'));}else{el.removeAttribute('aria-disabled');el.removeAttribute('title');}});
$$('.prog i[data-pct],.lhcard i[data-pct]',HV.root).forEach(function(i){if(i.style)i.style.width=Math.max(0,Math.min(100,Number(i.getAttribute('data-pct'))||0))+'%';});
var probs=eventRows().filter(function(e){return evKind(e).problem&&V.now-e.time<86400;}).length;$$('[data-cnt]',HV.root).forEach(function(n){n.textContent=probs?String(probs):'';n.hidden=!probs;});
scanFollow();
}
function more(id,title,html){return '<details class="more" data-open="'+id+'"'+(HV.open[id]?' open':'')+'><summary>'+title+'</summary>'+html+'</details>';}
function ovTab(title,b){return '<div class="panel-h"><h1 tabindex="-1">'+title+'</h1><span class="chip ok">'+t('данные модуля «Свой VPN»','«Own VPN» module data')+'</span></div><div data-b="'+b+'"></div>';}
function ovLeads(){return typeof ovShown==='function'&&ovShown()==='own';}
function srvCard(r){var k=r==='primary'?'p':'r';return '<section class="card srv" data-b-class="'+k+'.srv" data-ch="'+r+'"><h2>'+esc(roleName(r))+' · '+esc(chName(r))+'</h2><div class="f"><label for="pk-'+r+'">'+t('Подбирать лучший сервер','Pick the best server')+'</label><input class="tg" type="checkbox" id="pk-'+r+'" data-set="pick"'+(D().pick?' checked':'')+'><div class="h">'+t('Меняет сервер только когда канал простаивает. Один выключатель на оба канала.','Changes the server only while the channel is idle. One switch for both channels.')+'</div></div><div data-b="'+k+'.srvs"></div></section>';}
function tabSrv(){if(ovLeads())return ovTab(t('Серверы','Servers'),'ovsrv');return '<div class="panel-h"><h1 tabindex="-1">'+t('Серверы','Servers')+'</h1></div><div class="srvpair">'+srvCard('primary')+srvCard('reserve')+'</div>'+
'<section class="card"><h2>'+t('Серверы, не проходящие проверку','Servers failing checks')+'</h2><div data-b="deadsrv"></div></section>'+
'<section class="card"><h2>'+t('Подключения аккаунта VPN','VPN account connections')+hq('account-sessions')+'</h2><div data-b="acct"></div><p class="tiny mute">'+t('Лимит и число подключений других устройств задаются в «Каналы» → «Изменить пару каналов».','The limit and the connections of other devices are set in «Channels» → «Change the channel pair».')+'</p></section>'+
'<section class="card"><h2>'+t('Внешние причины: проверка провайдера','External causes: provider check')+hq('external-causes')+'</h2><div data-b="ext"></div></section>'+
'<section class="card spd"><div><h2>'+t('Тест скорости','Speed test')+'</h2><div data-b="speed" class="tbox"></div><div class="row"><button class="btn sm" data-act="speed" data-role="primary">'+t('Основной','Primary')+'</button><button class="btn sm" data-act="speed" data-role="reserve">'+t('Резерв','Reserve')+'</button></div></div><div>'+more('dSp',t('Параметры теста скорости','Speed test parameters'),'<div data-secid="speed">'+secBody('speed')+'</div>')+'</div></section>'+
'<p class="small srvnote"><a href="'+esc(glVpnUrl()||'#')+'" target="_blank" rel="noopener noreferrer" data-act="glvpn">'+t('Добавить или удалить серверы — в панели GL.iNet → VPN ↗','Add or remove servers in the GL.iNet panel → VPN ↗')+'</a> <button class="btn sm" data-act="lanes">'+t('Полосы','Lanes')+'</button></p>';}
var BT={};
function bootTL(){var g=t('ru','en'),z=function(h){BT[g]=h;$$('[data-lazy="boot"]',HV.root).forEach(function(x){x.innerHTML=h;});},m=function(r,e){return '<p class="small mute">'+t(r,e)+'</p>';};
if(Date.now()-(BT.t||0)<6e4&&BT[g])return BT[g];BT={t:Date.now()};
rpcCall('boot_timeline')().then(function(r){var l=r&&r.lines&&r.lines[g];z(l&&l.length?'<pre class="hv-cmd">'+esc(l.join('\n'))+'</pre>':m('Журнал загрузки пуст.','The boot log is empty.'));},function(){BT={};z(m('Роутер не ответил.','The router did not answer.'));});
return m('Загрузка…','Loading…');}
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
function wizNets(){var s=(typeof ovSt==='function'&&ovSt())||{},l=Array.isArray(s.nets)?s.nets:[];if(!l.length)return '';
return ' <span class="mute" data-wiz-netlist>'+t('Сейчас: ','Now: ')+esc(l.map(function(n){return (typeof infoNetName==='function'?infoNetName(n):n.name)+' — '+({vpn:t('через VPN','through VPN'),direct:t('напрямую','direct'),block:t('блокировать','block')}[n.mode]||n.mode);}).join(', '))+'.</span>';}
function wizardOwn(step){
var names=[t('Режим','Mode'),t('Роутер','Router'),t('Как работает','How it works'),t('Надёжность','Reliability'),t('Включение','Enabling')],body='',ov=(typeof ovSt==='function'&&ovSt())||{},br=((ov.settings||{}).bridge)!=='off';
if(HV.wbridge===undefined&&ov.settings)HV.wbridge=br;
if(HV.wusb===undefined&&ov.settings&&[0,1,2].indexOf(ov.settings.usb_logs)>=0)HV.wusb=String(ov.settings.usb_logs);
var usbv=HV.wusb||'0',USBN={'1':['авто: флешка, если вставлена','auto: the stick when plugged in'],'0':['выключено (как раньше)','off (as before)'],'2':['только флешка (беречь память роутера)','stick only (spare the router memory)']};
if(step===1)body='<h2>'+t('2. Проверяем роутер','2. Checking the router')+'</h2><p class="mute">'+t('«Свой VPN» работает только на проверенной плате и прошивке (сейчас GL.iNet MT3000, прошивка 4.11.0): другая плата или версия не включится (VPN-OWN-044 / VPN-OWN-045). Модель выбрать вручную нельзя.','«Own VPN» runs only on a verified board and firmware (now GL.iNet MT3000, firmware 4.11.0): another board or version will not switch on (VPN-OWN-044 / VPN-OWN-045). The model cannot be chosen by hand.')+'</p><div data-b="ready"></div>';
if(step===2)body='<h2>'+t('3. Как работает и что можно выбрать','3. How it works and what you can choose')+'</h2>'+
'<h3>'+t('Что делает модуль','What the module does')+'</h3><ul class="small">'+
'<li>'+t('При включении берёт из GL серверы каждого туннеля (в порядке GL), ключи WireGuard и вход OpenVPN и дальше работает по своей копии — VPN в GL можно выключить или удалить.','On enabling it takes from GL the servers of every tunnel (in GL\'s order), the WireGuard keys and the OpenVPN login, and then runs from its own copy - GL VPN may be switched off or deleted.')+'</li>'+
'<li>'+t('Выключает в GL всё, что ведёт VPN: клиентов, правила, сторож переключения. Защита GL (родительский контроль, блокировка по MAC, межсетевой экран) не трогается.','Switches off everything in GL that runs VPN: the clients, the rules, the switching watcher. GL protection (parental control, MAC block, firewall) is not touched.')+'</li>'+
'<li>'+t('Держит пару каналов: основной и горячий резерв другого протокола (обычно WireGuard и OpenVPN; какой из них основной, задаётся на «Серверы и линии»). При отказе сервера сначала пробует все серверы того же канала, по одному разу, потом другой протокол.','Keeps a pair of channels: the primary and a hot reserve of the other protocol (usually WireGuard and OpenVPN; which one is the primary is set on «Servers and lines»). On a server failure it first tries every server of the same channel once, then the other protocol.')+'</li>'+
'<li>'+t('Быстрые серверы поднимаются вверх списка, медленные опускаются (таблица скорости обновляется после каждой попытки). Не больше 6 входов OpenVPN за 10 минут — так NordVPN не отказывает.','Fast servers move up the list, slow ones down (the speed table is updated after every attempt). At most 6 OpenVPN logins per 10 minutes - so NordVPN does not refuse.')+'</li>'+
'<li>'+t('Kill switch: пока не работает ни один туннель, трафик LAN мимо VPN не идёт.','Kill switch: while no tunnel works, no LAN traffic goes past the VPN.')+'</li>'+
'<li data-wiz-nets>'+t('Все сети роутера со стороны LAN (LAN, гостевая сеть, IoT, клиенты VPN-сервера роутера) по умолчанию идут через VPN модуля с тем же Kill Switch и DNS; сеть, которую включат в GL позже, модуль подхватит сам. Путь каждой сети (через VPN, напрямую, блокировать) — в «Настройки › Свой VPN › Режим и мост».','Every LAN-side network of the router (the LAN, the guest network, IoT, the clients of the router VPN server) goes through the module VPN by default, with the same Kill Switch and DNS; a network switched on in GL later is taken by the module itself. The path of every network (through VPN, direct, block) is in «Settings › Own VPN › Mode and bridge».')+wizNets()+'</li></ul>'+
'<h3>'+t('Что можно выбрать','What you can choose')+'</h3>'+
'<label class="row rowtop10"><input type="checkbox" class="mt4" data-act="wbridge"'+(HV.wbridge!==false?' checked':'')+'> <span class="small"><b>'+t('Мост через резерв другого протокола','Bridge through the reserve of the other protocol')+'</b> — '+t('пока перебираются серверы упавшего канала, интернет идёт через живой туннель другого протокола (рекомендуется; без моста интернета нет весь перебор: около 11 с на сервер WireGuard и около 2 минут на сервер OpenVPN).','while the servers of a failed channel are tried, the internet goes through the live tunnel of the other protocol (recommended; without it there is no internet for the whole walk: about 11 s per WireGuard server and about 2 minutes per OpenVPN server).')+'</span></label>'+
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
function wizardOwnFinish(start){
if(HV.busy.wiz)return;HV.busy.wiz=true;
var mark=onboardingComplete(HV.inv)?Promise.resolve():rpcCall('setup_onboarding_skip')().then(function(){return reloadInventory();},function(){});
var bad=null;
mark.then(function(){if(HV.wbridge===undefined)return;return rpcCall('ownvpn',['action','version'])('set:bridge',HV.wbridge?1:0).then(function(r){if(!r||r.done!==true)bad=(r&&r.code)||'AUTO-CONTROL-UNVERIFIED';},function(){bad='AUTO-CONTROL-UNVERIFIED';});})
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
if(!HV.wmode&&!V.terms)return wizTerms();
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
function wizardSkip(){
if(HV.busy.wiz)return Promise.resolve(false);
var leave=function(msg){go(function(){HV.wiz=false;});setHash();if(msg)toast(msg);return true;};
HV.wizPend={};
if(onboardingComplete(HV.inv))return Promise.resolve(leave());
HV.busy.wiz=true;
return rpcCall('setup_onboarding_skip')().then(function(r){if(!(r&&(r.saved===true||r.pending)))throw {code:r&&r.code};return reloadInventory();})
.then(function(){snapshotDraft();return leave(t('Интерфейс открыт. Настройки остались как были; Auto не менялся.','The interface is open. Settings stayed as they were; Auto was not changed.'));})
.catch(function(e){var c=e&&codeOk(e.code)?e.code:'SETUP-SAVE-UNCONFIRMED';return leave(t('Интерфейс открыт, но отметка не сохранилась ('+c+'): мастер может появиться снова.','The interface is open, but the mark was not saved ('+c+'): the wizard may appear again.'));})
.finally(function(){HV.busy.wiz=false;});
}
function wizConfirm(p,n){if(n===36)toast(t('Сохраняем… проверяем роутер','Saving… checking the router'));
return new Promise(function(ok){setTimeout(ok,HV.waitMs||5000);}).then(reloadInventory).then(function(i){var s=i.settings||{};
if(onboardingComplete(i)&&s.plan_source===p.system.source&&s.plan_target===p.system.target)return;
if(n>1)return wizConfirm(p,n-1);throw {code:'ONBOARDING-SAVE-UNCONFIRMED'};});}
function wizardNeeded(){
if(HV.inv.error||onboardingComplete(HV.inv))return false;
V=snap();var s=HV.inv.settings||{};
return !(autoOn()||V.d.enabled||(s.plan_source&&s.plan_target)||(s.plan_source_tunnel&&s.plan_target_tunnel));
}
function appearanceLanguage(lang){var s=(HV.inv&&HV.inv.settings)||{};if(s.appearance_language===lang||(lang!=='ru'&&lang!=='en'))return Promise.resolve(false);
return rpcCall('setup_appearance',['language'])(lang).then(function(r){if(r&&r.saved===true){s.appearance_language=lang;return true;}return false;},function(){return false;});}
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
function render(){
if(!HV.root)return;viewNorm();V=snap();SNAP=null;if(typeof ovRefresh==='function')ovRefresh();SNAP=infoSnap();
var y=window.pageYOffset||0,focus=document.activeElement&&HV.root.contains(document.activeElement)?document.activeElement.id:null;
HV.root.className='hvx v-'+(HV.wiz?'wizard':HV.view);
if(HV.theme==='system')HV.root.removeAttribute('data-theme');else HV.root.setAttribute('data-theme',HV.theme);
HV.root.setAttribute('lang',locale);
var hdr=HV.wiz?'<header class="hdr sh"><div class="wrap shtop">'+brandHTML()+'<span class="fx1"></span>'+hdrLampsHTML()+'<span class="shtools">'+toolsHTML()+'</span></div></header>':shellHeader(),main;
if(HV.wiz)main='<main><div class="wrap">'+wizard()+'</div></main>';
else if(HV.help)main=helpHost();
else main='<main><div class="wrap">'+pageMain()+'</div></main>';
if(!HV.wiz)hdr+='<div data-b="news.line"></div>';
HV.root.innerHTML=hdr+main+footerHTML()+topHTML();
if(!HV.wiz&&(HV.page==='settings'||HV.page==='exp')&&HV.open['fold-exp'])expMount();
var cs=$$('.wacc',HV.root),b=$('#wstart',HV.root)||$('#wterms',HV.root);if(cs.length&&b)cs.forEach(function(c){c.onchange=function(){b.disabled=!cs.every(function(x){return x.checked;});};});
paintLive();recoFill();lwiFill();if(typeof svMount==='function')svMount();if(LAZY_HELP.api&&LAZY_HELP.api.page)LAZY_HELP.api.page.paint(HV.root);
if($('[data-help-list]',HV.root)&&HV.open['sec-help'])fillHelpLists();
if(focus){var f=document.getElementById(focus);if(f)f.focus();}
window.scrollTo(0,y);topUpdate();luciTop();
}
function luciTop(){try{if(!HV.root||!HV.root.style||typeof document==='undefined'||!document.querySelectorAll||typeof getComputedStyle!=='function')return;
var L=document.querySelectorAll('header,.navbar,.navbar-fixed-top,#header,body>.header,[data-emu-luci-bar]'),h=0,i,r,cs;
for(i=0;i<L.length;i++){if(HV.root.contains(L[i]))continue;cs=getComputedStyle(L[i]);if(!/fixed|sticky/.test(cs.position))continue;r=L[i].getBoundingClientRect();
if(r.height>0&&r.height<200&&r.top<=1&&r.bottom>h)h=Math.round(r.bottom);}
HV.root.style.setProperty('--hv-top',h+'px');}catch(e){}}
var LUCI_TOP_ON=false;function luciTopWatch(){if(LUCI_TOP_ON||typeof window==='undefined'||!window.addEventListener)return;LUCI_TOP_ON=true;window.addEventListener('resize',luciTop,{passive:true});}
var OLD_PAGE={own:'home',ch:'home',auto:'settings',srv:'servers',log:'log',set:'settings',sys:'settings',exp:'settings',home:'home',settings:'settings'};
function viewNorm(){
if(HV.view==='console'&&HV.tab)HV.page=OLD_PAGE[HV.tab]||'home';
if(HV.view!=='f1'&&HV.view!=='f5')HV.view=store.get(VIEW_KEY,'f5')==='f1'?'f1':'f5';
if(['home','servers','settings','log','help','exp'].indexOf(HV.page)<0)HV.page=OLD_PAGE[HV.page]||'home';
if(HV.page==='servers'){HV.page='settings';if(HV.sset!=='rules')HV.sset='servers';}
HV.tab=null;
}
function topHTML(){var l=t('Наверх','Back to top');return '<button type="button" class="totop" data-act="top" aria-label="'+l+'" title="'+l+'" hidden><span aria-hidden="true">↑</span></button>';}
function topUpdate(){var b=HV.root&&$('.totop',HV.root);if(b)b.hidden=!((window.pageYOffset||0)>(window.innerHeight||600))||!!$('.modal-bg',HV.root);}
function toTop(){var m=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)');window.scrollTo({top:0,behavior:m&&m.matches?'auto':'smooth'});var h=$('h1',HV.root);if(h&&h.focus)try{h.focus({preventScroll:true});}catch(e){}}
function go(fn){$$('.modal-bg',HV.root).forEach(function(m){m.remove();});HV.help=null;fn();render();window.scrollTo(0,0);var h=$('h1',HV.root);if(h&&h.focus)try{h.focus({preventScroll:true});}catch(e){}}
function setHash(){try{history.replaceState(null,'',window.location.pathname+window.location.search+'#'+(HV.help?'help'+(HV.help.r?'/'+HV.help.r:''):HV.page==='settings'&&typeof ssetCur==='function'?'settings/'+ssetCur():HV.page));}catch(e){}}
function onClick(e){var a=e.target.closest('[data-act]');if(!a||!HV.root.contains(a))return;var act=a.dataset.act;
if(/^hp/.test(act)){e.preventDefault();if(LAZY_HELP.api)LAZY_HELP.api.page.act(act,a,e);return;}
if(/^adv/.test(act)){e.preventDefault();if(a.disabled||a.getAttribute('aria-disabled')==='true')return;advClick(act,a);return;}
if(act==='keyaccept'){keyAccept(a);return;}
if(act==='recper'){ADV.per=a.dataset.p;$$('[data-lazy="rec"]',HV.root).forEach(function(z){if(z.innerHTML)z.innerHTML=recStatsHTML();});return;}
if(act==='gokeys'){e.preventDefault();go(function(){HV.page='settings';HV.open['sec-system']=true;ssetOpen('sec-system');});setHash();return;}
var H={
lang:function(){locale=locale==='ru'?'en':'ru';store.set(LANG_KEY,locale);appearanceLanguage(locale);render();},
theme:function(){HV.theme={system:'light',light:'dark',dark:'system'}[HV.theme];store.set(THEME_KEY,HV.theme);D().theme=HV.theme;render();},
view:function(){HV.view=a.dataset.v==='f1'?'f1':'f5';store.set(VIEW_KEY,HV.view);go(function(){});setHash();},
page:function(){go(function(){HV.page=a.dataset.p;if(HV.page==='servers'){HV.page='settings';HV.sset='servers';}else if(HV.page==='settings'&&(HV.sset==='servers'||HV.sset==='rules'))HV.sset=null;});setHash();},
sset:function(){e.preventDefault();go(function(){HV.page='settings';HV.sset=a.dataset.v;});setHash();},setlang:function(){var v=a.dataset.v==='en'?'en':'ru';if(v!==locale){locale=v;store.set(LANG_KEY,locale);appearanceLanguage(locale);render();}},
setsave:function(){setSave(a.dataset.id);},setundo:function(){setUndo(a.dataset.id);},sethelp:function(){var k='sh-'+a.dataset.id;HV.open[k]=!HV.open[k];var h=$('[data-help-of="'+a.dataset.id+'"]',HV.root);if(h)h.hidden=!HV.open[k];a.setAttribute('aria-expanded',String(!!HV.open[k]));},
lhview:function(){lhSetView(a.dataset.v);},lhgo:function(){lhGo(a.dataset.l);},lhonoff:function(){lhOnOff(a.dataset.l,a.dataset.on==='1');},
setgo:function(){var n=$('[data-sec="'+a.dataset.sec+'"]',HV.root);if(n&&n.scrollIntoView)n.scrollIntoView({block:'start'});},holdrelease:function(){ovHoldRelease();},fwcheck:function(){fwRecheck();},news:function(){newsAct(a,e);},usbprep:function(){usbPrepare();},usbstick:function(){usbStick(a.dataset.do,a.dataset.token);},usbforget:function(){usbForget();},
usbkit:function(){usbKitCheck();},usbkey:function(){usbKeygen();},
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
tgtest:tgTest,extcheck:extCheckNow,tgshow:tgShow,manualretry:manualRetry,tgforget:tgForget,glvpn:function(){if(!glVpnUrl()){e.preventDefault();toast(t('Откройте штатную панель GL.iNet → VPN','Open the GL.iNet panel → VPN'));}},
incident:incidentReport,restore:restoreOpen,vpnadd:vpnAddOpen,lanes:function(){HV.lv=a.dataset.v;lazyOpen(LNM,t('Полосы','Lanes'),'UI-HELP-LOAD-FAILED',HV);},vpnch:function(){vpnAddOpen({ch:(HV.inv||{}).profiles,st:(HV.st||{}).profiles});},ownvpn:function(){lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV);},ovservers:ovServersOpen,ownlane:function(){lazyOpen(OVM,t('Адреса полосы','Lane addresses'),'UI-HELP-LOAD-FAILED',{ovLane:a.dataset.v});},ovmode:function(){ovModeSwitch(a.dataset.v);},ovlog:function(){HV.ovlogAll=a.dataset.v==='all';paintLive();},ovbridge:function(){ovBridgeSet(!!a.checked);},ovautostop:function(){stopAuto();},decisions:decisionsModal,monrestore:restoreMonitor,
rewiz:function(){go(function(){HV.wiz=true;HV.step=1;HV.wmode=null;snapshotDraft();});},wclose:function(){go(function(){HV.wiz=false;HV.wmode=null;});},
wnext:function(){if(HV.wmode!=='own'&&HV.step===2){var d=D();if(!d.pairP||!d.pairR||d.pairP===d.pairR){needTwo();return;}}HV.step++;render();window.scrollTo(0,0);},
wprev:function(){if(HV.step<=1){HV.wmode=null;HV.step=1;}else HV.step--;render();},
wmode:function(){HV.wmode=a.dataset.v==='own'?'own':'gl';HV.step=1;render();window.scrollTo(0,0);},
wbridge:function(){HV.wbridge=HV.wbridge===false;},wusb:function(){HV.wusb=['0','1','2'].indexOf(a.dataset.v)>=0?a.dataset.v:'0';},wownsave:function(){wizardOwnFinish(false);},wownstart:function(){wizardOwnFinish(true);},
wskip:function(){wizardSkip();},
wterms:function(){var cs=$$('.wacc',HV.root);if(!cs.length||!cs.every(function(c){return c.checked;}))return;
acceptTerms().then(function(){return refreshNow();}).then(function(){render();window.scrollTo(0,0);}).catch(function(){});},
wsave:function(){wizardSave(false).then(function(ok){if(ok){go(function(){HV.wiz=false;});toast(t('Настройки сохранены. Auto выключен.','Settings saved. Auto is off.'));}});},
wstart:function(){if(AUTO_RETIRED)return autoRetiredModal();var accepted=V.terms;if(!accepted){var cs=$$('.wacc',HV.root);if(!cs.length||!cs.every(function(c){return c.checked;}))return;}
wizardSave(true).then(function(ok){if(!ok)return;return (accepted?Promise.resolve():acceptTerms()).then(function(){go(function(){HV.wiz=false;});return refreshNow();}).then(function(){toggleAuto();}).catch(function(){});});}
};
if(H[act]){if(a.tagName==='A'&&act!=='glvpn')e.preventDefault();if(a.getAttribute('aria-disabled')==='true'&&act!=='switch')return;H[act]();}
}
function onInput(e){var el=e.target;if(!HV.root.contains(el))return;
if(el.dataset&&el.dataset.setrow){setInput(el);return;}
if(advInput(el)||xdInput(el,e))return;
if(el.matches('[data-act="codeq"]')){HV.codeQ=el.value;HV.codePage=0;refreshCodePanels();return;}
if(el.matches('select[data-act="codepage"]')){moveCodes(el.value,el);return;}
if(!el.dataset||!el.dataset.set)return;var k=el.dataset.set,d=D(),v=el.type==='checkbox'?el.checked:el.value;
if(k==='extMode'){v=EXT_MODES[Number(v)]||'manual';d.extMode=v;if(e.type==='change')saveOrWiz(k,v);else{var eh=HV.root.querySelector&&HV.root.querySelector('[data-ext-hint]'),en=HV.root.querySelector&&HV.root.querySelector('[data-ext-name]');if(eh)eh.textContent=extHint(v);if(en)en.textContent=extStepName(v);}return;}if(el.type==='number'||el.type==='range'||['level','pingInt','tgHour','diagHours','deadK','authK','accLim','accOther'].indexOf(k)>=0)v=Number(v);
if(k==='pick'||k==='fast'||k==='nowait'||k==='bootMode'||k==='geo'||k==='wgfix'||k==='fwzone'||k==='lsrep'||k==='deadK'||k==='authK'||k==='accLim'||k==='accOther'||k==='lrebind'||k==='nfreeze'){d[k]=v;if(e.type==='change')saveOrWiz(k,v);return;}
if(k==='preset'){d.preset=v;var pv=presetValues(v);Object.keys(REC_MAP).forEach(function(x){d[x]=pv[REC_MAP[x]];}); }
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
function onKey(e){var g=e.target;
if(e.key==='Enter'&&g&&g.dataset&&g.dataset.setrow&&g.tagName==='INPUT'&&g.type!=='checkbox'){e.preventDefault();setInput(g);setSave(g.dataset.setrow);return;}
if((e.key==='Enter'||e.key===' ')&&e.target.matches&&e.target.matches('.ev-h,.codes-tbl tr')){e.preventDefault();e.target.click();}}
var INV_GEN=0;
function reloadInventory(){var gen=++INV_GEN;return loadInventory(0).then(function(inv){if(gen!==INV_GEN)return HV.inv;if(inv&&!inv.error)HV.inv=inv;else HV.inv=Object.assign({},HV.inv,{error:inv&&inv.error||'RPC-INVENTORY-UNAVAILABLE'});return HV.inv;});}
var STATUS_BUSY=null,STATUS_TRAIL=null;
function uiRouterAnswered(st){return !!st&&typeof st==='object'&&!Array.isArray(st)&&!st.rpc_error;}
function refreshNow(){
if(STATUS_BUSY){if(!STATUS_TRAIL)STATUS_TRAIL=STATUS_BUSY.then(function(){STATUS_TRAIL=null;return refreshNow();});return STATUS_TRAIL;}
var current=HV.st;
STATUS_BUSY=infoAutoRead().then(function(st){HV.st=uiNewestStatus(HV.st,st);if(uiRouterAnswered(st))HV.answerAt=Date.now()/1000;},function(){HV.st=uiStatusFailure(current,0);}).then(function(){STATUS_BUSY=null;paintLive();});
return STATUS_BUSY;
}
function browserLocale(){var l='';try{l=String((navigator.languages&&navigator.languages[0])||navigator.language||'').toLowerCase();}catch(e){}
return !l?'ru':/^(ru|uk|be|kk)\b/.test(l)?'ru':'en';}
function pickLocale(s){var q=null;try{q=new URLSearchParams(window.location.search).get('lang');}catch(e){}var saved=store.get(LANG_KEY,null);return q==='en'||q==='ru'?q:saved==='en'||saved==='ru'?saved:s.appearance_language==='en'||s.appearance_language==='ru'?s.appearance_language:browserLocale();}
function boot(root,data){
HV.root=root;HV.inv=data[0]||{};HV.st=data[1]||{rpc_error:'RPC-UNAVAILABLE'};HV.shownAt=Date.now()/1000;if(uiRouterAnswered(data[1]))HV.answerAt=HV.shownAt;
locale=pickLocale(HV.inv.settings||{});
var th=store.get(THEME_KEY,null);HV.theme=['system','light','dark'].indexOf(th)>=0?th:['light','dark'].indexOf((HV.inv.settings||{}).appearance_theme)>=0?(HV.inv.settings||{}).appearance_theme:'system';
HV.view=store.get(VIEW_KEY,'f5')==='f1'?'f1':'f5';
var h=(window.location.hash||'').slice(1);if(/^help(\/|$)/.test(h)){HV.help={r:h.slice(5)};HV.hfrom=HV.page;}else if(OLD_PAGE[h]||['servers','log'].indexOf(h)>=0){HV.page=h==='servers'||h==='log'?h:OLD_PAGE[h];}
else if(/^settings\/[a-z]+$/.test(h)){HV.page='settings';HV.sset=h.slice(9);}
var wq=null;try{wq=new URLSearchParams(window.location.search).get('wizard');}catch(e){}
HV.wiz=wizardNeeded()||(!HV.inv.error&&wq==='1');
HV.refresh=refreshNow;UI_STATUS_REFRESH=function(){refreshNow();};
root.addEventListener('click',onClick);root.addEventListener('input',onInput);root.addEventListener('change',onInput);root.addEventListener('toggle',onToggle,true);root.addEventListener('keydown',onKey);
window.addEventListener('scroll',topUpdate,{passive:true});luciTopWatch();
snapshotDraft();render();if(HV.help)helpApi().then(render,render);
try{advLoad();}catch(e){}
try{var el=errorDbLoad();if(el&&el.then)el.then(function(){V=null;paintLive();});}catch(e){}
window.addEventListener('hashchange',function(){var h=(window.location.hash||'').slice(1);if(/^help(\/|$)/.test(h)&&(!HV.help||HV.help.r!==h.slice(5)))openHelp(h.slice(5));});
document.addEventListener('keydown',function(e){var k=String(e.key||''),g=e.target||{};if(HV.wiz||!(k==='/'&&!/^(INPUT|TEXTAREA|SELECT)$/.test(g.tagName||'')&&!g.isContentEditable||(e.ctrlKey||e.metaKey)&&k.toLowerCase()==='k'))return;e.preventDefault();HV.hfocus=1;if(HV.help&&LAZY_HELP.api)LAZY_HELP.api.page.paint(HV.root);else openHelp(HV.help?HV.help.r:'');});
poll.add(function(){if(typeof document!=='undefined'&&document.hidden)return Promise.resolve();
if(HV.inv.error)return reloadInventory().then(function(inv){if(inv&&!inv.error){if(wizardNeeded())HV.wiz=true;snapshotDraft();render();}}).then(refreshNow,refreshNow);
return refreshNow();},10);
setInterval(function(){if(!document.hidden)paintLive();},1000);
document.addEventListener('visibilitychange',function(){if(!document.hidden){HV.shownAt=Date.now()/1000;refreshNow();}});
}

var INFO={busy:null,stale:90};
var INFO_STALE=90;
statusRpc=rpcCall('status');inventoryCall=rpcCall('inventory');
function infoAutoRead(){return statusCall();}
function infoOwnRead(){
if(INFO.busy)return INFO.busy;
var p;try{p=Promise.resolve(rpcCall('ownvpn_status',[])());}catch(e){p=Promise.reject(e);}
INFO.busy=p.then(function(r){INFO.busy=null;if(r&&typeof r==='object'&&!Array.isArray(r)&&typeof ovTake==='function')ovTake(r);return r;},
function(e){INFO.busy=null;throw e;});
return INFO.busy;
}
function codeNum(code){
if(typeof OV_TITLES!=='undefined'&&OV_TITLES[code])return OV_TITLES[code][0];
if(/^VPN-OWN-\d{3}$/.test(code||''))return '005-015-'+code.slice(-3);
var h=typeof errorDbOf==='function'?errorDbOf(code):null;
return h?h[1]:null;
}
function codeTitle(code){
if(typeof OV_TITLES!=='undefined'&&OV_TITLES[code])return t(OV_TITLES[code][2],OV_TITLES[code][3]);
var r=errorRow(code);return r?t(r[3],r[2]):'';
}
function codeDb(code){
if(typeof OV_TITLES!=='undefined'&&OV_TITLES[code])return code;
if(/^VPN-OWN-\d{3}$/.test(code||''))return code;
var h=typeof errorDbOf==='function'?errorDbOf(code):null;return h?h[0]:null;
}
function codeText(code){
if(!codeOk(code))return '';var n=codeNum(code),d=codeTitle(code),db=codeDb(code);
return (db&&db!==code?db+(n?' ('+n+')':'')+' '+code:code+(n?' ('+n+')':''))+(d?' — '+d:'');
}
function codeFull(code,bold){
if(!codeOk(code))return '';var n=codeNum(code),d=codeTitle(code),db=codeDb(code),a='<a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a>',nn=n?'(<span class="mono cnum">'+esc(n)+'</span>)':'';
return '<span class="cfull" data-cfull="'+esc(code)+'">'+(db&&db!==code?'<span class="mono cdb">'+esc(db)+'</span> '+(nn?nn+' ':'')+a:a+(nn?' '+nn:''))+
(d?' — <span class="cdec">'+(bold?'<b>'+esc(d)+'</b>':esc(d))+'</span>':'')+'</span>';
}
function infoArr(v){return Array.isArray(v)?v:[];}
function infoObj(v){return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}
var INFO_CC={de:['Германия','Germany'],nl:['Нидерланды','Netherlands'],pl:['Польша','Poland'],se:['Швеция','Sweden'],ch:['Швейцария','Switzerland'],
fr:['Франция','France'],at:['Австрия','Austria'],ua:['Украина','Ukraine'],us:['США','USA'],gb:['Великобритания','United Kingdom'],fi:['Финляндия','Finland'],
cz:['Чехия','Czechia'],es:['Испания','Spain'],it:['Италия','Italy'],no:['Норвегия','Norway'],dk:['Дания','Denmark'],be:['Бельгия','Belgium'],lt:['Литва','Lithuania'],
lv:['Латвия','Latvia'],ee:['Эстония','Estonia'],ro:['Румыния','Romania'],jp:['Япония','Japan'],ca:['Канада','Canada']};
function infoCountry(cc){if(typeof cc!=='string'||!cc)return null;var x=INFO_CC[cc.toLowerCase()];return x?t(x[0],x[1]):cc.toUpperCase();}
function infoTechName(n){return !n||/^(dst_net|copy|lane|line|ch|tun|tunnel|wg|ovo?|[tvsh])[_-]?[0-9]+$/i.test(String(n));}
function infoLaneName(l,n,country){return !infoTechName(l.name)?String(l.name):t('Полоса ','Lane ')+n+' · '+(country||t('любая страна','any country'));}
var SRV_TIER={work:0,unchecked:1,pause:2,dead:3,off:4};
function srvTier(s){return SRV_TIER[s&&s.state]!=null?SRV_TIER[s.state]:1;}
function srvSort(list){return list.slice().sort(function(a,b){var x=srvTier(a)-srvTier(b);if(x)return x;
var p=a.ping==null?1e9:a.ping,q=b.ping==null?1e9:b.ping;return p-q||String(a.name||a.id).localeCompare(String(b.name||b.id));});}
function infoServers(s){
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
var tx2=infoArr(s.tunnels).filter(function(z){return z&&z.server===x.id;})[0];
var proto='wg';
return {id:x.id,name:typeof x.name==='string'&&x.name?x.name:(x.host||x.id),host:x.host||null,country:x.country||null,tunnel:x.tunnel||null,proto:proto,
state:st,ping:tx2&&typeof tx2.rtt==='number'?tx2.rtt:(w&&typeof w.rtt==='number'?w.rtt:null)};}).concat(infoHosts(s));
}
function infoHosts(s){
var ov=infoObj(s.ovpn),held=infoObj(ov.held),now=typeof s.clock==='number'?s.clock:null;
return infoArr(s.hosts).filter(function(h){return h&&typeof h.id==='string';}).map(function(h){
var m=infoObj(ov[h.entry]),cur=m.host&&m.host===h.host,hd=held[h.host],st;
if(h.enabled===false)st='off';
else if(Array.isArray(hd)&&typeof hd[0]==='number'&&(now==null||hd[0]>now))st='pause';
else if(cur&&m.verdict==='alive')st='work';
else if(cur&&m.verdict==='dead')st='dead';
else st='unchecked';
return {id:h.id,name:typeof h.name==='string'&&h.name?h.name:(h.host||h.id),host:h.host||null,country:h.country||null,tunnel:h.entry||null,proto:'ovpn',state:st,ping:null};});
}
var EV_WORDS={tunnel:['туннель','tunnel'],channel:['канал','channel'],server:['сервер','server'],from:['с','from'],to:['на','to'],host:['адрес','host'],
lane:['полоса','lane'],country:['страна','country'],code:['код','code'],seconds:['секунд','seconds'],tried:['попыток','tries']};
function evDetailHTML(raw){
var f=String(raw==null?'':raw).trim();if(!f)return '';
if(!/(?:^|\s)[a-z_]+=/.test(f))return '<span class="small mute">'+esc(f)+'</span>';
var kv={},words=[];f.split(/\s+/).forEach(function(p){var i=p.indexOf('=');if(i>0)kv[p.slice(0,i)]=p.slice(i+1);});
if(kv.setting){var v=kv.value!==undefined?' = '+kv.value:'';words.push(t('настройка ','setting ')+kv.setting.replace(/^set:/,'')+v+(kv.applies==='now'?t(', действует сразу',', acts at once'):kv.applies==='next'?t(', со следующего включения',', from the next start'):''));}
Object.keys(EV_WORDS).forEach(function(k){var v=kv[k];if(v===undefined||v===''||(k==='tried'&&v==='0'))return;
if(k==='tried'&&(kv.tried_wg!==undefined||kv.tried_ovpn!==undefined))v+=' (WG '+(kv.tried_wg||'0')+' · OpenVPN '+(kv.tried_ovpn||'0')+')';
words.push(t(EV_WORDS[k][0],EV_WORDS[k][1])+' '+v);});
if(kv.retry_at&&!isNaN(Number(kv.retry_at)))words.push(t('повтор позже','retry later'));
return (words.length?'<span class="small mute" data-ev-words>'+esc(words.join(' · '))+'</span>':'')+
'<details class="evdev small"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono tiny mute" data-ev-raw>'+esc(f)+'</span></details>';
}
var TRANS_KIND={'server-change':['Смена сервера','Server change'],'protocol-change':['Смена протокола','Protocol change'],'bridge-start':['Уход на мост','To the bridge'],
'bridge-back':['Возврат с моста','Back from the bridge'],'bridge-end':['Мост: никто не ответил','Bridge: nobody answered'],'return-primary':['Возврат на основной','Back to the primary'],
'walk-exhausted':['Перебор без ответа','Walk without an answer'],'recovered':['Тот же сервер ответил','The same server answered'],
'power-cut':['Прервано отключением питания','Cut by a power loss']};
function secs(ds){if(typeof ds!=='number'||!isFinite(ds))return '—';var v=ds/10;if(v<60)return (v<10?v.toFixed(1):String(Math.round(v))).replace('.',locale==='en'?'.':',')+' '+t('с','s');
var r=Math.round(v),h=Math.floor(r/3600),m=Math.floor(r%3600/60),s=r%60;return h?h+' '+t('ч','h')+' '+m+' '+t('мин','min'):m+' '+t('мин','min')+(s?' '+s+' '+t('с','s'):'');}
var OWN_MINE={'VPN-OWN-051':1,'VPN-OWN-129':1,'VPN-OWN-163':1,'VPN-OWN-231':1,'VPN-OWN-225':1,'VPN-OWN-135':1,'VPN-OWN-177':1,'VPN-OWN-178':1,'VPN-OWN-184':1};
var OWN_SW={'VPN-OWN-034':1,'VPN-OWN-175':1,'VPN-OWN-012':1,'VPN-OWN-063':1,'VPN-OWN-203':1,'VPN-OWN-195':1,'VPN-OWN-196':1};
function infoLead(){return typeof ovLead==='function'?ovLead():'gl';}
function infoShown(){return typeof ovShown==='function'?ovShown():'gl';}
function infoAge(){return typeof OVS!=='undefined'&&OVS.rt?Math.max(0,Math.round((Date.now()-OVS.rt)/1000)):null;}
function infoNodata(src){
if(src==='own'||src==='switching'){
var s=typeof ovSt==='function'?ovSt():null,age=infoAge();
if(!s&&typeof OVS!=='undefined'&&OVS.fail)return {reason:'no-answer',text:t('Нет ответа роутера: модуль «Свой VPN» не прислал состояние; страница ничего не угадывает. Проверьте питание и сеть роутера; страница повторит запрос сама.',
'No answer from the router: the «Own VPN» module sent no state; the page guesses nothing. Check the router power and network; the page asks again by itself.')};
if(!s)return {reason:'loading',text:t('Состояние ещё не прочитано: страница ждёт первый ответ модуля «Свой VPN».','The state is not read yet: the page waits for the first answer of the «Own VPN» module.')};
if(age!=null&&age>INFO_STALE)return {reason:'stale',age:age,text:t('Данные устарели: последний ответ модуля был '+ageText(age)+' назад. Показано последнее известное состояние.','The data is old: the last answer of the module came '+ageText(age)+' ago. The last known state is shown.')};
return null;
}
var st=HV.st||{};
if(st.rpc_error||!uiRouterAnswered(st))return {reason:'no-answer',text:t('Нет ответа роутера: служба продукта не прислала состояние; страница ничего не угадывает.','No answer from the router: the product service sent no state; the page guesses nothing.')};
if(V&&V.d&&V.d.dataUnavailable)return {reason:'stale',text:t('Данные устарели: роутер давно не присылал свежих проверок.','The data is old: the router has sent no fresh checks for a while.')};
return null;
}
function infoSnap(){
if(!V)V=snap();
var lead=infoLead(),shown=infoShown(),src=shown==='own'?'own':lead==='switching'?'switching':'gl';
var out={src:src,lead:lead,nodata:infoNodata(src),version:infoVersion()};
if(typeof ovLoading==='function'&&ovLoading()){infoNone(out);infoLoadingState(out);return out;}
if(infoNoAnswer())return infoNone(out);
try{if(src==='gl')infoGl(out);else infoOwn(out);}catch(e){out.band={lamp:'n',title:t('Нет данных','No data'),sub:'',prot:''};out.err=String(e&&e.message||e);}
if(out.nodata)infoQuiet(out);
return out;
}
function infoNoAnswer(){
var st=HV.st||{},prod=!!st.rpc_error||!uiRouterAnswered(st);
var own=typeof ovSt==='function'&&!ovSt()&&typeof OVS!=='undefined'&&OVS.fail===true;
return prod&&own;
}
function infoLoadingState(o){
o.nodata={reason:'loading',text:t('Состояние ещё не прочитано: страница ждёт первый ответ роутера. ','The state is not read yet: the page waits for the first answer of the router. ')+codeText('PAIR-WAITING-VENDOR')};
o.band={lamp:'n',key:'loading',title:t('Загрузка…','Loading…'),sub:'',prot:'',code:'PAIR-WAITING-VENDOR'};
return o;
}
function infoNone(o){
o.src='none';o.lead='unknown';
o.nodata={reason:'no-answer',text:t('Нет ответа роутера: ни служба продукта, ни модуль «Свой VPN» не прислали состояние, поэтому кто ведёт VPN — неизвестно; страница ничего не угадывает. Проверьте питание и сеть роутера; страница повторяет запрос сама.',
'No answer from the router: neither the product service nor the «Own VPN» module sent its state, so who runs VPN is unknown; the page guesses nothing. Check the router power and network; the page asks again by itself.')};
o.band={lamp:'n',key:'no-answer',title:t('Состояние неизвестно — нет ответа роутера','State unknown - no answer from the router'),sub:'',prot:'',code:null};
o.primary={role:'primary',label:t('Основной канал','Primary channel'),none:true,rows:[]};
o.reserve={role:'reserve',label:t('Резерв','Reserve'),none:true,rows:[]};
o.events=[];o.trans={rows:[]};o.lines=[];o.lanes=null;o.servers=null;
o.day={tiles:[['—',t('время с VPN','time with VPN')],['—',t('переходов','switches')],['—',t('среднее переключение','average switch')],['—',t('без интернета при переходах','without internet in transitions')]]};
o.hdr={net:{lamp:'n',label:t('Интернет','Internet')},second:{id:'vpn',lamp:'n',label:'VPN'}};
o.autoLine=null;o.holdGl=null;o.hold={waiting:[]};o.bridge=false;o.taken=null;
return o;
}
var INFO_NODATA=/^(нет (свежих )?данных|no (fresh )?data)$/i;
function infoQuiet(o){
var q=function(v){return typeof v==='string'&&INFO_NODATA.test(v.trim())?'—':v;};
['primary','reserve'].forEach(function(k){var c=o[k];if(!c)return;c.rows=(c.rows||[]).map(function(r){return [r[0],q(r[1])];});c.title=q(c.title);c.label=c.label.replace(/ · (нет данных|no data)$/i,'');});
if(o.day)o.day.tiles=o.day.tiles.map(function(x){return [q(x[0]),x[1]];});
}
function infoVersion(){var v=VER();return {pkg:v.pkg,app:v.app,page:'ui'+String(HV_UI_MODULE).replace(/^dashboard/,''),view:HV.view==='f1'?'f1':'f5',design:designName(),model:v.model,detected:v.detected};}
function infoNetName(n){return n.fixed||n.dev==='br-lan'?'LAN':n.name==='guest'?t('гостевая сеть','guest network'):String(n.name||n.dev);}
function infoNetsLine(nets){var by=function(m){return nets.filter(function(n){return n&&n.mode===m;}).map(infoNetName);},v=by('vpn'),d=by('direct'),k=by('block');
return t('Через VPN: ','Through VPN: ')+(v.join(', ')||'—')+(d.length?' · '+t('напрямую (мимо VPN): ','direct (outside the VPN): ')+d.join(', '):'')+(k.length?' · '+t('заблокированы: ','blocked: ')+k.join(', '):'');}
function infoOwn(o){
var s=(typeof ovSt==='function'?ovSt():null)||{},p=s.channels?ovPair(s):{carrier:null,reserve:null},srv=infoServers(s),set=infoObj(s.settings);
var byId={};srv.forEach(function(x){byId[x.id]=x;});
var hostSrv=function(h){var b=String(h||'').split(':')[0];return srv.filter(function(x){return x.host===b;})[0]||null;};
var member=function(m){if(!m)return null;var sv=m.server?byId[m.server]:hostSrv(m.host);var ofTun=srv.filter(function(x){return x.tunnel===m.tunnel;});
if(!ofTun.length&&m.proto==='OpenVPN')ofTun=srv.filter(function(x){return x.proto==='ovpn';});
return {proto:m.proto,tunnel:m.tunnel,server:sv?sv.name:(m.server||null),host:m.host||(sv&&sv.host)||null,country:sv?sv.country:null,rtt:m.rtt,loss:m.loss,
ok:m.ok,connecting:!!m.connecting,code:m.code||null,lamp:m.connecting?'y':m.ok===false?'r':m.ok===true?'g':'n',
count:ofTun.length,working:ofTun.filter(function(x){return x.state==='work';}).length};};
var c=member(p.carrier),r=member(p.reserve),br=s.bridge&&typeof s.bridge==='object'?s.bridge:null,ctl=infoObj(s.ctl),hold=infoObj(ctl.hold);
var evs=infoArr(s.events).filter(function(e){return Array.isArray(e)&&typeof e[1]==='string'&&codeOk(e[1]);});
var lastCode=evs.length?evs[evs.length-1][1]:s.code;
var waiting=Object.keys(hold).filter(function(k){return hold[k]&&typeof hold[k].since==='number';}).map(function(k){return {channel:k,country:hold[k].cc,out:typeof hold[k].out==='number'};});
var gh=s.hold&&typeof s.hold==='object'?s.hold:null;
o.holdGl={setting:set.hold_gl!==false,held:gh?{since:gh.since,miss:gh.miss,devs:infoArr(gh.devs)}:null};
o.hold={waiting:waiting};
o.bridge=!!br;
var b;
if(s.mode==='restoring'&&gh)b={lamp:'y',key:'gl-hold',title:t('Возврат к GL: ждём VPN GL','Back to GL: waiting for GL\'s VPN'),code:'VPN-OWN-232',
sub:t('Блокировка сети держится, пока VPN GL не подтверждён','The network block holds until GL\'s VPN is confirmed')};
else if(s.mode==='restoring')b={lamp:'y',key:'restoring',title:t('Управление возвращается к GL','Control is going back to GL'),code:'VPN-OWN-163',sub:''};
else if(s.mode==='enabling')b={lamp:'y',key:'enabling',title:t('Модуль берёт VPN на себя','The module is taking VPN over'),code:'VPN-OWN-135',sub:''};
else if(s.mode==='on'&&s.enable&&s.enable.code==='VPN-OWN-374')b={lamp:'y',key:'enable-ovpn',title:t('WireGuard молчит: пробуем OpenVPN','WireGuard is silent: trying OpenVPN'),code:'VPN-OWN-374',
sub:t('Сеть ждёт без интернета, напрямую ничего не выходит; не подключится - управление вернётся GL','The network waits without internet, nothing goes out directly; if it does not connect, control goes back to GL')};
else if(o.lead==='unknown'&&ovSt())b={lamp:'r',key:'mode-unknown',title:t('Режим модуля неизвестен','The module mode is unknown'),code:/^VPN-OWN-(147|227)$/.test(s.code||'')?s.code:'VPN-OWN-147',
sub:t('Модуль сообщил: файл режима повреждён или пропал. Защита (Kill Switch) стоит, Auto не запускается.','The module reported: the mode file is damaged or missing. The kill switch stays, Auto does not start.')};
else if(s.wan==='down')b={lamp:'r',key:'wan',title:t('Нет интернета у провайдера','No internet from the provider'),code:'VPN-OWN-060',sub:t('Проверки VPN не засчитываются, пока нет WAN','VPN checks do not count while there is no WAN')};
else if(waiting.length)b={lamp:'r',key:'hold-wait',title:t('Держим страну: ждём сервер ','Holding the country: waiting for a server of ')+(infoCountry(waiting[0].country)||waiting[0].country),code:'VPN-OWN-194',
sub:t('Без интернета, наружу ничего не выходит; модуль продолжает пробовать серверы страны','No internet, nothing leaves; the module keeps trying the servers of the country')};
else if(br)b={lamp:'y',key:'bridge',title:t('Мост: трафик на ','Bridge: traffic on ')+(c?c.proto:'—'),code:'VPN-OWN-175',sub:t('Пока перебираются серверы упавшего канала, интернет идёт через живой туннель другого протокола','While the servers of the failed channel are tried, the internet goes through the live tunnel of the other protocol')};
else if(c&&c.ok===false&&(!r||r.ok!==true))b={lamp:'r',key:'all-dead',title:t('Все серверы не отвечают: защита держит','No server answers: the protection holds'),code:'VPN-OWN-055',
sub:t('Интернета нет, наружу мимо VPN ничего не выходит; модуль продолжает перебор','No internet, nothing leaves outside the VPN; the module keeps walking')};
else if(c&&c.connecting)b={lamp:'y',key:'connecting',title:t('VPN подключается','VPN is connecting'),code:null,sub:''};
else if(c&&c.ok===false)b={lamp:'y',key:'carrier-down',title:t('Основной канал не отвечает','The carrying channel does not answer'),code:lastCode,sub:''};
else if(c&&c.ok===true)b={lamp:'g',key:'ok',title:t('VPN работает','VPN works'),code:null,sub:''};
else if(c)b={lamp:'n',key:'unknown',title:t('Нет данных о несущем канале','No data on the carrying channel'),code:null,sub:''};
else b={lamp:'n',key:'none',title:s.mode==='on'?t('Канал ещё не поднят','No channel up yet'):t('VPN ведёт GL','GL runs VPN'),code:null,sub:''};
if(c&&!b.sub)b.sub=[infoCountry(c.country),c.proto,c.server].filter(Boolean).join(' · ');
else if(c&&b.key!=='mode-unknown')b.line=[infoCountry(c.country),c.proto,c.server].filter(Boolean).join(' · ');
var dir=infoArr(set.direct_ifaces);
var gd=s.guard&&typeof s.guard==='object'?s.guard:null,guardOk=s.mode==='on'&&!!gd&&gd.ok===true;
if(!guardOk)b.prot=(s.mode==='on'&&gd?t('Защита модуля не подтверждена: таблица межсетевого экрана не найдена','The module protection is not confirmed: the firewall table is not found'):
s.mode==='enabling'||s.mode==='restoring'?(gh?t('Переключается: сеть держит блокировка возврата','Switching: the return block holds the network'):t('Переключается: защита сейчас не подтверждена','Switching: the protection is not confirmed now')):
t('Защита модуля: нет данных межсетевого экрана','The module protection: no firewall data'))+' · '+(set.bridge==='off'?t('мост выключен','bridge off'):t('мост включён','bridge on'));
else b.prot=(Array.isArray(s.nets)&&s.nets.length?infoNetsLine(s.nets):t('Защищены: LAN, гостевая сеть, клиенты VPN-сервера','Protected: LAN, guest network, VPN server clients')+(dir.length?t(' (напрямую: ',' (direct: ')+dir.join(', ')+')':''))+
' · '+t('IPv6 наружу закрыт','IPv6 out blocked')+' · '+(set.bridge==='off'?t('мост выключен','bridge off'):t('мост включён','bridge on'));
o.band=b;
o.primary=c?{role:'carrier',label:br?t('Мост · несёт трафик','Bridge · carries traffic'):t('Основной · несёт трафик','Primary · carries traffic'),title:c.proto,host:c.server||c.host,lamp:c.lamp,active:true,
rows:[[t('Страна','Country'),infoCountry(c.country)||'—'],[t('Задержка','Latency'),c.rtt!=null?Math.round(c.rtt)+' '+t('мс','ms'):'—'],[t('Потери','Loss'),c.loss!=null?c.loss+' %':'—'],
[t('Серверов','Servers'),c.count+' · '+t('рабочих ','working ')+c.working]],code:c.ok===false?c.code:null}:null;
o.reserve=r?{role:'reserve',label:t('Резерв · ','Reserve · ')+(r.connecting?t('подключается','connecting'):r.ok===true?t('готов','ready'):r.ok===false?t('не готов','not ready'):t('нет данных','no data')),
title:r.proto,host:r.server||r.host,lamp:r.lamp,active:false,
rows:[[t('Страна','Country'),infoCountry(r.country)||'—'],[t('Состояние','State'),r.ok===true?t('в горячем резерве','in hot reserve'):r.connecting?t('подключается','connecting'):r.ok===false?t('не работает','failed'):t('нет данных','no data')],
[t('Серверов','Servers'),String(r.count)]],code:r.ok===false?r.code:null,own:true,sw:{ok:false,why:codeText('VPN-OWN-328')}}:null;
o.events=evs.slice().reverse().slice(0,40).map(function(e){var w=ovWall(e[0]),code=e[1],cls=typeof OV_TITLES!=='undefined'&&OV_TITLES[code]?OV_TITLES[code][1]:'i';
var sw=!!OWN_SW[code],mine=!!OWN_MINE[code]||/\b(reason|by|who)=owner\b/.test(String(e[2]||'')),problem=cls==='p'||cls==='t';
var title=codeTitle(code)||code,f=String(e[2]||''),km=f.match(/(?:^| )kind=([a-z-]+)/),sm=f.match(/(?:^| )seconds=([0-9.]+)/);
if(code==='VPN-OWN-203'&&km&&TRANS_KIND[km[1]])title=t(TRANS_KIND[km[1]][0],TRANS_KIND[km[1]][1])+(sm?' · '+secs(Math.round(Number(sm[1])*10)):'');
return {time:w,code:code,title:title,why:f,sw:sw,problem:problem,mine:mine,lamp:problem?(cls==='p'?'r':'y'):sw?'g':'n'};});
var tr=infoObj(s.transitions),kinds=infoArr(tr.kinds),rec=infoArr(tr.recent),now=Date.now()/1000;
o.trans={rows:kinds.filter(function(k){return k&&TRANS_KIND[k.kind];}).map(function(k){return {kind:k.kind,label:t(TRANS_KIND[k.kind][0],TRANS_KIND[k.kind][1]),n:k.n,avg:secs(k.avg_ds),max:secs(k.max_ds),
last:secs(k.last_ds)+(typeof k.last_wall==='number'&&k.last_wall>0&&typeof fmtTime==='function'?' · '+fmtTime(k.last_wall):'')};}),total:tr.total||0,code:'VPN-OWN-203'};
var dd=infoObj(tr.day),dn=0,gap=0,sum=0,part=false;
if(typeof dd.n==='number'){dn=dd.n;gap=Number(dd.gap_ds)||0;sum=Number(dd.sum_ds)||0;part=dd.partial===true;}
else{var day=rec.filter(function(x){return x&&typeof x.w==='number'&&now-x.w<86400;});dn=day.length;part=rec.length>=10&&dn===rec.length;
day.forEach(function(x){sum+=x.ds||0;if(x.b!==1&&x.k!=='bridge-back'&&x.k!=='return-primary')gap+=x.ds||0;});}
o.day={tiles:[[dn?Math.max(0,Math.round(1000-gap/864)/10).toString().replace('.',locale==='en'?'.':',')+' %':'—',t('время с VPN (по переходам модуля)','time with VPN (from the module transitions)')],
[(part?'≥ ':'')+String(dn),t('переходов за 24 ч','transitions in 24 h')],[dn?secs(Math.round(sum/dn)):'—',t('среднее переключение','average switch')],
[dn?secs(gap):'0 '+t('с','s'),t('без интернета при переходах','without internet in transitions')]],
note:t('Время без WAN не учитывается.','Time without WAN is not counted.')+(part?' '+t('Роутер хранит последние 50 переходов: за сутки их было больше.','The router keeps the last 50 transitions: there were more in the day.'):'')};
var holds={};infoArr(s.holds).forEach(function(h){if(h&&h.channel)holds[h.channel]=h;});
var pairCh=infoArr(s.channels).filter(function(x){return x&&x.role==='pair';})[0];
var lines=[];
if(pairCh)lines.push({id:pairCh.channel,name:t('Основная пара','Main pair'),country:infoCountry(c&&c.country||((holds[pairCh.channel]||{}).country)||null),hold:infoHoldState(holds[pairCh.channel],hold[pairCh.channel]),now:c?c.proto:'—'});
var laneN=0;
infoArr(s.lanes).forEach(function(l){if(!l||!l.channel)return;var tun=infoArr(s.tunnels).filter(function(z){return z&&z.tunnel===l.tunnel;})[0];
var ccode=l.country||(infoArr(l.home)[0])||null,cname=infoCountry(ccode);laneN++;
lines.push({id:l.channel,name:infoLaneName(l,laneN,cname),country:cname,dev:{set:l.set||null,channel:l.channel,tunnel:l.tunnel||null,name:l.name||null},hold:infoHoldState(holds[l.channel],hold[l.channel]),now:l.enabled===false?t('выключена','off'):(tun?'WireGuard':(infoObj(s.ovpn)[l.tunnel]?'OpenVPN':'—'))});});
o.lines=lines;
o.lanes=infoLanes(s,srv,c,r);
o.servers={wg:srvSort(srv.filter(function(x){return x.proto==='wg';})),ovpn:srvSort(srv.filter(function(x){return x.proto==='ovpn';}))};
var NET={ok:'g',bridge:'g','all-dead':'r','hold-wait':'r','gl-hold':'r',wan:'r','mode-unknown':'r',connecting:'y','carrier-down':'y',restoring:'y',enabling:'y'};
o.hdr={net:{lamp:NET[b.key]||'n',label:t('Интернет','Internet'),code:NET[b.key]==='r'?b.code:null},second:{id:'own',lamp:LAMP.own(),label:t('Свой VPN','Own VPN')}};
o.autoLine={lamp:'n',text:t('Auto не используется — ведёт свой VPN','Auto is not used - own VPN runs')};
o.taken=s.gl_takeover||null;
}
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
if(l.enabled===false)st='off';
else if(!on)st='none';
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
server:sv?sv.name:(l.server||(o.host?String(o.host):null)),st:st,rtt:w&&typeof w.rtt==='number'?w.rtt:null,loss:w&&typeof w.loss==='number'?w.loss:null,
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
function infoGl(o){
var ov=overall(),sr=selectedRole(),a;try{a=autoIndicator();}catch(e){a={lamp:'n',text:NODATA()};}
o.band={lamp:ov.lamp,key:ov.key,title:ov.title,sub:ov.sub,code:null,prot:(function(){try{return autoDetail();}catch(e){return '';}})()};
var card=function(role){var x=reading(role),act=sr===role&&!V.d.dataUnavailable;
return {role:role,label:roleName(role)+(act?t(' · несёт трафик',' · carries traffic'):t(' · ждёт',' · standing by')),title:chName(role),host:null,lamp:x.lamp,active:act,
rows:[[t('Задержка','Latency'),x.ms==null?'—':x.ms+' '+t('мс','ms')],[t('Состояние','State'),x.code?x.text.replace(' · '+x.code,''):x.text],[t('Проверено','Checked'),x.ageText]],code:x.code||null,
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
o.lines=lanes.map(function(l){return {id:l.id||l.name,name:l.name||l.id||'—',country:infoCountry(l.country),hold:{key:'off',text:'—'},now:l.state||'—'};});
o.servers=null;o.lanes=null;
o.hdr={net:{lamp:ov.lamp,label:t('Интернет','Internet')},second:{id:'auto',lamp:a.lamp,label:'Auto'}};
o.autoLine={lamp:a.lamp,text:a.text};
o.holdGl=null;o.hold={waiting:[]};o.bridge=false;o.taken=null;
}
var NET_OPTS=[['vpn','через VPN','through VPN'],['direct','напрямую (мимо VPN)','direct (outside the VPN)'],['block','блокировать','block']];
var SETTINGS_TABLE=[
{id:'mode',sec:1,label:['Режим','Mode'],ctl:'mode',read:'lead',save:{kind:'mode'},
help:['«Свой VPN» — туннели WireGuard и OpenVPN ведёт модуль HomenS.AI, VPN в GL выключен. «GL» — туннели ведёт GL, продукт Auto переключает пару. Переключение — ваша команда: страница спросит подтверждение и никогда не запускает Auto сама.',
'«Own VPN» - the HomenS.AI module runs the WireGuard and OpenVPN tunnels, GL\'s VPN is off. «GL» - GL runs the tunnels, the product Auto switches the pair. Switching is your own command: the page asks and never starts Auto by itself.']},
{id:'net_lan',sec:1,label:['Через VPN: LAN','Through VPN: LAN'],ctl:'info',def:true,read:'fixed.lan',save:{kind:'fixed'},
help:['Основная сеть роутера (LAN). Весь её трафик идёт только в туннели модуля, без VPN интернета нет (утечки нет). Варианта «напрямую» для LAN нет: модуль никогда не выпускает LAN мимо VPN.',
'The main network of the router (LAN). All its traffic goes only into the module tunnels; without VPN there is no internet (no leak). There is no «direct» choice for the LAN: the module never lets the LAN out outside the VPN.']},
{id:'net_guest',sec:1,label:['Гостевая сеть: путь','Guest network: path'],ctl:'select',opts:NET_OPTS,def:'vpn',read:'net.guest',net:{name:'guest'},save:{kind:'ownvpn',action:'net:'},
help:['Гостевой Wi-Fi GL. По умолчанию идёт через VPN модуля, как LAN: тот же Kill Switch (без живого туннеля интернета нет), DNS только через модуль, IPv6 наружу закрыт, полосы действуют и для него. «Напрямую» — гостевая сеть идёт в интернет мимо VPN по правилам GL (страница спросит подтверждение, VPN-OWN-411). «Блокировать» — из гостевой сети наружу ничего не выходит. Если гостевую сеть включить в GL позже, модуль подхватит её в течение одного такта (VPN-OWN-410).',
'GL\'s guest Wi-Fi. By default it goes through the module VPN like the LAN: the same Kill Switch (no live tunnel = no internet), DNS only through the module, IPv6 out blocked, the lanes act for it too. «Direct» - the guest network goes to the internet outside the VPN by GL\'s rules (the page asks for a confirmation, VPN-OWN-411). «Block» - nothing leaves the guest network. If the guest network is switched on in GL later, the module takes it within one tick (VPN-OWN-410).']},
{id:'net_vpns',sec:1,label:['Клиенты VPN-сервера роутера: путь','Clients of the router VPN server: path'],ctl:'select',opts:NET_OPTS,def:'vpn',read:'net.vpns',net:{zone:['wgserver','ovpnserver','wireguard','openvpn']},save:{kind:'ownvpn',action:'net:'},
help:['Устройства, подключённые к VPN-серверу самого роутера (WireGuard или OpenVPN сервер GL), если у его зоны в GL есть выход в интернет. По умолчанию идут через VPN модуля, как LAN; «Напрямую» — мимо VPN (с подтверждением); «Блокировать» — наружу ничего не выходит.',
'Devices connected to the router\'s own VPN server (GL\'s WireGuard or OpenVPN server), when its zone in GL has a way to the internet. By default they go through the module VPN like the LAN; «Direct» - outside the VPN (with a confirmation); «Block» - nothing leaves.']},
{id:'hold_gl',sec:1,label:['Держать блокировку до VPN GL при возврате','Keep the block until GL\'s VPN on the return'],ctl:'toggle',def:true,read:'own.hold_gl',save:{kind:'ownvpn',action:'set:hold_gl'},
help:['При возврате управления в GL сеть остаётся без интернета, пока VPN GL не подтверждён (ответ через клиент GL). Если GL не поднимется — на странице появится код и кнопка «Снять блокировку». Выключено — возврат как раньше, без ожидания. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'On the return to GL the network stays without internet until GL\'s VPN is confirmed (an answer through the GL client). If GL does not come up the page shows a code and the button «Remove the block». Off - the return as before, without the wait. Changed only here; the «Own VPN» window shows the same value.']},
{id:'net_freeze',sec:1,label:['Перезагрузка при зависании роутера (общая с Auto)','Reboot on a router hang (shared with Auto)'],ctl:'toggle',def:false,read:'inv.net_freeze_reboot',save:{kind:'response',key:'net_freeze_reboot'},
help:['Если роутер завис (сеть не отвечает, процессы стоят), сторож перезагружает его. Действует в обоих режимах: в «Свой VPN» это сторож сети модуля. По умолчанию выключено; то же значение — в «Система › Настройки Auto».',
'When the router hangs (the network does not answer, the processes stall) the watchdog reboots it. Acts in both modes: in «Own VPN» it is the module\'s network watchdog. Off by default; the same value is in «System › Auto settings».']},
{id:'usb_logs',sec:1,label:['Журналы на USB-флешку','Logs on a USB stick'],ctl:'select',opts:[['0','выключено (как раньше)','off (as before)'],['1','авто: флешка, если вставлена','auto: the stick when plugged in'],['2','только флешка (беречь память роутера)','stick only (spare the router memory)']],def:'0',read:'own.usb_logs',save:{kind:'ownvpn',action:'set:usb_logs'},where:'logs',topic:'own-usb-logs',
help:['Зачем: внутренняя флеш-память роутера изнашивается от частой записи, а обрыв питания во время записи может её повредить. С флешкой журнал событий, длинная история переходов и диагностика пишутся на флешку, во внутренней памяти остаётся только небольшое важное состояние (режим, копия GL, серверы, настройки, ключи — на флешку никогда). По умолчанию выключено: всё остаётся в роутере как раньше. «Авто» — флешка берётся сама, когда вставлена; нет флешки — всё как раньше. «Только флешка» — без флешки дополнительная история хранится только в RAM. Флешку можно вынуть в любой момент (VPN-OWN-397). Лучше exFAT (также FAT32, ext4, NTFS), свободно от 20 МБ. Модуль берёт новое значение сразу.',
'Why: the router\'s internal flash wears with frequent writes, and a power cut during a write can damage it. With a stick the event log, the long transition history and the diagnostics go to the stick, the internal memory keeps only the small important state (the mode, the GL copy, the servers, the settings, the keys - never on the stick). Off by default: everything stays on the router as before. «Auto» - the stick is taken by itself when it is plugged in; no stick - everything as before. «Stick only» - without a stick the extra history is kept only in RAM. The stick can be pulled out at any moment (VPN-OWN-397). exFAT is best (also FAT32, ext4, NTFS), at least 20 MB free. The module takes a new value at once.']},
{id:'usb_state',sec:1,label:['Запись состояния каждую секунду (для отладки)','State recording every second (for debugging)'],ctl:'toggle',def:true,read:'own.usb_state',save:{kind:'ownvpn',action:'set:usb_state'},where:'rec',topic:'own-usb-logs',
help:['Пока выбрана флешка, модуль раз в секунду записывает на неё короткую строку состояния (режим, WAN, каналы и серверы, мост, защита, последний код, нагрузка и память; в каждой строке boot и uptime) — в папку days/<дата>/state-1s/<час>.jsonl (время UTC, раздел HSDATA подготовленной флешки). Новый файл каждый час, всего не больше 500 МБ — самые старые часы удаляются первыми. Секретов в записи нет. Пишется пачками примерно раз в 30 секунд: при обрыве питания теряется не больше последних ~30–60 секунд. Во внутреннюю память роутера не пишется никогда; без флешки запись не идёт. Включено по умолчанию, можно выключить.',
'While the stick is chosen the module writes a short state line to it every second (the mode, WAN, the channels and servers, the bridge, the guard, the last code, the load and memory; boot and uptime in every line) - into days/<date>/state-1s/<hour>.jsonl (UTC time, the HSDATA partition of a prepared stick). A new file every hour, at most 500 MB in all - the oldest hours go first. No secrets in the recording. It is written in batches about every 30 seconds: a power cut loses at most the last ~30-60 seconds. Never written to the router\'s internal memory; no stick - no recording. On by default, can be switched off.']},
{id:'usb_warn_new',sec:1,label:['Предупреждать о новой флешке','Warn about a new stick'],ctl:'toggle',def:true,read:'own.usb_warn_new',save:{kind:'ownvpn',action:'set:usb_warn_new'},topic:'own-usb-logs',
help:['Модуль запоминает паспорт флешки, на которую пишет журналы (серийный номер USB, производитель, модель, размер, UUID и метка), во флеш-памяти роутера. Другая флешка (или эта же, отформатированная заново) не используется, пока вы не выберете «Использовать эту флешку» или «Не использовать» (VPN-OWN-413); та же флешка, вынутая и вставленная снова, предупреждения не даёт. «Забыть флешку» стирает паспорт: следующая флешка берётся сама. Выключено — любая флешка берётся как раньше. По умолчанию включено.',
'The module keeps the identity of the stick it writes the logs to (the USB serial number, the vendor, the model, the size, the UUID and the label) on the router flash. Another stick (or this one formatted again) is not used until you choose «Use this stick» or «Do not use» (VPN-OWN-413); the same stick pulled out and plugged in again gives no warning. «Forget the stick» clears the identity: the next stick is taken by itself. Off - any stick is taken as before. On by default.']},
{id:'glog',sec:1,label:['Журнал состояний до миллисекунды','State journal to the millisecond'],ctl:'toggle',def:true,read:'own.glog',save:{kind:'ownvpn',action:'set:glog'},topic:'own-glog',
help:['Модуль сразу записывает каждое событие и каждое изменение состояния всех серверов, каналов и протоколов (смена сервера, переход, попытка, результат проверки, ошибка) с временем до миллисекунды — одновременно в оперативную память, на внутреннюю флеш-память (не позже чем через 0,05 с, в пределах бюджета износа) и на USB-флешку (не позже чем через 0,2 с, если журналы идут на флешку). По журналу восстанавливается состояние каждого сервера в любой момент. Обрыв питания теряет не больше доли секунды. Подробно — в помощи «Журнал состояний». По умолчанию включено.', 'The module writes at once every event and every change of the state of all servers, channels and protocols (a server change, a transition, an attempt, a probe result, an error) with the time to the millisecond - at the same time into RAM, to the internal flash (within 0.05 s, inside the wear budget) and to the USB stick (within 0.2 s when the logs go to the stick). The state of every server at any moment is restored from it. A power cut loses at most a fraction of a second. Details: Help «The state journal». On by default.']},
{id:'glog_flash',sec:1,label:['Журнал состояний на внутренней флеш-памяти','State journal on the internal flash'],ctl:'select',opts:[['1','сразу (по умолчанию)','at once (default)'],['2','раз в секунду','once a second'],['0','выключено','off']],def:'1',read:'own.glog_flash',save:{kind:'ownvpn',action:'set:glog_flash'},topic:'own-glog',
help:["«Сразу» (по умолчанию): каждая запись сбрасывается на внутреннюю флеш сразу, пока позволяет бюджет износа (30 сбросов подряд, дальше один в секунду); «раз в секунду»: ещё меньше записей на флеш, обрыв питания теряет до 1 с; «выключено»: журнал только в оперативной памяти и на USB-флешке. Буквально «каждую миллисекунду» на внутреннюю флеш нельзя: она износилась бы за недели.", "«At once» (default): each record is flushed to the internal flash at once while the wear budget allows (30 flushes in a row, then one per second); «once a second»: even fewer flash writes, a power cut loses up to 1 s; «off»: the journal only in RAM and on the USB stick. Literally «every millisecond» to the internal flash is not possible: it would wear out in weeks."]},
{id:'glog_flash_hours',sec:1,label:["Журнал состояний на флеш роутера: хранить часов", "State journal on the router flash: keep hours"],ctl:'number',min:1,max:48,step:1,def:2,unit:["ч", "h"],read:'own.glog_flash_hours',save:{kind:'ownvpn',action:'set:glog_flash_hours'},topic:'own-glog',
help:["Копия журнала на внутренней флеш нужна, чтобы после сбоя или отключения питания понять, в каком состоянии всё было: поэтому она короткая — по умолчанию 2 часа (пока работает копия на USB-флешке). Неделя истории хранится на флешке. Износ флеш-памяти зависит от того, сколько байт записано, а не от того, сколько хранится: короткое хранение просто удаляет старые файлы целиком. Действует и лимит размера.", "The journal copy on the internal flash is there to understand the state after a failure or a power cut, so it is short: 2 hours by default (while the copy on the USB stick works). The week of history lives on the stick. The flash wear depends on the bytes written, not on how long they are kept: a short retention only removes old files whole. The size cap applies too."]},
{id:'glog_flash_hours_nostick',sec:1,label:["Журнал состояний на флеш роутера без USB-флешки: хранить часов", "State journal on the router flash without a USB stick: keep hours"],ctl:'number',min:2,max:72,step:1,def:24,unit:["ч", "h"],read:'own.glog_flash_hours_nostick',save:{kind:'ownvpn',action:'set:glog_flash_hours_nostick'},topic:'own-glog',
help:["Когда копии на USB-флешке нет (флешка не вставлена, выключена или отказала), внутренняя флеш — единственная сохраняемая копия: она хранит дольше, по умолчанию 24 часа.", "When there is no copy on a USB stick (none plugged in, switched off or refused), the internal flash is the only persistent copy: it keeps longer, 24 hours by default."]},
{id:'glog_usb_days',sec:1,label:["Журнал состояний на USB-флешке: хранить дней", "State journal on the USB stick: keep days"],ctl:'number',min:1,max:90,step:1,def:7,unit:["дн.", "d"],read:'own.glog_usb_days',save:{kind:'ownvpn',action:'set:glog_usb_days'},topic:'own-glog',
help:["Сколько дней хранится журнал состояний на USB-флешке (по умолчанию 7). Старые файлы удаляются целиком; лимит размера на флешке остаётся верхней границей.", "How many days the state journal is kept on the USB stick (7 by default). Old files go whole; the size cap on the stick stays the upper bound."]},
{id:'server_first',sec:2,label:['Сначала все серверы своего протокола','All servers of the protocol first'],ctl:'toggle',def:true,read:'own.server_first',save:{kind:'detector',key:'server_first'},
help:['Золотое правило: при отказе сервера модуль сначала перебирает ВСЕ серверы того же протокола и только потом переходит на другой протокол.','The golden rule: on a server failure the module first tries ALL servers of the same protocol and only then moves to the other protocol.']},
{id:'warm',sec:2,label:['Фоновая проверка запасных серверов','Background check of the spare servers'],ctl:'toggle',def:true,read:'own.warm',save:{kind:'detector',key:'server_warm',own:'warm'},
help:['Модуль заранее проверяет запасные серверы канала, чтобы при отказе сразу взять живой. Выключено — запасные проверяются только при отказе. Модуль берёт новое значение в течение минуты.',
'The module checks the spare servers of a channel in advance, so that on a failure it takes a live one at once. Off - the spare servers are checked only on a failure. The module takes a new value within a minute.']},
{id:'warm_every',sec:2,label:['Период проверки запасных серверов','Period of the spare-server check'],ctl:'number',min:60,max:1800,step:10,def:240,unit:['с','s'],read:'own.warm_every',save:{kind:'detector',key:'server_warm_every',own:'warm_every'},
help:['Как часто модуль проверяет каждый запасной сервер. Чаще — свежее знание, но больше рукопожатий у поставщика.','How often the module checks each spare server. More often - fresher knowledge, but more handshakes at the provider.']},
{id:'warm_fresh',sec:2,label:['Окно свежести ответа запасного сервера','Freshness window of a spare server answer'],ctl:'number',min:120,max:900,step:10,def:300,unit:['с','s'],read:'own.warm_fresh',save:{kind:'detector',key:'server_first_fresh_s',own:'warm_fresh'},
help:['Ответ запасного сервера моложе этого окна считается свежим: при отказе модуль переходит на такой сервер без новой пробы.','A spare server answer younger than this window counts as fresh: on a failure the module moves to such a server without a new probe.']},
{id:'first_total',sec:2,label:['Общий предел перебора серверов канала','Cap of the whole walk through a channel'],ctl:'number',min:10,max:600,step:1,zero:true,def:0,unit:['с (0 — без предела)','s (0 = none)'],read:'own.first_total',save:{kind:'detector',key:'server_first_total',own:'first_total'},
help:['Защитный предел всего перебора серверов одного канала: после него модуль переходит на другой протокол, даже если серверы канала ещё не все испробованы. 0 — без предела (по умолчанию), иначе 10–600 с.',
'A protective cap of the whole walk through the servers of one channel: after it the module moves to the other protocol even if not every server of the channel was tried. 0 = none (the default), otherwise 10-600 s.']},
{id:'warm_best',sec:2,label:['Запасных серверов на канал','Spare servers per channel'],ctl:'number',min:1,max:2,step:1,def:2,unit:['',''],read:'own.warm_best',save:{kind:'ownvpn',action:'set:warm_best'},
help:['Сколько проверенных запасных серверов модуль держит наготове для каждого канала (1–2). Аналога в настройках Auto нет. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'How many checked spare servers the module keeps ready for each channel (1-2). Auto has no such setting. Changed only here; the «Own VPN» window shows the same value.']},
{id:'fails_needed',sec:2,label:['Неудач подряд до отказа сервера','Failures in a row before a server fails'],ctl:'number',min:2,max:10,step:1,def:3,unit:['','' ],read:'own.fails_needed',save:{kind:'ownvpn',action:'set:fails_needed'},
help:['Сколько проверок подряд должен провалить сервер, чтобы модуль счёл его нерабочим. Больше — спокойнее (реже ложные переходы), меньше — быстрее реакция. Меняется только здесь; окно «Свой VPN» показывает это же значение.','How many checks in a row a server must fail before the module treats it as failed. More - calmer (fewer false switches), fewer - faster reaction. Changed only here; the «Own VPN» window shows the same value.']},
{id:'flap_replace',sec:2,label:['Мигающий сервер заменить после мостов за 10 мин','Replace a flapping server after bridges in 10 min'],ctl:'number',min:1,max:100,step:1,def:2,unit:['мост(а)','bridge(s)'],read:'own.bridge_flap',save:{kind:'ownvpn',action:'set:bridge_flap'},win:['bridge_flap_window',600,['за 10 мин','in 10 min'],['за 10 минут','within 10 minutes']],
help:['Сервер основного канала, из-за которого за 10 минут столько раз пришлось уходить на мост, признаётся мигающим: он получает обычный блок отказавшего сервера, и трафик вернётся уже на другой живой сервер (VPN-OWN-254). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'A server of the primary channel that caused this many bridges within 10 minutes is judged flapping: it gets the usual block of a failed server and the traffic comes back to another live server (VPN-OWN-254). Changed only here; the «Own VPN» window shows the same value.']},
{id:'flap_window',sec:2,label:['Окно счёта мостов мигающего сервера','Window of the flapping-server bridge count'],ctl:'number',min:60,max:86400,step:1,def:600,unit:['с','s'],read:'own.bridge_flap_window',save:{kind:'ownvpn',action:'set:bridge_flap_window'},
help:['За сколько секунд считаются мосты из строки выше. Меняется только здесь; окно «Свой VPN» показывает это же значение.','Within how many seconds the bridges of the row above are counted. Changed only here; the «Own VPN» window shows the same value.']},
{id:'walk_fresh',sec:2,label:['Новый отказ — новый полный перебор после работы без перерыва','A new failure = a new full walk after working without a break'],ctl:'number',min:1,max:86400,step:1,def:120,unit:['с','s'],read:'own.walk_fresh',save:{kind:'ownvpn',action:'set:walk_fresh'},
help:['Если сервер проработал столько секунд без перерыва, следующий отказ — новый случай: снова перебираются все серверы протокола по разу. Отказ раньше — продолжение прежнего перебора (уже испробованные серверы не повторяются). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'When a server has worked this many seconds without a break the next failure is a new case: every server of the protocol is tried once again. A failure sooner continues the previous walk (the servers already tried are not repeated). Changed only here; the «Own VPN» window shows the same value.']},
{id:'ovpn_walk_cap',sec:2,label:['Предел перебора OpenVPN (защитный)','OpenVPN walk cap (safety)'],ctl:'toggle',def:false,read:'own.ovpn_walk_cap',save:{kind:'ownvpn',action:'set:ovpn_walk_cap'},
help:['Выключено (по умолчанию): перебор OpenVPN никогда не заканчивается, пока остался непробованный хост, — золотое правило (каждый адрес по разу с паузами входа провайдера, потом другой протокол). Включено: защитный предел — перебор хостов OpenVPN заканчивается после двойного времени полного перебора его адресов (VPN-OWN-159 why=cap), и очередь переходит к другому протоколу, даже если хост ещё остался. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'Off (the default): an OpenVPN walk never ends while an untried host is left - the golden rule (every address once with the provider login pauses, then the other protocol). On: a safety cap - the walk of the OpenVPN hosts ends after twice the time of a full walk of its addresses (VPN-OWN-159 why=cap) and the turn passes to the other protocol even with a host left. Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_switch',sec:2,label:['Менять сервер при плохом качестве','Change the server on bad quality'],ctl:'toggle',def:false,read:'own.q_switch',save:{kind:'ownvpn',action:'set:q_switch'},
help:['Если туннель-носитель жив, но потери или задержка дольше «Плохое качество держится» выше порога отказа, модуль меняет сервер этого туннеля на следующий живой сервер того же протокола (новый сначала должен ответить; плохой помечается отказавшим, туннель не считается мёртвым — ни моста, ни «все серверы мертвы»; если менять не на что — только сообщение). Один раз на эпизод, не больше «Сигналов отказа в час». Выключено (по умолчанию) — модуль только сообщает о плохом качестве (VPN-OWN-520) и о его конце (VPN-OWN-521), отказ по-прежнему — только пропуски проб подряд. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'When the carrying tunnel is alive but its loss or latency stays above the fail threshold longer than «Bad quality lasts», the module changes the server of this tunnel to the next live server of the same protocol (the new one must answer first; the bad one is marked failed, the tunnel is not judged dead - no bridge, no «all servers dead»; with nothing to change to - only the report). Once per episode, at most «Failure signals per hour». Off (the default) - the module only reports the bad quality (VPN-OWN-520) and its end (VPN-OWN-521); a failure is still only missed probes in a row. Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_fail_loss',sec:2,label:['Плохое качество: потери от','Bad quality: loss from'],ctl:'number',min:1,max:100,step:1,def:40,unit:['%','%'],read:'own.q_fail_loss',save:{kind:'ownvpn',action:'set:q_fail_loss'},
help:['Потери проб за окно последних 20 проб, с которых туннель считается плохим (VPN-OWN-520). Должен быть выше порога возврата — зазор против дребезга. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'The probe loss within the window of the last 20 probes from which the tunnel counts as bad (VPN-OWN-520). It must be above the recover threshold - a gap against flapping. Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_rec_loss',sec:2,label:['Хорошее качество снова: потери до','Good quality again: loss up to'],ctl:'number',min:0,max:99,step:1,def:10,unit:['%','%'],read:'own.q_rec_loss',save:{kind:'ownvpn',action:'set:q_rec_loss'},
help:['Потери, при которых плохое качество считается закончившимся (VPN-OWN-521). Всегда ниже порога отказа (модуль сам держит зазор). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'The loss at which the bad quality counts as over (VPN-OWN-521). Always below the fail threshold (the module keeps the gap itself). Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_fail_rtt',sec:2,label:['Плохое качество: задержка от','Bad quality: latency from'],ctl:'number',min:50,max:10000,step:50,def:1000,unit:['мс','ms'],read:'own.q_fail_rtt',save:{kind:'ownvpn',action:'set:q_fail_rtt'},
help:['Средняя задержка ответов в окне проб, с которой туннель считается плохим. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'The mean answer latency in the probe window from which the tunnel counts as bad. Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_rec_rtt',sec:2,label:['Хорошее качество снова: задержка до','Good quality again: latency up to'],ctl:'number',min:0,max:10000,step:50,def:500,unit:['мс','ms'],read:'own.q_rec_rtt',save:{kind:'ownvpn',action:'set:q_rec_rtt'},
help:['Средняя задержка, при которой плохое качество считается закончившимся. Всегда ниже порога отказа. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'The mean latency at which the bad quality counts as over. Always below the fail threshold. Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_min',sec:2,label:['Проб в окне до вывода о качестве','Probes in the window before a quality verdict'],ctl:'number',min:3,max:20,step:1,def:10,unit:['',''],read:'own.q_min',save:{kind:'ownvpn',action:'set:q_min'},
help:['Сколько проб должно быть в окне, прежде чем модуль судит о качестве (меньше — быстрее, но больше случайных выводов). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'How many probes the window must hold before the module judges the quality (fewer - faster, but more chance verdicts). Changed only here; the «Own VPN» window shows the same value.']},
{id:'q_hold',sec:2,label:['Плохое качество держится','Bad quality lasts'],ctl:'number',min:0,max:3600,step:10,def:60,unit:['с','s'],read:'own.q_hold',save:{kind:'ownvpn',action:'set:q_hold'},
help:['Сколько секунд плохое качество должно держаться, прежде чем при включённой смене сервера оно засчитывается как отказ. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'How many seconds the bad quality must last before, with the server change on, it counts as a failure. Changed only here; the «Own VPN» window shows the same value.']},
{id:'probe_need',sec:2,label:['Целей пробы должны ответить','Probe targets that must answer'],ctl:'number',min:1,max:4,step:1,def:1,unit:['',''],read:'own.probe_need',save:{kind:'ownvpn',action:'set:probe_need'},
help:['Из скольких адресов пробы (по умолчанию 1.1.1.1 и 9.9.9.9) должны ответить, чтобы проба считалась удачной. 1 (по умолчанию) — достаточно одного, как раньше; больше — строже (сервер, который не пропускает часть адресов, засчитывается отказом). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'How many of the probe addresses (by default 1.1.1.1 and 9.9.9.9) must answer for a probe to pass. 1 (the default) - one is enough, as before; more - stricter (a server that drops some addresses counts as a failure). Changed only here; the «Own VPN» window shows the same value.']},
{id:'tput_rate',sec:2,label:['Проверка скорости туннеля: порог','Tunnel speed check: threshold'],ctl:'number',min:0,max:100000,step:8,def:0,unit:['КБ/с (0 — выключена; выкл. по умолчанию, включите после проверки, например 64)','KB/s (0 = off; off by default, switch it on after a check, e.g. 64)'],read:'own.tput_rate',save:{kind:'ownvpn',action:'set:tput_rate'},
help:['Раз в «Период проверки скорости» модуль скачивает небольшой файл HTTPS через туннель-носитель (только через туннель, никогда через WAN; по одному туннелю за раз). Если туннель отвечает на пинг, а скорость дважды подряд ниже порога, модуль меняет сервер этого туннеля на следующий живой сервер того же протокола (VPN-OWN-523): новый сервер сначала должен ответить, медленный помечается отказавшим и снова не берётся до конца памяти перебора; туннель не считается мёртвым — ни моста, ни «все серверы мертвы». Если менять не на что, только сообщение (signal=none). Если виноват адрес проверки, а не туннель (VPN-OWN-524), или туннель занят вашим трафиком, — смены нет. 0 — проверка выключена; по умолчанию выключена — включите после проверки на своём роутере. Адрес проверки — tput_url, по умолчанию speed.cloudflare.com (Cloudflare видит выходной IP VPN-сервера); его имя узнаётся через этот же туннель (DNS через HTTPS к dns.google), никогда через DNS роутера. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'Every «Speed check period» the module downloads a small HTTPS file through the carrying tunnel (only through the tunnel, never the WAN; one tunnel at a time). When the tunnel answers the ping but the speed is below the threshold twice in a row, the module changes the server of this tunnel to the next live server of the same protocol (VPN-OWN-523): the new server must answer first, the slow one is marked failed and not taken again until the walk memory ends; the tunnel is not judged dead - no bridge, no «all servers dead». With nothing to change to, only the report (signal=none). When the check address rather than the tunnel is to blame (VPN-OWN-524) or the tunnel is busy with your traffic, there is no change. 0 = the check is off; off by default - switch it on after a check on your router. The test address is tput_url, by default speed.cloudflare.com (Cloudflare sees the exit IP of the VPN server); its name is resolved through the same tunnel (DNS over HTTPS to dns.google), never by the router DNS. Changed only here; the «Own VPN» window shows the same value.']},
{id:'tput_every',sec:2,label:['Период проверки скорости','Speed check period'],ctl:'number',min:300,max:86400,step:60,def:900,unit:['с','s'],read:'own.tput_every',save:{kind:'ownvpn',action:'set:tput_every'},
help:['Как часто проверяется скорость (каждая проверка — около 256 КБ трафика через VPN). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'How often the speed is checked (each check is about 256 KB of traffic through the VPN). Changed only here; the «Own VPN» window shows the same value.']},
{id:'tput_bytes',sec:2,label:['Предел размера проверки скорости','Size cap of the speed check'],ctl:'number',min:16384,max:4194304,step:16384,def:262144,unit:['байт','bytes'],read:'own.tput_bytes',save:{kind:'ownvpn',action:'set:tput_bytes'},
help:['Больше этого файл проверки не скачивается. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'The check file is never downloaded beyond this. Changed only here; the «Own VPN» window shows the same value.']},
{id:'tput_timeout',sec:2,label:['Время на проверку скорости','Time for the speed check'],ctl:'number',min:5,max:60,step:1,def:15,unit:['с','s'],read:'own.tput_timeout',save:{kind:'ownvpn',action:'set:tput_timeout'},
help:['Проверка, не уложившаяся в это время, считается медленной (если скачано мало). Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'A check that does not finish within this time counts as slow (when little was downloaded). Changed only here; the «Own VPN» window shows the same value.']},
{id:'signal_max',sec:2,label:['Сигналов отказа по качеству и скорости в час','Quality and speed failure signals per hour'],ctl:'number',min:0,max:20,step:1,def:2,unit:['',''],read:'own.signal_max',save:{kind:'ownvpn',action:'set:signal_max'},
help:['Не больше стольких смен сервера в час из-за плохого качества или скорости; лишние только сообщаются (VPN-OWN-525). Отказ по пропускам проб не ограничен. 0 — такие сигналы никогда не меняют сервер. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'At most this many server changes per hour because of a bad quality or speed; the extra ones are only reported (VPN-OWN-525). A failure by missed probes is never limited. 0 = such signals never change the server. Changed only here; the «Own VPN» window shows the same value.']},
{id:'ipv6_block',sec:2,label:['Блокировать IPv6 наружу','Block IPv6 out'],ctl:'info',def:true,read:'fixed.ipv6',save:{kind:'fixed'},
help:['В режиме «Свой VPN» весь IPv6 из сетей роутера наружу закрыт (и DNS по IPv6), пока модуль не умеет нести IPv6 в туннеле. Устройства работают по IPv4. Это правило защиты, а не выбор.',
'In «Own VPN» mode all IPv6 from the router networks to the outside is blocked (DNS over IPv6 too) until the module can carry IPv6 in the tunnel. Devices work over IPv4. This is a protection rule, not a choice.']},
{id:'test',sec:3,label:['Непрерывная проверка, когда все серверы не отвечают','Continuous testing while every server is dead'],ctl:'toggle',def:true,read:'own.test',save:{kind:'ownvpn',action:'set:test'},
help:['Когда не отвечает ни один член пары (Kill Switch держит LAN), модуль постоянно проверяет оба протокола: серверы WireGuard — пачками рукопожатий через отдельный временный интерфейс (без входа и без вашего трафика), серверы OpenVPN — попытками входа в темпе аккаунта. Первый ответивший сервер берётся сразу — интернет возвращается в момент, когда сервер ожил (VPN-OWN-540 начало, 542 ответ, 541 конец). Без WAN проверка ждёт. Выключено — после полного перебора модуль ждёт обычных повторных кругов.',
'While no member of the pair answers (the kill switch holds the LAN), the module tests both protocols all the time: the WireGuard servers in batches of handshakes through a separate temporary interface (no login, none of your traffic), the OpenVPN servers by login attempts at the pace of the account. The first server that answers is taken at once - the internet comes back the moment a server is alive again (VPN-OWN-540 start, 542 an answer, 541 the end). Without the WAN the testing waits. Off = after the full walk the module waits for the usual later rounds.']},
{id:'test_window',sec:3,label:['Непрерывная проверка: окно одной пачки','Continuous testing: the window of one batch'],ctl:'number',min:4,max:60,step:1,def:6,unit:['с','s'],read:'own.test_window',save:{kind:'ownvpn',action:'set:test_window'},
help:['Сколько секунд пачка серверов WireGuard ждёт рукопожатия, прежде чем проверяется следующая пачка (первый ответ заканчивает пачку сразу). Меньше — быстрее обход всех серверов, больше — надёжнее для медленных серверов.',
'How many seconds a batch of WireGuard servers waits for a handshake before the next batch is tested (the first answer ends the batch at once). Less = a faster round over every server, more = safer for slow servers.']},
{id:'test_batch',sec:3,label:['Непрерывная проверка: серверов в пачке','Continuous testing: servers in a batch'],ctl:'number',min:1,max:16,step:1,def:4,unit:['',''],read:'own.test_batch',save:{kind:'ownvpn',action:'set:test_batch'},
help:['Сколько серверов WireGuard проверяется одновременно в одной пачке (по одному рукопожатию на сервер). Больше — быстрее обход, но больше одновременных попыток к провайдеру.',
'How many WireGuard servers are tested at the same time in one batch (one handshake per server). More = a faster round, but more simultaneous attempts towards the provider.']},
{id:'bridge',sec:3,label:['Мост через резерв другого протокола','Bridge through the reserve of the other protocol'],ctl:'toggle',def:true,read:'own.bridge',save:{kind:'ownvpn',action:'set:bridge'},
help:['Пока перебираются серверы упавшего канала, интернет сразу идёт через живой туннель другого протокола (VPN-OWN-175). Выключено — на время перебора интернета нет: около 11 с на сервер WireGuard и около 2 минут на сервер OpenVPN (пауза между входами OpenVPN). Если вы обновились со старой версии, проверьте эту строку: сохранённое раньше «выкл» теперь действует. Меняется только здесь; окно «Свой VPN» показывает это же значение.','While the servers of a failed channel are tried, the internet goes at once through the live tunnel of the other protocol (VPN-OWN-175). Off - no internet during the walk: about 11 s per WireGuard server and about 2 minutes per OpenVPN server (the pause between OpenVPN logins). After an upgrade from an older version check this row: an «off» saved before now acts. Changed only here; the «Own VPN» window shows the same value.']},
{id:'outage_max',sec:3,label:['Не дольше без интернета, если сервер жив (страж простоя)','At most this long without internet while a server is alive (outage guard)'],ctl:'number',min:60,max:1800,step:10,def:180,unit:['с','s'],read:'own.outage_max',save:{kind:'ownvpn',action:'set:outage_max'},
help:['Страж простоя (решение владельца 30.11: больше 3 минут без интернета, когда серверы на самом деле живы, быть не должно). Действует только при включённом мосте. Если у сети нет рабочего пути столько секунд (время без WAN не считается), а какой-то сервер пары недавно ответил проверке (фоновой или непрерывной, за последние 120 с, и после этого не отказывал при настоящей попытке), сеть сразу переходит на этот сервер, как через мост: перебор упавшего канала идёт дальше за ним (VPN-OWN-543, 005-015-543). Пока сети нет, непрерывная проверка серверов WireGuard идёт и рядом с перебором. Мимо VPN ничего не выходит. Хосты OpenVPN заранее не проверяются (только входом, в темпе аккаунта). 60..1800 с, по умолчанию 180.','The outage guard (owner 30.11: no more than 3 minutes without internet while servers are really alive). Only with the bridge on. When the network has had no working path for this many seconds (time without the WAN does not count) and a server of the pair answered a check recently (the background or the continuous one, within the last 120 s, and did not fail a real attempt after it), the network moves to that server at once, like a bridge: the walk of the failed channel goes on behind it (VPN-OWN-543, 005-015-543). While the network is down, the continuous testing of the WireGuard servers runs beside the walk too. Nothing goes out past the VPN. OpenVPN hosts are not checked in advance (only by a login, at the pace of the account). 60..1800 s, 180 by default.']},
{id:'bridge_back',sec:3,label:['Возврат с моста после стабильных ответов','Back from the bridge after stable answers'],ctl:'number',min:1,max:3600,step:1,def:60,unit:['с','s'],read:'own.bridge_confirm',save:{kind:'ownvpn',action:'set:bridge_confirm'},
help:['Сколько секунд найденный сервер упавшего канала должен отвечать без перерыва, прежде чем трафик вернётся с моста на него. Меняется только здесь; окно «Свой VPN» показывает это же значение.','How many seconds the found server of the failed channel must answer without a break before the traffic goes back to it from the bridge. Changed only here; the «Own VPN» window shows the same value.']},
{id:'return_primary',sec:3,label:['Возврат на основной протокол','Return to the primary protocol'],ctl:'select',opts:[['hold_reserve','держать рабочий','keep the working one'],['healthy_primary','когда основной стабилен','when the primary is stable'],['priority_channel','по приоритету','by priority']],def:'hold_reserve',read:'inv.recovery_return_policy',save:{kind:'recovery',field:'returnPolicy'},
help:['«Держать рабочий» — трафик остаётся на рабочем канале (по умолчанию). «Когда основной стабилен» — возврат после устойчивой работы основного. «По приоритету» — возврат на приоритетный канал быстрее. «По приоритету» с приоритетным каналом «резерв» (строка ниже): «Свой VPN» не возвращается никогда — его первый участник всегда основной. Общая с Auto: одно значение для обоих режимов.',
'«Keep the working one» - the traffic stays on the working channel (the default). «When the primary is stable» - back after the primary works steadily. «By priority» - a faster return to the priority channel. «By priority» with the priority channel «reserve» (the row below): «Own VPN» never returns - its first member is always the primary. Shared with Auto: one value for both modes.']},
{id:'return_stable',sec:3,label:['Возврат «когда основной стабилен»: устойчивая работа основного','Return «when the primary is stable»: the primary works steadily for'],ctl:'number',min:30,max:600,step:10,def:120,unit:['с','s'],read:'inv.recovery_primary_stable',save:{kind:'recovery',field:'stab'},
help:['Защитное время политики «когда основной стабилен»: столько секунд основной протокол должен работать без отказа, прежде чем трафик вернётся на него. Общая с Auto: одно значение для обоих режимов.',
'The guard time of the policy «when the primary is stable»: the primary protocol must work this many seconds without a failure before the traffic goes back to it. Shared with Auto: one value for both modes.']},
{id:'return_member',sec:3,label:['Приоритетный канал для «по приоритету»','Priority channel for «by priority»'],ctl:'select',opts:[['primary','основной','primary'],['reserve','резерв (Свой VPN не возвращается)','reserve («Own VPN» does not return)']],def:'primary',read:'inv.recovery_priority_member',save:{kind:'recovery',field:'priorityMember'},
help:['«Основной» — по приоритету модуль возвращается на основной протокол. «Резерв» — так умеет только Auto; «Свой VPN» тогда не возвращается никогда (его первый участник всегда основной). Общая с Auto.',
'«Primary» - by priority the module returns to the primary protocol. «Reserve» - only Auto can do it; «Own VPN» then never returns (its first member is always the primary). Shared with Auto.']},
{id:'bridge_budget',sec:3,label:['Мостов в час без замедления','Bridges per hour without slowing down'],ctl:'number',min:1,max:100,step:1,def:3,unit:['',''],read:'own.bridge_budget',save:{kind:'ownvpn',action:'set:bridge_budget'},win:['bridge_window',3600,['в час','per hour'],['за час','per hour']],
help:['Бюджет моста: столько уходов на мост за час проходят как обычно. Следующий мост тоже сразу несёт интернет, но назад трафик вернётся только после «спокойного возврата» (строка ниже, VPN-OWN-255) — защита от «качелей», когда серверы то отвечают, то нет. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'The bridge budget: this many bridges per hour go as usual. The next bridge carries the internet at once too, but the traffic goes back only after the «calm way back» (the row below, VPN-OWN-255) - a protection against a swing when servers answer on and off. Changed only here; the «Own VPN» window shows the same value.']},
{id:'bridge_window',sec:3,label:['Окно бюджета моста','Window of the bridge budget'],ctl:'number',min:60,max:86400,step:1,def:3600,unit:['с','s'],read:'own.bridge_window',save:{kind:'ownvpn',action:'set:bridge_window'},
help:['За сколько секунд считается бюджет моста из строки выше. Меняется только здесь; окно «Свой VPN» показывает это же значение.','Within how many seconds the bridge budget of the row above is counted. Changed only here; the «Own VPN» window shows the same value.']},
{id:'bridge_stable',sec:3,label:['Спокойный возврат после исчерпания бюджета','Calm way back after the budget is spent'],ctl:'number',min:1,max:86400,step:1,def:300,unit:['с','s'],read:'own.bridge_stable',save:{kind:'ownvpn',action:'set:bridge_stable'},
help:['Когда бюджет моста исчерпан, трафик возвращается на основной канал только после стольких секунд без его отказа (одиночный потерянный ответ отсчёт не сбрасывает, отказ = несколько пропусков подряд) и последней минуты ответов без разрыва. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'When the bridge budget is spent the traffic goes back to the primary channel only after this many seconds without its failure (a single lost answer does not restart the count, a failure = several misses in a row) and the last minute of unbroken answers. Changed only here; the «Own VPN» window shows the same value.']},
{id:'ovpn_gap',sec:4,label:['Промежуток между входами OpenVPN','Gap between OpenVPN logins'],ctl:'number',min:0,max:900,step:10,def:120,unit:['с','s'],read:'own.ovpn_login_gap',save:{kind:'ownvpn',action:'set:ovpn_login_gap'},
help:['Не меньше этого времени между двумя входами OpenVPN одного аккаунта по любой причине (старт, смена хоста, перезапуск, мост, полоса): поставщик VPN не примет частые входы за атаку (VPN-OWN-243). 0 — без промежутка.',
'At least this time between two OpenVPN logins of one account for any reason (a start, a host change, a restart, the bridge, a lane): the VPN provider does not take frequent logins for an attack (VPN-OWN-243). 0 = no gap.']},
{id:'ovpn_per10',sec:4,label:['Входов OpenVPN за 10 минут','OpenVPN logins per 10 minutes'],ctl:'number',min:1,max:20,step:1,def:6,unit:['',''],read:'own.ovpn_login_pace',save:{kind:'ownvpn',action:'set:ovpn_login_pace'},
help:['Сколько входов OpenVPN одного аккаунта разрешено за 10 минут (решение владельца 25.11: не больше 6); следующий вход ждёт, а не получает отказ (VPN-OWN-174). Считаются только попытки, дошедшие до поставщика. NordVPN официально: не больше 3 сессий за 10 минут (Too many connection attempts → ждать 10 мин); 6 — проверено на стенде, 3 — по документации NordVPN. 1..6 сохраняются сразу, больше 6 — только после вопроса о риске (VPN-OWN-464). Для сведения (замерено 30.11.2026 на NordVPN OpenVPN, -109, MT3000; у других провайдеров может быть иначе): вход раз в 180 с - 20 из 20, раз в 100 с и раз в 60 с - 6 из 6, раз в 30 с - отказ на 6-м входе за 2,5 мин; при двух своих живых сеансах вход раз в 100 с дал 4 отказа из 6. Значение по умолчанию решает владелец.',
'How many OpenVPN logins of one account are allowed in 10 minutes (owner decision 25.11: at most 6); the next login waits instead of being refused (VPN-OWN-174). Only attempts that reached the provider count. NordVPN officially: at most 3 sessions in 10 minutes (Too many connection attempts -> wait 10 minutes); 6 is tested on the stand, 3 is by the NordVPN documentation. 1..6 are saved at once, more than 6 only after the risk question (VPN-OWN-464). For information (measured 30.11.2026 on NordVPN OpenVPN, -109, MT3000; other providers may differ): a login every 180 s - 20 of 20, every 100 s and every 60 s - 6 of 6, every 30 s - refused at the 6th login within 2.5 min; with two own live sessions a login every 100 s gave 4 refusals of 6. The owner decides the default.']},
{id:'ovpn_pause',sec:4,label:['Пауза после отказа входа','Pause after a refused login'],ctl:'number',min:60,max:1800,step:60,def:300,unit:['с (растёт до 1800)','s (grows to 1800)'],read:'own.ovpn_auth_pause',save:{kind:'ownvpn',action:'set:ovpn_auth_pause'},
help:['После отказа поставщика во входе (AUTH_FAILED) следующий вход ждёт эту паузу; при повторных отказах пауза растёт до 1800 с.','After the provider refused a login (AUTH_FAILED) the next login waits this pause; on repeated refusals it grows to 1800 s.']},
{id:'ovpn_unclean',sec:4,label:['Пауза после нечистого конца сеанса OpenVPN','Pause after an unclean end of an OpenVPN session'],ctl:'number',min:0,max:900,step:10,def:60,unit:['с','s'],read:'own.ovpn_unclean_pause',save:{kind:'ownvpn',action:'set:ovpn_unclean_pause'},
help:['Если сеанс закончился нечисто (процесс пришлось убить, туннель был мёртв, остался процесс прежнего запуска), новые входы всего аккаунта ждут столько секунд, но не меньше промежутка между входами: у поставщика мог остаться старый сеанс (VPN-OWN-244). 0 — без паузы.',
'When a session ended uncleanly (the process had to be killed, the tunnel was dead, a process of an earlier run was left) new logins of the whole account wait this many seconds, never less than the gap between logins: the provider may still hold the old session (VPN-OWN-244). 0 = no pause.']},
{id:'ovpn_fail_hold',sec:4,label:['Пауза хоста OpenVPN после отказа','Pause of an OpenVPN host after a failure'],ctl:'number',min:60,max:1800,step:10,def:180,unit:['с','s'],read:'own.ovpn_fail_hold',save:{kind:'ownvpn',action:'set:ovpn_fail_hold'},
help:['Хост OpenVPN, который отказал не по паролю (TLS, молчание), не пробуется снова столько секунд (решение владельца 30.11: было 30 минут). За 10 минут можно проверить три хоста, поэтому по умолчанию 180 с. В одном переборе каждый хост пробуется один раз; новый круг берёт отказавший хост снова после этой паузы. Темп входов (6 за 10 минут), промежуток между входами, пауза после отказа пароля и после SIGKILL не меняются (VPN-OWN-127). 60..1800 с.','An OpenVPN host that failed not on the password (TLS, silence) is not tried again for this many seconds (owner 30.11: it was 30 minutes). Three hosts can be checked in 10 minutes, so 180 s by default. In one walk every host is tried once; a new round takes a failed host again after this pause. The login pace (6 per 10 minutes), the gap between logins, the pause after a refused password and after SIGKILL are unchanged (VPN-OWN-127). 60..1800 s.']},
{id:'acc_limit',sec:4,label:['Лимит подключений аккаунта (общая с Auto)','Account connection limit (shared with Auto)'],ctl:'number',min:1,max:50,step:1,def:10,unit:['',''],read:'inv.account_sessions_limit',save:{kind:'response',key:'account_sessions_limit'},
help:['Сколько одновременных подключений разрешает аккаунт поставщика (NordVPN: 10). Модуль не открывает проверочное подключение сверх лимита. Действует в обоих режимах; то же значение — в «Система › Настройки Auto».',
'How many simultaneous connections the provider account allows (NordVPN: 10). The module never opens a test connection beyond the limit. Acts in both modes; the same value is in «System › Auto settings».']},
{id:'acc_other',sec:4,label:['Подключений аккаунта занято другими устройствами (общая с Auto)','Account connections taken by other devices (shared with Auto)'],ctl:'number',min:0,max:50,step:1,def:2,unit:['',''],read:'inv.account_sessions_other',save:{kind:'response',key:'account_sessions_other'},
help:['Сколько подключений того же аккаунта заняты вне роутера (телефоны, ноутбуки); модуль вычитает их из лимита. Действует в обоих режимах.','How many connections of the same account are taken outside the router (phones, laptops); the module subtracts them from the limit. Acts in both modes.']},
{id:'lines',sec:5,label:['Держать страну, уход через N минут — у каждой линии','Hold the country, leave after N minutes - on every line'],ctl:'link',read:'none',save:{kind:'go',page:'servers'},
help:['«Держать страну» задаётся на карточке каждой линии в разделе «Серверы и линии»: при отказе сервера перебираются только серверы той же страны.','«Hold the country» is set on the card of every line in «Servers and lines»: on a server failure only servers of the same country are tried.']},
{id:'tg_max_hour',sec:6,label:['Уведомлений Telegram «Свой VPN» в час','«Own VPN» Telegram notices per hour'],ctl:'number',min:1,max:60,step:1,def:6,unit:['',''],read:'own.tg_max_hour',save:{kind:'ownvpn',action:'set:tg_max_hour'},
help:['Не больше стольких уведомлений «Свой VPN» в Telegram за час; лишние и повторы того же вида свёрнуты и придут одной сводкой с числом повторов каждого кода (VPN-OWN-526). Журнал хранит каждое событие. Уведомления безопасности (Kill Switch, утечка, флеш только для чтения, несовместимая прошивка, возврат в GL) не задерживаются никогда. Меняется только здесь; окно «Свой VPN» показывает это же значение.',
'At most this many «Own VPN» Telegram notices per hour; the extra ones and the repeats of a kind are folded and come as one summary with the count of each code (VPN-OWN-526). The journal keeps every event. The safety notices (Kill Switch, a leak, the read-only flash, an incompatible firmware, the return to GL) are never held. Changed only here; the «Own VPN» window shows the same value.']},
{id:'flash_rated_cycles',sec:7,label:["Ресурс флеш-памяти роутера (оценка)", "Router flash endurance (estimate)"],ctl:'number',min:1000,max:1000000,step:1000,def:30000,unit:["циклов стирания на блок", "erase cycles per block"],read:'own.flash_rated_cycles',save:{kind:'ownvpn',action:'set:flash_rated_cycles'},topic:'own-flash-wear',
help:["По этому числу считается процент износа флеш-памяти. 30 000 — осторожная оценка для флеш-памяти SPI-NAND этого роутера (производители таких микросхем обычно указывают 60 000–100 000). Меняет только процент на странице и пороги 70 % / 90 %, а не саму флеш-память.", "The flash wear percent is counted against this number. 30 000 is a conservative estimate for the SPI-NAND flash of this router (the makers of such chips usually state 60 000-100 000). It changes only the percent on the page and the 70 % / 90 % thresholds, not the flash itself."]},
{id:'lang',sec:7,label:['Язык','Language'],ctl:'select',opts:[['ru','Русский','Русский'],['en','English','English']],def:'ru',read:'ui.lang',save:{kind:'ui',key:'lang'},
help:['Язык страницы. Хранится в этом браузере и в настройках роутера.','The page language. Kept in this browser and in the router settings.']},
{id:'theme',sec:7,label:['Тема','Theme'],ctl:'select',opts:[['system','как в системе','as the system'],['light','светлая','light'],['dark','тёмная','dark']],def:'system',read:'ui.theme',save:{kind:'ui',key:'theme'},
help:['Светлая, тёмная или как в системе.','Light, dark or as the system.']},
{id:'view',sec:7,label:['Вид','View'],ctl:'select',opts:[['f5','Ф-5 «Один экран»','F-5 «One screen»'],['f1','Ф-1 «Золотая сетка 2»','F-1 «Golden grid 2»']],def:'f5',read:'ui.view',save:{kind:'ui',key:'view'},
help:['Ф-5 «Один экран» — основной вид: меню справа в шапке, широкая полоса состояния. Ф-1 «Золотая сетка 2» — меню сверху, колонки 38,2 / 61,8 %.','F-5 «One screen» - the main view: the menu at the right of the header, a wide state band. F-1 «Golden grid 2» - the menu on top, columns 38.2 / 61.8 %.']},
{id:'news',sec:7,label:['Новости и проверка обновлений','News and the update check'],ctl:'toggle',def:true,read:'own.news',save:{kind:'ownvpn',action:'set:news'},topic:'news-updates',
help:['Строка новостей под шапкой и проверка новой версии. Модуль на роутере раз в 6 часов (и при открытии страницы, если прошло больше 6 часов) читает файлы новостей с GitHub HomenSAI — только через VPN: без живого VPN запрос не отправляется вовсе, напрямую через провайдера никогда. В запросе нет номера роутера, версии и MAC. Ничего не устанавливается само. Выключено — строки нет и запросов нет. По умолчанию включено.',
'The news line under the header and the check for a new version. The module on the router reads the news files from GitHub HomenSAI every 6 hours (and when the page is opened after more than 6 hours) - only through the VPN: without a live VPN nothing is sent at all, never directly through the provider. The request carries no router id, version or MAC. Nothing is installed by itself. Off - no line and no requests. On by default.']},
{id:'news_channel',sec:7,label:['Предлагать обновления','Offer updates'],ctl:'select',opts:[['0','только стабильные','stable only'],['1','стабильные и альфа (тестовые)','stable and alpha (test)']],def:'0',read:'own.news_channel',save:{kind:'ownvpn',action:'set:news_channel'},topic:'news-updates',
help:['Какие версии строка новостей предлагает как обновление («Обновить до …»). По умолчанию — только стабильные. Альфа — тестовые версии, они могут быть менее надёжными. Новости о работе над версиями видны в обоих случаях.',
'Which versions the news line offers as an update («Update to …»). By default stable only. Alpha = the test versions, they may be less reliable. The news about the work on the versions are shown in both cases.']},
];
var SETTINGS_SECTIONS=[[1,'Режим и защита','Mode and protection'],[2,'Переключение серверов','Server switching'],[3,'Мост и возврат','Bridge and return'],[4,'OpenVPN','OpenVPN'],
[5,'Страны и линии','Countries and lines'],[6,'Уведомления в Telegram','Telegram notifications'],[7,'Система','System']];

var OV_STOP_GROUPS=[["Пределы одной попытки", "Limits of one attempt"], ["Обнаружение отказа", "Failure detection"], ["Память перебора", "The walk memory"], ["Защита аккаунта и от шторма", "Account and storm guards"], ["Переключение и возврат", "Switch and return"], ["Восстановление и лечение", "Restore and heal"], ["Безопасность (не выключается)", "Safety (never off)"]];
var OV_STOPS=[["handshake_wait",0,"handshake",10,"VPN-OWN-085","005-015-085","Сколько ждать первое рукопожатие нового сервера WireGuard, прежде чем перевести трафик (быстрое окно попытки).","How long to wait for the first handshake of a new WireGuard server before moving the traffic (the fast window).",false,false,"s",false],["dead_wait",0,"handshake",11,"VPN-OWN-084","005-015-084","Сервер считается мёртвым только после 11 с без рукопожатия в сумме (3 попытки WireGuard); меньше - «медленный», не мёртвый.","A server is dead only after 11 s without a handshake in total (3 WireGuard initiations); less = «slow», not dead.",false,false,"s",false],["pending_wait",0,"time",11,"VPN-OWN-012","005-015-012","Асинхронная попытка (смена сервера без ожидания) считается неудачной, если за 11 с не было ни одного ответа.","An asynchronous attempt (a server change without waiting) fails when nothing answered within 11 s.",false,false,"s",false],["hold_max",0,"time",45,"VPN-OWN-012","005-015-012","Сколько максимум держать попытку, которую ещё подключает исполнитель OpenVPN (потом она считается неудачной).","The longest hold of an attempt the OpenVPN executor still connects (then it is judged failed).",false,false,"s",false],["ovpn_connect_wait",0,"time",30,"VPN-OWN-114","005-015-114","Сколько исполнитель OpenVPN ждёт подключения к одному хосту.","How long the OpenVPN executor waits for one host to connect.",false,false,"s",false],["ovpn_probe_tries",0,"count",3,"VPN-OWN-114","005-015-114","Сколько проверок через новый туннель OpenVPN делается, прежде чем хост признан неработающим.","How many probes through a new OpenVPN tunnel before the host is judged not working.",false,false,"",false],["ovpn_dead_probes",0,"ping",3,"VPN-OWN-114","005-015-114","Сколько неудачных проверок подряд через работающий туннель OpenVPN = туннель мёртв.","How many failed probes in a row through a working OpenVPN tunnel = the tunnel is dead.",false,false,"",false],["ovpn_stop_wait",0,"time",3,"VPN-OWN-117","005-015-117","Сколько ждать штатного завершения процесса OpenVPN до SIGKILL.","How long to wait for an OpenVPN process to end before SIGKILL.",false,false,"s",false],["cmd_timeout",0,"time",10,"VPN-OWN-042","005-015-042","Предел одной команды ip/wg/nft шага плана.","The limit of one ip/wg/nft command of a plan step.",false,false,"s",false],["gl_cmd_timeout",0,"time",120,"VPN-OWN-042","005-015-042","Предел одной служебной команды GL (vpn-client start/stop, ifup/ifdown) при передаче и возврате.","The limit of one GL service command (vpn-client start/stop, ifup/ifdown) in the hand-off and the return.",false,false,"s",false],["cmd_tries",0,"count",2,"VPN-OWN-042","005-015-042","Сколько раз повторяется неудачная команда маршрута шага плана, прежде чем план откатывается.","How many times a failed route command of a plan step runs before the plan rolls back.",false,false,"",false],["resolve_budget",0,"time",60,"VPN-OWN-005","005-015-005","Сколько всего секунд импорт тратит на разрешение имён серверов (мёртвый DNS не держит импорт).","How many seconds the import spends on resolving server names in total (a dead DNS never holds the import).",false,false,"s",false],["gl_sync_every",0,"time",3600,"VPN-OWN-169","005-015-169","Как часто демон сравнивает данные VPN в GL с собственной копией модуля (новые серверы того же аккаунта берутся сами).","How often the daemon compares the VPN data in GL with the module's own copy (new servers of the same account are taken by themselves).",false,false,"s",false],["gl_sync_resolve",0,"time",5,"VPN-OWN-169","005-015-169","Сколько секунд сравнение с GL тратит на разрешение имён НОВЫХ серверов (известные берутся из копии): такт не ждёт DNS.","How many seconds the comparison with GL spends on resolving the names of NEW servers (known ones come from the copy): the tick never waits on DNS.",false,false,"s",false],["restart_wait",0,"time",6,"VPN-OWN-065","005-015-065","Сколько ждать рукопожатие после перезапуска пира на том же интерфейсе.","How long to wait for a handshake after a restart of the peer on the same interface.",false,false,"s",false],["wan_wait",0,"wan",60,"VPN-OWN-060","005-015-060","Сколько ждать интернет (WAN) при включении режима.","How long to wait for the internet (WAN) when the mode is enabled.",false,false,"s",false],["fails_needed",1,"ping",3,"VPN-OWN-054","005-015-054","Сколько неудачных проверок связи подряд через туннель = туннель мёртв (начало перебора и моста; полоса «стабильная» +1, «быстрая» -1). По умолчанию 3 (решение владельца 26.11; было 2: при потере 2 % проверок - 1,6 ложного моста в час).","How many failed probes in a row through a tunnel = the tunnel is dead (the walk and the bridge start; a «stable» lane +1, a «fast» one -1). Default 3 (owner 26.11; was 2: at 2 % lost probes 1.6 false bridges per hour).",false,false,"",false],["probe_timeout_max",1,"ping",3,"VPN-OWN-054","005-015-054","Предел ожидания ответа одной проверки (3 x средняя задержка + 0,2 с, от 1 до 3 с).","The limit of one probe answer (3 x the mean RTT + 0.2 s, 1 to 3 s).",false,false,"s",false],["hs_fresh",1,"handshake",180,"VPN-OWN-062","005-015-062","Рукопожатие моложе 180 с при неудачной проверке = «туннель есть, трафика нет» (только название причины).","A handshake younger than 180 s with a failed probe = «tunnel up, no traffic» (only the name of the cause).",false,false,"s",false],["hs_aging",1,"handshake",150,"VPN-OWN-054","005-015-054","Возраст рукопожатия, после которого оно считается стареющим.","The handshake age after which it is aging.",false,false,"s",false],["hs_stale",1,"handshake",180,"VPN-OWN-054","005-015-054","Возраст рукопожатия, после которого сеанс WireGuard протух.","The handshake age after which the WireGuard session is stale.",false,false,"s",false],["txnorx",1,"ping",15,"VPN-OWN-092","005-015-092","Отправка без приёма через WireGuard 15 с = туннель мёртв сразу.","Sending without receiving through WireGuard for 15 s = the tunnel is dead at once.",false,false,"s",false],["ovpn_txnorx",1,"ping",20,"VPN-OWN-121","005-015-121","Отправка без приёма через OpenVPN 20 с = туннель мёртв сразу.","Sending without receiving through OpenVPN for 20 s = the tunnel is dead at once.",false,false,"s",false],["late_tick",1,"clock",6,"VPN-OWN-093","005-015-093","Такт опоздал на 6 с и больше (роутер завис): счётчики сбрасываются, вердикта в этот такт нет. Выкл - не сбрасывать.","The tick came 6 s or more late (the router stalled): the counters reset, no verdict this tick. Off = no reset.",true,false,"s",false],["clock_jump",1,"clock",5,"VPN-OWN-090","005-015-090","Скачок часов больше 5 с назад = часам не верим (ошибка рукопожатия не улика).","A clock jump of more than 5 s back = the clock is not trusted (a failed handshake is no evidence).",false,false,"s",false],["clock_jump_max",1,"clock",600,"VPN-OWN-090","005-015-090","Скачок часов больше 600 с вперёд = часам не верим.","A clock jump of more than 600 s forward = the clock is not trusted.",false,false,"s",false],["clock_no_penalty",1,"clock",0,"VPN-OWN-089","005-015-089","Часы не синхронизированы: неудача сервера не наказывается блоком (только пропуск cool). Выкл - наказывать как обычно.","The clock is not synchronised: a server failure is not punished by a block (only the cool skip). Off = punish as usual.",true,false,"",false],["wan_down_no_verdict",1,"wan",0,"VPN-OWN-060","005-015-060","Нет интернета (WAN): туннели не признаются мёртвыми, серверы не перебираются (без WAN ни один сервер не проверить).","No internet (WAN): no tunnel is judged dead, no server is walked (without the WAN no server can be checked).",false,false,"",false],["wan_cold",1,"wan",180,"VPN-OWN-375","005-015-375","Холодный WAN: первые 180 с после того, как интернет (WAN) появился (после обрыва или после загрузки), первое рукопожатие WireGuard может идти дольше 10 с. В это окно шаги серверов WireGuard идут без ожидания в такте (асинхронно, ответ ждётся до 30 с, правило wan_cold_wait), а молчание сервера не делает его мёртвым: нет блока, нет удара, в переборе он не считается опробованным (только короткий пропуск). Отметки, собранные пока WAN не было, снимаются. 0 = выкл.","Cold WAN: for the first 180 s after the internet (WAN) came up (after an outage or after the boot) the first WireGuard handshake may take longer than 10 s. Within this window the WireGuard server steps run without waiting in the tick (asynchronously, the answer is awaited up to 30 s, the rule wan_cold_wait), and a silent server is not made dead: no block, no strike, it does not count as tried in the walk (only the short skip). The marks collected while the WAN was down are cleared. 0 = off.",false,false,"s",false],["wan_cold_wait",1,"handshake",30,"VPN-OWN-375","005-015-375","Холодный WAN: сколько асинхронная попытка сервера WireGuard, начатая в окне wan_cold, ждёт ответа (вместо 11 с); не ответил - сервер только коротко пропускается.","Cold WAN: how long an asynchronous WireGuard server attempt started within the wan_cold window waits for an answer (instead of 11 s); no answer - the server is only skipped for a short time.",false,false,"s",false],["walk_fresh",2,"time",120,"VPN-OWN-159","005-015-159","Один перебор = одна авария: после того как канал проработал без разрыва столько секунд, следующий отказ начинает НОВЫЙ перебор - снова все серверы протокола по разу (прошлые отказы только ставят сервер в конец очереди). Пока канал не простоял столько, отказы идут в одном переборе (каждый сервер один раз). Стенд 26.11: без этого второй и третий круг пропускали серверы.","One walk = one failure: once the channel has worked this many seconds without a break, the next failure starts a NEW walk - every server of the protocol once again (earlier failures only put a server at the end of the queue). Until then the failures belong to one walk (every server once). Stand 26.11: without it the 2nd and 3rd round skipped servers.",false,false,"s",false],["failed_memory",2,"cooldown",1800,"VPN-OWN-159","005-015-159","Сервер, отказавший при попытке, 30 мин считается испробованным: перебор берёт сначала все остальные (сама память правила). Внутри одной аварии (эпизода) каждый сервер и каждый хост OpenVPN пробуется один раз до конца эпизода - это золотое правило, оно не меняется; по времени оно ничего не держит: вне эпизода оно только ставит сервер в конец очереди. Повтор хоста OpenVPN держит только ovpn_soft_backoff (180 с, решение владельца 30.11).","A server that failed an attempt counts as tried for 30 min: the walk takes every other one first (the golden rule memory). Inside one failure (an episode) every server and every OpenVPN host is tried once until the episode ends - this is the golden rule and stays; it holds nothing by time: outside an episode it only puts the server at the end of the queue. A retry of an OpenVPN host is held only by ovpn_soft_backoff (180 s, owner 30.11).",false,false,"s",false],["block_steps",2,"cooldown",[1800],"VPN-OWN-056","005-015-056","Блок отказавшего сервера WireGuard (как в продукте: 30 мин; в новом переборе он только ставит сервер в конец очереди, а непрерывная проверка находит ожившего сразу). Выкл - без блока (порядок перебора всё равно по памяти отказов). Только серверы WireGuard: хост OpenVPN держит правило ovpn_soft_backoff (настройка ovpn_fail_hold, 180 с).","The block of a failed WireGuard server (like the product: 30 min; a new walk only puts the server at the end of the queue, and the continuous testing finds a server that is alive again at once). Off = no block (the walk order still follows the failure memory). WireGuard servers only: an OpenVPN host is held by the rule ovpn_soft_backoff (setting ovpn_fail_hold, 180 s).",true,false,"s",false],["strike_forget",2,"cooldown",3600,"VPN-OWN-056","005-015-056","Через сколько забываются удары сервера (и вердикт «аккаунт под подозрением»).","When the strikes of a server (and a suspect-account verdict) are forgotten.",false,false,"s",false],["cool",2,"cooldown",10,"VPN-OWN-084","005-015-084","Короткий пропуск сервера без блока (медленный, cookie, часы без синхронизации). Выкл - без пропуска.","A short skip of a server without a block (slow, a cookie, an unsynchronised clock). Off = no skip.",true,false,"s",false],["silent_forget",2,"cooldown",120,"VPN-OWN-084","005-015-084","Через сколько забываются «молчащие секунды» сервера, не набравшие 11 с.","When the silent seconds of a server below 11 s are forgotten.",false,false,"s",false],["ovpn_soft_backoff",2,"cooldown",[180],"VPN-OWN-127","005-015-127","Хост OpenVPN, отказавший не по паролю (TLS, молчание), не пробуется снова 180 с (решение владельца 30.11: было 30 мин; настройка ovpn_fail_hold, 60..1800 с, «Настройки» › OpenVPN). В одном переборе каждый хост по-прежнему пробуется один раз (память эпизода), а новый круг или непрерывная проверка берут его снова через 180 с: за 10 минут можно проверить три хоста - значит, каждые 3 минуты. Темп входов, пауза после отказа поставщика, пауза после SIGKILL и бюджет сеансов не меняются. Выкл - без исключения.","An OpenVPN host that failed not on the password (TLS, silence) is not tried again for 180 s (owner 30.11: was 30 min; setting ovpn_fail_hold, 60..1800 s, «Settings» › OpenVPN). Inside one walk every host is still tried once (the episode memory); a new round or the continuous testing takes it again after 180 s: three hosts can be checked in 10 minutes - so every 3 minutes. The login pace, the pause after a provider refusal, the pause after SIGKILL and the session budget are unchanged. Off = no hold.",true,false,"s",false],["ovpn_soft_window",2,"cooldown",900,"VPN-OWN-127","005-015-127","Окно, в котором повторные отказы хоста OpenVPN удлиняют его исключение.","The window in which repeated failures of an OpenVPN host extend its hold.",false,false,"s",false],["warm_dead_skip",2,"cooldown",300,"VPN-OWN-012","005-015-012","Перебор (пары и полосы) пропускает сервер, который фоновая проверка нашла мёртвым меньше walk_fresh (120 с) назад: он известно мёртв (правило владельца 23.11). Более старый вердикт (до 300 с) только ставит сервер последним среди непробованных. Выключено — фоновый вердикт никогда не пропускает сервер.","The walk (of the pair and of a lane) skips a server the background check found dead less than walk_fresh (120 s) ago: it is known dead (the owner rule 23.11). An older verdict (up to 300 s) only puts the server last among the untried ones. Off = a background verdict never skips a server.",true,false,"s",false],["ovpn_kill_pause",2,"cooldown",60,"VPN-OWN-117","005-015-117","Хост OpenVPN, процесс которого пришлось убить SIGKILL, ждёт 60 с до нового сеанса (у сервера мог остаться старый).","An OpenVPN host whose process needed SIGKILL waits 60 s before a new session (the server may keep the old one).",true,false,"s",false],["storm",3,"storm",6,"VPN-OWN-098","005-015-098","Страж штурма: не больше 6 попыток (смен сервера/перезапусков) в минуту.","The storm guard: at most 6 attempts (server changes / restarts) per minute.",true,false,"",true],["account_check",3,"account",3,"VPN-OWN-094","005-015-094","После 3 молчащих серверов подряд - проверка ключа/аккаунта/WAN на последнем рабочем сервере (VPN-OWN-094).","After 3 silent servers in a row - the key/account/WAN check on the last good server (VPN-OWN-094).",true,false,"",true],["account_pause",3,"account",[30,60,120,300],"VPN-OWN-095","005-015-095","Аккаунт под подозрением (проверка не прошла): пауза перед следующей попыткой 30 -> 60 -> 120 -> 300 с (VPN-OWN-095).","The account is suspect (the check failed): the pause before the next attempt 30 -> 60 -> 120 -> 300 s (VPN-OWN-095).",true,false,"s",true],["session_budget",3,"account",10,"VPN-OWN-097","005-015-097","Бюджет сеансов аккаунта (10 у поставщика минус занятые другими): смена сервера не открывает лишний сеанс (VPN-OWN-097).","The account session budget (10 at the provider minus the ones used by others): a server change never opens one more.",true,false,"",true],["ovpn_auth_pause",3,"account",[300,600,1200,1800],"VPN-OWN-111","005-015-111","Отказ пароля OpenVPN (AUTH_FAILED): новые входы всего аккаунта ждут 300 -> 600 -> 1200 -> 1800 с (VPN-OWN-111/113).","An OpenVPN password refusal (AUTH_FAILED): new logins of the whole account wait 300 -> 600 -> 1200 -> 1800 s.",true,false,"s",true],["ovpn_login_pace",3,"account",6,"VPN-OWN-174","005-015-174","Темп входов OpenVPN (решение владельца 25.11): не больше 6 входов аккаунта за 10 минут - следующий вход ждёт, а не получает отказ NordVPN AUTH_FAILED с паузой 5 минут (замер стенда 24.11: около 7 входов за 10 минут проходят, дальше отказ) (VPN-OWN-174).","The OpenVPN login pace (owner 25.11): at most 6 account logins per 10 minutes - the next login waits instead of getting the NordVPN AUTH_FAILED refusal with a 5-minute pause (stand 24.11: about 7 logins per 10 minutes pass, then refusals) (VPN-OWN-174).",true,false,"",true],["ovpn_login_gap",3,"account",120,"VPN-OWN-243","005-015-243","Наименьший промежуток между двумя входами OpenVPN одного аккаунта (решение владельца 26.11, по умолчанию 120 с): следующий вход по любой причине (старт, смена хоста, перезапуск хоста, перезапуск модуля, правка владельца, мост, полоса) ждёт, пока с начала предыдущего не пройдёт это время (VPN-OWN-243). Стенд 26.11: NordVPN отказал четвёртому входу за 70 с. Настройка ovpn.login_gap (0 или выкл - без промежутка; темп 6 входов за 10 минут остаётся).","The least gap between two OpenVPN logins of one account (owner 26.11, 120 s by default): the next login for any cause (a start, a host change, a restart of the host, a restart of the module, an owner edit, the bridge, a lane) waits until this time has passed since the previous one began (VPN-OWN-243). Stand 26.11: NordVPN refused the fourth login within 70 s. Setting ovpn.login_gap (0 or off = no gap; the pace of 6 logins per 10 minutes stays).",true,false,"s",true],["ovpn_session_linger",3,"account",600,"VPN-OWN-378","005-015-378","Загрузка прервала наш сеанс OpenVPN (питание пропало при работающем процессе): первый отказ входа в эти секунды после загрузки считается старым сеансом у провайдера - без паузы аккаунта, тот же хост ещё раз после промежутка между входами. Один раз; 0 = выкл.","A boot interrupted our OpenVPN session (the power went while the process ran): the first refused login within this many seconds after the boot counts as the old session at the provider - no account pause, the same host once more after the login gap. Once; 0 = off.",false,false,"s",false],["ovpn_unclean_pause",3,"account",60,"VPN-OWN-244","005-015-244","Нечистый конец сеанса OpenVPN (процесс пришлось убить SIGKILL, туннель был мёртв или процесс умер сам, процесс прежнего запуска модуля остановлен): у поставщика мог остаться старый сеанс, поэтому новый вход всего аккаунта ждёт это время после конца - по умолчанию 60 с, но не меньше промежутка ovpn_login_gap (VPN-OWN-244). Настройка ovpn.unclean_pause (0 или выкл - без паузы).","An unclean end of an OpenVPN session (the process needed SIGKILL, the tunnel was dead or the process died by itself, a process of an earlier run of the module was stopped): the provider may still hold the old session, so a new login of the whole account waits this long after the end - 60 s by default, never less than the gap ovpn_login_gap (VPN-OWN-244). Setting ovpn.unclean_pause (0 or off = no pause).",true,false,"s",true],["ovpn_self_retry",3,"cooldown",[120,300,600,1200,1800],"VPN-OWN-127","005-015-127","Участник OpenVPN с единственным хостом никогда не выключается навсегда: после отказа или смерти процесса этот хост пробуется снова через 120 -> 300 -> 600 -> 1200 -> 1800 с (но не дольше исключения ovpn_soft_backoff - настройка ovpn_fail_hold, 180 с, решение владельца 30.11: без 30-минутных пауз OpenVPN), всегда под промежутком и темпом входов (VPN-OWN-127 rule=ovpn_self_retry). У участника с несколькими хостами текущий хост снова в переборе, когда кончится его исключение. Выкл - снова сразу, как разрешат промежуток и темп.","An OpenVPN member with a single host is never off for good: after a failure or the death of its process that host is tried again after 120 -> 300 -> 600 -> 1200 -> 1800 s (never longer than the hold ovpn_soft_backoff - setting ovpn_fail_hold, 180 s, owner 30.11: no 30-minute OpenVPN pauses), always under the login gap and pace (VPN-OWN-127 rule=ovpn_self_retry). A member with several hosts gets its current host back in the walk when its hold ends. Off = again at once, as soon as the gap and the pace allow.",true,false,"s",false],["first_total",3,"time",0,"VPN-OWN-034","005-015-034","Общий предел перебора внутри канала (0 = нет, по умолчанию). Пока есть непробованный сервер - не действует.","A cap on the whole walk inside the channel (0 = none, the default). Never acts while an untried server is left.",true,false,"s",false],["budget_lane",3,"count",10,"VPN-OWN-064","005-015-064","Бюджет починок одной полосы: 10 за 10 мин (VPN-OWN-064). Перебор непробованных серверов полосы не держит.","The repair budget of one lane: 10 per 10 min (VPN-OWN-064). It never holds a walk of the lane's untried servers.",true,false,"",false],["budget_optional",3,"count",6,"VPN-OWN-064","005-015-064","Бюджет необязательных починок (починка запасного члена пары, который не везёт): 6 за 10 мин на туннель. Перебор канала, который везёт, не ограничивает; возврат на основной идёт из своего бюджета budget_return (-73 indep).","The budget of optional repairs (a repair of the pair member that does not carry): 6 per 10 min per tunnel. Never limits the walk of the carrying channel; the return to the primary has its own budget budget_return (-73 indep).",true,false,"",false],["budget_return",3,"count",3,"VPN-OWN-064","005-015-064","Свой бюджет возврата на основной канал: не больше 3 возвратов за 10 мин (защита от «мигания» вместе с return_after и return_flap). Починки запасного его не тратят, поэтому возврат больше не ждёт 10 мин (VPN-OWN-064 rule=budget_return).","The own budget of the return to the primary: at most 3 returns per 10 min (the anti-flap guard together with return_after and return_flap). Repairs of the spare never spend it, so the return never waits 10 min any more (VPN-OWN-064 rule=budget_return).",true,false,"",false],["budget_window",3,"time",600,"VPN-OWN-064","005-015-064","Окно бюджетов (10 мин).","The budget window (10 min).",false,false,"s",false],["restart_every",3,"time",300,"VPN-OWN-065","005-015-065","Перезапуск пира того же сервера - не чаще раза в 5 мин (в переборе не используется: там только серверы).","A restart of the peer of the same server - at most once per 5 min (never in the walk: servers only).",false,false,"s",false],["warm_gap",3,"storm",30,"VPN-OWN-149","005-015-149","Между двумя фоновыми проверками запасных серверов не меньше 30 с.","At least 30 s between two background checks of the spare servers.",false,false,"s",false],["warm_every",3,"time",240,"VPN-OWN-149","005-015-149","Период фоновой проверки одного запасного сервера.","The background check period of one spare server.",false,false,"s",false],["warm_fresh",3,"time",300,"VPN-OWN-149","005-015-149","Сколько секунд действует ответ фоновой проверки.","How long the answer of a background check holds.",false,false,"s",false],["switch_hold",4,"time",10,"VPN-OWN-034","005-015-034","Неудавшийся переход на другого члена пары не повторяется 10 с (и возврат не раньше 10 с после перехода). Выкл - сразу.","A failed move to another pair member is not repeated for 10 s (and a return not before 10 s after a move). Off = at once.",true,false,"s",false],["bridge_confirm",4,"time",60,"VPN-OWN-034","005-015-034","Мост: путь назад на упавший основной канал - только после стольких секунд его ответов без разрыва (после начала моста или последней смены его сервера). Не выключается: без подтверждения трафик уходил назад на старое рукопожатие мёртвого туннеля (F79-2).","The bridge: the way back to the failed primary channel only after this many seconds of its unbroken answers (after the bridge started or its server last changed). Not switchable: without it the traffic went back on the old handshake of a dead tunnel (F79-2).",false,false,"s",false],["bridge_flap",4,"count",2,"VPN-OWN-254","005-015-254","Мост: столько мостов с ОДНОГО сервера основного канала за bridge_flap_window = сервер мигает: он получает обычный блок отказавшего, за мостом идёт смена сервера внутри канала, назад трафик вернётся уже на другой сервер (VPN-OWN-254). Выкл - назад на тот же сервер.","The bridge: this many bridges from ONE server of the primary channel within bridge_flap_window = the server flaps: it gets the usual block of a failed one, the server changes inside the channel behind the bridge, the traffic comes back to another server (VPN-OWN-254). Off = back to the same server.",true,false,"",false],["bridge_flap_window",4,"time",600,"VPN-OWN-254","005-015-254","Окно, в котором считаются мосты с одного сервера (bridge_flap), секунды.","The window in which the bridges from one server are counted (bridge_flap), seconds.",false,false,"s",false],["bridge_budget",4,"count",3,"VPN-OWN-255","005-015-255","Бюджет моста: столько мостов за bridge_window; следующий мост тоже несёт LAN, но назад только после bridge_stable секунд без отказа основного (VPN-OWN-255). Выкл - всегда bridge_confirm.","The bridge budget: this many bridges per bridge_window; the next bridge carries the LAN too, but goes back only after bridge_stable seconds without a failure of the primary (VPN-OWN-255). Off = always bridge_confirm.",true,false,"",false],["bridge_window",4,"time",3600,"VPN-OWN-255","005-015-255","Окно бюджета моста (bridge_budget), секунды.","The window of the bridge budget (bridge_budget), seconds.",false,false,"s",false],["bridge_stable",4,"time",300,"VPN-OWN-255","005-015-255","Бюджет моста исчерпан: путь назад на основной только после стольких секунд без его отказа (отказ = fails_needed пропусков подряд; одиночный пропуск отсчёт не сбрасывает) и последних bridge_confirm секунд ответов без разрыва.","The bridge budget is spent: the way back to the primary only after this many seconds without its failure (a failure = fails_needed misses in a row; a single miss does not restart the count) and the last bridge_confirm seconds of unbroken answers.",false,false,"s",false],["outage_max",4,"time",180,"VPN-OWN-543","005-015-543","Страж простоя (решение владельца 30.11: «не должно быть ситуации, когда больше 3 минут нет интернета при том, что реально серверы живые»; только при включённом мосте): если у LAN нет рабочего пути столько секунд (время без WAN не считается), а какой-то сервер любого члена пары недавно ответил (фоновая или непрерывная проверка за последние walk_fresh секунд, после его последнего отказа), LAN сразу переходит на этот сервер, как через мост: перебор упавшего члена идёт дальше за ним, назад - по обычному правилу моста (VPN-OWN-543). Пока LAN без пути, непрерывная проверка серверов WireGuard идёт и рядом с перебором. Никогда не напрямую в интернет. 60..1800 с, по умолчанию 180. Выкл - без стража. Мост выключен - строгое ожидание всех хостов OpenVPN остаётся.","The outage guard (owner 30.11: «there must be no situation with more than 3 minutes without internet while servers are really alive»; only with the bridge on): when the LAN has had no working path for this many seconds (time without the WAN does not count) and some server of any member of the pair answered recently (the background or the continuous check within the last walk_fresh seconds, after its last failure), the LAN moves to that server at once, like a bridge: the walk of the failed member goes on behind it, the way back by the usual bridge rule (VPN-OWN-543). While the LAN has no path the continuous testing of the WireGuard servers runs beside the walk too. Never directly to the internet. 60..1800 s, default 180. Off = no guard. With the bridge off the strict wait for every OpenVPN host stays.",true,false,"s",false],["test_void",4,"cooldown",[300,600,1800],"VPN-OWN-542","005-015-542","Ответ проверки (рукопожатие непрерывной или фоновой проверки) отменён настоящей неудачей: сервер, взятый по такому ответу (VPN-OWN-542 / 543), не дал трафика - его следующие ответы проверки не берутся столько секунд (300 -> 600 -> 1800 при повторах), будь у отказа блок или нет (подозрение аккаунта, часы без синхронизации, block_steps выкл). Так сервер «рукопожатие есть, трафика нет» не берётся каждые 12 с. Обычный перебор его не пропускает. Выкл - без отмены.","A check's answer (the handshake of the continuous or the background check) voided by a real failure: a server taken on such an answer (VPN-OWN-542 / 543) passed no traffic - its next check answers are not taken for this many seconds (300 -> 600 -> 1800 on repeats), whether or not the failure left a block (a suspect account, an unsynchronised clock, block_steps off). So a «handshake yes, traffic no» server is not taken every 12 s. The usual walk does not skip it. Off = no void.",true,false,"s",false],["steady_miss",4,"ping",2,"VPN-OWN-034","005-015-034","Одиночный пропуск пробы не рвёт отсчёт ответов туннеля (путь назад с моста bridge_confirm, возврат на основной return_after, возврат полосы домой, конец эпизода отказа): отсчёт начинается заново только при двух пропусках подряд или если пропусков больше этого числа среди последних 20 проб. Выкл (или 0) - любой пропуск начинает отсчёт заново. Проба модуля теряет одиночные ответы и на живом туннеле (стенд -106: пропуск каждые ~62 с, а ПК через тот же туннель без потерь): без этого правила трафик не возвращался с моста на исправный туннель WireGuard.","A single lost probe does not break the count of a tunnel's answers (the way back from the bridge bridge_confirm, the return to the primary return_after, a lane's return home, the end of a failure episode): the count starts anew only on two misses in a row or when more than this many of the last 20 probes were lost. Off (or 0) = any miss starts the count anew. The module's probe loses single answers on a live tunnel too (stand -106: a miss every ~62 s while the LAN had no loss through the same tunnel): without this rule the traffic never came back from the bridge to a working WireGuard tunnel.",true,false,"",false],["return_after",4,"time",120,"VPN-OWN-063","005-015-063","Возврат на основной канал - после 120 с его безотказной работы (только если возврат разрешён настройкой).","The return to the primary - after 120 s of its answers (only when the setting allows a return).",false,false,"s",false],["return_max",4,"time",960,"VPN-OWN-063","005-015-063","Предел удвоения задержки возврата при «мигающем» основном канале.","The cap of the doubled return delay of a flapping primary.",false,false,"s",false],["return_flap",4,"time",120,"VPN-OWN-063","005-015-063","Основной снова упал за 120 с после возврата = мигает (задержка возврата удваивается).","The primary failed again within 120 s after a return = it flaps (the return delay doubles).",false,false,"s",false],["return_reset",4,"time",1800,"VPN-OWN-063","005-015-063","30 мин на основном возвращают обычную задержку возврата.","30 min on the primary bring the usual return delay back.",false,false,"s",false],["lane_return",4,"time",{"stable":900,"normal":300,"fast":120},"VPN-OWN-075","005-015-075","Возврат полосы домой по характеру: стабильный 15 мин, обычный 5 мин, быстрый 2 мин.","The return of a lane home by its character: stable 15 min, normal 5 min, fast 2 min.",false,false,"s",false],["round_pause",4,"time",0,"VPN-OWN-055","005-015-055","Когда перебраны ВСЕ серверы обоих протоколов (159, другой протокол мёртв или не может работать) - следующий круг идёт под Kill Switch; это правило - наименьший промежуток между его попытками (VPN-OWN-055 rule=round_pause). 0 (по умолчанию) = без отдельной паузы: темп = сама попытка (11 с без рукопожатия у WireGuard, на стенде ~23 с) + страж штурма и пауза аккаунта.","When EVERY server of both protocols was tried (159, the other protocol dead or unable to run) - the next round runs under the Kill Switch; this rule is the least gap between its attempts (VPN-OWN-055 rule=round_pause). 0 (the default) = no pause of its own: the pace is the attempt itself (11 s without a handshake for WireGuard, ~23 s on the stand) + the storm guard and the account pause.",true,false,"s",false],["all_dead_gl_after",4,"time",300,"VPN-OWN-055","005-015-055","Не используется в этой версии: когда не работает ни один туннель, всегда действует kill switch (сеть без интернета, мимо VPN ничего не идёт). Правило оставлено только для настроек, сохранённых старыми версиями: там через 300 с без работающих туннелей управление отдавалось GL.","Not used in this version: when no tunnel works, the kill switch always acts (the network stays offline, nothing goes past the VPN). The rule is kept only for settings saved by older versions: there, after 300 s with no working tunnel, control went back to GL.",false,false,"s",false],["gl_route_all",5,"restore",60,"VPN-OWN-162","005-015-162","Возврат GL: через 60 с достаточно одного поднятого клиента GL (остальные - VPN-OWN-162).","The return to GL: after 60 s one GL client up is enough (the rest - VPN-OWN-162).",false,false,"s",false],["gl_lan_watch",5,"restore",300,"VPN-OWN-377","005-015-377","После возврата в GL (после удержания или прерванного возврата при загрузке) модуль ещё столько секунд следит за клиентами GL, через которые идут правила LAN, и бережно поднимает включённый, но не поднятый клиент (как при удержании); раньше заканчивает, когда все поднялись. 0 = выкл.","After the return to GL (after the hold or an interrupted return at the boot) the module watches the GL clients that the LAN rules go through for this many seconds more and gently raises a client that is enabled but not up (like the hold); it ends earlier when all are up. 0 = off.",false,false,"s",false],["enable_wait",5,"restore",600,"VPN-OWN-311","005-015-311","Включение по кнопке владельца ждёт, пока GL закончит переключение (VPN-OWN-048), не дольше 600 с; затем VPN-OWN-311, режим не включён (владелец нажимает снова).","An enable pressed by the owner waits until GL has finished switching (VPN-OWN-048), at most 600 s; then VPN-OWN-311, the mode stays off (the owner presses again).",false,false,"s",false],["enable_wait_step",5,"restore",5,"VPN-OWN-310","005-015-310","Пока включение ждёт GL: проверка готовности раз в 5 с, замок модуля между проверками свободен.","While the enable waits for GL: the gate is read every 5 s, the module lock is free between the reads.",false,false,"s",false],["enable_wait_beat",5,"restore",40,"VPN-OWN-310","005-015-310","Ожидающее включение живо, пока его фоновый процесс отмечается (раз в шаг ожидания под замком); отметка старше 40 с = процесс пропал: ожидание снимается, новое нажатие запускает включение заново.","A waiting enable is alive while its background worker checks in (every wait step, under the lock); a mark older than 40 s = the worker is gone: the wait is cleared, a new press starts the enable again.",false,false,"s",false],["enable_ovpn_wait",5,"restore",300,"VPN-OWN-374","005-015-374","Включение «Свой VPN»: если ни один сервер WireGuard пары не ответил, модуль всё равно берёт VPN у GL (kill switch стоит, напрямую ничего не выходит) и пробует OpenVPN пары по золотому правилу, не дольше 300 с; не подключился - управление возвращается GL (VPN-OWN-366). 0 = OpenVPN при включении не пробовать (включение отменяется сразу, VPN остаётся у GL).","Enabling «Own VPN»: when no WireGuard server of the pair answered, the module still takes VPN over from GL (the kill switch stands, nothing goes out directly) and tries the pair's OpenVPN by the golden rule for at most 300 s; not connected - control goes back to GL (VPN-OWN-366). 0 = OpenVPN is not tried at the enable (the enable is cancelled at once, VPN stays with GL).",false,false,"s",false],["enable_ovpn_hosts",5,"restore",4,"VPN-OWN-374","005-015-374","Сколько входов OpenVPN (отдельных хостов, с паузами аккаунта: не больше 6 входов за 10 минут) допускает это окно включения; после последнего входа ждётся его ответ. 0 = без предела, только время.","How many OpenVPN logins (distinct hosts, with the account's pauses: at most 6 logins in 10 minutes) this enable window allows; the answer of the last login is awaited. 0 = no limit, the time only.",false,false,"",false],["gl_watch",5,"heal",60,"VPN-OWN-157","005-015-157","Как часто проверять, не вернул ли GL себе отключённое (лечение).","How often to check whether GL took a taken item back.",false,false,"s",false],["heal_backoff",5,"heal",1800,"VPN-OWN-157","005-015-157","Повторное лечение одного и того же: пауза растёт вдвое до 30 мин. Выкл - лечить каждую проверку.","Healing the same item again: the pause doubles up to 30 min. Off = heal at every check.",true,false,"s",false],["netwd_freeze",5,"heal",20,"VPN-OWN-140","005-015-140","Сетевой сторож (по умолчанию выключен): зависание сети 20 с = перезагрузка.","The network watchdog (off by default): 20 s frozen = reboot.",false,false,"s",false],["netwd_min_uptime",5,"heal",300,"VPN-OWN-140","005-015-140","Сторож не перезагружает раньше 5 мин после загрузки.","The watchdog never reboots within 5 min of a boot.",false,false,"s",false],["netwd_max_chain",5,"heal",2,"VPN-OWN-140","005-015-140","Не больше 2 перезагрузок сторожа подряд.","At most 2 watchdog reboots in a row.",false,false,"",false],["netwd_stable_uptime",5,"heal",1800,"VPN-OWN-140","005-015-140","30 мин без зависания обнуляют цепочку перезагрузок.","30 min without a hang reset the reboot chain.",false,false,"s",false],["netwd_gap",5,"heal",10,"VPN-OWN-140","005-015-140","Перерыв замеров больше 10 с перезапускает счёт зависания.","A sample gap over 10 s restarts the freeze timer.",false,false,"s",false],["kill_switch",6,"safety",0,"VPN-OWN-055","005-015-055","Kill Switch: когда не работает ничего, LAN заблокирован (никогда не идёт в интернет мимо VPN).","Kill Switch: when nothing works the LAN is blocked (never to the internet around the VPN).",false,true,"",false],["no_leak",6,"safety",0,"VPN-OWN-052","005-015-052","Нет утечки: трафик LAN и DNS идут только через туннели модуля (и во время перебора, и при смене).","No leak: the LAN traffic and DNS go only through the module tunnels (in the walk and in a change too).",false,true,"",false],["plan_lock",6,"safety",60,"VPN-OWN-048","005-015-048","Замок: один план за раз (демон, команда, сторож не меняют сеть одновременно).","The lock: one plan at a time (the daemon, a command and the watchdog never change the network at once).",false,true,"s",false],["restore_rollback",6,"safety",120,"VPN-OWN-139","005-015-139","Возврат GL откатывается, если за 120 с GL не поднял ни одного клиента: LAN не уходит с туннелей модуля.","The return to GL rolls back when GL brought no client up within 120 s: the LAN never leaves the module tunnels.",false,true,"s",false],["gate_confirm",6,"safety",3,"VPN-OWN-044","005-015-044","Проверка платы/прошивки/готовности: 3 подтверждённых отказа подряд = возврат GL (модель не обходит проверки).","The board/firmware/readiness gate: 3 confirmed refusals in a row = the return to GL (never bypassed).",false,true,"",false]];
var OV_BOUNDS={"bridge":[0,1],"bridge_budget":[1,100],"bridge_confirm":[1,3600],"bridge_flap":[1,100],"bridge_flap_window":[60,86400],"bridge_stable":[1,86400],"bridge_window":[60,86400],"fails_needed":[2,10],"flash_rated_cycles":[1000,1000000],"glog":[0,1],"glog_flash":[0,2],"glog_flash_hours":[1,48],"glog_flash_hours_nostick":[2,72],"glog_flash_mb":[1,64],"glog_usb_days":[1,90],"glog_usb_mb":[16,8192],"hold_gl":[0,1],"news":[0,1],"news_channel":[0,1],"outage_max":[60,1800],"ovpn_auth_pause":[60,1800],"ovpn_fail_hold":[60,1800],"ovpn_login_gap":[0,900],"ovpn_login_pace":[1,20],"ovpn_unclean_pause":[0,900],"ovpn_walk_cap":[0,1],"probe_need":[1,4],"q_fail_loss":[1,100],"q_fail_rtt":[50,10000],"q_hold":[0,3600],"q_min":[3,20],"q_rec_loss":[0,99],"q_rec_rtt":[0,10000],"q_switch":[0,1],"signal_max":[0,20],"test_batch":[1,16],"test_window":[4,60],"tg_max_hour":[1,60],"tput_bytes":[16384,4194304],"tput_every":[300,86400],"tput_rate":[0,100000],"tput_timeout":[5,60],"usb_logs":[0,2],"usb_state":[0,1],"usb_warn_new":[0,1],"walk_fresh":[1,86400],"warm_best":[1,2]};
var UI_DESIGN={rev:2,f5:['Ф-5 «Один экран»','F-5 «One screen»'],f1:['Ф-1 «Золотая сетка 2»','F-1 «Golden grid 2»']};
function designName(){var d=UI_DESIGN[HV.view==='f1'?'f1':'f5'];return t('дизайн ','design ')+t(d[0],d[1])+t(' ред. ',' rev. ')+UI_DESIGN.rev;}
var MENU=[['home','Главная','Home'],['servers','Серверы и линии','Servers and lines'],['settings','Настройки','Settings'],['log','Журнал','Log'],['help','Помощь','Help']];
var SNAP=null;
function S0(){return SNAP||(SNAP=infoSnap());}
function lampI(l,big){var c=['g','y','r','n'].indexOf(l)>=0?l:'n';return '<i class="lamp '+c+(big?' xl':'')+'" role="img" aria-label="'+esc({g:t('зелёный','green'),y:t('жёлтый','yellow'),r:t('красный','red'),n:t('серый','grey')}[c])+'" data-lamp-state="'+c+'"></i>';}
function verLine(){var v=VER();return esc(v.model)+' · <span class="mono" data-pkg>'+esc(v.pkg)+'</span> · <span data-design>'+esc(designName())+'</span> · <span class="mono" data-pagebuild>'+esc('ui'+String(HV_UI_MODULE).replace(/^dashboard/,''))+'</span>';}
function srvDirty(){try{return !!(OSM.m&&typeof OSM.m.dirty==='function'&&OSM.m.dirty()>0);}catch(e){return false;}}
function dirtyMark(){return srvDirty()?' <span class="warn" data-srv-dirty title="'+esc(t('Есть несохранённые изменения','There are unsaved changes'))+'" aria-label="'+esc(t('есть несохранённые изменения','unsaved changes'))+'">•</span>':'';}
function menuHTML(){var srvOn=HV.page==='settings'&&(HV.sset==='servers'||HV.sset==='rules');
return '<nav class="shmenu" aria-label="'+t('Меню','Menu')+'">'+MENU.map(function(m){var cur=m[0]==='help'?!!HV.help:!HV.help&&(m[0]==='servers'?srvOn:m[0]==='settings'?HV.page==='settings'&&!srvOn:HV.page===m[0]);return '<button type="button" data-act="'+(m[0]==='help'?'helpall':'page')+'" data-p="'+m[0]+'"'+(cur?' aria-current="page"':'')+'>'+t(m[1],m[2])+(m[0]==='servers'?dirtyMark():'')+'</button>';}).join('')+'</nav>';}
function hdrLampsHTML(){return '<span data-b="sh.hlamps"></span>';}
function shHlamps(){var h=S0().hdr||{net:{lamp:'n',label:t('Интернет','Internet')},second:{lamp:'n',label:'—'}};
return '<span class="shl" role="group" aria-label="'+t('Состояние','Status')+'"><span class="hlamp" data-hl="net">'+lampI(h.net.lamp)+' '+esc(h.net.label)+(h.net.code?' <span class="tiny mono" data-hl-code title="'+esc(codeText(h.net.code))+'">'+esc(h.net.code)+'</span>':'')+'</span> <span class="hlamp" data-hl="'+esc(h.second.id||'second')+'">'+lampI(h.second.lamp)+' '+esc(h.second.label)+'</span></span>';}
function viewSwitchHTML(){
return '<span class="seg" role="group" aria-label="'+t('Вид','View')+'"><span class="seglbl">'+t('Вид','View')+'</span>'+[['f5','Ф-5','F-5'],['f1','Ф-1','F-1']].map(function(x){return '<button type="button" data-act="view" data-v="'+x[0]+'" aria-pressed="'+(HV.view===x[0])+'" title="'+esc(t(UI_DESIGN[x[0]][0],UI_DESIGN[x[0]][1]))+'">'+x[1+(locale==='en'?1:0)]+'</button>';}).join('')+'</span>';}
function toolsHTML(){
return (HV.view==='f1'||HV.wiz?viewSwitchHTML():'')+'<span class="seg" role="group" aria-label="'+t('Язык','Language')+'"><button type="button" data-act="setlang" data-v="ru" aria-pressed="'+(locale==='ru')+'">RU</button><button type="button" data-act="setlang" data-v="en" aria-pressed="'+(locale==='en')+'">EN</button></span>'+
'<button class="iconbtn" data-act="theme" title="'+t('Тема','Theme')+'" aria-label="'+t('Переключить тему','Switch theme')+'">'+({system:'◐',light:'☀',dark:'☾'}[HV.theme])+'</button>';}
function brandHTML(){return '<a class="brand" href="https://homensai.com" target="_blank" rel="noopener noreferrer" title="homensai.com"><span class="logo">HS</span></a><div class="shb"><b>HomenS<span class="ai">.AI</span> Auto VPN</b><div class="tiny mute shver" data-ver>'+verLine()+'</div></div>';}
function shellHeader(){
if(HV.view==='f1')return '<header class="hdr sh f1"><div class="wrap shtop">'+brandHTML()+'<span class="fx1"></span>'+hdrLampsHTML()+'<span data-b="sh.mode"></span><span class="shtools">'+toolsHTML()+'</span></div><div class="shnav"><div class="wrap">'+menuHTML()+'</div></div></header>';
return '<header class="hdr sh f5"><div class="wrap shtop">'+brandHTML()+'<span class="fx1"></span>'+menuHTML()+'<span class="shtools">'+toolsHTML()+'</span></div></header>';
}
function footerHTML(){var v=VER();return '<footer class="attr hv-attribution" data-attribution="1"><div class="wrap"><strong>HomenS<span class="ai">.AI</span> Auto VPN</strong><span data-model>'+esc(v.model)+'</span><a href="https://homensai.com" target="_blank" rel="noopener noreferrer">'+t('Разработчик · Serhii Khomenko','Developer · Serhii Khomenko')+'</a>'+
'<span data-b="buildline">'+buildLine()+'</span><span>'+t('пакет ','package ')+'<b class="mono" data-pkg>'+esc(v.pkg)+'</b> · <b data-design>'+esc(designName())+'</b> · '+t('страница ','page ')+'<span class="mono">ui'+esc(String(HV_UI_MODULE).replace(/^dashboard/,''))+'</span></span><span>'+esc(v.style)+'</span><span class="copy">© 2026 Serhii Khomenko · HomenS.AI · <a href="https://homensai.com" target="_blank" rel="noopener noreferrer">homensai.com</a></span></div></footer>';}
function screenTitle(ru,en){return '<div class="shtitle" role="heading" aria-level="2">'+t(ru,en)+'</div>';}
function shNodata(){var n=S0().nodata;if(n&&HV.inv&&HV.inv.error&&HV.page==='home'&&!HV.help)return '';
return n?'<p class="note bad warnbar" data-nodata="'+esc(n.reason)+'" role="status">'+lampI('n')+' <b>'+(n.reason==='loading'?t('Загрузка…','Loading…'):t('Нет данных','No data'))+'</b> — '+esc(n.text)+'</p>':'';}
function shMode(){var l=typeof ovLead==='function'?ovLead():'gl';return typeof ovModeHTML==='function'?ovModeHTML(l):'';}
function shStateHTML(){var s=S0(),b=s.band||{},nd=s.nodata&&s.nodata.reason!=='stale';
if(s.src==='none')return '<div class="lbl">'+t('Состояние','State')+'</div><div class="shst">'+lampI('n',true)+'<h1 tabindex="-1" data-state="'+esc(b.key==='loading'?'loading':'no-answer')+'">'+esc(b.title)+'</h1></div>';
return '<div class="lbl">'+t('Состояние','State')+'</div><div class="shst">'+lampI(nd?'n':b.lamp,true)+'<h1 tabindex="-1" data-state="'+esc(nd?'nodata':b.key||'')+'">'+esc(nd?t('Состояние неизвестно','State unknown'):b.title)+'</h1></div>'+
(b.sub&&!nd?'<div class="shsub">'+esc(b.sub)+'</div>':'')+(b.line&&!nd?'<div class="small">'+esc(b.line)+'</div>':'')+
(b.code&&!nd?'<div class="small mt5" data-band-code>'+codeFull(b.code)+'</div>':'')+
(b.prot&&!nd?'<div class="small mute shprot">'+esc(b.prot)+'</div>':'')+
shFlashRo()+shWearChip()+
(s.holdGl&&s.holdGl.held?'<p class="small" data-holdgl="held">'+(b.code==='VPN-OWN-232'?'':codeFull('VPN-OWN-232')+'<br>')+'<span class="tiny" data-hold-own>'+codeFull('VPN-OWN-324')+'</span><br>'+'<button type="button" class="btn sm danger" data-act="holdrelease">'+t('Снять блокировку','Remove the block')+'</button></p>':'')+
(s.src==='gl'?'<div class="shact">'+autoSwitchHTML(false)+hq('auto-two-channels','Auto')+' '+B['check.l']()+'</div>':
'<div class="shact"><button type="button" class="btn sm" disabled data-pending-act="check">↻ '+t('Проверить сейчас','Check now')+'</button> <button type="button" class="btn sm" disabled data-pending-act="server">'+t('Переключить сервер','Switch server')+'</button><div class="tiny mute" data-pending-why>'+codeFull('VPN-OWN-328')+'</div></div>');}
function shBandRight(){var s=S0();
if(s.src==='none')return '<div class="shmodebox">'+shMode()+'<div class="mt8">'+shHlamps()+'</div></div>';
return '<div class="shmodebox">'+shMode()+'<div class="small mute" data-lead>'+(s.src==='own'?t('туннели ведёт модуль HomenS.AI, VPN в GL выключен','the HomenS.AI module runs the tunnels, GL\'s VPN is off'):s.src==='switching'?t('режим переключается…','the mode is switching…'):(AUTO_RETIRED&&!ovAutoRunning()?t('туннели ведёт GL','GL runs the tunnels'):t('туннели ведёт GL, переключает Auto','GL runs the tunnels, Auto switches')))+'</div>'+
'<div class="mt8">'+shHlamps()+'</div><div class="small mt5" data-autoline>'+lampI(s.autoLine.lamp)+' '+esc(s.autoLine.text)+'</div>'+shAutoRetired()+'</div>';}
function shAutoRetired(){return AUTO_RETIRED&&!ovAutoRunning()?autoRetiredHTML('small mt5'):'';}
function shCard(c,cls){
if(c&&c.none)return '<section class="card shch'+(cls?' '+cls:'')+'" data-card="'+esc(c.role)+'" data-nodata-card><div class="shch-h"><span class="lbl">'+esc(c.label)+'</span>'+lampI('n')+'</div><h2>'+t('нет данных','no data')+'</h2></section>';
if(!c)return '<section class="card shch'+(cls?' '+cls:'')+'"><div class="lbl">'+t('Канал','Channel')+'</div><p class="small mute">'+(S0().src==='switching'?t('Туннели модуля сняты: VPN возвращается к GL.','The module tunnels are down: VPN goes back to GL.'):t('Канала нет.','No channel.'))+'</p></section>';
var sw=c.sw?'<div class="mt13">'+((c.role==='primary'||c.role==='reserve')&&!c.own?'<button type="button" class="btn sm" data-act="switch" data-role="'+c.role+'"'+(c.sw.ok?'':' aria-disabled="true"')+'>'+t('Переключить сюда','Switch here')+'</button>':
'<button type="button" class="btn sm" disabled title="'+esc(c.sw.why)+'" data-pending-switch>'+t('Переключить сюда','Switch here')+'</button><div class="tiny mute">'+esc(c.sw.why)+'</div>')+'</div>':'';
return '<section class="card shch'+(c.active?' act':'')+(cls?' '+cls:'')+'" data-card="'+esc(c.role)+'"><div class="shch-h"><span class="lbl">'+esc(c.label)+(c.active?'':' '+hq('reserve'))+'</span>'+lampI(c.lamp)+'</div>'+
'<h2>'+esc(c.title||'—')+'</h2>'+(c.host?'<div class="mono small">'+esc(c.host)+'</div>':'')+
'<dl class="kv small">'+c.rows.map(function(r){return '<dt>'+esc(r[0])+'</dt><dd>'+esc(r[1])+'</dd>';}).join('')+'</dl>'+(c.code?'<div class="small">'+codeFull(c.code)+'</div>':'')+sw+'</section>';}
function shPair(){var s=S0();return '<div class="shpair">'+shCard(s.primary,'a')+shCard(s.reserve,'b')+'</div>';}
function shEvents(id){var s=S0(),f=(id==='d'?HV.filters.d:HV.filters.a)||'all',n=id==='d'?40:8;
var list=(s.events||[]).filter(function(e){return f==='all'||(f==='switch'&&e.sw)||(f==='problem'&&e.problem)||(f==='mine'&&e.mine);}).slice(0,n);
return list.length?'<ul class="shev">'+list.map(function(e){var same=e.code&&e.title===codeTitle(e.code);return '<li data-ev="'+esc(e.code||'')+'"><span class="mono mute tm">'+(e.time!=null?esc(fmtTime(e.time)):'—')+'</span>'+lampI(e.lamp)+'<span>'+(same?codeFull(e.code,true):'<b>'+esc(e.title)+'</b>'+(e.code?' '+codeFull(e.code):''))+(e.why?'<br>'+evDetailHTML(e.why):'')+'</span></li>';}).join('')+'</ul>':
'<p class="small mute" data-noevents>'+(s.nodata?'—':t('Событий нет','No events'))+'</p>';}
function shEventsCard(id){return '<section class="card shevc"><div class="row sb"><h2>'+t('События и причины','Events and reasons')+hq('report')+'</h2><span class="tiny mute">'+t('коды — с цифровым кодом и расшифровкой','codes with the numeric code and the decoding')+'</span></div>'+filtersHTML(id==='d'?HV.filters.d:HV.filters.a,id||'a')+'<div data-b="sh.events'+(id==='d'?'.d':'')+'"></div></section>';}
function shDay(){var d=S0().day;return '<div class="lbl">'+t('За 24 часа','Last 24 hours')+'</div><div class="shday">'+(d?d.tiles.map(function(x,i){return '<div><div class="'+(i===0?'big':'mid')+'">'+esc(x[0])+'</div><div class="small mute">'+esc(x[1])+'</div></div>';}).join(''):'')+'</div>'+(d&&d.note?'<div class="tiny mute">'+esc(d.note)+'</div>':'');}
function shTrans(){var tr=S0().trans||{rows:[]};
return '<div class="lbl">'+t('Переходы','Transitions')+'</div>'+(tr.rows.length?'<table class="shtab shcards"><thead><tr><th>'+t('Вид','Kind')+'</th><th>'+t('Число','Count')+'</th><th>'+t('Среднее','Average')+'</th><th>'+t('Худшее','Worst')+'</th><th>'+t('Последний','Last')+'</th></tr></thead><tbody>'+
tr.rows.map(function(r){return '<tr data-kind="'+esc(r.kind)+'"><td data-l="'+t('Вид','Kind')+'">'+esc(r.label)+'</td><td data-l="'+t('Число','Count')+'">'+esc(String(r.n))+'</td><td data-l="'+t('Среднее','Average')+'">'+esc(r.avg)+'</td><td data-l="'+t('Худшее','Worst')+'">'+esc(r.max)+'</td><td data-l="'+t('Последний','Last')+'">'+esc(r.last||'—')+'</td></tr>';}).join('')+'</tbody></table>':'<p class="small mute">'+(S0().src==='none'?'—':t('Переходов ещё не было.','No transitions yet.'))+'</p>')+
(tr.code?'<div class="tiny mute">'+t('Время без интернета не учитывается · ','Time without internet is not counted · ')+codeFull(tr.code)+'</div>':'');}
function shLines(){var l=S0().lines||[];
return '<div class="lbl">'+t('Линии','Lines')+'</div>'+(l.length?'<table class="shtab shcards" data-lines-tab><thead><tr><th>'+t('Линия','Line')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Держать','Hold')+'</th><th>'+t('Сейчас','Now')+'</th></tr></thead><tbody>'+
l.map(function(x){var d=x.dev?[x.dev.set,x.dev.channel,x.dev.tunnel].filter(Boolean):[];return '<tr data-line="'+esc(x.id)+'"><td data-l="'+t('Линия','Line')+'">'+esc(x.name)+(d.length?'<details class="evdev small"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono tiny mute" data-dev-raw>'+esc(d.join(' · '))+'</span></details>':'')+'</td><td data-l="'+t('Страна','Country')+'">'+esc(x.country||'—')+'</td><td data-l="'+t('Держать','Hold')+'"><span class="chip'+(x.hold.key==='on'?' ok':x.hold.key==='wait'?' warn':'')+'" data-hold="'+esc(x.hold.key)+'">'+esc(x.hold.text)+'</span></td><td data-l="'+t('Сейчас','Now')+'">'+esc(x.now)+'</td></tr>';}).join('')+'</tbody></table>':'<p class="small mute">'+(S0().src==='none'?'—':t('Линий нет.','No lines.'))+'</p>');}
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
B['sh.nodata']=function(){return fwBanner()+shNodata();};B['sh.state']=shStateHTML;B['sh.bandr']=shBandRight;B['sh.pair']=shPair;B['sh.events']=function(){return shEvents('a');};B['sh.events.d']=function(){return shEvents('d');};
B['sh.day']=shDay;B['sh.trans']=shTrans;B['sh.lines']=shLines;B['sh.hlamps']=shHlamps;B['sh.mode']=shMode;B['sh.srv']=function(){return shServerLists();};

function pageHome(){
var top='<div data-b="sh.nodata"></div><div data-b="banner"></div>'+screenTitle('Главная','Home');
if(HV.view==='f1')return top+'<div class="shgrid"><div class="shcol"><section class="card shgold" data-g="status" aria-live="polite"><div data-b="sh.state"></div></section><section class="card"><div data-b="sh.day"></div></section><section class="card"><div data-b="sh.trans"></div></section></div>'+
'<div class="shcol"><div data-b="sh.pair"></div>'+(S0().src==='gl'?'<div data-b="manual"></div>':'')+'<div data-b="sh.lanes"></div><section class="card"><div data-b="sh.lines"></div></section>'+shEventsCard('a')+'</div></div>';
return top+'<section class="card shband" data-g="status" aria-live="polite"><div data-b="sh.state"></div><div data-b="sh.bandr"></div></section><div data-b="sh.pair"></div>'+(S0().src==='gl'?'<div data-b="manual"></div>':'')+'<div data-b="sh.lanes"></div>'+
'<div class="shtwo">'+shEventsCard('a')+'<div class="shcol"><section class="card"><div data-b="sh.day"></div></section><section class="card"><div data-b="sh.trans"></div></section></div></div>'+
'<section class="card mt13"><div data-b="sh.lines"></div></section>';
}
var SRV_STATE={work:['работает','working'],unchecked:['не проверен','not checked'],pause:['пауза','paused'],dead:['не отвечает','no answer'],off:['выключен','off']};
function shServerLists(){var s=S0();
if(!s.servers)return '';
var one=function(p,name){var l=s.servers[p]||[];return '<section class="card"><h2>'+name+' <span class="small mute">('+l.length+')</span></h2>'+(l.length?'<table class="shtab"><thead><tr><th>'+t('Сервер','Server')+'</th><th>'+t('Страна','Country')+'</th><th>'+t('Состояние','State')+'</th><th>'+t('Пинг','Ping')+'</th></tr></thead><tbody>'+
l.map(function(x){return '<tr data-srv="'+esc(x.id)+'" data-tier="'+esc(x.state)+'"><td class="mono">'+esc(x.name)+'</td><td>'+esc(infoCountry(x.country)||'—')+'</td><td>'+lampI({work:'g',unchecked:'n',pause:'y',dead:'r',off:'n'}[x.state])+' '+esc(t(SRV_STATE[x.state][0],SRV_STATE[x.state][1]))+'</td><td>'+(x.ping!=null?Math.round(x.ping)+' '+t('мс','ms'):'—')+'</td></tr>';}).join('')+'</tbody></table>':'<p class="small mute">'+t('Серверов нет.','No servers.')+'</p>')+'</section>';};
return '<div class="shtwo">'+one('wg','WireGuard')+one('ovpn','OpenVPN')+'</div>';}
var SET_STATE={};
function setRead(row){
var r=row.read||'',s=(typeof ovSt==='function'&&ovSt())||{},os=s.settings||{},inv=(HV.inv||{}).settings||{};
if(r==='lead')return typeof ovLead==='function'?ovLead():'gl';
if(r.indexOf('own.')===0){var k=r.slice(4),v=os[k];if(v===undefined)return row.def;return row.ctl==='toggle'?(v!==false&&v!=='off'&&v!==0):v;}
if(r.indexOf('inv.')===0){var v2=inv[r.slice(4)];return v2===undefined||v2===null||v2===''?row.def:v2;}
if(r.indexOf('net.')===0){var nn=netOf(row);if(nn)return nn.mode;var dir=Array.isArray(os.direct_ifaces)?os.direct_ifaces:[],dev=row.net&&row.net.dev||r.slice(4);return dir.indexOf(dev)>=0?'direct':row.def;}
if(r==='ui.lang')return locale;if(r==='ui.theme')return HV.theme;if(r==='ui.view')return HV.view==='f1'?'f1':'f5';
if(r==='fixed.ipv6'||r==='fixed.lan')return true;
if(r.indexOf('stop.')===0){var cf=os.stops&&typeof os.stops==='object'?os.stops:{},k2=r.slice(5),m=cf.master!=='off';
if(k2==='master')return m;return cf.rules&&typeof cf.rules[k2]==='boolean'?cf.rules[k2]:m;}
return row.def;
}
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
'VPN-OWN-494':['сторож: флешка перестала отвечать','watchdog: the stick stopped answering'],
'VPN-OWN-431':['проверка флешки после неправильного отключения (fsck)','the stick check after an improper unmount (fsck)'],
'VPN-OWN-413':['неизвестная флешка ждёт вашего решения','an unknown stick waits for your choice']};
function logsWhere(){
var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:null;
if(!l)return t('Журналы: внутренняя память','Logs: internal memory');
if(l.target==='usb')return t('Журналы: USB-флешка','Logs: USB stick')+(typeof l.free_mb==='number'?t(' (свободно ',' (free ')+l.free_mb+t(' МБ)',' MB)'):'');
if(l.target==='ram')return t('Журналы: только RAM — флешки нет (VPN-OWN-399)','Logs: RAM only - no stick (VPN-OWN-399)');
var why=LOGS_WHY[l.code];
return t('Журналы: внутренняя память','Logs: internal memory')+(why?t(' — ',' - ')+t(why[0],why[1])+' ('+l.code+')':'');
}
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
function usbStickDesc(x){if(!x||typeof x!=='object')return t('нет данных','unknown');
var gb=typeof x.size_mb==='number'&&x.size_mb>0?Math.round(x.size_mb/102.4)/10+t(' ГБ',' GB'):'';
return [x.vendor,x.model,gb,x.label?t('метка ','label ')+x.label:'',x.sn?t('серийный …','serial …')+x.sn:t('без серийного номера','no serial number')]
.filter(function(v){return v;}).map(function(v){return esc(String(v));}).join(' · ')+(x.seen?' · '+esc(t('последний раз ','last used ')+x.seen):'');}
function usbUnknownHTML(){var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:{},u=l.unk;
if(!(l.setting>0)||!u||typeof u!=='object'||typeof u.token!=='string')return '';
return '<div class="note warn" data-usb-unknown="'+esc(u.token)+'"><b>'+t('Флешка неизвестна','The stick is unknown')+'</b> (VPN-OWN-413)<br>'+
t('Была: ','Was: ')+usbStickDesc(u.was)+'<br>'+t('Поставлена: ','Plugged in: ')+usbStickDesc(u.new)+'<br>'+
(u.refused?t('Вы выбрали «Не использовать» — до извлечения флешки журналы пишутся в роутер.','You chose «Do not use» - the logs go to the router until the stick is removed.'):
t('Пока вы не решите, журналы пишутся в роутер. Использовать эту флешку?','Until you decide the logs go to the router. Use this stick?')+
' <button type="button" class="btn sm" data-act="usbstick" data-do="accept" data-token="'+esc(u.token)+'">'+t('Использовать эту флешку','Use this stick')+'</button>'+
' <button type="button" class="btn sm ghost" data-act="usbstick" data-do="refuse" data-token="'+esc(u.token)+'">'+t('Не использовать','Do not use')+'</button>')+'</div>';}
function usbStick(what,token){
rpcCall('ownvpn',['action','version','text','name'])('usb_stick',0,what,token||'').then(function(r){
if(r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
if(!r||r.done!==true)failModal(t('Выбор не сохранён','The choice was not saved'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else toast(codeText(r.code));},
function(){failModal(t('Выбор не сохранён','The choice was not saved'),'AUTO-CONTROL-UNVERIFIED');});
}
function usbForget(){
modal({title:t('Забыть флешку?','Forget the stick?'),body:'<p class="small">'+t('Паспорт флешки будет стёрт из памяти роутера; следующая вставленная флешка будет взята сама (об этом будет одно сообщение, VPN-OWN-414).','The identity of the stick is cleared from the router memory; the next stick plugged in is taken by itself (one message says so, VPN-OWN-414).')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Забыть флешку','Forget the stick'),fn:function(){usbStick('forget','');}}]});
}
function usbDisks(){var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:{};return l.setting>0&&Array.isArray(l.disks)?l.disks.filter(function(d){return d&&typeof d.name==='string';}):[];}
function usbPrepButton(){var s=(typeof ovSt==='function'&&ovSt())||{},l=s.logs&&typeof s.logs==='object'?s.logs:{};
return (usbDisks().length?' <button type="button" class="btn sm" data-act="usbprep">'+t('Подготовить флешку…','Prepare the stick…')+'</button>':'')+
(l.setting>0?' <button type="button" class="btn sm ghost" data-act="usbforget">'+t('Забыть флешку…','Forget the stick…')+'</button>':'')+
(l.setting>0&&typeof l.kit==='string'?' <button type="button" class="btn sm" data-act="usbkit">'+t('Проверить аварийный комплект','Check the recovery kit')+'</button>'+' <button type="button" class="btn sm" data-act="usbkey">'+t('Ключ восстановления…','Recovery key…')+'</button>'+(typeof l.kitgen==='number'?' <span class="tiny" data-kitgen>'+t('комплект: поколение ','kit: generation ')+l.kitgen+'</span>':''):'');}
function usbKitCheck(){
rpcCall('ownvpn',['action','version'])('usb_recover_check',0).then(function(r){
var lines=r&&Array.isArray(r.lines)?r.lines:[];
modal({title:t('Аварийный комплект на флешке','The recovery kit on the stick'),wide:true,body:(r&&codeOk(r.code)?'<p>'+codeFull(r.code)+'</p>':'')+
'<pre class="small mono" data-kitcheck>'+esc(lines.join('\n'))+'</pre><p class="tiny mute">'+t('Проверка ничего не меняет. Восстановление — по ssh: hs-recover.sh --mode package|config|full --passfile ФАЙЛ — только с вашей фразой восстановления; без ключа восстановления комплект не защищён фразой и изменения отклоняются (подробности — в помощи).','The check changes nothing. Recovery - over ssh: hs-recover.sh --mode package|config|full --passfile FILE - only with your recovery phrase; without the recovery key the kit is not protected by the phrase and changes are refused (details in Help).')+'</p>'});
},function(){failModal(t('Комплект не проверен','The kit was not checked'),'AUTO-CONTROL-UNVERIFIED');});
}
function usbKeygen(){
modal({title:t('Ключ восстановления комплекта','The recovery key of the kit'),body:'<p class="small" data-usbkey-note>'+t('Придумайте фразу восстановления (не короче 16 знаков) и запишите её на бумаге. Фраза нигде не сохраняется: ею защищён закрытый ключ, без неё зашифрованные копии настроек в комплекте не открыть. Новый ключ заменяет старый: старые копии открываются только старым ключом.','Choose a recovery phrase (at least 16 characters) and write it down on paper. The phrase is stored nowhere: it protects the private key, without it the encrypted settings copies of the kit cannot be opened. A new key replaces the old one: old copies open only with the old key.')+'</p>'+
'<input type="password" class="shtxt" data-usbkey-p1 autocomplete="new-password" placeholder="'+esc(t('Фраза','Phrase'))+'"> <input type="password" class="shtxt" data-usbkey-p2 autocomplete="new-password" placeholder="'+esc(t('Ещё раз','Again'))+'">',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Создать ключ','Create the key'),fn:function(bg){
var p1=bg&&bg.querySelector('[data-usbkey-p1]'),p2=bg&&bg.querySelector('[data-usbkey-p2]'),a=p1?String(p1.value||''):'',b=p2?String(p2.value||''):'';
if(a!==b){toast(t('Фразы не совпадают','The phrases differ'));return;}
if(a.length<16){toast(t('Фраза короче 16 знаков','The phrase is shorter than 16 characters'));return;}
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
var opts=ds.map(function(d,i){var gb=typeof d.size_mb==='number'?Math.round(d.size_mb/102.4)/10:null,lb=Array.isArray(d.labels)?d.labels:[];
return '<label class="row"><input type="radio" name="usbprepdev" value="'+esc(d.name)+'" data-size="'+(typeof d.size_mb==='number'?d.size_mb:0)+'" data-disk="'+esc(typeof d.id==='string'?d.id:'')+'"'+(i===0?' checked':'')+'> <span class="mono">'+esc(d.name)+'</span> <span class="small">'+(gb!==null?gb+t(' ГБ',' GB'):'')+(d.id?' · '+esc(d.id):'')+(lb.length?' · '+esc(lb.join(', ')):'')+'</span></label>';}).join('');
modal({title:t('Подготовить флешку?','Prepare the stick?'),body:'<p class="note warn" data-usbprep-warn>'+t('Всё, что есть на выбранной флешке, будет стёрто. На ней появятся два раздела: HSKIT (exFAT, 2–4 ГБ — аварийный комплект, читается на любом компьютере) и HSDATA (ext4, остальное место — журналы и запись состояния, устойчивее к обрыву питания). VPN при этом работает как обычно.','Everything on the chosen stick will be erased. It gets two partitions: HSKIT (exFAT, 2–4 GB - the recovery kit, readable on any computer) and HSDATA (ext4, the rest - the logs and the state recording, more robust against a power cut). VPN keeps working meanwhile.')+'</p>'+opts+
'<p class="small">'+t('Для подтверждения введите слово СТЕРЕТЬ (или ERASE):','To confirm type the word ERASE:')+'</p><input type="text" class="shtxt" data-usbprep-word autocomplete="off">',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Стереть и подготовить','Erase and prepare'),cls:'danger',fn:function(bg){
var dev=bg&&bg.querySelector('input[name=usbprepdev]:checked'),w=bg&&bg.querySelector('[data-usbprep-word]');
rpcCall('ownvpn',['action','version','name','text','size','disk'])('usb_prepare',0,dev?dev.value:'',w?String(w.value||'').trim():'',dev?(parseInt(dev.getAttribute('data-size'),10)||0):0,dev?(dev.getAttribute('data-disk')||''):'').then(function(r){
if(r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
if(!r||r.done!==true)failModal(t('Флешка не подготовлена','The stick was not prepared'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else toast(codeText(r.code));},
function(){failModal(t('Флешка не подготовлена','The stick was not prepared'),'AUTO-CONTROL-UNVERIFIED');});}}]});
}
function setVal(row){var x=SET_STATE[row.id];return x&&x.v!==undefined?x.v:setRead(row);}
function setPending(row){return row.save&&row.save.kind==='pending';}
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
function setGuardChip(id){
var s=(typeof ovSt==='function'&&ovSt())||{},m=s.mode,g=s.guard&&typeof s.guard==='object'?s.guard:null,a=' id="'+id+'"';
if(m==='on'&&g&&g.ok===true)return '<span class="chip ok"'+a+' data-fixed="on">'+t('всегда · подтверждено межсетевым экраном','always · confirmed by the firewall')+'</span>';
if(m==='on'&&g)return '<span class="chip warn"'+a+' data-fixed="missing">'+t('не подтверждено: таблица защиты модуля не найдена','not confirmed: the module guard table is not found')+'</span>';
if(m==='enabling'||m==='restoring')return '<span class="chip"'+a+' data-fixed="switching">'+(s.hold?t('переключается: сеть держит блокировка возврата','switching: the return block holds the network'):t('переключается: защита сейчас не подтверждена','switching: the protection is not confirmed now'))+'</span>';
if(m==='off')return '<span class="chip"'+a+' data-fixed="gl">'+t('VPN ведёт GL: защита по настройкам GL','GL runs VPN: protection as set in GL')+'</span>';
return '<span class="chip"'+a+' data-fixed="unknown">'+t('неизвестно: нет данных межсетевого экрана','unknown: no firewall data')+'</span>';
}
function setCodes(h){return String(h).replace(/VPN-OWN-\d{3}/g,function(k){return codeFull(k)||k;});}
function setHelpId(row){return 'sh-'+row.id;}
function setStateHTML(row,x){
return x.err?'<span class="tiny bad" data-setstate="err">'+codeFull(x.err)+'</span>':x.saving?'<span class="tiny mute" data-setstate="saving">'+t('сохраняется…','saving…')+'</span>':
x.dirty?'<span class="tiny warn" data-setstate="dirty">'+t('не сохранено','not saved')+' <button type="button" class="btn sm pri" data-act="setsave" data-id="'+row.id+'">'+t('Сохранить','Save')+'</button> <button type="button" class="btn sm ghost" data-act="setundo" data-id="'+row.id+'">'+t('Отменить','Undo')+'</button></span>':
x.saved?'<span class="tiny ok" data-setstate="saved">'+t('сохранено','saved')+(x.later?' — '+t('заработает при следующем включении режима','applies at the next start of the mode'):'')+'</span>'+(x.note?'<br><span class="tiny warn" data-setnote>'+codeFull(x.note)+'</span>':''):'';
}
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
'<div class="small mute shhelp"'+(HV.open[setHelpId(row)]?'':' hidden')+' data-help-of="'+row.id+'">'+setCodes(esc(hlp))+(row.topic?' <a href="#" data-act="help" data-h="'+esc(row.topic)+'" data-row-topic="'+esc(row.topic)+'">'+t('Подробнее в помощи','More in Help')+' ›</a>':'')+'</div><div data-stbox="'+row.id+'" data-sh="'+(pend||row.net?'':shSig(state))+'">'+state+'</div></div><div class="shset-r">'+setCtl(row)+'</div></div>';
}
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
function setVersionRow(){var v=VER();return '<div class="shset" data-row="version"><div class="shset-l"><label>'+t('Версия','Version')+'</label></div><div class="shset-r"><span class="chip"><span class="mono" data-pkg>'+esc(v.pkg)+'</span> · '+esc(designName())+' · <span class="mono">ui'+esc(String(HV_UI_MODULE).replace(/^dashboard/,''))+'</span></span></div></div>';}
var SSET_OWN=[['mode','Режим и мост','Mode and bridge'],['servers','Серверы и линии','Servers and lines'],['rules','Линии и правила','Lines and rules'],['stops','Остановки','Stops'],['journal','Журнал','Journal']];
var SSET_GL=[['auto','Режим и Auto','Mode and Auto'],['mode','Режим и мост','Mode and bridge'],['servers','Серверы и линии','Servers and lines'],['rules','Линии и правила','Lines and rules'],['stops','Остановки','Stops'],['journal','Журнал','Journal']];
var SSET_PROD=[['system','Система','System'],['tg','Уведомления в Telegram','Telegram notifications']];
function ssetGl(){return S0().src==='gl';}
function ssetList(){return (ssetGl()?SSET_GL:SSET_OWN).concat(SSET_PROD);}
function ssetCur(){var gl=ssetGl(),s=HV.sset||(gl?'auto':'mode');if(!gl&&s==='auto')s='mode';
var ok=ssetList().map(function(x){return x[0];});return ok.indexOf(s)>=0?s:ok[0];}
function ssetName(k){var r=SSET_OWN.concat(SSET_GL,SSET_PROD).filter(function(x){return x[0]===k;})[0];return r?t(r[1],r[2]):k;}
function ssetProd(k){return SSET_PROD.some(function(x){return x[0]===k;});}
function ssetBar(cur){
var gl=ssetGl(),grp=gl&&cur==='auto'?t('GL','GL'):t('Свой VPN','Own VPN');
var b=function(x){return '<button type="button" role="tab" data-act="sset" data-v="'+x[0]+'" aria-selected="'+(x[0]===cur)+'"'+(x[0]===cur?' aria-current="page"':'')+'>'+t(x[1],x[2])+(x[0]==='servers'||x[0]==='rules'?dirtyMark():'')+'</button>';};
var tabs=gl?'<span class="sublbl">'+t('GL','GL')+'</span>'+SSET_GL.slice(0,1).map(b).join('')+'<span class="subsep"></span><span class="sublbl" data-own-off>'+t('Свой VPN (выключен)','Own VPN (off)')+'</span>'+SSET_GL.slice(1).map(b).join(''):
'<span class="sublbl">'+esc(grp)+'</span>'+SSET_OWN.map(b).join('');
return '<p class="crumb shcrumb" data-crumb>'+t('Настройки','Settings')+' › '+(ssetProd(cur)?'':esc(grp)+' › ')+'<b>'+esc(ssetName(cur))+'</b></p>'+
'<div class="subtabs shsubtabs" role="tablist" aria-label="'+t('Разделы настроек','Settings sections')+'">'+tabs+
'<span class="subsep"></span><span class="sublbl">'+t('Продукт','Product')+'</span>'+SSET_PROD.map(b).join('')+'</div>';
}
function shFlashRo(){var f=((typeof ovSt==='function'&&ovSt())||{}).flash_ro;if(!f||typeof f!=='object')return '';
return '<p class="note bad small" role="alert" data-flash-ro="'+esc(String(f.why||''))+'">'+codeFull('VPN-OWN-388')+'<br><span class="tiny">'+
t('Флеш роутера только для чтения: сохранение настроек и правок серверов на этих страницах отклоняется (иначе оно молча пропало бы после перезагрузки); включение «Свой VPN» и возврат управления GL тоже отклоняются, пока флеш не исправлен. Модуль работает из памяти: Kill Switch и текущие туннели остаются.',
'The router flash is read-only: saving settings and server edits on these pages is refused (it would silently vanish at the reboot); enabling «Own VPN» and giving control back to GL are refused too until the flash is repaired. The module runs from memory: the Kill Switch and the current tunnels stay.')+'<br>'+codeFull('VPN-OWN-389')+'</span></p>';}
function ssetOffNote(){return shFlashRo()+(ssetGl()?'<p class="note small" data-own-off-note>'+t('«Свой VPN» сейчас выключен, VPN ведёт GL. Значения на этой странице можно менять и сохранять сейчас: модуль запишет их и возьмёт при следующем включении «Свой VPN» (после сохранения строка скажет «заработает при следующем включении режима»).',
'«Own VPN» is off now, GL runs VPN. The values on this page can be changed and saved now: the module stores them and takes them at the next start of «Own VPN» (after saving the row says «applies at the next start of the mode»).')+'</p>':'');}
function ssetIntro(){return '<p class="small mute">'+t('Сохраняются только по кнопке «Сохранить» у настройки. Сохранение никогда не включает Auto и не принимает условия.','A setting is saved only by its «Save» button. Saving never starts Auto and never accepts the terms.')+'</p>';}
function ssetRows(sec){return setRowsOf(sec).map(setRowHTML).join('');}
function ssetSec(sec,extra){var s=SETTINGS_SECTIONS.filter(function(x){return x[0]===sec;})[0];
return '<section class="card shsets" data-sec="'+sec+'"><h2>'+esc(t(s[1],s[2]))+'</h2>'+ssetRows(sec)+(extra||'')+'</section>';}
function ssetMode(){
var s=S0(),b=s.band||{},st=(typeof ovSt==='function'&&ovSt())||{};
var state='<section class="card" data-sv-state><h2>'+t('Состояние модуля','Module state')+'</h2><div class="shst">'+lampI(s.src==='none'?'n':b.lamp)+' <b>'+esc(b.title||'—')+'</b></div>'+
(b.code?'<div class="small mt5">'+codeFull(b.code)+'</div>':'')+(b.prot?'<div class="small mute mt5">'+esc(b.prot)+'</div>':'')+
'<dl class="kv small mt8"><dt>'+t('Режим','Mode')+'</dt><dd>'+esc(({on:t('включён: ведёт модуль','on: the module runs VPN'),off:t('выключен: ведёт GL','off: GL runs VPN'),enabling:t('включается','switching on'),restoring:t('возврат к GL','back to GL')})[st.mode]||st.mode||'—')+'</dd><dt>'+t('Последний код','Last code')+'</dt><dd>'+(codeOk(st.code)?codeFull(st.code):'—')+'</dd></dl>'+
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
function ssetAuto(){
return '<section class="card shsets" data-sec="auto"><h2>'+t('Режим','Mode')+'</h2>'+SETTINGS_TABLE.filter(function(r){return r.id==='mode';}).map(setRowHTML).join('')+
'<p class="small mute">'+t('Туннели ведёт GL, Auto переключает пару. Настройки «Своего VPN» (мост, остановки, серверы модуля) можно менять и сейчас; действуют они после переключения на «Свой VPN»: ','GL runs the tunnels, Auto switches the pair. The «Own VPN» settings (bridge, stops, module servers) can be changed now too; they act after switching to «Own VPN»: ')+
'<a href="#" data-act="sset" data-v="mode">'+t('Режим и мост','Mode and bridge')+'</a> · <a href="#" data-act="sset" data-v="stops">'+t('Остановки','Stops')+'</a> · <a href="#" data-act="sset" data-v="servers">'+t('Серверы и линии','Servers and lines')+'</a>.</p></section>'+
'<section class="card" data-auto-now><h2>Auto</h2><p class="small"><span class="chip" data-b="autochip"></span> <span data-b="autoplain"></span></p>'+(AUTO_RETIRED?autoRetiredHTML():'')+'</section>'+
'<section class="card" data-g="advisor"><div data-b="adv.card"></div></section>'+
'<section class="card shsets">'+secHTML('pair',{tag:false})+secHTML('rules',{tag:false})+secHTML('load',{tag:false})+'</section>';
}
function ssetSrv(view){
var host=shFlashRo()+'<div class="svhost" data-svhost="'+(view==='rules'?'rules':'srv')+'"><p class="small mute">'+t('Загружается…','Loading…')+'</p></div>';
if(!ssetGl())return host;
var gl='<section class="card"><h2>'+t('Серверы ведёт GL','GL runs the servers')+'</h2><p class="small mute">'+t('В режиме «GL» туннели и их серверы — это клиенты VPN в GL; Auto переключает пару. Ниже — копия «Своего VPN»: её можно готовить заранее, модуль возьмёт её при переключении на «Свой VPN».',
'In «GL» the tunnels and their servers are GL\'s VPN clients; Auto switches the pair. Below is the «Own VPN» copy: it can be prepared in advance, the module takes it when switched to «Own VPN».')+'</p></section>';
if(view==='rules')return gl+host;
return gl+tabSrv()+'<section class="card"><h2>'+t('Тест сбоя','Failure test')+hq('controlled-fault')+'</h2><div data-b="fault" class="tbox"></div><button class="btn sm" data-act="fault">'+t('Запустить тест сбоя','Run failure test')+'</button></section>'+
'<h2 class="mt21">'+t('Копия «Своего VPN»','The «Own VPN» copy')+'</h2>'+host;
}
var STOP_ROWS={};
function stopUnit(kind,unit){return unit==='s'||(unit===undefined&&['time','handshake','wan'].indexOf(kind)>=0)?t(' с',' s'):'';}
function stopVal(v,kind,unit){return Array.isArray(v)?v.join(' · ')+stopUnit(kind,unit):v&&typeof v==='object'?Object.keys(v).map(function(k){return k+' '+v[k];}).join(' · ')+stopUnit(kind,unit):v==null?'—':(typeof v==='boolean'?(v?t('да','yes'):t('нет','no')):String(v)+stopUnit(kind,unit));}
function stopGuard(id){return typeof OV_STOPS!=='undefined'&&OV_STOPS.some(function(r){return r[0]===id&&r[11]===true;});}
function stopRow(r){
var id=r[0],own=(((typeof ovSt==='function'&&ovSt())||{}).settings)||{},now=own.stops_now&&typeof own.stops_now==='object'?own.stops_now:{},
cur=Object.prototype.hasOwnProperty.call(now,id)?now[id]:own[id],live=SETTINGS_TABLE.filter(function(x){return x.read==='own.'+id&&x.save.kind==='ownvpn';})[0];
var key='stop_'+id,on=r[8]&&!r[9],row=STOP_ROWS[key]||{id:key,sec:'stops',label:[id,id],help:[r[6],r[7]],ctl:'toggle',def:true,read:'stop.'+id,save:{kind:'ownvpn',action:'stop:'+id},stop:id};
if(on)STOP_ROWS[key]=row;
var x=SET_STATE[key]||{},guard=r[11]===true;
var sw=r[9]?stopLock('safety',t('Всегда действует: правило защиты сети, не выключается никогда','Always in force: a network protection rule, never switched off'),'ok'):!r[8]?stopLock('always',t('Всегда действует: это правило не выключается','Always in force: this rule is not switched off')):
'<input class="tg" type="checkbox" role="switch" id="st-'+key+'" data-setrow="'+key+'" aria-label="'+esc(t(r[6],r[7]))+'"'+(setVal(row)?' checked':'')+'>'+(guard?'<div class="tiny warn" data-stop-guard>'+t('защита аккаунта','account protection')+'</div>':'');
var state=setStateHTML(row,x);
var chg=live?(live.sec===4?' <a href="#" class="small" data-act="setgo" data-sec="4" data-stop-live="'+esc(live.id)+'">'+t('изменить','change')+'</a>':' <a href="#" class="small" data-act="sset" data-v="mode" data-stop-live="'+esc(live.id)+'">'+t('изменить','change')+'</a>'):'';
var how=on||live?'<div class="small stophow" data-stop-how="'+esc(id)+'">'+esc(stopHow(r,on,live))+'</div>':'';
return '<tr data-row="'+key+'" data-stop="'+esc(id)+'"'+(on?'':' class="fixed"')+'><td data-l="'+esc(t('Правило: что делает','Rule: what it does'))+'">'+setCodes(esc(t(r[6],r[7])))+how+'<details class="evdev tiny"><summary>'+t('★ для разработчиков','★ for developers')+'</summary><span class="mono mute" data-stop-key>'+esc(id)+'</span></details><div data-stbox="'+key+'" data-sh="'+shSig(state)+'">'+state+'</div></td><td class="mono" data-l="'+esc(t('По умолчанию','Default'))+'">'+esc(stopVal(r[3],r[2],r[10]))+'</td>'+
'<td class="mono" data-l="'+esc(t('Сейчас','Now'))+'" data-stop-now="'+(cur===undefined?'default':'set')+'">'+esc(cur===undefined?t('по умолчанию','default'):stopVal(cur,r[2],r[10]))+chg+'</td><td data-l="'+esc(t('Вкл','On'))+'">'+sw+'</td><td class="small" data-l="'+esc(t('Код','Code'))+'">'+codeFull(r[4])+'</td></tr>';
}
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
function ssetJournal(){
return shEventsCard('d')+'<section class="card"><div data-b="sh.trans"></div></section>'+
'<section class="card">'+more('dDec','<b>'+t('Журнал решений: уровни и ускорение','Decision log: levels and boost')+'</b>','<p class="small"><a href="#" data-act="decisions">'+t('Открыть','Open')+'</a></p>')+
'<p class="small"><button type="button" class="btn sm" data-act="page" data-p="log">'+t('Весь журнал продукта →','The whole product log →')+'</button></p></section>';
}
var EXPERT_SECS=['adv','xdet','speed'];
function ssetSystem(){
return '<section class="card shsets" data-sec="7"><h2>'+t('Язык, тема, вид, версия','Language, theme, view, version')+'</h2>'+ssetRows(7)+setVersionRow()+setWearRow()+'</section>'+
'<section class="card shsets">'+secHTML('history',{tag:false})+secHTML('system',{tag:false})+secHTML('about',{tag:false})+'</section>'+
'<section class="card shsets"><details class="shfold" data-open="fold-expert"'+(HV.open['fold-expert']?' open':'')+'><summary><b>'+t('Экспертные настройки продукта','Expert settings of the product')+' ('+EXPERT_SECS.length+')</b> — '+t('автоподстройка, детектор и датчики, тест скорости','auto-adaptation, detector and sensors, speed test')+'</summary>'+
(ssetGl()?'':'<p class="note small" data-expert-own>'+t('Эти разделы относятся к Auto (режим «GL»): автоподстройка, детектор и датчики, тест скорости. Сейчас VPN ведёт «Свой VPN», поэтому их данные пустые («нет данных») — это не ошибка. Правила «Своего VPN» — «Настройки › Свой VPN › Остановки».',
'These sections belong to Auto (the «GL» mode): auto-adaptation, detector and sensors, speed test. «Own VPN» runs the VPN now, so their data are empty («no data») - this is not a fault. The rules of «Own VPN» are in Settings › Own VPN › Stops.')+'</p>')+
EXPERT_SECS.map(function(id){return secHTML(id,{tag:false});}).join('')+'<p>'+vpnAddBtn()+' <button type="button" class="btn sm" data-act="restore">'+t('Вернуть как было','Restore as it was')+'</button></p></details>'+
(ssetGl()?'':'<details class="shfold" data-open="fold-auto"'+(HV.open['fold-auto']?' open':'')+'><summary><b>'+t('Настройки Auto (режим «GL»)','Auto settings (the «GL» mode)')+' (3)</b> — '+t('пара, правила переключения, нагрузка; действуют после переключения на «GL», кроме общих: перезагрузка при зависании роутера, лимит сессий аккаунта, политика возврата и её защитное время действуют и в «Свой VPN»','the pair, the switching rules, the load; they act after switching to «GL», except the shared ones: the reboot on a router hang, the account session limit, the return policy and its guard time act in «Own VPN» too')+'</summary>'+
'<div data-g="advisor"><div data-b="adv.card"></div></div>'+secHTML('pair',{tag:false})+secHTML('rules',{tag:false})+secHTML('load',{tag:false})+'</details>')+
'<details class="shfold" data-open="fold-exp"'+(HV.open['fold-exp']?' open':'')+'><summary><b>'+t('Экспериментальные настройки','Experimental settings')+' ('+XS_FOLDED+')</b> — '+t('не используются','not in use')+'</summary>'+(HV.open['fold-exp']?expHost():'<div data-exp-later></div>')+'</details></section>';
}
function vpnAddBtn(){return ssetGl()?'<button type="button" class="btn sm" data-act="vpnadd">'+t('Добавить VPN-канал','Add a VPN channel')+'</button>':
'<button type="button" class="btn sm" data-act="sset" data-v="servers" data-vpnadd-own>'+t('Добавить VPN: файлы на «Серверы и линии» →','Add VPN: files on «Servers and lines» →')+'</button>';}
function ssetTg(){return '<section class="card shsets" data-sec="6">'+ssetRows(6)+secHTML('tg',{tag:false})+'</section>';}
function pageSettings(){
var cur=ssetCur(),body={mode:ssetMode,auto:ssetAuto,servers:function(){return ssetSrv('srv');},rules:function(){return ssetSrv('rules');},stops:ssetStops,journal:ssetJournal,system:ssetSystem,tg:ssetTg}[cur]();
return '<div data-b="sh.nodata"></div>'+screenTitle('Настройки','Settings')+'<h1 tabindex="-1" class="vh">'+t('Настройки','Settings')+' — '+esc(ssetName(cur))+'</h1>'+ssetBar(cur)+
(cur==='servers'||cur==='rules'||cur==='journal'?'':ssetIntro())+'<div class="ssetbody" data-sset="'+cur+'">'+body+'</div>';
}
function pageServers(){HV.page='settings';if(HV.sset!=='rules')HV.sset='servers';return pageSettings();}
var OV_LANE_CHAR={get:function(set){var m=/^dst_net(\d{1,9})$/.exec(set||'');if(!m)return null;var w=String(((HV.inv||{}).settings||{}).lanes_character||'').split(/\s+/).filter(Boolean),f=w.filter(function(x){return x.split(':')[0]===m[1];})[0];return f?f.split(':')[1]:'normal';},
save:function(set,ch){var m=/^dst_net(\d{1,9})$/.exec(set||''),s=(HV.inv||{}).settings||{};if(!m||['stable','normal','fast'].indexOf(ch)<0)return Promise.resolve({done:false,code:'SETUP-RANGE'});
var w=String(s.lanes_character||'').split(/\s+/).filter(function(x){return x&&x.split(':')[0]!==m[1];});if(ch!=='normal')w.push(m[1]+':'+ch);if(w.length>8)return Promise.resolve({done:false,code:'SETUP-RANGE'});
var v=w.join(' ');return rpcCall('setup_response',['metric','lanes_character'])(s.response_metric||'icmp-1.1.1.1',v).then(function(r){if(r&&r.saved===true){s.lanes_character=v;return {done:true};}return {done:false,code:(r&&codeOk(r.code)&&r.code)||'SETUP-SAVE-UNCONFIRMED'};});}};
function svHooks(){var title=t('Серверы и линии','Servers and lines');
return {row:errorRow,title:codeTitle,num:codeNum,status:ovSt,laneChar:OV_LANE_CHAR,onView:function(v){HV.sset=v==='rules'?'rules':'servers';setHash();render();},
laneAddr:function(set,done){lazyMod(OVM).then(function(m){if(m.laneOpen)m.laneOpen(set,done);else toast(t('Окна адресов полосы в этой версии страницы нет.','This version of the page has no lane address window.'));},function(){OVM.p=0;failModal(title,'UI-HELP-LOAD-FAILED');});}};}
function svMount(){var el=HV.root&&$('[data-svhost]',HV.root);if(!el)return;var v=el.getAttribute('data-svhost');
lazyMod(OSM).then(function(m){OSM.m=m;if(!el.isConnected)return;if(typeof m.mount==='function'){var pr=m.mount(el,HV,svHooks(),v);
var dl=typeof window!=='undefined'&&window.HV_SVDLG;if(dl&&m._t)Promise.resolve(pr).then(function(){setTimeout(function(){try{m._t.run(dl.a,dl.d);}catch(e){}},300);});}
else el.innerHTML='<p class="small bad">'+t('Страница серверов этой версии не встраивается.','The servers page of this version cannot be embedded.')+'</p>';},
function(){OSM.p=0;el.innerHTML='<p class="small bad">'+codeFull('UI-HELP-LOAD-FAILED')+'</p>';});}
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
if(x.bad){x.err='SETUP-RANGE';x.dirty=false;}
setRepaintRow(row);return true;}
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
function setCall(row,v){
var k=row.save.kind;
if(k==='ownvpn'&&row.net){var nn=netOf(row),nv={vpn:0,direct:1,block:2}[v];if(!nn||nv===undefined)return null;
return v==='direct'?['ownvpn',['action','version','ack'],['net:'+nn.dev,nv,'risk']]:['ownvpn',['action','version'],['net:'+nn.dev,nv]];}
if(k==='ownvpn')return setRisk(row,v)?['ownvpn',['action','version','ack'],[row.save.action,row.ctl==='toggle'?(v?1:0):Number(v),'risk']]:
['ownvpn',['action','version'],[row.save.action,row.ctl==='toggle'?(v?1:0):Number(v)]];
if(k==='detector'){var o={};o[row.save.key]=row.ctl==='toggle'?!!v:v;return ['setup_detector',[row.save.key],[o[row.save.key]]];}
if(k==='response'){var ps=(HV.inv||{}).settings||{};return ['setup_response',['metric',row.save.key],[ps.response_metric||'icmp-1.1.1.1',row.ctl==='toggle'?!!v:Number(v)]];}
if(k==='recovery'){var d=Object.assign({},draftFromInventory());d[row.save.field]=v;var a=recoveryArgs(d);var ks=Object.keys(a);return ['setup_recovery',ks,ks.map(function(x){return a[x];})];}
return null;
}
function setRisk(row,v){
var a=row.save&&row.save.action||'';
if(row.stop&&v===false&&stopGuard(row.stop))return 'rule';
if(row.id==='stop_master'&&v===false)return 'master';
if(row.net&&v==='direct')return 'direct';
if(a==='set:ovpn_login_pace'&&Number(v)>6)return 'pace';
if((a==='set:ovpn_login_gap'||a==='set:ovpn_unclean_pause')&&Number(v)===0)return 'gap';
return null;
}
function setRiskAsk(row,kind,go){
if(kind==='direct'){var n=netOf(row);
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
x.saving=true;x.later=false;var sent=x.v;setRepaintRow(row);
return rpcCall(c[0],c[1]).apply(null,c[2]).then(function(r){x.saving=false;
var ok=r&&(r.saved===true||r.done===true);
if(c[0]==='ownvpn'&&r&&r.status&&typeof r.status==='object'&&typeof ovTake==='function')ovTake(r.status);
if(!ok){x.err=(r&&codeOk(r.code)&&r.code)||'SETUP-SAVE-UNCONFIRMED';}
else{x.saved=true;x.dirty=false;x.err=null;x.later=c[0]==='ownvpn'&&r.applies==='next';x.note=r&&codeOk(r.note)?r.note:null;
if(row.save.kind!=='ownvpn'){var s=(HV.inv||{}).settings;if(s&&(row.save.kind==='detector'||row.save.kind==='response'))s[row.save.key]=x.v;if(row.save.kind==='recovery'){D()[row.save.field]=x.v;var rk={returnPolicy:'recovery_return_policy',stab:'recovery_primary_stable',priorityMember:'recovery_priority_member'}[row.save.field];if(s&&rk)s[rk]=x.v;}
var so=row.save.own&&typeof ovSt==='function'&&ovSt();if(so){so.settings=Object.assign({},so.settings||{});so.settings[row.save.own]=row.ctl==='toggle'?(x.v?'on':'off'):x.v;}}
if(row.save.kind==='ownvpn'&&typeof ovSt==='function'){var st=ovSt();if(st){st.settings=Object.assign({},st.settings||{});
if(row.net){var nn2=netOf(row);if(nn2){var nm=Object.assign({},st.settings.net_mode||{});nm[nn2.dev]=x.v;st.settings.net_mode=nm;nn2.mode=x.v;}}
else if(row.save.action.indexOf('stop:')===0){var cf=Object.assign({master:'on',rules:{}},st.settings.stops||{});cf.rules=Object.assign({},cf.rules||{});var k3=row.save.action.slice(5);
if(k3==='master')cf.master=x.v?'on':'off';else cf.rules[k3]=!!x.v;st.settings.stops=cf;}
else st.settings[row.save.action.slice(4)]=row.ctl==='toggle'?(row.id==='bridge'?(x.v?'on':'off'):!!x.v):x.v;}}
if(String(x.v)===String(sent))delete x.v;else{x.saved=false;x.dirty=true;}}
setRepaintRow(row);return ok;},function(){x.saving=false;x.err='SETUP-SAVE-UNCONFIRMED';setRepaintRow(row);return false;});}
function setUndo(id){delete SET_STATE[id];var row=setRow(id);if(row)setRepaintRow(row,true);}
function pageLog(){
return '<div data-b="sh.nodata"></div>'+screenTitle('Журнал','Log')+'<div class="row sb"><h1 tabindex="-1">'+t('Журнал','Log')+'</h1><button class="btn sm" data-act="incident">'+t('Отчёт для печати','Printable report')+'</button></div>'+
shEventsCard('d')+(S0().src==='gl'?'<section class="card">'+
more('aLat','<b>'+t('График отклика за 6 часов','Response chart, 6 hours')+'</b>','<div data-lazy="lat">'+(HV.open.aLat?latencyChart():'')+'</div>')+
more('aSw','<b>'+t('Время каждого переключения','Timing of each switch')+'</b>','<div data-lazy="sw">'+(HV.open.aSw?switchTimesTable():'')+'</div>')+
more('aRec','<b>'+t('Время восстановления: медиана, P95, максимум','Recovery time: median, P95, maximum')+'</b>','<div data-lazy="rec">'+(HV.open.aRec?recStatsHTML():'')+'</div>')+
more('aTr','<b>'+t('Трафик за месяц','Monthly traffic')+'</b>','<div data-lazy="tr">'+(HV.open.aTr?trafficChart():'')+'</div>')+
'<p><button class="btn sm" data-act="lanes" data-v="s">'+t('Многополосный режим','Multi-lane mode')+'</button></p>'+more('dLive','<b>'+t('Живой журнал (эксперт)','Live log (expert)')+'</b>','<div data-b="live"></div>')+'</section>':'<section class="card"><div data-b="sh.trans"></div></section>')+
'<section class="card">'+more('dBoot','<b>'+t('Загрузка по секундам','Boot by seconds')+'</b>'+hq('boot-timeline'),'<div data-lazy="boot">'+(HV.open.dBoot?bootTL():'')+'</div>')+more('dDec','<b>'+t('Журнал решений: уровни и ускорение','Decision log: levels and boost')+'</b>','<p class="small"><a href="#" data-act="decisions">'+t('Открыть','Open')+'</a></p>')+'</section>';
}
function pageHelp(){
return '<div data-b="sh.nodata"></div>'+screenTitle('Помощь','Help')+'<section class="card"><h1 tabindex="-1">'+t('Помощь','Help')+'</h1><p class="small">'+t('Темы помощи, коды ошибок с цифровым кодом и расшифровкой, промпты для ИИ и обучение на 5 минут.','Help topics, error codes with the numeric code and the decoding, AI prompts and a 5-minute training.')+'</p>'+
'<p><button type="button" class="btn pri" data-act="helpall">'+t('Открыть помощь и поиск','Open help and search')+'</button> <button type="button" class="btn sm" data-act="learn">🎓 '+t('Пройти обучение (5 минут)','Take the training (5 minutes)')+'</button> <button type="button" class="btn sm" data-act="rewiz">'+t('Мастер первого запуска','First-run wizard')+'</button></p></section>'+
'<section class="card">'+helpSecHTML([t('Помощь, коды и обучение','Help, codes and training'),t('промпты для ИИ · коды · обучение 5 минут','AI prompts · codes · 5-minute training')],codesPanelHTML()+'<div class="row mt8">'+lanHelperHTML()+' <button class="btn sm" data-act="advtour" data-i="0">🎓 '+t('Как работает автоподстройка (5 шагов)','How auto-adaptation works (5 steps)')+'</button></div>')+'</section>';
}
function pageMain(){return ({home:pageHome,servers:pageServers,settings:pageSettings,log:pageLog,help:pageHelp,exp:pageSettings}[HV.page]||pageHome)();}
function ovHoldRelease(){
if(OVS.holdBusy)return;
modal({title:t('Снять блокировку?','Remove the block?'),body:'<p>'+t('VPN GL ещё не подтверждён. Если снять блокировку, сеть пойдёт в интернет так, как настроен GL — возможно, мимо VPN.','GL\'s VPN is not confirmed yet. Without the block the network goes to the internet as GL is set up - possibly outside the VPN.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Снять блокировку','Remove the block'),cls:'danger',fn:function(){
if(OVS.holdBusy)return;OVS.holdBusy=true;
rpcCall('ownvpn',['action','version'])('hold_release',0).then(function(r){OVS.holdBusy=false;if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
var gone=r&&r.code==='VPN-OWN-015'&&r.status&&typeof r.status==='object'&&r.status.mode==='off';
if(!r||(r.done!==true&&!gone))failModal(t('Блокировка не снята','The block was not removed'),(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');else toast(codeText('VPN-OWN-231'));paintLive();},
function(){OVS.holdBusy=false;failModal(t('Блокировка не снята','The block was not removed'),'AUTO-CONTROL-UNVERIFIED');});}}]});
}
function settingsAllHTML(){var keep=HV.sset,out=ssetList().map(function(x){HV.sset=x[0];return pageSettings();}).join('');HV.sset=keep;return out;}
var SSET_OF_SEC={'own-mode':'mode','own-servers':'servers','own-rules':'rules','own-stops':'stops','own-journal':'journal','sec-tg':'tg','sec-history':'system','sec-system':'system','sec-about':'system','sec-adv':'system','sec-xdet':'system','sec-speed':'system'};
function ssetOpen(key){
if(key==='sec-pair'||key==='sec-rules'||key==='sec-load'){if(S0().src==='gl')HV.sset='auto';else{HV.sset='system';HV.open['fold-auto']=true;}return;}
if(SSET_OF_SEC[key]){HV.sset=SSET_OF_SEC[key];if(['sec-adv','sec-xdet','sec-speed'].indexOf(key)>=0)HV.open['fold-expert']=true;}
}

var NEWS={v:null,n:null,busy:false,fail:false,asked:false,t:0,i:0,paused:false,panel:false,gone:{},chk:false,ack:false,timer:0};
var NEWS_KEY='homensai-vpn-news-hidden';
var NEWS_KIND={work:['В РАБОТЕ','IN PROGRESS','warn'],ready:['ГОТОВО','READY','ok'],important:['ВАЖНО','IMPORTANT','bad'],info:['ИНФО','INFO','acc']};
var NEWS_WHY={'no-vpn':['нет живого VPN — запрос не отправлялся','no live VPN - nothing was sent'],net:['сеть через VPN не ответила','the network through the VPN did not answer'],
size:['файл больше 32 КБ','the file is over 32 KB'],format:['файл не прошёл проверку','the file failed the check'],http:['GitHub ответил ошибкой','GitHub answered with an error']};
function newsArr(x){return Array.isArray(x)?x:[];}
function newsHidden(){try{var x=JSON.parse(store.get(NEWS_KEY,'[]'));return Array.isArray(x)?x.filter(function(s){return typeof s==='string';}):[];}catch(e){return [];}}
function newsHide(id){var l=newsHidden().filter(function(x){return x!==id;});l.push(id);store.set(NEWS_KEY,JSON.stringify(l.slice(-50)));}
function newsItems(){var v=NEWS.v,h=newsHidden();if(!v||v.on!==true)return [];
return newsArr(v.items).filter(function(x){return x&&typeof x==='object'&&NEWS_KIND[x.kind]&&typeof x.id==='string'&&!NEWS.gone[x.id]&&(x.kind==='important'||h.indexOf(x.id)<0);});}
function newsText(x){var tx=x&&x.text&&typeof x.text==='object'?x.text:{};var ru=typeof tx.ru==='string'?tx.ru:'',en=typeof tx.en==='string'?tx.en:'';return t(ru||en,en||ru);}
function newsShort(v){var m=/-(\d{1,5})$/.exec(String(v||''));return m?'-'+m[1]:String(v||'');}
function newsUpd(){var v=NEWS.v;return v&&v.on===true&&v.update&&typeof v.update==='object'&&typeof v.update.version==='string'?v.update:null;}
function newsLink(u){return typeof u==='string'&&/^https:\/\/(github\.com\/HomenSAI|homensai\.github\.io)(\/[A-Za-z0-9._~\/#?=&+-]*)?$/.test(u)&&u.indexOf('..')<0?u:'';}
function newsPad(n){return (n<10?'0':'')+n;}
function newsWhen(iso){var d=new Date(typeof iso==='string'?iso:NaN);return isNaN(d.getTime())?'—':newsPad(d.getDate())+'.'+newsPad(d.getMonth()+1)+' '+newsPad(d.getHours())+':'+newsPad(d.getMinutes());}
function newsHM(sec){var d=new Date(sec*1000);return isNaN(d.getTime())?'—':newsPad(d.getHours())+':'+newsPad(d.getMinutes());}
function newsMQ(q){try{return typeof window.matchMedia==='function'&&window.matchMedia(q).matches;}catch(e){return false;}}
function newsMode(){if(newsMQ('(max-width: 640px)'))return 'phone';if(NEWS.paused||newsMQ('(prefers-reduced-motion: reduce)'))return 'still';return 'run';}
function newsPoll(){var s=(typeof ovSt==='function'&&ovSt())||{},b=s.news&&typeof s.news==='object'?s.news:null;
if(!b||NEWS.busy||(NEWS.fail&&Date.now()-NEWS.t<60000))return;
if(b.on!==true){if(NEWS.v&&NEWS.v.on!==false)NEWS.v={on:false,items:[]};return;}
if(b.due===true&&!NEWS.asked){NEWS.asked=true;newsCheck('page');return;}
if(NEWS.n!==b.n||(Date.now()-NEWS.t>1800000))newsGet();}
function newsTake(v){var ok=!!v&&typeof v==='object'&&!Array.isArray(v);if(ok){NEWS.v=v;NEWS.n=v.n;}NEWS.fail=!ok;NEWS.t=Date.now()||1;}
function newsGet(){NEWS.busy=true;
var done=function(r){NEWS.busy=false;newsTake(r&&r.news);newsTimer();if(typeof paintLive==='function')paintLive();};
try{rpcCall('ownvpn_view',['action'])('news_get').then(done,function(){done(null);});}catch(e){done(null);}}
function newsCheck(by){if(NEWS.chk)return;NEWS.chk=true;
var done=function(r){NEWS.chk=false;if(r&&r.news)newsTake(r.news);
if(by==='owner'){if(r&&r.done===true)toast(t('Проверка запущена — ответ через VPN появится здесь','The check started - the answer through the VPN appears here'));
else if(r&&r.why==='rate')toast(t('Слишком часто: повторите через ','Too often: try again in ')+(Number(r.wait)||60)+t(' с',' s'));
else if(r&&r.why==='running')toast(t('Проверка уже идёт','A check is already running'));
else if(r&&r.why==='off')toast(t('Новости выключены в настройках','The news are off in the settings'));
else toast(t('Проверку не удалось запустить','The check could not start'));}
if(typeof paintLive==='function')paintLive();};
try{rpcCall('ownvpn',['action','by'])('news_check',by).then(done,function(){done(null);});}catch(e){done(null);}}
function newsTimer(){if(NEWS.timer)return;NEWS.timer=setTimeout(function(){NEWS.timer=0;var n=newsItems().length;
if(n>1&&!NEWS.paused&&newsMode()!=='run'){NEWS.i=(NEWS.i+1)%n;if(typeof paintLive==='function')paintLive();}if(n>0)newsTimer();},8000)||0;}
function newsPill(x,small){var k=NEWS_KIND[x.kind];return '<span class="hvn-pill '+k[2]+(small?' sm':'')+'" data-kind="'+esc(x.kind)+'">'+esc(t(k[0],k[1]))+'</span>';}
function newsDur(chars){var s=Math.ceil((chars*7+900)/40/10)*10;return Math.max(20,Math.min(120,s));}
function newsBtn(n,label,title,extra){return '<button type="button" class="hvn-ico" data-act="news" data-n="'+n+'" title="'+esc(title)+'" aria-label="'+esc(title)+'"'+(extra||'')+'>'+label+'</button>';}
function newsLineHTML(){
newsPoll();
var items=newsItems(),n=items.length;if(!n)return '';
if(NEWS.i>=n)NEWS.i=0;
var cur=items[NEWS.i],mode=newsMode(),up=newsUpd();
var act=cur.kind==='ready'&&up&&cur.version===up.version?'<button type="button" class="hvn-act" data-act="news" data-n="upd">'+esc(t('Обновить до ','Update to ')+newsShort(up.version))+'</button>':'';
var cnt='<span class="hvn-cnt" data-news-count>'+(NEWS.i+1)+' / '+n+'</span>';
var lane;
if(mode==='run'){var order=items.slice(NEWS.i).concat(items.slice(0,NEWS.i)),chars=0;
var run=order.map(function(x,k){var s=newsText(x);chars+=s.length+4;return (k?'<span class="hvn-sep" aria-hidden="true">◆</span>'+newsPill(x,true)+' ':'')+(x.kind==='ready'?'<b>'+esc(s)+'</b>':esc(s));}).join('');
lane='<div class="hvn-lane run"><span class="hvn-run hvn-d'+newsDur(chars)+'">'+run+'</span></div>';}
else lane='<div class="hvn-lane"><span class="hvn-one" aria-live="polite">'+(cur.kind==='ready'?'<b>'+esc(newsText(cur))+'</b>':esc(newsText(cur)))+'</span></div>';
var tools=(mode==='phone'?newsBtn('prev','‹',t('Предыдущая новость','Previous news'))+newsBtn('next','›',t('Следующая новость','Next news'))+
newsBtn('panel','☰',t('Все новости','All news'),' aria-expanded="'+NEWS.panel+'"'):
newsBtn('pause',NEWS.paused?'▶':'❚❚',NEWS.paused?t('Продолжить','Resume'):t('Пауза','Pause'),' aria-pressed="'+NEWS.paused+'"')+newsBtn('panel','☰',t('Все новости','All news'),' aria-expanded="'+NEWS.panel+'"'))+
newsBtn('close','✕',cur.kind==='important'?t('Скрыть до следующего открытия страницы','Hide until the next page open'):t('Скрыть эту новость','Hide this news'));
var line=mode==='phone'?'<div class="hvn phone'+(NEWS.paused?' paused':'')+'" role="region" aria-label="'+esc(t('Новости и обновления','News and updates'))+'" data-news-mode="phone">'+newsPill(cur)+cnt+'<span class="fx1"></span>'+tools+lane+act+'</div>':
'<div class="hvn'+(NEWS.paused?' paused':'')+'" role="region" aria-label="'+esc(t('Новости и обновления','News and updates'))+'" data-news-mode="'+mode+'">'+newsPill(cur)+lane+act+cnt+tools+'</div>';
return line+(NEWS.panel?newsPanelHTML():'');
}
function newsPanelHTML(){var v=NEWS.v||{},items=newsArr(v.items),up=newsUpd();
var via=v.via==='gl'?t('через VPN GL','through GL\'s VPN'):t('через VPN','through the VPN');
var head='<h3>'+t('Новости и обновления','News and updates')+' <span class="tiny mute" data-news-checked>· '+(typeof v.t==='number'?t('проверено ','checked ')+newsHM(v.t)+' '+via:t('ещё не проверено','not checked yet'))+
' · '+t('источник GitHub ','source GitHub ')+'<span class="mono">'+esc(String(v.src||''))+'</span></span></h3>';
var fail=v.why&&NEWS_WHY[v.why]?'<p class="small" data-news-why="'+esc(v.why)+'">'+codeFull('VPN-OWN-496')+' — '+esc(t(NEWS_WHY[v.why][0],NEWS_WHY[v.why][1]))+(typeof v['try']==='number'?' ('+newsHM(v['try'])+')':'')+'</p>':'';
var rows=items.filter(function(x){return x&&NEWS_KIND[x.kind];}).map(function(x){var l=newsLink(x.link);
var right=x.kind==='ready'&&up&&x.version===up.version?'<button type="button" class="hvn-act" data-act="news" data-n="upd">'+t('Обновить','Update')+'</button>':l?'<a class="hvn-more" href="'+esc(l)+'" target="_blank" rel="noopener noreferrer">'+t('подробнее ›','more ›')+'</a>':'';
return '<div class="hvn-row" data-news-id="'+esc(x.id)+'">'+newsPill(x)+'<span class="tiny mute">'+esc(newsWhen(x.date))+'</span><span>'+(x.version?'<b>'+esc(newsShort(x.version))+'</b> — ':'')+esc(newsText(x))+'</span>'+right+'</div>';}).join('');
var dis=NEWS.chk||v.running===true||(Number(v.wait)>0);
return '<section class="card hvn-panel" data-news-panel>'+head+fail+(rows||'<p class="small mute">'+t('Новостей нет.','No news.')+'</p>')+
'<p class="mt8"><button type="button" class="btn sm" data-act="news" data-n="check"'+(dis?' disabled':'')+'>↻ '+t('Проверить сейчас','Check now')+'</button>'+
(v.running===true?' <span class="tiny mute">'+t('проверка идёт…','checking…')+'</span>':'')+'</p></section>';}
function newsUpdateHTML(up){var ch=up.channel==='alpha'?t('альфа (тестовые версии)','alpha (test versions)'):t('стабильный','stable');
var text=newsText(up),l=newsLink(up.link),sha=typeof up.sha256==='string'&&/^[0-9a-f]{64}$/.test(up.sha256)?up.sha256:'',signed=typeof up.sig==='string'&&up.sig!=='';
return '<dl class="kv small"><dt>'+t('Версия','Version')+'</dt><dd class="mono" data-upd-version>'+esc(up.version)+'</dd><dt>'+t('Канал','Channel')+'</dt><dd>'+esc(ch)+'</dd>'+
'<dt>'+t('Установлена','Installed')+'</dt><dd class="mono">'+esc(String((NEWS.v||{}).installed||'—'))+'</dd><dt>'+t('Дата','Date')+'</dt><dd>'+esc(String(up.date||'—'))+'</dd>'+
'<dt>SHA-256</dt><dd class="mono" data-upd-sha>'+(sha?esc(sha):t('не указан','not given'))+'</dd>'+
'<dt>'+t('Подпись','Signature')+'</dt><dd data-upd-sig="'+(signed?'unverified':'none')+'">'+(signed?t('есть, но не проверена: ключа проверки в этой версии нет','present but not verified: this version has no key to check it'):t('отсутствует: ключи подписи ещё не выпущены','missing: the signing keys are not issued yet'))+'</dd></dl>'+
(text?'<p><b>'+t('Что изменилось','What changed')+':</b> '+esc(text)+'</p>':'')+
'<p class="note warn small" data-upd-risk>'+t('Пакет не подписан ключом владельца: страница не может доказать, что файл по ссылке — подлинный. Ничего не устанавливается само. Перед установкой сверьте SHA-256 файла, сохраните резервную копию настроек; совместимость прошивки, место и копия проверяются при установке как обычно.',
'The package is not signed with the owner\'s key: the page cannot prove the file behind the link is genuine. Nothing is installed by itself. Before installing compare the SHA-256 of the file and keep a backup of the settings; the firmware compatibility, the free room and the backup are checked at the install as usual.')+'</p>'+
'<label class="small"><input type="checkbox" data-act="news" data-n="ack"'+(NEWS.ack?' checked':'')+'> '+t('Я понимаю риски','I understand the risks')+'</label>'+
'<p class="mt8"><a class="btn sm" data-news-link data-act="news" data-n="link" target="_blank" rel="noopener noreferrer"'+(NEWS.ack&&l?' href="'+esc(l)+'"':' aria-disabled="true"')+'>'+t('Открыть страницу выпуска','Open the release page')+'</a></p>';}
function newsUpdate(){var up=newsUpd();if(!up)return;NEWS.ack=false;
modal({title:t('Обновление','Update')+' · '+esc(newsShort(up.version)),body:'<div data-news-upd>'+newsUpdateHTML(up)+'</div>',buttons:[{t:t('Закрыть','Close')}]});}
function newsAck(on){NEWS.ack=!!on;var up=newsUpd(),l=up&&newsLink(up.link),a=HV.root&&$('[data-news-link]',HV.root);if(!a)return;
if(NEWS.ack&&l){a.setAttribute('href',l);a.removeAttribute('aria-disabled');}else{a.removeAttribute('href');a.setAttribute('aria-disabled','true');}}
function newsAct(a,e){var n=a.getAttribute('data-n'),items=newsItems(),cur=items[NEWS.i];
if(n==='ack'){newsAck(a.checked);return;}
if(n==='link'){if(a.getAttribute('aria-disabled')==='true'&&e&&e.preventDefault)e.preventDefault();return;}
if(e&&e.preventDefault)e.preventDefault();
if(n==='pause')NEWS.paused=!NEWS.paused;
else if(n==='panel')NEWS.panel=!NEWS.panel;
else if(n==='prev'&&items.length)NEWS.i=(NEWS.i-1+items.length)%items.length;
else if(n==='next'&&items.length)NEWS.i=(NEWS.i+1)%items.length;
else if(n==='close'&&cur){if(cur.kind==='important')NEWS.gone[cur.id]=true;else newsHide(cur.id);NEWS.i=0;}
else if(n==='check'){newsCheck('owner');return;}
else if(n==='upd'){newsUpdate();return;}
if(typeof paintLive==='function')paintLive();}
B['news.line']=newsLineHTML;

var LH_KEY='homensai-vpn-lanes-view',LH_VIEWS=[['table','Таблица','Table'],['tiles','Плитки','Tiles'],['map','Карта','Map']];
var LH={busy:false};
function lhView(){var v=store.get(LH_KEY,'tiles');return v==='table'||v==='map'?v:'tiles';}
function lhPl(n,a,b,d,e1,e2){if(locale==='en')return n+' '+(n===1?e1:e2);var m=n%10,h=n%100;return n+' '+(m===1&&h!==11?a:m>=2&&m<=4&&(h<10||h>=20)?b:d);}
var LH_ST={ok:['несёт','carries','ok','g'],sw:['переключается','switching','warn','y'],dead:['все мертвы — блокировка','all dead — blocked','bad','r'],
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
if(l.code)return codeFull(l.code);
if(l.st==='none')return t('модуль ещё не прислал проверку этой полосы','the module has not reported a check of this lane yet');
return '';}
function lhPct(l){return l.count?Math.round(100*l.working/l.count):0;}
function lhMeter(l){if(!l.count||l.st==='off')return '';var p=lhPct(l);return '<span class="lhmeter '+(p>=50?'ok':p>0?'warn':'bad')+'" role="img" aria-label="'+esc(lhSrvN(l))+'"><i data-pct="'+p+'"></i></span>';}
function lhShort(v){var s=String(v||'');return /^[0-9.:]+$/.test(s)||s.indexOf('.')<0?s:s.split('.')[0];}
function lhSrvShort(v){return v?'<span title="'+esc(v)+'">'+esc(lhShort(v))+'</span>':'—';}
function lhCC(l){return l.cc?'<span class="lhcc mono">'+esc(String(l.cc).toUpperCase())+'</span> ':'';}
function lhProto(l,short){return l.proto?(short?(l.proto==='WireGuard'?'WG':'OVPN'):l.proto):'—';}
function lhBtns(l){
var go='<button type="button" class="btn sm" data-act="lhgo" data-l="'+esc(l.id)+'" title="'+esc(t('Смена сервера полосы — на странице «Серверы и линии»','The lane\'s server is changed on «Servers and lines»'))+'">'+t('Переключить…','Switch…')+'</button>';
if(!l.enabled)return '<button type="button" class="btn sm pri" data-act="lhonoff" data-l="'+esc(l.id)+'" data-on="1">'+t('Включить','Switch on')+'</button>';
return go+' <button type="button" class="btn sm ghost" data-act="lhonoff" data-l="'+esc(l.id)+'" data-on="0">'+t('Выключить','Switch off')+'</button>';}
function lhSummary(x){
var c=x.cnt,n=x.list.length,parts=[[c.ok,'ok',t('несут','carry')],[c.sw,'sw',t('переключается','switching')],[c.dead,'dead',t('блокировка','blocked')],[c.none,'none',t('нет данных','no data')],[c.off,'off',t('выключена','off')]];
var line=parts.filter(function(p,i){return p[0]||i<3||p[1]==='off';}).map(function(p){return '<b class="lhs-'+p[1]+'">'+p[0]+' '+esc(p[2])+'</b>';}).join(' · ');
var bar=parts.filter(function(p){return p[0];}).map(function(p){return '<i class="lhs-'+p[1]+'" data-pct="'+(100*p[0]/n).toFixed(2)+'" title="'+esc(p[2]+' '+p[0])+'"></i>';}).join('');
var leg=parts.filter(function(p){return p[0]||p[1]!=='none';}).map(function(p){return '<span>'+lampI(LH_ST[p[1]][3])+' '+esc(lhStName(p[1]))+' '+p[0]+'</span>';}).join('');
return '<div class="lhsum"><div class="lhsum-t" data-lh-sum>'+lhPl(n,'полоса','полосы','полос','lane','lanes')+': '+line+'</div>'+
'<div class="lhsum-r"><span class="lhbar" role="img" aria-label="'+esc(t('доли состояний полос','shares of the lane states'))+'">'+bar+'</span><span class="lhleg">'+leg+'</span></div></div>';}
function lhSwitch(v){
return '<span class="seg lhsw" role="group" aria-label="'+esc(t('Вид полос','Lanes view'))+'" data-lh-switch>'+LH_VIEWS.map(function(x){return '<button type="button" data-act="lhview" data-v="'+x[0]+'" aria-pressed="'+(v===x[0])+'">'+esc(t(x[1],x[2]))+'</button>';}).join('')+'</span>';}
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
function lhTile(l){
var cl=lhCode(l);
return '<div class="lhtile st-'+l.st+'" data-lh-lane="'+esc(l.id)+'" data-lh-st="'+esc(l.st)+'"><div class="lhth"><span class="lhtn">'+lampI(LH_ST[l.st][3])+' '+esc(l.name)+'</span>'+lhChip(l.st)+'</div>'+
'<div class="tiny mute">'+esc(lhDst(l))+'</div><div class="small">'+lhCC(l)+esc(l.country||'—')+' · '+esc(lhProto(l))+'</div><div class="mono lhsrv small">'+esc(l.server||'—')+'</div>'+
'<div class="lhmet"><span>'+t('задержка','latency')+'<br><b>'+esc(lhMs(l.rtt))+'</b></span><span>'+t('потери','loss')+'<br><b>'+esc(lhLoss(l.loss))+'</b></span></div>'+
'<div class="tiny mute">'+esc(lhSrvN(l))+' · '+esc(lhTime(l))+'</div>'+lhMeter(l)+(cl?'<div class="lhcl small">'+cl+'</div>':'')+'<div class="lhbt">'+lhBtns(l)+'</div></div>';}
function lhTiles(x){return '<div class="lhtiles" data-lh-view-body="tiles">'+x.list.map(lhTile).join('')+'</div>';}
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
function lhSetView(v){if(!LH_VIEWS.some(function(x){return x[0]===v;}))return;store.set(LH_KEY,v);paintLive();}
function lhGo(id){
go(function(){HV.page='settings';HV.sset='servers';});setHash();
if(!id||typeof document==='undefined')return;var n=0;
(function look(){var el=HV.root&&HV.root.querySelector?HV.root.querySelector('[data-l="'+String(id).replace(/["\\]/g,'')+'"]'):null;
if(el&&el.scrollIntoView){el.scrollIntoView({block:'center'});return;}if(++n<12)setTimeout(look,400);})();}
function lhOnOff(id,on){
var x=(S0().lanes||{list:[]}).list.filter(function(l){return l.id===id;})[0];if(!x||LH.busy)return;
var body='<p>'+(on?t('Полоса «','The lane «')+esc(x.name)+t('» снова повезёт свои адреса через свой туннель.','» carries its addresses through its own tunnel again.'):
t('Полоса «','The lane «')+esc(x.name)+t('» выключится: её адреса пойдут через основную пару.','» is switched off: its addresses go through the main pair.'))+'</p><p class="small mute">'+t('То же, что выключатель полосы на странице «Серверы и линии». Записывается сразу.','The same as the lane switch on «Servers and lines». Written at once.')+'</p>';
modal({title:on?t('Включить полосу?','Switch the lane on?'):t('Выключить полосу?','Switch the lane off?'),body:body,
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:on?t('Включить','Switch on'):t('Выключить','Switch off'),cls:on?'pri':'danger',fn:function(){lhWrite(x,on);}}]});}
function lhRid(){var a='abcdefghijklmnopqrstuvwxyz0123456789',s='lh';for(var i=0;i<22;i++)s+=a.charAt(Math.floor(Math.random()*36));return s;}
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
function send(n){return Promise.resolve(rpcCall('ownvpn_view',['action'])('servers_get')).then(function(v){
var rev=v&&typeof v==='object'?v.rev:null;if(typeof rev!=='number')return fail(v&&v.code,v);
return Promise.resolve(rpcCall('ownvpn',['action','base','rid','ops'])('edit',rev,rid,[{op:'lane',line:x.id,on:!!on}])).then(function(r){
if(r&&r.done!==true&&r.code==='VPN-OWN-048'&&n<3){toast(t('Модуль занят, повтор ','The module is busy, repeat ')+(n+1)+'/3');return new Promise(function(ok){later(function(){ok(send(n+1));},2000);});}
if(!r||r.done!==true)return fail(r&&r.code||'VPN-OWN-193',r);
LH.busy=false;toast(codeText(r.code||'VPN-OWN-191'));again();});});}
return send(0).catch(function(){fail(null);});}

var EXP={n:'homensai-vpn.exp321',m:0,p:0};
function expHost(){return '<div data-exp-host><p role="status">'+t('Загрузка…','Loading…')+'</p></div>';}
function expMount(){var h=$('[data-exp-host]',HV.root);if(!h)return;if(EXP.m)return EXP.m.mount(h);if(!EXP.p)EXP.p=L.require(EXP.n).then(function(m){EXP.m=m.create({t:t,esc:esc,rpcCall:rpcCall,toast:toast,modal:modal,codeFull:codeFull});expMount();},function(){EXP.p=0;h.innerHTML='<p role="alert">UI-EXP-LOAD-FAILED</p>';});}

function lazyMod(o){if(!o.p)o.p=L.require(o.n).then(function(m){return m.create({t:t,esc:esc,rpcCall:rpcCall,ownStatus:infoOwnRead,autoStatus:infoAutoRead,toast:toast,modal:modal,failModal:failModal,codeOk:codeOk,probeDecision:probeDecision,fmtTime:fmtTime,codeNotice:codeNotice,codeText:codeText,codeFull:codeFull,codeNum:codeNum,reloadInventory:reloadInventory,
returnGl:ovReturnAsk,enableOwn:ovEnableAsk,autoRunning:ovAutoRunning,returnBody:ovReturnBody,goSettings:ovGoSettings,
autoRetired:function(){return AUTO_RETIRED===true;},autoRetiredHTML:autoRetiredHTML,
logsWhere:function(){return (typeof usbLampHTML==='function'?usbLampHTML():'')+setCodes(esc(logsWhere().replace(/^(Журналы|Logs): /,'')));}});});return o.p;}
function lazyOpen(o,ti,code,a,b){lazyMod(o).then(function(m){m.open(a,b);},function(){o.p=0;failModal(ti,code);});}
var RST={n:'homensai-vpn.restore321',p:0};
function decisionsModal(){lazyMod(RST).then(function(m){m.decisions();},function(){RST.p=0;failModal(t('Журнал решений','Decision log'),'UI-HELP-LOAD-FAILED');});}
function restoreOpen(){lazyOpen(RST,t('Вернуть как было','Restore as it was'),'PREINSTALL-RESTORE-LOAD-FAILED');}
var VAD={n:'homensai-vpn.vpnadd321',p:0};
function vpnAddOpen(a){lazyOpen(VAD,t('Добавить VPN-канал','Add a VPN channel'),'VPN-IMPORT-LOAD-FAILED',a);}
function recoFill(){var n=$('[data-reco]',HV.root);if(n)lazyMod(VAD).then(function(m){n.innerHTML=m.reco();},function(){VAD.p=0;});}
function recoIf(){var p=(HV.inv||{}).profiles;return (p&&!p.length?recoEmpty():'')+'<div data-lwi></div>';}
var LNM={n:'homensai-vpn.lanes321',p:0};
var OVM={n:'homensai-vpn.ownvpn321',p:0};
var OSM={n:'homensai-vpn.ovservers321',p:0};
function ovServersOpen(){
var title=t('Серверы и линии','Servers and lines');
lazyOpen(OSM,title,'UI-HELP-LOAD-FAILED',HV,{row:errorRow,title:codeTitle,num:codeNum,status:ovSt,laneChar:typeof OV_LANE_CHAR!=='undefined'?OV_LANE_CHAR:null,laneAddr:function(set,done){lazyMod(OVM).then(function(m){if(m.laneOpen)m.laneOpen(set,done);else toast(t('Окна адресов полосы в этой версии страницы нет.','This version of the page has no lane address window.'));},function(){OVM.p=0;failModal(title,'UI-HELP-LOAD-FAILED');});}});
}
function lwiFill(){var n=$('[data-lwi]',HV.root);if(n&&((HV.st||{}).lanes||{}).invite)lazyMod(LNM).then(function(m){m.invite(HV,n);},function(){LNM.p=0;});}
function recoEmpty(){return '<div class="mt10" data-reco></div>';}
var OVS={st:null,t:0,rt:0,busy:false,fail:false};
function ovTake(r){var ok=!!r&&typeof r==='object'&&!Array.isArray(r);OVS.st=ok?r:null;OVS.rt=Date.now();OVS.fail=!ok;return ok;}
function ovSt(){var s=OVS.st;return s&&typeof s==='object'&&!Array.isArray(s)?s:null;}
function ovRefresh(){
if(OVS.busy||(OVS.t&&Date.now()-OVS.t<20000))return;
OVS.busy=true;
var done=function(ok,r){OVS.busy=false;OVS.t=Date.now()||1;if(ok&&r&&typeof r==='object'&&!Array.isArray(r))ovTake(r);else if(ovSt())OVS.fail=true;else ovTake(null);ovLeadSeen();};
try{infoOwnRead().then(function(r){done(true,r);},function(){done(false);});}catch(e){done(false);}
}
function ovShown(){var l=ovLead();if(l!=='unknown')OVS.last=l;return l==='unknown'?(OVS.last||'gl'):l;}
function ovLeadSeen(){
var lead=ovShown(),was=OVS.lead;
if(was===lead||!(was==='own'||lead==='own')||HV.wiz||typeof render!=='function'){OVS.lead=lead;try{paintLive();}catch(e){}return;}
if(HV.root&&typeof $==='function'&&$('.modal-bg',HV.root)){OVS.t=(Date.now()||1)-15000;try{paintLive();}catch(e){}return;}
OVS.lead=lead;try{render();}catch(e){}
}
function ovLoading(){return !ovSt()&&!OVS.fail&&!OVS.rt&&!OVS.last;}
function ovLead(){var s=ovSt();if(!s)return OVS.fail||ovLoading()?'unknown':'gl';var m=s.mode;return m==='on'?'own':(m==='enabling'||m==='restoring')?'switching':m==='off'?'gl':'unknown';}
function ovConfirmed(){var f=(ovSt()||{}).full_control;return !!(f&&f.setting===true&&f.consent===f.warning_version);}
LAMP.own=function(){var l=ovLead();if(l==='switching')return 'y';if(l!=='own')return 'n';var s=ovSt()||{},p=s.channels?ovPair(s):{},c=p.carrier,r=p.reserve,hold=(s.ctl&&s.ctl.hold)||{};
if(s.wan==='down'||Object.keys(hold).some(function(k){return hold[k]&&typeof hold[k].since==='number'&&typeof hold[k].out!=='number';}))return 'r';
if(s.bridge&&typeof s.bridge==='object')return 'y';if(c&&c.ok===true)return 'g';if(c&&c.ok===false&&(!r||r.ok!==true))return 'r';return c&&(c.connecting||c.ok===false)?'y':'n';};
function ownCardHTML(){
ovRefresh();
var s=ovSt(),lead=ovLead(),mode=s?s.mode:null,chip,line;
if(lead==='own'){chip=t('Вкл','On');line=t('VPN ведёт модуль HomenS.AI («Свой VPN»). Встроенное управление VPN в GL выключено.','The HomenS.AI module («Own VPN») runs VPN. GL\'s own VPN control is off.');}
else if(lead==='switching'){chip=mode==='restoring'?t('Возврат к GL','Back to GL'):t('Включается','Switching on');line=mode==='restoring'?t('Управление возвращается к GL…','Control is going back to GL…'):t('Модуль берёт VPN на себя…','The module is taking VPN over…');}
else if(lead==='unknown'&&ovLoading()){chip=t('Загрузка…','Loading…');line=t('Состояние «Свой VPN» ещё не прочитано: страница ждёт первый ответ роутера. Переключатель пока выключен. ','The state of «Own VPN» is not read yet: the page waits for the first answer of the router. The switch is off for now. ')+codeText('PAIR-WAITING-VENDOR');}
else if(lead==='unknown'){chip=t('Нет данных','No data');line=s?t('Модуль не знает свой режим (файл режима повреждён или записан не полностью): кто ведёт VPN, неизвестно. Переключатель выключен, Auto не запускается (VPN-OWN-176).','The module does not know its mode (the mode file is damaged or half-written): who runs VPN is unknown. The switch is off, Auto does not start (VPN-OWN-176).'):t('Нет ответа роутера: состояние «Свой VPN» неизвестно.','No answer from the router: the state of «Own VPN» is unknown.');}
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
var OVT={busy:false};
function ovAutoRunning(){try{return !!autoOn();}catch(e){return false;}}
function ovModeHTML(lead){
var own=lead==='own',gl=lead==='gl',dis=lead==='switching'||lead==='unknown'||OVT.busy;
function b(v,on,ru,en){return '<button type="button" class="btn sm'+(on?' pri':'')+'" data-act="ovmode" data-v="'+v+'" aria-pressed="'+(on?'true':'false')+'"'+(dis?' disabled':'')+'>'+t(ru,en)+'</button>';}
return '<div class="ov-mode" role="group" data-ov-mode="'+lead+'" aria-label="'+t('Режим VPN','VPN mode')+'">'+b('own',own,'Свой VPN','Own VPN')+' '+(AUTO_RETIRED?b('gl',gl,'GL','GL'):b('gl',gl,'GL','GL'))+
(gl&&ovAutoRunning()?' <button type="button" class="btn sm danger" data-act="ovautostop">'+t('Стоп Авто','Stop Auto')+'</button>':'')+
(OVT.busy?' <span class="small mute" data-ov-busy="1">'+(OVT.retry?esc(ovRetryText(OVT.retry)):t('Переключается…','Switching…'))+'</span>':'')+'</div>';
}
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
function ovEnable(after){
var title=t('«Свой VPN» не включился','«Own VPN» did not switch on');
if(ovAutoRunning()){OVT.busy=false;paintLive();ovAfter(after,{code:'VPN-OWN-047'});return failModal(t('Auto не остановлен','Auto not stopped'),'VPN-OWN-047');}
if(!ovConfirmed()){OVT.busy=false;paintLive();if(typeof after==='function')return ovAfter(after,{code:'VPN-OWN-130'});return lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV,{fromToggle:true});}
rpcCall('ownvpn',['action','version'])('enable',0).then(function(r){
if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
if(typeof after==='function')try{after(r);}catch(e){}
if(r&&r.code==='VPN-OWN-310'){OVT.busy=false;OVS.t=0;paintLive();return ovCodeToast(r.code);}
if(!r||r.done!==true){OVT.busy=false;OVS.t=0;paintLive();return failModal(title,(r&&r.code)||'AUTO-CONTROL-UNVERIFIED',ovAutoNote());}
if(r.code)ovCodeToast(r.code);
ovPoll(function(m,s){var e=s&&s.enable&&s.enable.code;return e!=='VPN-OWN-374'&&(m==='on'||(m!=='enabling'&&m!=='restoring'&&typeof e==='string'&&e!=='VPN-OWN-135'));},200,function(m,s){
OVT.busy=false;OVS.t=0;paintLive();
var e=s&&s.enable&&s.enable.code;
if(e==='VPN-OWN-374')return ovCodeToast(e);
if(m==='on'){OVT.autoStopped=false;return ovCodeToast('VPN-OWN-051');}
if(e==='VPN-OWN-310')return ovCodeToast(e);
failModal(title,typeof e==='string'&&e!=='VPN-OWN-135'?e:'VPN-OWN-135',(typeof e==='string'&&e!=='VPN-OWN-135'?'':t('Включение ещё идёт в фоне — состояние видно в полосе состояния. ','The start still runs in the background - the state band shows it. '))+ovAutoNote());});
},function(){OVT.busy=false;OVS.t=0;paintLive();if(typeof after==='function')try{after(null);}catch(e){}failModal(title,'AUTO-CONTROL-UNVERIFIED',ovAutoNote());});
}
function ovAfter(after,why){if(typeof after==='function')try{after(null,why);}catch(e){}}
function ovAsk(o,cancel){var done=false;o.buttons.forEach(function(b){if(b.fn&&b.cls!=='ghost'){var f=b.fn;b.fn=function(x){done=true;f(x);};}});
o.onClose=function(){setTimeout(function(){if(!done){done=true;cancel();}},0);};return modal(o);}
function ovEnableAsk(st,after){
if(st&&typeof st==='object'&&!Array.isArray(st))ovTake(st);
if(OVT.busy){ovAfter(after,{busy:true});return toast(t('Переключение уже идёт: подождите.','A switch is running already: wait.'));}
if(!ovAutoRunning()){OVT.busy=true;paintLive();return ovEnable(after);}
ovAsk({title:t('Остановить Auto и включить «Свой VPN»?','Stop Auto and enable «Own VPN»?'),body:'<p>'+t('Auto сейчас работает. Сначала Auto будет остановлен (сам он не запустится), затем модуль HomenS.AI возьмёт VPN на себя, VPN GL выключится целиком.','Auto runs now. Auto is stopped first (it does not start by itself), then the HomenS.AI module takes VPN over and GL VPN goes off entirely.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Остановить Auto и включить','Stop Auto and enable'),cls:'pri',fn:function(){OVT.busy=true;paintLive();ovAutoOffThen(function(){ovEnable(after);});}}]},function(){ovAfter(after,{cancelled:true});});
}
var OV_RET_WAIT={'VPN-OWN-144':1,'VPN-OWN-229':1,'VPN-OWN-232':1,'VPN-OWN-015':1,'VPN-OWN-163':1};
function ovReturnList(holdGl){
return '<ul class="small retlist" data-ret-list="1"><li data-retlist-a="1"><b>Auto:</b> '+(AUTO_RETIRED?t('не включится — в этой версии Auto выключен; после возврата VPN ведут клиенты GL так, как они настроены в GL.','will not start - Auto is off in this version; after the return GL\'s clients run VPN as they are set up in GL.'):t('не включится сам; включить его можно кнопкой Auto после возврата.','will not start by itself; it can be turned on with the Auto button after the return.'))+'</li>'+
'<li data-ret-ks="1"><b>'+t('Kill switch модуля','The module kill switch')+':</b> '+t('держит сеть всё время возврата: пока GL поднимает свои клиенты (до ~2 минут), напрямую, мимо VPN, ничего не выходит.','holds the network for the whole return: while GL brings up its clients (up to ~2 minutes) nothing leaves directly, outside the VPN.')+'</li>'+
'<li data-ret-holdgl="'+(holdGl?'on':'off')+'"><b>'+t('Блокировка после возврата («Держать блокировку до VPN GL»)','The block after the return («Keep the block until GL\'s VPN»)')+':</b> '+(holdGl?t('включена — блокировка остаётся, пока VPN GL не подтверждён (подробно ниже).','on - the block stays until GL\'s VPN is confirmed (details below).'):t('выключена — блокировка снимается сразу после возврата (подробно ниже).','off - the block goes right after the return (details below).'))+'</li></ul>';}
function ovReturnBody(holdGl,auto,off){
return '<p>'+t('Модуль вернёт VPN под управление GL ровно как было. Это идёт в фоне до нескольких минут; страница следит за состоянием.','The module gives VPN back to GL exactly as it was. It runs in the background for up to a few minutes; the page follows the state.')+'</p>'+ovReturnList(holdGl)+
(holdGl?'<p class="warn" data-ret-hold="on"><b>'+t('Пока VPN GL не подтверждён, интернета у сети не будет','The network has no internet until GL\'s VPN is confirmed')+'</b> — '+t('так задано настройкой «Держать блокировку до VPN GL при возврате» (Настройки › Свой VPN › Режим и мост). Если клиент GL не поднимется (истёк вход, мёртвый сервер), сеть останется без интернета, пока вы не нажмёте «Снять блокировку» (тогда сеть пойдёт так, как настроен GL — возможно, мимо VPN).','set by «Keep the block until GL\'s VPN on the return» (Settings › Own VPN › Mode and bridge). If the GL client does not come up (login expired, dead server) the network stays without internet until you press «Remove the block» (the network then goes as GL is set up - possibly outside the VPN).')+'</p>':
'<p class="warn" data-ret-hold="off">'+t('Настройка «Держать блокировку до VPN GL» выключена: сразу после возврата сеть пойдёт так, как настроен GL — если VPN GL не поднимется, возможно, мимо VPN.','The setting «Keep the block until GL\'s VPN» is off: right after the return the network goes as GL is set up - if GL\'s VPN does not come up, possibly outside the VPN.')+'</p>')+
(off?'<p data-ret-off="1">'+t('Разрешение «Свой VPN» будет снято только после удачного возврата; если возврат не удастся, разрешение останется (VPN-OWN-325).','The «Own VPN» permission is withdrawn only after a successful return; if the return fails the permission stays (VPN-OWN-325).')+'</p>':'')+
(AUTO_RETIRED?autoRetiredHTML('small mute'):'');
}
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
if(m==='off')return;
var rc=(s&&s.restore&&s.restore.code)||((OVS.st||{}).restore||{}).code;
if(OV_RET_WAIT[rc]||(s&&s.hold))return ovRetPaused(rc||'VPN-OWN-229',s);
failModal(title,rc||'VPN-OWN-139');
});
},function(){OVT.busy=false;OVT.retry=0;OVS.t=0;paintLive();if(o.answered)try{o.answered(null);}catch(e){}failModal(title,'AUTO-CONTROL-UNVERIFIED');});
}
function ovEnableCancel(){
var title=t('Ожидание включения не отменено','The waiting enable was not cancelled');
modal({title:t('Отменить ожидание включения?','Cancel the waiting enable?'),body:'<p data-ov-wait-cancel="1">'+t('Модуль не включит «Свой VPN» сам, когда GL закончит переключение; VPN продолжит вести GL. Включить можно снова кнопкой «Включить «Свой VPN»».','The module will not enable «Own VPN» by itself when GL finishes switching; GL keeps running VPN. You can enable it again with «Enable «Own VPN»».')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Отменить ожидание','Cancel the wait'),cls:'pri',fn:function(){
OVT.busy=true;paintLive();
infoOwnRead().then(function(s){
if(!s||typeof s!=='object'||s.mode!=='off'||!s.enable||s.enable.code!=='VPN-OWN-310'){OVT.busy=false;OVS.t=0;paintLive();
return toast(t('Ожидание уже закончилось: ничего не отправлено.','The wait has already ended: nothing was sent.'));}
return rpcCall('ownvpn',['action','version'])('restore',0).then(function(r){
OVT.busy=false;if(r&&r.status&&typeof r.status==='object')ovTake(r.status);OVS.t=0;paintLive();
if(r&&r.done===true)return ovCodeToast(r.code||'VPN-OWN-312');
failModal(title,(r&&codeOk(r.code)&&r.code)||'AUTO-CONTROL-UNVERIFIED');
});},function(){OVT.busy=false;OVS.t=0;paintLive();failModal(title,'AUTO-CONTROL-UNVERIFIED');});}}]});
}
var OV_RET_BUSY_MAX=5;
function ovRetryText(n){return t('Модуль занят, повтор '+n+'/'+OV_RET_BUSY_MAX+' — ','The module is busy, repeat '+n+'/'+OV_RET_BUSY_MAX+' - ')+codeText('VPN-OWN-048');}
function ovGoSettings(sub){$$('.modal-bg',HV.root).forEach(function(n){if(typeof n._drop==='function')n._drop();else n.remove();});HV.page='settings';HV.help=false;HV.sset=sub||'mode';if(typeof setHash==='function')setHash();render();}
function ovModeSwitch(v){
if(OVT.busy)return;
var lead=ovLead();
if(lead==='switching'&&v==='own'&&(ovSt()||{}).hold)return failModal(t('Вернуться на «Свой VPN» сейчас нельзя','Going back to «Own VPN» is not possible now'),'VPN-OWN-324');
if(lead==='switching'||lead==='unknown')return toast(t('Состояние «Свой VPN» сейчас меняется или неизвестно: подождите.','The «Own VPN» state is changing or unknown: wait.'));
if(v==='own'){
if(lead==='own')return;
if(!V.terms)return termsModal(function(){refreshNow().then(function(){ovModeSwitch('own');});},t('Принять условия','Accept the terms'));
var fc=(ovSt()||{}).full_control;
var askOwner=fc&&fc.allowed===false&&(fc.code==='VPN-OWN-129'||fc.code==='VPN-OWN-130')&&(ovSt()||{}).settings_bad!==true;
if(askOwner)return lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV,{fromToggle:true});
if(fc&&fc.allowed===false)return failModal(t('«Свой VPN» здесь не включается','«Own VPN» cannot run here'),fc.code||'VPN-OWN-044');
if(!ovConfirmed())return lazyOpen(OVM,t('Свой VPN','Own VPN'),'UI-HELP-LOAD-FAILED',HV,{fromToggle:true});
return modal({title:t('Перейти на «Свой VPN»?','Switch to «Own VPN»?'),body:'<p>'+(ovAutoRunning()?t('Auto будет остановлен, затем ','Auto will be stopped, then '):'')+
(AUTO_RETIRED?t('модуль HomenS.AI возьмёт VPN на себя, VPN GL выключится целиком. Вернуться можно этим же переключателем («GL»).','the HomenS.AI module takes VPN over and GL VPN goes off entirely. The same switch brings it back («GL»).'):
t('модуль HomenS.AI возьмёт VPN на себя, VPN GL выключится целиком. Вернуться можно этим же переключателем («GL»).','the HomenS.AI module takes VPN over and GL VPN goes off entirely. The same switch brings it back («GL»).'))+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Перейти на «Свой VPN»','Switch to «Own VPN»'),cls:'pri',fn:function(){OVT.busy=true;paintLive();ovAutoOffThen(function(){ovEnable();});}}]});
}
if(lead==='gl'){
if(((ovSt()||{}).enable||{}).code==='VPN-OWN-310')return ovEnableCancel();
if(ovAutoRunning())return;
if(AUTO_RETIRED)return modal({title:t('VPN ведёт GL','GL runs VPN'),body:'<p>'+t('VPN уже ведёт GL с его собственными настройками.','GL already runs VPN with its own settings.')+'</p>'+autoRetiredHTML()});
return modal({title:t('Запустить Auto?','Start Auto?'),body:'<p>'+t('VPN уже ведёт GL. Auto продукта будет переключать каналы при сбое.','GL already runs VPN. The product Auto switches the channels on a failure.')+'</p>',
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:t('Запустить Auto','Start Auto'),cls:'pri',fn:function(){toggleAuto();}}]});
}
return ovReturnAsk({action:'restore'});
}
B.ovcard=function(){return ownCardHTML();};
B.ovset=function(){
ovRefresh();
var s=ovSt(),lead=ovLead(),st=(s&&s.settings)||{},br=st.bridge!=='off';
return ovModeHTML(lead)+(s?'<label class="row rowtop10"><input type="checkbox" class="mt4" data-act="ovbridge"'+(br?' checked=""':'')+(OVT.busy?' disabled=""':'')+'> <span class="small"><b>'+
t('Мост через резерв другого протокола','Bridge through the reserve of the other protocol')+'</b> — '+t('пока перебираются серверы упавшего канала, интернет идёт через живой туннель другого протокола. Работающий модуль берёт значение сразу; при выключенном режиме — со следующего включения.','while the servers of a failed channel are tried, the internet goes through the live tunnel of the other protocol. The running module takes the value at once; with the mode off - at the next start.')+'</span></label>':'');
};
function ovArr(v){return Array.isArray(v)?v:[];}
function ovObj(v){return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}
function ovWall(t){var s=ovSt();if(!s||typeof s.clock!=='number'||typeof t!=='number')return null;return Math.round((OVS.rt-(s.clock-t)*1000)/1000);}
var OV_SWITCH={'VPN-OWN-034':1,'VPN-OWN-175':1,'VPN-OWN-012':1,'VPN-OWN-063':1};
function ovEvents(only){return ovArr((ovSt()||{}).events).filter(function(e){return Array.isArray(e)&&typeof e[1]==='string'&&(!only||OV_SWITCH[e[1]]);});}
function ovEvRow(e){var w=ovWall(e[0]);return '<li class="row nwtop"><span class="tm mono">'+(w!=null?esc(fmtTime(w)):'—')+'</span> <span>'+ovCodeLine(e[1])+(e[2]?'<div>'+evDetailHTML(e[2])+'</div>':'')+'</span></li>';}
LAMP.ov=(function(base){return function(){if(ovShown()!=='own')return base();var s=ovSt();if(!s)return 'n';var c=ovPair(s).carrier;return c&&c.ok===true?'g':c&&c.connecting?'y':c&&c.ok===false?'r':'n';};})(LAMP.ov);
function ovLanesHTML(s){
var l=ovArr(s.lanes).filter(function(x){return x&&typeof x.set==='string'&&/^[A-Za-z0-9_]{1,31}$/.test(x.set);});
return l.length?'<h3>'+t('Полосы','Lanes')+'</h3><ul class="evl" data-ov-lanes="1">'+l.map(function(x){return '<li class="row"><span class="mono">'+esc(x.set)+'</span> <span class="small">'+t('доменов ','domains ')+Number(x.domains||0)+t(', IP / подсетей ',', IPs / subnets ')+Number(x.nets||0)+'</span> <button type="button" class="btn sm" data-act="ownlane" data-v="'+esc(x.set)+'">'+t('Адреса полосы…','Lane addresses…')+'</button></li>';}).join('')+'</ul>':'';
}
B.ovch=function(){
ovRefresh();var s=ovSt();if(!s)return '<p class="small mute">'+t('Нет ответа от модуля.','No answer from the module.')+'</p>';
var p=ovPair(s),sw=ovEvents(true),last=sw.length?sw[sw.length-1]:null,lw=last?ovWall(last[0]):null;
var head='<section class="card hero" data-g="ovlast"><h2>'+t('Последний переход','Last switch')+'</h2>'+(last?'<div class="big">'+(lw!=null?esc(fmtTime(lw)):'—')+'</div><p>'+ovCodeLine(last[1])+'</p>'+(last[2]?'<p class="tiny mute mono">'+esc(String(last[2]))+'</p>':''):'<p class="small mute">'+t('В последних событиях модуля переходов нет.','No switches among the last events of the module.')+'</p>')+'</section>';
return '<div class="gold"><div class="gcol gl">'+head+'</div><div class="gcol gr"><div class="chpair">'+ovMemberCard(p.carrier,'c')+ovMemberCard(p.reserve,'r')+'</div>'+
(sw.length>1?'<section class="card"><h2>'+t('Переходы модуля','Module switches')+'</h2><ul class="evl">'+sw.slice(-10).reverse().map(ovEvRow).join('')+'</ul></section>':'')+(ovLanesHTML(s)?'<section class="card">'+ovLanesHTML(s)+'</section>':'')+'</div></div>';
};
function ovKey(o,k){return Object.prototype.hasOwnProperty.call(o,k)?o[k]:undefined;}
function ovMin(x){return Math.max(1,Math.ceil(x/60))+' '+t('мин','min');}
function ovPause(until,s){return t('пауза после отказа','paused after a failure')+(typeof until==='number'&&typeof s.clock==='number'&&until>s.clock?t(', ещё ',', ')+ovMin(until-s.clock)+t('',' left'):'');}
function ovByGroup(a,b){return a.g-b.g||a.v-b.v||a.i-b.i;}
function ovServerRows(s){
var warm=ovObj(s.warm),ctl=ovObj(s.ctl),rank=ovObj(ctl.rank),fa=ovObj(ctl.failed_at),bl=ovObj(s.blocked),car=Object.create(null);
ovArr(s.channels).forEach(function(c){
if(!c||typeof c.server!=='string'||(car[c.server]&&c.role==='lane'))return;
var x=ovArr(s.tunnels).filter(function(z){return z&&z.tunnel===c.tunnel;})[0];
car[c.server]={w:c.role==='lane'?t('полоса','lane'):t('несёт трафик','carrying'),ok:x?!(x.fails>0):null,rtt:x&&typeof x.rtt==='number'?x.rtt:null};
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
B.ovautostop=function(){return ovAutoRunning()?'<button type="button" class="btn sm danger" data-act="ovautostop">'+t('Стоп Авто','Stop Auto')+'</button>':'';};
function ovAutoWhy(){return AUTO_RETIRED?t('Выключено: VPN ведёт «Свой VPN»; Auto отключён в этой версии (','Disabled: «Own VPN» runs VPN; Auto is off in this version (')+AUTO_RETIRED_DB+' · '+AUTO_RETIRED_NUM+').':t('Выключено: VPN ведёт «Свой VPN». Сначала переключатель «GL».','Disabled: «Own VPN» runs VPN. First the «GL» switch.');}
function ovAutoOff(){if(ovShown()!=='own')return false;failModal(t('Auto сейчас не используется','Auto is not used now'),'VPN-OWN-176');return true;}
B.ovlog=function(){
ovRefresh();var s=ovSt();if(!s)return '<p class="small mute">'+t('Нет ответа от модуля.','No answer from the module.')+'</p>';
var ev=ovEvents(HV.ovlogAll?false:true);
return '<div class="row mb10"><button type="button" class="btn sm'+(HV.ovlogAll?'':' pri')+'" data-act="ovlog" data-v="sw">'+t('Переходы','Switches')+'</button><button type="button" class="btn sm'+(HV.ovlogAll?' pri':'')+'" data-act="ovlog" data-v="all">'+t('Все события','All events')+'</button></div>'+
(ev.length?'<ul class="evl">'+ev.slice().reverse().map(ovEvRow).join('')+'</ul>':'<p class="small mute">'+(HV.ovlogAll?t('Событий пока нет (показаны последние 40).','No events yet (the last 40 are shown).'):t('В последних событиях модуля переходов нет.','No switches among the last events of the module.'))+'</p>');
};
function ovRedraw(k){if(HV.root)$$('[data-b="'+k+'"]',HV.root).forEach(function(el){el.__hv=null;});paintLive();}
function ovBridgeSet(on){
rpcCall('ownvpn',['action','version'])('set:bridge',on?1:0).then(function(r){
if(r&&r.status&&typeof r.status==='object')ovTake(r.status);
if(!r||r.done!==true)failModal(t('Настройка моста не сохранена','The bridge setting was not saved'),(r&&r.code)||'AUTO-CONTROL-UNVERIFIED');
else toast(t('Мост: ','Bridge: ')+(on?t('вкл.','on'):t('выкл.','off'))+' · '+(r.applies==='now'?t('действует сразу','acts at once'):t('со следующего включения режима','from the next start of the mode')));
ovRedraw('ovset');
},function(){failModal(t('Настройка моста не сохранена','The bridge setting was not saved'),'AUTO-CONTROL-UNVERIFIED');ovRedraw('ovset');});
}
function ovCodeLine(code){return codeOk(code)?codeFull(code):'';}
function ovPair(s){
var ch=(Array.isArray(s.channels)?s.channels:[]).filter(function(c){return c&&c.role!=='lane';})[0]||null,tun=Array.isArray(s.tunnels)?s.tunnels:[],ov=s.ovpn&&typeof s.ovpn==='object'?s.ovpn:{};
var lane={};(Array.isArray(s.lanes)?s.lanes:[]).forEach(function(l){if(l&&l.tunnel)lane[l.tunnel]=1;});
var carrier=null,reserve=null,oid=Object.keys(ov).filter(function(k){var x=ov[k];return ['held','soft','next','now'].indexOf(k)<0&&!lane[k]&&x&&typeof x==='object'&&!Array.isArray(x);}).sort()[0];
function wg(tid){var x=tun.filter(function(z){return z&&z.tunnel===tid;})[0];return x?{proto:'WireGuard',tunnel:x.tunnel,dev:x.dev,server:x.server,host:null,rtt:x.rtt,loss:x.loss,ok:!(x.fails>0)}:null;}
function op(tid){var x=ov[tid];return x?{proto:'OpenVPN',tunnel:tid,dev:x.dev,server:null,host:x.host,rtt:null,loss:null,ok:x.verdict==='alive',connecting:x.connecting===true,code:x.code}:null;}
if(ch){
if(ch.kind==='ovpn'){carrier=op(ch.tunnel)||{proto:'OpenVPN',tunnel:ch.tunnel,dev:ch.dev,host:ch.host};var w=tun.filter(function(z){return z&&z.tunnel!==ch.tunnel;})[0];reserve=w?wg(w.tunnel):null;}
else{carrier=wg(ch.tunnel)||{proto:'WireGuard',tunnel:ch.tunnel,dev:ch.dev};carrier.server=ch.server||carrier.server;carrier.host=ch.host?ch.host+(ch.port?':'+ch.port:''):null;reserve=oid?op(oid):null;}
}
return {carrier:carrier,reserve:reserve};
}
function ovMemberCard(m,role){
var head=role==='c'?t('Несущий канал','Carrying channel'):t('Горячий резерв','Hot reserve');
if(!m)return '<section class="card chcard" data-ov-member="'+role+'"><div class="ch-h"><b>'+head+'</b></div><p class="small mute">'+t('Нет данных от модуля.','No data from the module.')+'</p></section>';
var lamp=m.connecting?'y':m.ok===false?'r':m.ok===true?'g':'n';
return '<section class="card chcard" data-ov-member="'+role+'"><div class="ch-h"><i class="lamp l '+lamp+'"></i><div><div class="tiny mute">'+head+'</div><b>'+esc(m.proto)+'</b>'+(m.server?' · <span class="mono">'+esc(String(m.server))+'</span>':'')+'</div></div>'+
'<dl class="kv small"><dt>'+t('Сервер','Server')+'</dt><dd class="mono">'+esc(m.host||'—')+'</dd><dt>'+t('Интерфейс','Interface')+'</dt><dd class="mono">'+esc(m.dev||'—')+'</dd>'+
(m.rtt!=null?'<dt>'+t('Задержка','Latency')+'</dt><dd>'+esc(String(Math.round(m.rtt)))+' '+t('мс','ms')+'</dd>':'')+
(m.loss!=null?'<dt>'+t('Потери','Loss')+'</dt><dd>'+esc(String(m.loss))+' %</dd>':'')+
'<dt>'+t('Состояние','State')+'</dt><dd>'+(m.connecting?t('подключается','connecting'):m.ok===false?t('не работает','failed'):m.ok===true?t('работает','working'):t('нет данных от модуля','no data from the module'))+'</dd></dl>'+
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
B.ovstrip=function(){return esc(ovStripText());};
function ovStripText(){var s=ovSt();if(!s)return t('Нет ответа от модуля.','No answer from the module.');var p=ovPair(s),c=p.carrier;
if(s.bridge&&typeof s.bridge==='object')return t('Мост: трафик идёт через резерв другого протокола, пока перебираются серверы.','Bridge: traffic goes through the reserve of the other protocol while servers are tried.');
return c?(c.connecting?t('Несущий канал подключается: ','The carrying channel is connecting: '):c.ok===false?t('Несущий канал не отвечает: ','The carrying channel does not answer: '):c.ok===true?t('Трафик идёт через ','Traffic goes through '):t('Нет данных о несущем канале: ','No data on the carrying channel: '))+c.proto+(c.server?' · '+c.server:'')+(p.reserve?t(', резерв — ',', reserve: ')+p.reserve.proto:''):t('Канал ещё не поднят.','No channel up yet.');}
B.ovgl=function(){return ownGlHTML();};
function ownLayout(){
return '<div class="gold"><div class="gcol gl">'+ownCardSlot()+'<section class="card" data-g="owngl"><div data-b="ovgl"></div></section></div>'+
'<div class="gcol gr"><section class="card" data-g="ownhome" aria-live="polite"><h2>'+t('Туннели «Своего VPN»','«Own VPN» tunnels')+hq('own-vpn')+'</h2><div data-b="ovhome"></div></section></div></div>';
}
function ownCardSlot(o){return '<section class="card ovcard"'+(o?' data-o="'+o+'"':'')+' data-g="own" aria-live="polite"><div data-b="ovcard"></div></section>';}

return {boot:boot,showCode:showCode,render:render,paintLive:paintLive,read:infoAutoRead,rpcPath:function(){return RPC_PATH;},
help:{HV:HV,go:go,render:render,setHash:setHash,t:t,esc:esc,store:store,toast:toast,copyText:copyText,open:openHelp,layout:helpLayout,key:HELP_LAYOUT_KEY,ssetOpen:ssetOpen},
_test:{NEWS:NEWS,newsLineHTML:newsLineHTML,newsPanelHTML:newsPanelHTML,newsUpdateHTML:newsUpdateHTML,newsAct:newsAct,newsItems:newsItems,newsTake:newsTake,newsMode:newsMode,newsDur:newsDur,HV:HV,snap:function(){V=snap();return V;},overall:overall,autoIndicator:autoIndicator,autoDetail:autoDetail,headLampsHTML:headLampsHTML,ovEnable:ovEnable,ovEnableAsk:ovEnableAsk,ovReturnAsk:ovReturnAsk,render:render,autoState:autoState,reading:reading,VER:VER,rpcCall:rpcCall,rpcPath:function(){return RPC_PATH;},noticesHTML:noticesHTML,brandHTML:brandHTML,toolsHTML:toolsHTML,footerHTML:footerHTML,
homeA:pageHome,settingsA:settingsAllHTML,tabs:{home:pageHome,servers:pageServers,settings:settingsAllHTML,log:pageLog,help:pageHelp,own:pageHome,ch:pageHome,auto:settingsAllHTML,srv:pageServers,set:settingsAllHTML,sys:settingsAllHTML},pages:{home:pageHome,servers:pageServers,settings:settingsAllHTML,settingsOne:pageSettings,log:pageLog,help:pageHelp},shellHeader:shellHeader,infoSnap:infoSnap,SETTINGS_TABLE:SETTINGS_TABLE,SETTINGS_SECTIONS:SETTINGS_SECTIONS,SET_STATE:SET_STATE,ssetCur:ssetCur,ssetBar:ssetBar,ssetList:ssetList,SSET_OWN:SSET_OWN,SSET_GL:SSET_GL,SSET_PROD:SSET_PROD,STOP_ROWS:STOP_ROWS,ssetStops:ssetStops,svMount:svMount,svHooks:svHooks,menuHTML:menuHTML,setRow:setRow,setRead:setRead,setCall:setCall,setSave:setSave,ovEnableCancel:ovEnableCancel,shFlashRo:shFlashRo,ssetMode:ssetMode,ssetSrv:ssetSrv,shStateHTML:shStateHTML,saveImmediate:saveImmediate,SIQ:function(){return SIQ;},saveQueued:saveQueued,saveOrWiz:saveOrWiz,wizPendFlush:wizPendFlush,wizOnce:wizOnce,tgTest:tgTest,advRpc:advRpc,lazyMod:lazyMod,setInput:setInput,setUndo:setUndo,setRowHTML:setRowHTML,setValid:setValid,netOf:netOf,netExtraRows:netExtraRows,setRowsOf:setRowsOf,setRisk:setRisk,codeFull:codeFull,codeText:codeText,codeNum:codeNum,srvSort:srvSort,UI_DESIGN:UI_DESIGN,designName:designName,OVS:OVS,OVT:OVT,autoRetiredModal:autoRetiredModal,autoRetired:function(v){if(v!==undefined)AUTO_RETIRED=v===true;return AUTO_RETIRED;},autoRetiredHTML:autoRetiredHTML,autoRetiredLine:autoRetiredLine,RPC_READS:RPC_READS,ovModeSwitch:ovModeSwitch,ovToGl:ovToGl,vpnAddBtn:vpnAddBtn,ovTake:ovTake,ovSt:ovSt,ovLoading:ovLoading,infoOwnRead:infoOwnRead,infoAutoRead:infoAutoRead,INFO:INFO,ERRDB:function(t){ERRDB=errorDbParse(t);},wizard:wizard,pickLocale:pickLocale,toggleAuto:toggleAuto,stopAuto:stopAuto,switchTo:switchTo,
checkNow:checkNow,speedTest:speedTest,faultTest:faultTest,saveSection:saveSection,wizardSave:wizardSave,onClick:onClick,onInput:onInput,codeHint:codeHint,termsModal:termsModal,eventsHTML:eventsHTML,draft:D,setLocale:function(l){locale=l;},
ADV:ADV,xdBody:xdBody,xdLoad:xdLoad,XD:XD,ovReturnBody:ovReturnBody,advFineHTML:advFineHTML,advFineEx:advFineEx,luciTop:luciTop,setSync:setSync,shSig:shSig,stopEditable:stopEditable,LAZY_HELP:LAZY_HELP,advAt:advAt,advCardHTML:advCardHTML,advSectionBody:advSectionBody,advClick:advClick,advInput:advInput,advTour:advTour,advChart:advChart,
XD:XD,xdU:xdU,wizardSkip:wizardSkip,wizardNeeded:wizardNeeded,buildLine:buildLine,recStatsHTML:recStatsHTML,sensorsHTML:sensorsHTML,sensorBanner:sensorBanner,keyAccept:keyAccept,tgShow:tgShow,manualRetry:manualRetry,manualFeedback:manualFeedback,manualOperation:function(){return MANUAL_SWITCH_OPERATION;},evKind:evKind,B:B,LAMP:LAMP,LH:{view:lhView,setView:lhSetView,key:LH_KEY,views:LH_VIEWS,onOff:lhOnOff,write:lhWrite,go:lhGo,card:shLanes},
refreshNow:refreshNow,reloadInventory:reloadInventory,discardSection:discardSection,restoreMonitor:restoreMonitor,stopFault:stopFault,speedCancel:speedCancel,paintLive:paintLive,overall:overall,readingOf:readingOf,joinedProfile:joinedProfile,speedPauseNow:speedPauseNow,sensorWan:sensorWan,sensorKeys:sensorKeys,switchAllowed:switchAllowed,speedHTML:speedHTML,faultHTML:faultHTML,monitorExtra:monitorExtra,sensorsHTML:sensorsHTML,lastSwitch:lastSwitch,readinessHTML:readinessHTML,statsTiles:statsTiles}};
})();
return view.extend({
handleSave:null,handleSaveApply:null,handleReset:null,
load:function(){return Promise.all([loadInventory(0),HVX.read().catch(function(){return {rpc_error:HVX.rpcPath().state==='closed'?'RPC-PATH-CLOSED':'RPC-UNAVAILABLE'};})]);},
render:function(data){
if(typeof document!=='undefined'&&document.head&&!document.querySelector('link[data-hvx-css]'))document.head.appendChild(E('link',{'rel':'stylesheet','data-hvx-css':'1','href':L.resource('view/homensai-vpn/'+HV_STYLESHEET)}));
var root=E('div',{'class':'hvx','id':'hvx'});HVX.boot(root,data);return root;
}
});
