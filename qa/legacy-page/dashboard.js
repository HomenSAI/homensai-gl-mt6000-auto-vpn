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
else if(el.setAttribute)el.setAttribute('style',String(css));  // test doubles without a CSSOM only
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
try { savedLanguage=localStorage.getItem('homensai-vpn-language')||'en'; } catch(e) {}
var requestedLanguage=new URLSearchParams(window.location.search).get('lang');
var locale=(requestedLanguage||savedLanguage)==='ru'?'ru':'en';
var translations = {"Туннель не подключён": "Tunnel disconnected", "HTTPS через VPN не проходит": "HTTPS through VPN failed", "DNS не отвечает": "DNS unavailable", "Маршрут не соответствует VPN": "Route does not match VPN", "Путь проверки не подтверждён": "Probe path unverified", "Ошибка службы или зависимости": "Service or dependency error", "Ошибка сохранения статистики": "Statistics storage error", "Статистика восстановлена из резервной копии": "Statistics restored from backup", "Время роутера ещё не установлено": "Router clock is not set", "Профиль сейчас не подключён": "This VPN is not connected", "Профиль вне лимита текущего раунда": "Skipped this round (check limit reached)", "Служба остановлена": "Service unavailable", "График появится после двух успешных измерений. Искусственных данных здесь нет.": "The chart appears after two successful checks. Nothing is made up.", "Приоритет": "Priority", "Наблюдать": "Monitor", "ожидается": "pending", " из ": " of ", "Нет данных": "No data", "Ошибка": "Error", "Каждые ": "Every ", " мин": " min", "Отключён": "Disabled", "Отправлен ": "Sent ", "Нет подтверждённой отправки": "No confirmed delivery", "Измерено ": "Measured ", "нет данных": "no data", "Подключённые серверы не обнаружены.": "No connected servers detected.", "Задержка серверов во времени": "Server latency over time", "Сервер": "Server", "Канал": "Channel", "Протокол": "Protocol", "Интерфейс": "Interface", "Результат": "Result", "Время проверки": "Checked at", "Текущие проверки серверов": "Current check per server", "Неактивные профили перечислены без запуска: тестирование такого сервера требует отдельного согласованного окна подключения.": "VPNs that are not connected are listed but never started by this program. To test one, connect it yourself in the GL.iNet VPN Dashboard.", "Рейтинг измеренных профилей": "Ranking of measured servers", "Успех проверок": "Checks passed", " мс": " ms", "Это рейтинг по часовым агрегатам до семи дней наблюдения, не тест пропускной способности. Приоритеты не применяются автоматически.": "The ranking uses hourly averages from up to seven days of checks. It is not a speed test and changes no priorities by itself.", "VPN-трафик по календарным месяцам · Europe/Berlin": "VPN traffic by calendar month · Europe/Berlin", "Месяц": "Month", "Входящий": "Received", "Исходящий": "Sent", "Всего": "Total", "Наблюдение": "Observation", " интерфейс-часов": " interface-hours", " · граница оценена": " · estimated month boundary", "Уникальные VPN-интерфейсы считаются один раз. Это объёмы интерфейсов, включая служебный трафик. Пропуски наблюдения: ": "Unique VPN interfaces are counted once, including protocol overhead. Observation gaps: ", ". После потери питания возможна потеря последнего интервала checkpoint.": ". A power loss may lose the latest checkpoint interval.", "Монитор служб": "Service monitor", "Скачать журнал": "Export events"};
function tr(value){return locale==='ru'?value:(translations[value]||value);}
function bi(en,ru){return locale==='ru'?ru:en;}
function diagnosticText(value){return translations[value]||value;}


var statusRpc=rpc.declare({object:'homensai-vpn',reject:true,method:'status',expect:{}});
var statusCall=function(){return uiStatusRequest(statusRpc);};
var inventoryCall=rpc.declare({object:'homensai-vpn',reject:true,method:'inventory',expect:{}});
var scanCall=rpc.declare({object:'homensai-vpn',reject:true,method:'scan',expect:{}});
var codes={
'VPN-001':diagnosticText("Туннель не подключён"), 'VPN-003':diagnosticText("HTTPS через VPN не проходит"),
'DNS-001':diagnosticText("DNS не отвечает"), 'ROUTE-001':diagnosticText("Маршрут не соответствует VPN"),
'CHECK-001':diagnosticText("Путь проверки не подтверждён"), 'SYSTEM-001':diagnosticText("Ошибка службы или зависимости"),
'STORAGE-001':diagnosticText("Ошибка сохранения статистики"), 'STORAGE-RECOVERED':diagnosticText("Статистика восстановлена из резервной копии"), 'CLOCK-001':diagnosticText("Время роутера ещё не установлено"), 'PROFILE-INACTIVE':diagnosticText("Профиль сейчас не подключён"),
'CHECK-LIMIT':diagnosticText("Профиль вне лимита текущего раунда"), 'SERVICE-STOPPED':diagnosticText("Служба остановлена")
};
function text(value){return value==null?'—':String(value);}
function bytes(value){return Number.isFinite(value)?(value/1000000000).toFixed(3)+' GB':'—';}
function cell(value){return E('td',{},text(value));}
function badge(code){return E('strong',{'class':'hv-badge '+(!code?'hv-ok':code==='PROFILE-INACTIVE'?'hv-idle':'hv-warn')},code?(codes[code]||code):'OK');}
function metric(label,value,detail){return E('div',{'class':'hv-metric'},[E('span',{},label),E('strong',{},text(value)),E('small',{},detail)]);}
function histogram(accounting,onPeriod,period){
function dateKey(date){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit',day:'2-digit'}).format(date);}
var today=dateKey(new Date()),parts=today.split('-').map(Number),weekStart=new Date(Date.UTC(parts[0],parts[1]-1,parts[2]-6)).toISOString().slice(0,10);
var section=E('section',{'class':'hv-chart-card'},[E('h3',{},bi('Server uptime and failures','Работа серверов и сбои'))]);
section.appendChild(E('select',{'aria-label':bi('Statistics period','Период статистики'),'change':function(ev){onPeriod(ev.target.value);}},[
E('option',{value:'day',selected:period==='day'},bi('Today','Сегодня')),E('option',{value:'week',selected:period==='week'},bi('Last 7 calendar days','Последние 7 календарных дней')),E('option',{value:'month',selected:period==='month'},bi('Current calendar month','Текущий календарный месяц'))]));
var profiles=Object.keys(accounting.activity||{}).map(function(key){var p=accounting.activity[key],totals={up:0,down:0,unknown:0,connections:0,failures:0};if(p.periods&&p.periods[period]){Object.keys(totals).forEach(function(k){totals[k]=p.periods[period][k]||0;});}else Object.keys(p.days||{}).forEach(function(day){if(period==='day'?day!==today:period==='week'?day<weekStart||day>today:day.slice(0,7)!==today.slice(0,7)||day>today)return;Object.keys(totals).forEach(function(k){totals[k]+=p.days[day][k]||0;});});return {p:p,t:totals};});
if(!profiles.length)section.appendChild(E('p',{},bi('History starts when monitoring started; nothing is guessed for earlier time.','История начинается с запуска мониторинга; за более раннее время ничего не придумывается.')));
['openvpn','wireguard'].forEach(function(protocol){
section.appendChild(E('h4',{},protocol==='openvpn'?'OpenVPN':'WireGuard'));
var group=E('div',{'class':'hv-histograms'});
profiles.filter(function(r){return r.p.protocol===protocol;}).sort(function(a,b){return b.t.up-a.t.up;}).forEach(function(r){
var total=r.t.up+r.t.down+r.t.unknown,bar=document.createElementNS('http://www.w3.org/2000/svg','svg'),offset=160;bar.setAttribute('class','hv-stack');bar.setAttribute('viewBox','0 0 68 160');
[['up','var(--ok)'],['down','var(--bad)'],['unknown','var(--muted)']].forEach(function(entry){var value=r.t[entry[0]],percent=total?100*value/total:0;if(value){var ns='http://www.w3.org/2000/svg',rect=document.createElementNS(ns,'rect'),title=document.createElementNS(ns,'title');var height=percent*1.6;offset-=height;rect.setAttribute('x','0');rect.setAttribute('y',offset);rect.setAttribute('width','68');rect.setAttribute('height',height);rect.setAttribute('fill',entry[1]);title.textContent=entry[0]+': '+(value/3600).toFixed(2)+' h · '+percent.toFixed(1)+'%';rect.appendChild(title);bar.appendChild(rect);if(percent>=12){var label=document.createElementNS(ns,'text');label.setAttribute('x','34');label.setAttribute('y',offset+height/2+4);label.setAttribute('text-anchor','middle');label.setAttribute('class','hv-stack-label');label.textContent=percent.toFixed(0)+'%';bar.appendChild(label);}}});
group.appendChild(E('div',{'class':'hv-histogram'},[E('strong',{},(r.t.up/3600).toFixed(2)+' h'),bar,E('b',{},serverTitle(r.p)),E('small',{},bi('Connections: ','Подключений: ')+r.t.connections+' · '+bi('Failures: ','Сбоев: ')+r.t.failures),!total?E('small',{},bi('No active observation','Нет активных измерений')):null]));
});section.appendChild(group);
});
section.appendChild(E('p',{},bi('Green: time it worked. Red: time it failed. Grey: not observed. Connections: how many times the VPN came up.','Зелёный: время работы. Красный: время сбоя. Серый: не наблюдалось. Подключения: сколько раз VPN поднимался.')));
return section;
}

function loadBrand(){
return Promise.all(['brand','robot','brand-ui'].map(function(name){
return new Promise(function(resolve,reject){
var path=L.resource('view/homensai-vpn/style/js/'+name+'.js');
if(document.querySelector('script[data-homensai-style="'+name+'"]')){resolve();return;}
var script=document.createElement('script');script.async=false;script.src=path;script.setAttribute('data-homensai-style',name);
script.onload=resolve;script.onerror=function(){script.remove();reject(new Error('Brand resource unavailable'));};document.head.appendChild(script);
});
}));
}


var FOOL_PAUSE_SECONDS=10;
var FOOL_RANGES={
'system.interval':[10,300,'seconds','секунд'],
'system.duration':[1,240,'minutes','минут'],
'system.priority':[1,1000,'','' ],
'telegram.interval':[5,10080,'minutes','минут'],
'telegram.hour':[0,23,'','' ],
'monitor.interval':[10,300,'seconds','секунд'],
'monitor.checkpoint':[300,3600,'seconds','секунд'],
'monitor.live_log_limit':[1,2000,'observations','наблюдений'],
'monitor.history_days':[1,7,'days','дней'],
'monitor.probe_limit':[1,16,'','' ],
'speed.budget_mib':[1,32,'MiB','МиБ'],
'speed.duration':[2,15,'seconds','секунд'],
'speed.streams':[1,4,'','' ],
'speed.daily_mib':[1,1024,'MiB','МиБ'],
'speed.busy_mbps':[1,1000,'Mbps','Мбит/с'],
'recovery.failures':[3,10,'','' ],
'recovery.successes':[2,10,'','' ],
'recovery.cooldown':[60,1800,'seconds','секунд'],
'recovery.min_dwell':[60,3600,'seconds','секунд'],
'recovery.primary_successes':[2,10,'','' ],
'recovery.primary_stable':[30,600,'seconds','секунд'],
'recovery.rescue_stable':[0,60,'seconds','секунд'],
'recovery.attempt_limit':[1,10,'attempts','попыток'],
'recovery.attempt_window':[1,15,'minutes','минут'],
'recovery.interval':[10,300,'seconds','секунд']
};
var FOOL_TEXT={name:[1,64],channel:[1,64],chat:[1,33],token:[0,120]};
function foolRangeText(key){
var r=FOOL_RANGES[key];
return bi('from '+r[0]+' to '+r[1]+(r[2]?' '+r[2]:''),'от '+r[0]+' до '+r[1]+(r[3]?' '+r[3]:''));
}
function foolCheckNumber(key,raw){
var r=FOOL_RANGES[key],text=String(raw==null?'':raw),range=foolRangeText(key);
if(text==='')return {ok:false,message:bi('This field is empty. Type a whole number '+range+'.','Поле пустое. Введите целое число '+range+'.')};
if(!/^-?[0-9]+$/.test(text))return {ok:false,message:bi('“'+text.slice(0,20)+'” is not a whole number. Use digits only, no letters, spaces, commas or decimals. Allowed: '+range+'.','«'+text.slice(0,20)+'» — не целое число. Только цифры, без букв, пробелов, запятых и дробей. Допустимо: '+range+'.')};
var n=Number(text);
if(n<r[0])return {ok:false,message:bi('This number is too small. Allowed: '+range+'.','Число слишком маленькое. Допустимо: '+range+'.')};
if(n>r[1])return {ok:false,message:bi('This number is too big. Allowed: '+range+'.','Число слишком большое. Допустимо: '+range+'.')};
return {ok:true,value:n,message:''};
}
function foolCheckText(kind,raw){
var lim=FOOL_TEXT[kind],rawText=String(raw==null?'':raw),text=rawText.trim();
if(/[\x00-\x1f\x7f]/.test(rawText))return {ok:false,message:bi('Line breaks and control characters are not allowed.','Переносы строк и управляющие символы не допускаются.')};
if(text.length<lim[0])return {ok:false,message:bi('This field cannot be empty. Type '+lim[0]+' to '+lim[1]+' characters.','Поле не может быть пустым. Введите от '+lim[0]+' до '+lim[1]+' символов.')};
if(text.length>lim[1])return {ok:false,message:bi('Too long. At most '+lim[1]+' characters.','Слишком длинно. Не больше '+lim[1]+' символов.')};
if(kind==='chat'&&!/^(?:-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$/.test(rawText))return {ok:false,message:bi('Enter a numeric chat ID or a channel name such as @channel_name.','Введите числовой ID чата или имя канала, например @channel_name.')};
if(kind==='token'&&text!==''&&!/^[0-9]{6,15}:[A-Za-z0-9_-]{30,100}$/.test(rawText))return {ok:false,message:bi('Use the complete bot token from BotFather, without spaces.','Введите полный токен бота из BotFather, без пробелов.')};
return {ok:true,message:''};
}
function foolSetText(node,text){node.textContent=text;}
function foolNumberRow(title,node,key,onChange){
var r=FOOL_RANGES[key];
node.setAttribute('min',String(r[0]));node.setAttribute('max',String(r[1]));node.setAttribute('step','1');node.setAttribute('inputmode','numeric');
node.setAttribute('aria-label',title);
var hint=E('small',{'class':'hv-fool-hint'},bi('Allowed: ','Допустимо: ')+foolRangeText(key)+'.');
var error=E('small',{'class':'hv-fool-error','role':'alert','aria-live':'polite'},'');
function check(){
var res=foolCheckNumber(key,node.value);
foolSetText(error,res.message);
node.setAttribute('aria-invalid',res.ok?'false':'true');
if(node.classList){if(res.ok)node.classList.remove('hv-fool-invalid');else node.classList.add('hv-fool-invalid');}
node.fool_ok=res.ok;
return res.ok;
}
function handler(){check();if(onChange)onChange();}
if(typeof node.addEventListener==='function'){node.addEventListener('input',handler);node.addEventListener('change',handler);}
var row=E('label',{'class':'hv-wizard-field hv-fool-field'},[E('span',{},title),node,hint,error]);
check();
return {row:row,check:check,node:node,error:error};
}
function foolTextRow(title,node,kind,onChange,required){
var lim=FOOL_TEXT[kind];
node.setAttribute('maxlength',String(lim[1]));node.setAttribute('aria-label',title);
var hint=E('small',{'class':'hv-fool-hint'},bi(lim[0]+' to '+lim[1]+' characters.','от '+lim[0]+' до '+lim[1]+' символов.'));
var error=E('small',{'class':'hv-fool-error','role':'alert','aria-live':'polite'},'');
function check(){
var res=foolCheckText(kind,node.value);
if(required&&String(node.value||'').trim()==='')res={ok:false,message:bi('Paste the bot token from BotFather. No stored token is available.','Вставьте токен бота из BotFather. Сохранённого токена нет.')};
foolSetText(error,res.message);node.setAttribute('aria-invalid',res.ok?'false':'true');
if(node.classList){if(res.ok)node.classList.remove('hv-fool-invalid');else node.classList.add('hv-fool-invalid');}
return res.ok;
}
function handler(){check();if(onChange)onChange();}
if(typeof node.addEventListener==='function'){node.addEventListener('input',handler);node.addEventListener('change',handler);}
var row=E('label',{'class':'hv-wizard-field hv-fool-field'},[E('span',{},title),node,hint,error]);
check();
return {row:row,check:check,node:node,error:error};
}
function foolGate(button,checks){
var ok=true;checks.forEach(function(check){if(!check())ok=false;});
if(button){button.fool_checks=checks;button.disabled=!ok||!!button.fool_lock;if(button.setAttribute)button.setAttribute('aria-disabled',button.disabled?'true':'false');}
return ok;
}

var FOOL_LOCKS=Object.create(null);
function foolLabelTarget(button,opts){return opts&&opts.status?opts.status:button;}
function foolShow(button,opts,text){
var target=foolLabelTarget(button,opts);
if(!button.fool_saved){
button.fool_saved={snapshot:target.childNodes?Array.prototype.slice.call(target.childNodes):null,text:target.textContent,title:button.getAttribute?button.getAttribute('title'):null,aria:button.getAttribute?button.getAttribute('aria-label'):null};
}
target.textContent=text;
if(opts&&opts.status){button.setAttribute('title',text);}
}
function foolRestore(button,opts){
var saved=button.fool_saved,target=foolLabelTarget(button,opts);
if(!saved)return;
if(saved.snapshot&&saved.snapshot.length&&typeof target.appendChild==='function'){target.textContent='';saved.snapshot.forEach(function(n){target.appendChild(n);});}
else target.textContent=saved.text==null?'':saved.text;
if(opts&&opts.status){if(saved.title==null){if(button.removeAttribute)button.removeAttribute('title');}else button.setAttribute('title',saved.title);}
button.fool_saved=null;
}
function foolPause(button,lock,opts){
lock.left=FOOL_PAUSE_SECONDS;
button.disabled=true;
function tick(){
if(lock.left>0){
lock.display=lock.left;
lock.watchers.forEach(function(w){foolShow(w.button,w.opts,bi('Wait '+lock.left+' s','Подождите '+lock.left+' с'));});
lock.left--;
lock.timer=setTimeout(tick,1000);
return;
}
lock.timer=null;lock.phase='idle';
if(lock.key)delete FOOL_LOCKS[lock.key];
lock.watchers.forEach(function(w){
w.button.fool_lock=null;foolRestore(w.button,w.opts);
if(w.button.fool_checks)foolGate(w.button,w.button.fool_checks);else w.button.disabled=w.disabled;
});
lock.watchers=[];
}
lock.phase='pause';tick();
}
function guardedAction(button,fn,opts){
opts=opts||{};
var key=opts.key||null,existing=key?FOOL_LOCKS[key]:button.fool_lock;
if(existing){guardResume(button,key,opts);return Promise.resolve(undefined);}
var lock={key:key,phase:'work',left:0,timer:null,watchers:[]};
if(key)FOOL_LOCKS[key]=lock;
foolWatch(button,lock,opts);
var promise;
try{promise=Promise.resolve(fn());}catch(error){promise=Promise.reject(error);}
function finish(){foolPause(button,lock,opts);}
return promise.then(function(value){finish();return value;},function(error){
var code=error&&safeCode(error.code)?error.code:(opts.failCode||'UI-ACTION-FAILED');
ui.addNotification(null,E('p',{},[errorCodeLink(code),' · ',bi('The request did not finish and its result is not confirmed. Check the current state, then try again if needed.','Запрос не завершился, его результат не подтверждён. Проверьте текущее состояние и при необходимости повторите.')]));
finish();
});
}
function guardResume(button,key,opts){
var lock=key?FOOL_LOCKS[key]:button.fool_lock;
if(!lock)return button;
foolWatch(button,lock,opts||{});
return button;
}
function foolWatch(button,lock,opts){
if(!lock.watchers.some(function(w){return w.button===button;}))lock.watchers.push({button:button,opts:opts,disabled:!!button.disabled});
button.disabled=true;button.fool_lock=lock;
foolShow(button,opts,lock.phase==='pause'?bi('Wait '+lock.display+' s','Подождите '+lock.display+' с'):bi('Working…','Выполняется…'));
}
function confirmAction(title,paragraphs,confirmLabel,onConfirm,danger,onCancel){
var confirmed=false;
var body=(paragraphs||[]).map(function(text){return E('p',{},text);});
body.unshift(E('p',{'class':'hv-fool-ask'},bi('Are you sure?','Вы уверены?')));
var buttons=E('div',{'class':'hv-wizard-actions'},[
E('button',{'type':'button','class':'cbi-button hv-confirm-cancel','click':function(){if(confirmed)return;confirmed=true;ui.hideModal();if(onCancel)return onCancel();}},bi('Cancel','Отмена')),
E('button',{'type':'button','class':'cbi-button '+(danger?'cbi-button-negative hv-danger-action':'cbi-button-action hv-primary-action')+' hv-confirm-ok','click':function(){if(confirmed)return;confirmed=true;ui.hideModal();return onConfirm();}},confirmLabel)]);
ui.showModal(title,body.concat([buttons]));
}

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
var UI_TIMER_NODES=[];
function uiOperationTimerText(status,now){
status=status||{};var timing=status.switch_timing;UI_SWITCH_AVG=timing&&Number.isFinite(timing.avg_seconds)&&timing.avg_seconds>0&&timing.avg_seconds<=600?timing.avg_seconds:null;var manual=manualOperationModel(status,now),transition=typeof uiTransitionModel==='function'?uiTransitionModel(status,now):{live:false};
if(manual.busy)return manual.uncertain?bi('Result not confirmed','Результат не подтверждён')+(Number.isFinite(manual.elapsed)?' · '+uiClock(manual.elapsed)+bi(' elapsed',' прошло'):''):uiOperationTimer(manual.stage,manual.elapsed,Number.isFinite(manual.deadline)?manual.deadline-now:null,manual.checking,!!(status.manual_switch_control&&status.manual_switch_control.instant===true));
var command=typeof autoCommandPending!=='undefined'&&(autoCommandPending||autoObservedOperation),elapsed=command?autoElapsedMs(command)/1000:transition.started?now-transition.started:null;
if(transition.live)return uiTransitionText(transition,elapsed,now);
if(command)return uiOperationTimer(null,elapsed,null,false);
return '';
}
function uiTransitionText(transition,elapsed,now){return uiOperationTimer(transition.state,elapsed,transition.deadline-now,transition.phase==='checking');}
function uiTimerNode(status,now){var node=E('span',{'class':'hv-op-timer','data-op-timer':'1'},uiOperationTimerText(status,now));node.hvStatus=status;UI_TIMER_NODES.push(node);return node;}
function uiTimerTick(){
if(typeof autoCountdownTick==='function')autoCountdownTick();
UI_TIMER_NODES=UI_TIMER_NODES.filter(function(node){return node.isConnected!==false;}).slice(-40);
UI_TIMER_NODES.forEach(function(node){var status=node.hvStatus,text=uiOperationTimerText(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000);if(node.textContent!==text)node.textContent=text;});
}
function manualFresh(time,now,limit){return Number.isFinite(time)&&now-time>=-5&&now-time<=limit;}
function manualResultFresh(row,now){
var stamp=row.updated_at,id=row.request_id,tick=manualClockTick();
if(!Number.isFinite(stamp)||stamp<0)return false;
var known=typeof id==='string'&&/^[a-f0-9]{32}$/.test(id),first=known?MANUAL_RESULT_SEEN.get(id):undefined;
if(known&&first===undefined){first=tick;MANUAL_RESULT_SEEN.set(id,first);}
return (!known||tick-first>=0&&tick-first<=300000)&&(manualFresh(stamp,now,300)||known&&stamp>now+5);
}
function manualHoldText(){return bi('Channel selected manually and held. Resume Auto restores normal selection; failover protection remains active.','Канал выбран вручную и удерживается. «Возобновить Auto» возвращает обычный автовыбор; защита при отказе сохраняется.');}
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
function manualRecordedResult(status,now){
var request=status.manual_switch||{};
if(status.rpc_error||status.error||!observationFresh(status,now)||!manualFresh(request.updated_at,now,300)||request.state!=='COMPLETED'||request.completed!==true||request.code!=='MANUAL-ALREADY-SELECTED')return null;
return E('p',{'data-manual-result':'already-selected'},[typeof errorCodeLink==='function'?errorCodeLink(request.code):request.code,' · ',bi('Last manual request: the channel was already selected and verified; no additional switch was needed.','Последний ручной запрос: канал уже был выбран и проверен; повторное переключение не потребовалось.')]);
}
function manualFailureResult(status,now){
var saved=MANUAL_SWITCH_FEEDBACK,current=status.manual_switch||{},row=saved&&(!/^[a-f0-9]{32}$/.test(saved.request_id)||!/^[a-f0-9]{32}$/.test(current.request_id)||saved.request_id===current.request_id)&&(!Number.isFinite(current.updated_at)||current.updated_at<saved.updated_at)?saved:current;
if(['REFUSED','CANCELLED','UNCONFIRMED'].indexOf(row.state)<0||row.completed!==false||!manualResultFresh(row,now))return null;
var code=typeof row.code==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(row.code)?row.code:'MANUAL-REQUEST-UNCONFIRMED';
var label=row.state==='CANCELLED'?bi('Switch cancelled: ','Переключение отменено: '):row.state==='UNCONFIRMED'?bi('Switch result not confirmed: ','Результат переключения не подтверждён: '):bi('Switch refused: ','Переключение отклонено: ');
return E('div',{'class':'hv-manual-error','data-manual-diagnostic':'last-request','role':'status'},[E('strong',{},label+code),E('p',{},manualReason([code]))]);
}
function renderManualSwitch(status,inventory){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),model=manualControlModel(status,now),buttons=[],labels={},actionMarks={},signals={},settings=(inventory||{}).settings||{},ns=status.native_failover||{},route=status.channel_path||{},profiles=status.profiles||[];
var source=profiles.filter(function(p){return p.id===(settings.plan_source||route.source_profile_id||ns.source);})[0],target=profiles.filter(function(p){return p.id===(settings.plan_target||route.target_profile_id||ns.target);})[0];
var selection=manualSelectionModel(status,source,target,now),recovery=typeof uiRecoveryModel==='function'?uiRecoveryModel(status,now):null,liveTransition=typeof uiTransitionModel==='function'&&uiTransitionModel(status,now).live;
var held=model.mode==='continuous-pair'&&['source','target'].indexOf(model.hold)>=0;
var pendingDirection=model.busy?model.direction:selection.moving?(ns.state==='RESTORING'||ns.reason==='PAIR-CONNECTING'||ns.reason==='PAIR-WAITING-PROBES'?'primary':'reserve'):null;
function notice(text){ui.addNotification(null,E('p',{},text));}
function button(direction,label){
var resume=direction==='resume',profile=direction==='primary'?source:target,enabled=model[direction].allowed&&(resume?held:!!profile&&!!selection.selected&&selection.selected!==direction&&!selection.code&&!selection.moving&&profileHealth(profile,now).state==='healthy'),n=E('button',{'type':'button','class':'cbi-button cbi-button-action','data-manual-direction':direction,'disabled':enabled?null:'','click':function(){
var at=typeof statusNow==='function'?statusNow(status):Date.now()/1000,live=manualSelectionModel(status,source,target,at);
if(MANUAL_SWITCH_PENDING||!enabled||!manualControlModel(status,at)[direction].allowed||!resume&&(!live.selected||live.selected===direction||live.code||live.moving))return;
var operation={direction:direction,request_id:null,previous:(status.manual_switch||{}).request_id,baseline:Number.isFinite(status.server_time)?status.server_time:(status.manual_switch_control||{}).time||status.time,t0:Date.now(),tick:manualClockTick(),acknowledged:false,uncertain:false};
MANUAL_SWITCH_OPERATION=operation;MANUAL_SWITCH_FEEDBACK=null;MANUAL_SWITCH_PENDING=true;MANUAL_SWITCH_DIRECTION=direction;
buttons.forEach(function(node){node.disabled=true;var key=node.hvManualDirection;if(key==='primary'||key==='reserve'){node.setAttribute('class','hv-manual-channel hv-manual-'+(node.hvTone==='red'?'red':key===direction?'switching':'yellow'));if(labels[key])labels[key].textContent=bi('Waiting for the router','Ждём роутер');if(actionMarks[key])actionMarks[key].textContent=key===direction?bi('Switching…','Переключение…'):bi('Wait','Подождите');if(signals[key])signals[key].setAttribute('data-active','false');}});
if(typeof uiOperationRefresh==='function')uiOperationRefresh(false);var request;
try{var call=model.mode==='continuous-pair'?rpc.declare({object:'homensai-vpn',reject:true,reject:true,method:'pair_manual',params:['direction','control_revision','request_source'],expect:{}}):rpc.declare({object:'homensai-vpn',reject:true,reject:true,method:'manual_switch',params:['direction','control_revision','request_source'],expect:{}});request=call(direction,model.revision,'manual');}catch(e){request=Promise.reject(e);}
return Promise.resolve(request).then(function(result){
if(MANUAL_SWITCH_OPERATION!==operation)return;
if(result&&result.accepted===true&&result.queued===true&&result.completed===false&&typeof result.request_id==='string'&&/^[a-f0-9]{32}$/.test(result.request_id)){operation.request_id=result.request_id;operation.acknowledged=true;}
else if(result&&result.accepted===false&&result.queued!==true){
var codes=Array.isArray(result.blockers)?result.blockers.filter(function(c){return typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c);}):[];
var running=['PAIR-MANUAL-BUSY','TRANSACTION-IN-PROGRESS'].indexOf(codes[0])>=0;
MANUAL_SWITCH_FEEDBACK=running?null:{state:'REFUSED',completed:false,updated_at:typeof statusNow==='function'?statusNow(status):Date.now()/1000,code:codes[0]||'MANUAL-REQUEST-UNCONFIRMED'};
MANUAL_SWITCH_OPERATION=null;MANUAL_SWITCH_PENDING=false;MANUAL_SWITCH_DIRECTION=null;
var timer=running?uiOperationTimerText(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000):'';
notice(running?bi('Not sent again: an operation is already running','Повторно не отправлено: операция уже выполняется')+(timer?' · '+timer:''):manualReason(codes));
}else operation.uncertain=true;
}).catch(function(){if(MANUAL_SWITCH_OPERATION===operation)operation.uncertain=true;}).finally(function(){buttons.forEach(function(node){node.disabled=true;});if(typeof uiOperationRefresh==='function')uiOperationRefresh();});
}},label);n.hvManualDirection=direction;buttons.push(n);return n;
}
function signal(direction,active){
var icons=[
'<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
'<rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 18h.01M10 18h.01M17 14V2M2 6a16 16 0 0 1 20 0M5 9a11 11 0 0 1 9-1"/>',
'<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/>'
];
var names=[bi('Computer','Компьютер'),bi('Router','Роутер'),bi('VPN server','VPN-сервер')],parts=[];
icons.forEach(function(paths,index){
if(index)parts.push(E('span',{'class':'hv-signal-wire','aria-hidden':'true'},[E('i',{}),E('i',{}),E('i',{})]));
var icon=E('span',{'class':'hv-signal-device','aria-hidden':'true'});
icon.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+paths+'</svg>';
parts.push(E('span',{'class':'hv-signal-node'},[icon,E('span',{},names[index])]));
});
var diagram=E('span',{'class':'hv-channel-signal','data-active':active?'true':'false','role':'img','aria-label':bi('Computer connected through the router to the VPN server','Компьютер подключён через роутер к VPN-серверу')},parts);
signals[direction]=diagram;return diagram;
}
function choice(direction,profile,role){
var selected=selection.selected===direction,pending=model.busy||selection.moving;
var health=profile?profileHealth(profile,now).state:'unknown';
var stale=!!status.rpc_error||!!status.error||!observationFresh(status,now);
if(stale||selection.code&&health==='healthy')health='unknown';
var tone=channelLampTone(status,inventory,direction==='primary'?'source':'target',now);
if(!pending&&tone.carrier&&tone.color==='green')selected=true;
var waiting=!pending&&health==='healthy'&&!selected;
var color=pending?(tone.color==='red'||tone.color==='grey'?tone.color:pendingDirection===direction?'switching':'yellow'):tone.color;
var protocol=profile?(typeof protocolLabel==='function'?protocolLabel(profile):profile.protocol==='wireguard'?'WireGuard':'OpenVPN'):bi('Profile not chosen','Профиль не выбран');
var healthText=selection.code?bi('Traffic selection is not verified','Выбор канала трафика не подтверждён')+' · '+selection.code:waiting?channelAliveText(direction,status,now):pending?(model.uncertain?bi('Request not confirmed','Запрос не подтверждён'):pendingDirection===direction?bi('Switching','Переключение'):bi('Waiting for the router','Ждём роутер')):!selected?(health==='healthy'?channelAliveText(direction,status,now):bi('Internet channel not in use','Интернет-канал не задействован')):health==='healthy'?(direction==='primary'?bi('Internet: primary channel in use','Интернет: задействован основной канал'):bi('Internet: reserve in use','Интернет: задействован резерв')):health==='failed'?bi('Internet: connection check failed','Интернет: ошибка проверки соединения')+(profile&&profile.code?' · '+profile.code:''):health==='inactive'?bi('Internet: VPN tunnel disconnected','Интернет: VPN-туннель отключён'):bi('Internet: checking the connection','Интернет: выполняется проверка соединения');
var country=profile&&typeof countryLabel==='function'?countryLabel(profile):null;
var indicator=E('strong',{'class':'hv-manual-health hv-health-'+health},healthText);labels[direction]=indicator;
var action=E('b',{'class':'hv-manual-enable'},pending?bi('Wait','Подождите'):selected?bi('In use','Используется'):bi('Switch to this channel','Переключиться на канал'));actionMarks[direction]=action;
var card=button(direction,[E('small',{},role),E('strong',{'class':'hv-manual-protocol'},protocol),country?E('span',{},country):null,typeof endpointText==='function'?E('small',{},endpointText(profile,now)):null,typeof renderChannelPing==='function'?renderChannelPing(profile,status,now):null,signal(direction,selected&&health==='healthy'&&!pending),indicator,
action,pending&&pendingDirection===direction?uiTimerNode(status,now):null].filter(Boolean));
card.setAttribute('class','hv-manual-channel hv-manual-'+color);card.hvTone=tone.color;card.setAttribute('aria-pressed',selected?'true':'false');card.setAttribute('data-selected',selected?'true':'false');
if(selected&&!pending)card.disabled=true;
if(!selected&&!pending&&card.disabled)action.textContent=bi('Switch unavailable','Переключение недоступно');
var reasonBody=!selected&&card.disabled?(pending?(model.uncertain?bi('The result is not confirmed. Refreshing the router state; Stop remains available.','Результат не подтверждён. Обновляем состояние роутера; Stop остаётся доступен.'):bi('A switch is running: wait for its result.','Идёт переключение: дождитесь результата.')):recovery?[E('strong',{},(recovery.code==='SWITCH-RESULT-UNCONFIRMED'?bi('Switch result not confirmed','Результат переключения не подтверждён'):bi('Recovery needed','Нужно восстановление'))+' · '),typeof errorCodeLink==='function'?errorCodeLink(recovery.code):recovery.code]:selection.code?manualReason([selection.code]):!selection.selected?bi('Channel selection is not verified.','Выбор канала не подтверждён.'):manualReason(model[direction].blockers)):null;
var reason=reasonBody?E('p',{'class':'hv-manual-diagnostic','id':'hv-manual-reason-'+direction,'data-manual-diagnostic':direction,'role':'status'},reasonBody):null;
if(reason)card.setAttribute('aria-describedby','hv-manual-reason-'+direction);
return E('div',{'class':'hv-manual-choice'},[card,reason||E('p',{'class':'hv-manual-diagnostic hv-manual-diagnostic-empty','aria-hidden':'true'},'')]);
}
return E('section',{'class':'hv-chart-card hv-manual-switch','data-manual-controls':'1'},[
E('h3',{},bi('Manual channel switch','Ручное переключение канала')),
recovery&&!model.busy?E('div',{'class':'hv-manual-error','data-manual-recovery':recovery.code,'role':'status'},[E('strong',{},(recovery.code==='SWITCH-RESULT-UNCONFIRMED'?bi('Switch result not confirmed: ','Результат переключения не подтверждён: '):bi('Recovery needed: ','Нужно восстановление: '))+recovery.code),E('p',{},uiRecoveryText(recovery))]):null,
typeof renderLatencyRecommendation==='function'?renderLatencyRecommendation(status,inventory,'manual'):null,
E('div',{'class':'hv-manual-channel-grid'},[choice('primary',source,bi('Primary channel','Основной канал')),choice('reserve',target,bi('Reserve channel','Резервный канал'))]),
manualRecordedResult(status,now),
E('p',{},bi('Green: carries your traffic; Auto keeps watching it. Yellow: alive, you can switch to it. Grey: waiting for the router. Red: error. A manual switch never turns Auto off: if the chosen channel fails, Auto moves traffic to the other one.','Зелёный — несёт ваш трафик, Auto следит за ним. Жёлтый — живой, на него можно переключиться. Серый — ждём роутер. Красный — ошибка. Ручное переключение не выключает Auto: если выбранный канал откажет, Auto переведёт трафик на другой.')),
false&&!selection.selected&&!selection.moving&&!selection.off?E('p',{'role':'status'},bi('The router has not returned a verified channel selection yet. Updating its policy state; no channel is assumed active from a button press.','Роутер ещё не передал проверенный выбор канала. Обновляем состояние маршрутизации; нажатие кнопки само по себе не означает, что канал выбран.')):null,
!model.busy?manualFailureResult(status,now):null,
model.busy||liveTransition?E('p',{'class':'hv-op-line','data-manual-timer':'1'},uiTimerNode(status,now)):null,
model.busy?E('p',{'role':'status','data-manual-operation':model.uncertain?'unconfirmed':'pending'},model.uncertain?bi('The switch result is not confirmed. Waiting for a fresh result from the router; you can press Auto to stop.','Результат переключения не подтверждён. Ждём актуальный ответ роутера; можно нажать Auto для остановки.'):bi('A switch request is pending. Wait for confirmation or press the Auto power button to stop.','Запрос переключения ожидает подтверждения. Дождитесь результата или нажмите кнопку Auto для остановки.')):null
].filter(Boolean));
}

var autoLivePoints=[],autoLiveKey='',autoLiveContext=null,autoLivePollAdded=false,autoLiveCall=null;
var AUTO_LIVE_COLORS={source:'#16a34a',target:'#2563eb',off:'#64748b',down:'#dc2626',blocked:'#9333ea'};
function autoLiveBothDown(status,inventory,now){
var rows=(status||{}).profiles;if(!Array.isArray(rows)||!rows.length||!observationFresh(status,now))return false;
var ids=typeof rolePairIds==='function'?rolePairIds(status,inventory||{},now):[];
if(ids.length!==2||!ids[0]||!ids[1]||ids[0]===ids[1])return false;
return ids.every(function(id){var p=rows.filter(function(r){return r&&r.id===id;})[0];return p&&observationFresh(p,now)&&!(p.code==null&&p.dns_ok===true&&p.https_success>=2);});
}
function autoLiveSample(status,now,inventory){
status=status||{};
var ns=(status||{}).native_failover||{},valid=Number.isFinite(now)&&!status.rpc_error&&!(status.speed_pause&&status.speed_pause.active)&&observationFresh(status,now)&&Number.isFinite(ns.time)&&now-ns.time>=-5&&now-ns.time<=30;
var kind='unknown',state=String(ns.state||'UNKNOWN');
var path=typeof channelPathSelection==='function'?channelPathSelection(status,now,ns.source,ns.target):{authoritative:ns.mode==='continuous-pair',selected:null,moving:false,code:ns.mode==='continuous-pair'?'KERNEL-POLICY-UNVERIFIED':null};
if(valid){
var intent=status.auto_control||{},pairRunning=intent.requested==='on'&&intent.pair_phase==='RUNNING';
if(['DISABLED','STOPPED','EXPIRED'].indexOf(state)>=0||state==='ROLLED-BACK'&&!pairRunning)kind='off';
else if(path.authoritative)kind=path.moving?'switching':path.selected?(path.selected===(status.channel_path||{}).source_profile_id?'source':'target'):state==='BLOCKED'||state==='FAILED'?'blocked':'unknown';
else if(state==='OBSERVING'&&ns.certified===true)kind='source';
else if(['COMMITTED','DEGRADED-ON-RESERVE','STOPPED-ON-RESERVE'].indexOf(state)>=0)kind='target';
else if(['ARMED','APPLYING','WAIT-CLIENT','RESTORING'].indexOf(state)>=0)kind='switching';
else if(['DISABLED','STOPPED','EXPIRED','ROLLED-BACK'].indexOf(state)>=0)kind='off';
else if(['BLOCKED','FAILED'].indexOf(state)>=0)kind='blocked';
}
if(Number.isFinite(now)&&!status.rpc_error&&autoLiveBothDown(status,inventory,now))kind='down';
var codes=Array.isArray(ns.blockers)?ns.blockers.slice(0,3):[];if(path.code&&codes.indexOf(path.code)<0)codes.push(path.code);
return {time:now,stamp:valid?ns.time:null,kind:kind,state:state,selected_profile_id:path.selected,codes:codes};
}
function autoLiveAppend(points,sample){
var rows=points.slice(-599),last=rows[rows.length-1];
if(!Number.isFinite(sample.time)||last&&sample.time<last.time)return rows;
if(last&&sample.time===last.time){rows[rows.length-1]=sample;return rows;}
if(last&&sample.stamp!==null&&last.stamp!==null&&sample.stamp<last.stamp)return rows;
rows.push(sample);
return rows.filter(function(p){return sample.time-p.time<=1800;});
}
function autoLiveSegments(points){
var rows=[];
for(var i=1;i<points.length;i++){
var a=points[i-1],b=points[i],gap=b.time-a.time;
rows.push({a:a,b:b,kind:a.kind,gap:gap>15||!AUTO_LIVE_COLORS[a.kind]||!AUTO_LIVE_COLORS[b.kind]});
}
return rows;
}
function autoLiveDisplayPoints(points){
var last=null,previous=null;
return points.map(function(point){
if(previous&&point.time-previous.time>15)last=null;
var kind=point.kind;
if(kind==='switching')kind=last||'unknown';
else if(!AUTO_LIVE_COLORS[kind])last=null;
if(AUTO_LIVE_COLORS[kind])last=kind;
previous=point;return Object.assign({},point,{kind:kind});
});
}
function autoLiveLabel(kind){return kind==='source'?bi('Primary selected','Выбран основной'):kind==='target'?bi('Reserve selected','Выбран резерв'):kind==='switching'?bi('Starting / switching / restoring','Запуск / переключение / восстановление'):kind==='off'?bi('Auto off','Auto выключен'):kind==='down'?bi('No working channel: both channels fail the router checks','Нет работающего канала: оба канала не проходят проверки роутера'):kind==='blocked'?bi('Auto is blocked, the route is not being managed','Auto заблокирован, маршрутом никто не управляет'):bi('No fresh confirmation: Auto is not running or the data is old','Нет свежего подтверждения: Auto не работает или данные устарели');}
function autoLiveSvg(tag,attributes,text){
var node=document.createElementNS('http://www.w3.org/2000/svg',tag);
Object.keys(attributes||{}).forEach(function(key){node.setAttribute(key,String(attributes[key]));});
if(text!==undefined)node.textContent=text;
return node;
}
function drawAutoLive(root,status,inventory){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),settings=(inventory||{}).settings||{},ns=(status||{}).native_failover||{};
var key=[settings.plan_source||ns.source||'',settings.plan_target||ns.target||''].join('|');
if(key!==autoLiveKey){autoLivePoints=[];autoLiveKey=key;}
var sample=autoLiveSample(status,now,inventory);autoLivePoints=autoLiveAppend(autoLivePoints,sample);
var width=Math.max(280,Math.min(720,root.clientWidth||document.documentElement.clientWidth-80||720));
var points=autoLiveDisplayPoints(autoLivePoints),from=Math.max(now-1800,Math.min(now-60,points.length?points[0].time:now-60)),span=now-from,left=width<480?88:122,right=width-16;
var displayed=points.length?points[points.length-1]:sample;
var x=function(t){return left+(t-from)/span*(right-left);};
var y=function(kind){return kind==='source'?44:kind==='target'?91:132;};
var svg=autoLiveSvg('svg',{viewBox:'0 0 '+width+' 168',width:'100%',height:'168',role:'img','aria-label':bi('Live selected VPN route over time','Выбранный VPN-маршрут в реальном времени')});
[['source',bi('Primary','Основной')],['target',bi('Reserve','Резерв')],['off',bi('Off / no channel','Выкл. / нет канала')]].forEach(function(row){var yy=y(row[0]);svg.appendChild(autoLiveSvg('line',{x1:left,y1:yy,x2:right,y2:yy,stroke:'#cbd5e1','stroke-dasharray':'3 5'}));svg.appendChild(autoLiveSvg('text',{x:6,y:yy+4,fill:'currentColor','font-size':12},row[1]));});
autoLiveSegments(points).forEach(function(segment){if(segment.gap)return;var a=segment.a,b=segment.b;svg.appendChild(autoLiveSvg('path',{d:'M '+x(a.time)+' '+y(a.kind)+' H '+x(b.time)+' V '+y(b.kind),fill:'none',stroke:AUTO_LIVE_COLORS[segment.kind],'stroke-width':3}));});
var lastRoute=null,changes=[];
points.forEach(function(point){if(point.kind==='source'||point.kind==='target'){if(lastRoute&&lastRoute.kind!==point.kind)changes.push(point);lastRoute=point;}});
changes.slice(-5).forEach(function(point){var xx=x(point.time);svg.appendChild(autoLiveSvg('line',{x1:xx,y1:23,x2:xx,y2:106,stroke:AUTO_LIVE_COLORS[point.kind],'stroke-dasharray':'2 3'}));svg.appendChild(autoLiveSvg('text',{x:Math.max(left,Math.min(right-54,xx+3)),y:17,fill:'currentColor','font-size':10},new Date(point.time*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB')));});
if(points.length&&AUTO_LIVE_COLORS[displayed.kind])svg.appendChild(autoLiveSvg('circle',{cx:x(displayed.time),cy:y(displayed.kind),r:5,fill:AUTO_LIVE_COLORS[displayed.kind]}));
[from,from+span/2,from+span].forEach(function(stamp){svg.appendChild(autoLiveSvg('text',{x:x(stamp),y:157,'text-anchor':stamp===from?'start':stamp===from+span?'end':'middle',fill:'currentColor','font-size':10},new Date(stamp*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB')));});
while(root.firstChild)root.removeChild(root.firstChild);
root.appendChild(E('h3',{},bi('Live channel switching','Переключение каналов в реальном времени')));
root.appendChild(E('p',{'class':'hv-auto-live-state'},autoLiveLabel(sample.kind)+' · '+new Date(now*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB')));
root.appendChild(svg);
root.appendChild(E('p',{'class':'hv-muted'},bi('Green: primary · Blue: reserve · Grey: off · Purple: Auto blocked · Red: no working channel. During a transition the last confirmed route is held until a new one is confirmed; missing observations leave a gap. Updated every 2 seconds while open. This shows confirmed route selection, not bandwidth or external-LAN verification.','Зелёный: основной · Синий: резерв · Серый: выключено · Фиолетовый: Auto заблокирован · Красный: нет работающего канала. При переходе остаётся последний подтверждённый маршрут до подтверждения нового; отсутствие данных показано разрывом. Обновление каждые 2 секунды, пока страница открыта. График показывает подтверждённый выбор маршрута, а не скорость или проверку внешнего LAN.')));
}
function renderAutoLive(status,inventory){
var root=E('div',{'id':'hv-auto-live-chart','class':'hv-auto-live-chart'});
autoLiveContext={status:status,inventory:inventory};drawAutoLive(root,status,inventory);
if(!autoLivePollAdded&&typeof poll!=='undefined'){
autoLivePollAdded=true;
poll.add(function(){
var node=document.getElementById('hv-auto-live-chart');
if(!node||!node.getClientRects().length||typeof document!=='undefined'&&document.hidden)return Promise.resolve();
if(!autoLiveCall)autoLiveCall=rpc.declare({object:'homensai-vpn',reject:true,method:'auto_live',expect:{}});
return autoLiveCall().then(function(live){if(document.getElementById('hv-auto-live-chart')===node)drawAutoLive(node,live,autoLiveContext.inventory);}).catch(function(){if(document.getElementById('hv-auto-live-chart')===node)drawAutoLive(node,{rpc_error:true},autoLiveContext.inventory);});
},2);
}
return root;
}
var autoDayHours=24;
function autoDayWindow(value){var n=Number(value);return Number.isInteger(n)&&n>=1&&n<=24?n:24;}
try{if(typeof window!=='undefined'&&window.sessionStorage)autoDayHours=autoDayWindow(window.sessionStorage.getItem('homensai-vpn-day-hours'));}catch(e){}
function autoDaySegments(history,now,hours){
if(!history||!Array.isArray(history.segments)||!Number.isFinite(now))return [];
var from=now-autoDayWindow(hours)*3600,last=null,previousEnd=null,rows=[];
history.segments.slice(-4096).forEach(function(row){
if(!row||['source','target','off','unknown','switching','blocked','down'].indexOf(row.kind)<0||!Number.isFinite(row.start)||!Number.isFinite(row.end)||row.start>row.end||row.start>now||row.end>now+5){last=null;previousEnd=null;return;}
if(previousEnd!==row.start)last=null;
var kind=row.kind==='switching'?last:row.kind;
previousEnd=row.end;
if(!AUTO_LIVE_COLORS[kind]){last=null;return;}
last=kind;if(row.end>from)rows.push({start:Math.max(from,row.start),end:Math.min(now,row.end),kind:kind});
});return rows;
}
function autoDayFailures(history,now,hours){
var from=now-autoDayWindow(hours)*3600,bins=[],totals={source:0,target:0},excluded=0;
function routes(){return {source:0,target:0,off:0,unrecorded:0};}
for(var i=0;i<autoDayWindow(hours);i++)bins.push({start:from+i*3600,source:0,target:0,selected:routes(),routes:{source:routes(),target:routes()}});
((history||{}).events||[]).forEach(function(row){
if(!Array.isArray(row)||!Number.isFinite(row[0])||row[0]<from||row[0]>now)return;
if(['source','target'].indexOf(row[1])<0){excluded++;return;}
var bin=bins[Math.min(bins.length-1,Math.floor((row[0]-from)/3600))],selected=['source','target','off'].indexOf(row[2])>=0?row[2]:'unrecorded';
bin[row[1]]++;totals[row[1]]++;bin.selected[selected]++;bin.routes[row[1]][selected]++;
});return {bins:bins,totals:totals,excluded:excluded};
}
function drawAutoFailures(plot,history,now,hours,width,left,right){
while(plot.firstChild)plot.removeChild(plot.firstChild);
var data=autoDayFailures(history,now,hours),max=Math.max(1,...data.bins.map(function(b){return Math.max(b.source,b.target);}));
var labels={source:bi('Primary','Основной'),target:bi('Reserve','Резервный')},colors={source:'#2563eb',target:'#e07816'};
var routeLabels={source:bi('primary','основной'),target:bi('reserve','резерв'),off:bi('Auto off','Auto выключен'),unrecorded:bi('route not recorded','маршрут не записан')};
plot.appendChild(E('h3',{},bi('Failure episodes · last '+hours+' h','Отказы каналов · последние '+hours+' ч')));
plot.appendChild(E('div',{'class':'hv-failure-legend'},['source','target'].map(function(role){return E('span',{'class':'hv-failure-key','data-failure-role':role},[E('span',{'aria-hidden':'true','style':'background:'+colors[role]}),labels[role]+': '+data.totals[role]]);})));
var svg=autoLiveSvg('svg',{viewBox:'0 0 '+width+' 175',width:'100%',height:175,role:'img','aria-label':bi('Primary failures in blue; reserve failures in orange; episodes per hour','Отказы основного — синим, резервного — оранжевым; эпизоды по часам')});
[0,max].forEach(function(n){var y=135-n/max*100;svg.appendChild(autoLiveSvg('line',{x1:left,x2:right,y1:y,y2:y,stroke:'#cbd5e1'}));svg.appendChild(autoLiveSvg('text',{x:left-8,y:y+4,'text-anchor':'end',fill:'currentColor','font-size':11},String(n)));});
var step=(right-left)/hours;
data.bins.forEach(function(bin,index){
['source','target'].forEach(function(role,j){
if(!bin[role])return;
var bar=autoLiveSvg('rect',{x:left+index*step+j*step/2,y:135-bin[role]/max*100,width:Math.max(.5,step/2-1),height:bin[role]/max*100,fill:colors[role],'data-failure-role':role});
var routes=Object.keys(routeLabels).filter(function(k){return bin.routes[role][k]>0;}).map(function(k){return routeLabels[k]+': '+bin.routes[role][k];}).join(', ');
bar.appendChild(autoLiveSvg('title',{},new Date(bin.start*1000).toLocaleString()+' — '+new Date((bin.start+3600)*1000).toLocaleTimeString()+' · '+labels[role]+': '+bin[role]+' · '+bi('Traffic route during these failures: ','Маршрут при этих отказах: ')+routes));svg.appendChild(bar);
});
});
[0,.5,1].forEach(function(f){svg.appendChild(autoLiveSvg('text',{x:left+(right-left)*f,y:160,'text-anchor':f===0?'start':f===1?'end':'middle',fill:'currentColor','font-size':10},new Date((now-hours*3600+f*hours*3600)*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB',{hour:'2-digit',minute:'2-digit'})));});
plot.appendChild(svg);
if(!data.totals.source&&!data.totals.target)plot.appendChild(E('p',{'class':'hv-muted'},bi('No failure episodes with saved channel roles in this window.','В этом окне пока нет отказов с сохранённой ролью.')));
plot.appendChild(E('p',{'class':'hv-muted'},bi('One outage is counted once until recovery. Blue: primary. Orange: reserve. Hover over a bar for the recorded traffic route.','Один отказ считается один раз до восстановления. Синий — основной, оранжевый — резервный. Наведите на столбец, чтобы увидеть записанный маршрут.')));
if(!history||history.details_dropped||!Number.isFinite(history.since)||history.since>now-hours*3600)plot.appendChild(E('p',{'class':'hv-muted'},bi('Incomplete history: only what was saved is shown.','История неполная: показано только то, что сохранилось.')));
}
function renderAutoDay(status){
var root=E('section',{'id':'hv-auto-day-chart','class':'hv-auto-live-chart hv-auto-day-chart'});
var failures=E('div',{'class':'hv-auto-failures'});
var heading=E('h3'),plot=E('div',{'class':'hv-auto-day-plot'}),value=E('output',{'for':'hv-auto-day-range','class':'hv-auto-day-window-value'});
var slider=E('input',{'type':'range','id':'hv-auto-day-range','min':1,'max':24,'step':1,'value':autoDayHours,'aria-label':bi('Graph window, 1 to 24 hours','Окно графика, от 1 до 24 часов'),'input':function(event){
autoDayHours=autoDayWindow(event.target.value);slider.value=autoDayHours;
try{window.sessionStorage.setItem('homensai-vpn-day-hours',String(autoDayHours));}catch(e){}
drawPlot();
}});
function drawPlot(){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),hours=autoDayWindow(autoDayHours),span=hours*3600;
var history=(((status||{}).accounting||{}).reliability||{}).route_history||{},segments=autoDaySegments(history,now,hours);
var width=Math.max(280,Math.min(720,document.documentElement.clientWidth-80||720)),left=width<480?88:122,right=width-16;
var from=now-span,x=function(t){return left+(t-from)/span*(right-left);},y=function(kind){return kind==='source'?44:kind==='target'?91:132;};
var svg=autoLiveSvg('svg',{viewBox:'0 0 '+width+' 168',width:'100%',height:'168',role:'img','aria-label':bi('Saved selected VPN route over the last '+hours+' hours','Сохранённый VPN-маршрут за последние '+hours+' ч')});
[['source',bi('Primary','Основной')],['target',bi('Reserve','Резерв')],['off',bi('Off / no channel','Выкл. / нет канала')]].forEach(function(row){
svg.appendChild(autoLiveSvg('line',{x1:left,x2:right,y1:y(row[0]),y2:y(row[0]),stroke:'#cbd5e1','stroke-dasharray':'3 5'}));
svg.appendChild(autoLiveSvg('text',{x:6,y:y(row[0])+4,fill:'currentColor','font-size':12},row[1]));
});
var previous=null;
segments.forEach(function(row){
if(previous&&previous.end===row.start&&previous.kind!==row.kind)svg.appendChild(autoLiveSvg('line',{x1:x(row.start),x2:x(row.start),y1:y(previous.kind),y2:y(row.kind),stroke:AUTO_LIVE_COLORS[row.kind],'stroke-width':2}));
var path=autoLiveSvg('line',{x1:x(row.start),x2:x(row.end),y1:y(row.kind),y2:y(row.kind),stroke:AUTO_LIVE_COLORS[row.kind],'stroke-width':3});
path.appendChild(autoLiveSvg('title',{},autoLiveLabel(row.kind)+' · '+new Date(row.start*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB')+' — '+new Date(row.end*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB')));svg.appendChild(path);previous=row;
});
[0,.25,.5,.75,1].forEach(function(fraction,index){var stamp=from+fraction*span;svg.appendChild(autoLiveSvg('text',{x:x(stamp),y:157,'text-anchor':index===0?'start':index===4?'end':'middle',fill:'currentColor','font-size':10},new Date(stamp*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB',{hour:'2-digit',minute:'2-digit'})));});
while(plot.firstChild)plot.removeChild(plot.firstChild);plot.appendChild(svg);
drawAutoFailures(failures,(((status||{}).accounting||{}).reliability||{}).failure_history,now,hours,width,left,right);
heading.textContent=bi('Channel switching · last '+hours+' h','Переключение каналов · последние '+hours+' ч');
value.textContent=hours+' '+bi('h','ч');slider.setAttribute('aria-valuetext',hours+' '+bi('hours','ч'));
}
root.appendChild(heading);root.appendChild(plot);
root.appendChild(E('div',{'class':'hv-auto-day-window'},[E('label',{'for':'hv-auto-day-range'},[bi('Graph window: ','Окно графика: '),value]),slider,E('div',{'class':'hv-auto-day-range-labels'},[E('span',{},bi('1 h','1 ч')),E('span',{},bi('24 h','24 ч'))])]));
root.appendChild(E('p',{'class':'hv-muted'},bi('History is saved on the router. Three levels: primary, reserve, off. During a transition the last confirmed route remains; missing data leaves a gap.','История хранится на роутере. Три уровня: основной, резерв, выключено. При переходе остаётся последний подтверждённый маршрут; отсутствие данных показано разрывом.')));
root.appendChild(failures);drawPlot();return root;
}

function autoRequestAcknowledged(result,stop){return !!result&&typeof result==='object'&&result.queued===true&&result.accepted!==false&&(stop||result.accepted===true);}
function autoWindowDeadline(intent,settings){
function positive(raw){
if(typeof raw==='number')return Number.isFinite(raw)&&raw>0?raw:0;
if(typeof raw!=='string')return 0;
raw=raw.trim();if(!raw)return 0;
if(/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(raw)){var n=Number(raw);return Number.isFinite(n)&&n>0?n:0;}
if(!/T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(raw))return 0;
var parsed=Date.parse(raw)/1000;return Number.isFinite(parsed)&&parsed>0?parsed:0;
}
return positive((intent||{}).until)||positive((settings||{}).native_until);
}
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

function autoNoInternetLink(){
return E('a',{'href':'#help','click':function(ev){if(typeof openHelpTopic==='function'){ev.preventDefault();openHelpTopic('no-internet');}}},bi('Help: no internet?','Справка: нет интернета?'));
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
['wgclient1','ovpnclient1'].forEach(function(name){AUTO_REMEDIES['autostart-'+name]={title:['Review '+name+' startup','Проверьте автозапуск '+name],path:['LuCI → Network → Interfaces → '+name+' → Edit → General Setup','LuCI → Сеть → Интерфейсы → '+name+' → Изменить → Основные настройки'],text:['After stopping Auto and verifying completed recovery, clear Bring up on boot for this interface, then Save & Apply. Auto manages its startup separately. This is a startup check, not a hardware acceleration failure.','После остановки Auto и подтверждённого завершения восстановления снимите Bring up on boot («Поднимать при загрузке») у этого интерфейса, затем Save & Apply («Сохранить и применить»). Auto управляет запуском отдельно. Это проверка автозапуска, а не ошибка аппаратного ускорения.'],route:'/cgi-bin/luci/admin/network/network'};});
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
['PAIR-EXTERNAL-POLICY-CHANGE','PAIR-EXTERNAL-NETWORK-CHANGE','PAIR-EXTERNAL-CONFIG-CHANGE','PAIR-RECOVERY-REQUIRED','PAIR-STATE-UNVERIFIED','PAIR-PROFILES-UNVERIFIED','EXISTING-TUNNEL-BINDING-UNVERIFIED','PAIR-PREPARATION-REQUIRED','PREP-HNAT-CONFIG','PREP-WGCLIENT1-AUTOSTART','PREP-OVPNCLIENT1-AUTOSTART','PREP-STOCK-VPN-BOOT','PREP-SFE-BOOT','PREP-SFE-AUTOLOAD','PREP-SFE-RUNTIME'].forEach(function(code){
if(!Object.prototype.hasOwnProperty.call(AUTO_BLOCKERS,code)){var guide=AUTO_REMEDIES[autoRemedyKey(code)];AUTO_BLOCKERS[code]=guide.title.slice();}
});
AUTO_REMEDIES.restart={title:['Router restart required','Нужна перезагрузка роутера'],path:['LuCI → System → Reboot','LuCI → Система → Перезагрузка'],text:['The boot/acceleration setting is saved and verified. Restart this router deliberately, then wait for fresh preparation checks before a separate Auto Start. The preparation button never reboots the router itself.','Настройка автозапуска/ускорения сохранена и проверена. Отдельно перезагрузите этот роутер, дождитесь новых проверок подготовки и затем явно запустите Auto. Кнопка подготовки сама роутер не перезагружает.'],route:'/cgi-bin/luci/admin/system/reboot'};
AUTO_BLOCKERS['PREPARATION-RESTART-REQUIRED']=AUTO_REMEDIES.restart.title.slice();
AUTO_BLOCKERS['PREPARATION-RECOVERY-REQUIRED']=['A preparation change needs recovery','Изменение подготовки требует восстановления'];
['source','target'].forEach(function(role){
var primary=role==='source',key=primary?'sourceboot':'targetboot';
AUTO_REMEDIES[key]={title:primary?['Disable primary VPN boot startup','Отключите автозапуск основного VPN']:['Disable reserve VPN boot startup','Отключите автозапуск резервного VPN'],path:['LuCI → Network → Interfaces → selected '+(primary?'primary':'reserve')+' VPN → Edit → General Setup','LuCI → Сеть → Интерфейсы → выбранный '+(primary?'основной':'резервный')+' VPN → Изменить → Основные настройки'],text:['Disable Bring up on boot for the selected client. Auto manages startup separately; the current connection is preserved.','Выключите «Поднимать при загрузке» для выбранного клиента. Auto управляет запуском отдельно; текущее подключение сохраняется.'],route:'/cgi-bin/luci/admin/network/network'};
AUTO_BLOCKERS['PREP-'+role.toUpperCase()+'-AUTOSTART']=AUTO_REMEDIES[key].title.slice();
});
var AUTO_LAN_ONLY=['LAN-TRIAL-REQUIRED','BOUNDED-DEADLINE-REQUIRED','SESSION-LOSS-NOT-ACCEPTED'];
function autoReadiness(status,inventory,now){
var ns=status.native_failover||{},settings=(inventory&&inventory.settings)||{},rows=status.profiles||[];
var monitorFresh=!status.rpc_error&&Number.isFinite(status.time)&&now-status.time>=-5&&now-status.time<=90;
var controllerFresh=monitorFresh&&Number.isFinite(ns.time)&&now-ns.time>=-5&&now-ns.time<=30;
function find(id){return rows.filter(function(p){return p.id===id;})[0];}
var source=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'source',now):find(settings.plan_source),target=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'target',now):find(settings.plan_target);
var configured=!!(settings.setup_complete&&source&&target&&source.id!==target.id);
var bothHealthy=configured&&profileHealth(source,now).state==='healthy'&&profileHealth(target,now).state==='healthy';
var technical=(Array.isArray(ns.blockers)?ns.blockers:[]).filter(function(code){return AUTO_LAN_ONLY.indexOf(code)<0;});
var certified=controllerFresh&&(ns.certified===true||ns.state==='COMMITTED'||ns.state==='DEGRADED-ON-RESERVE');
var steps=[
{key:'monitor',done:monitorFresh,
title:bi('Monitor is running','Мониторинг работает'),
hint:bi('The router status is missing or stale. Monitoring starts by itself; wait a minute and reload the page.','Статус роутера отсутствует или устарел. Мониторинг запускается сам: подождите минуту и обновите страницу.')},
{key:'profiles',done:bothHealthy,
title:bi('Primary and reserve are chosen and healthy','Основной и резервный профили выбраны и работают'),
hint:!configured?bi('Choose a primary and a different reserve in Settings → Channels: primary and reserve (Console: Channels → Change the channel pair).','Выберите основной и другой, резервный профиль: «Настройки → Каналы: основной и резерв» (в «Пульте» — «Каналы» → «Изменить пару каналов»).'):bi('Both tunnels must be connected and pass the DNS/HTTPS check. Connect them in GL.iNet VPN Dashboard.','Оба туннеля должны быть подключены и проходить проверку DNS/HTTPS. Подключите их в VPN Dashboard GL.iNet.')},
{key:'session',done:settings.native_session_loss===true,
title:bi('You accepted a brief call drop when switching','Вы согласились на короткий обрыв звонков при переключении'),
hint:bi('A switch can interrupt calls and downloads for a few seconds. Confirm this in Settings (System setup).','Переключение может на несколько секунд прервать звонки и загрузки. Подтвердите это в «Настройках» (мастер системы).')},
{key:'router',done:controllerFresh&&technical.length===0,codes:technical,
title:bi('Router is ready for switching','Роутер готов к переключению'),
hint:!controllerFresh?bi('The switching controller is not reporting. Check the Live log (Advanced menu).','Контроллер переключения не отвечает. Проверьте «Живой журнал» (меню «Расширенные настройки»).'):bi('The router reports conditions that block switching (listed below).','Роутер сообщает условия, блокирующие переключение (перечислены ниже).')},
{key:'trial',done:certified,
title:bi('LAN trial passed for this pair','LAN-тест для этой пары пройден'),
hint:bi('On a computer connected by cable run the LAN helper: it briefly switches to the reserve and back and proves DNS, HTTPS and the exit IP from the LAN. Only then Start is accepted.','На компьютере, подключённом кабелем, запустите LAN-помощник: он кратко переключит на резерв и обратно и докажет работу DNS, HTTPS и внешнего IP из LAN. Только после этого «Старт» будет принят.')}
];
var next=steps.filter(function(step){return !step.done;})[0]||null;
return {steps:steps,next:next,ready:!next};
}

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
function techCodeNodes(text){
return String(text).split(' · ').reduce(function(nodes,part,index){
if(index)nodes.push(' · ');
var known=typeof findErrorCodes==='function'&&findErrorCodes(part).length===1&&findErrorCodes(part)[0].code===part;
nodes.push(known&&typeof errorCodeLink==='function'?errorCodeLink(part):part);return nodes;},[]);
}
function renderAutoLight(light,technicalCode,countdown){
var working=autoWorking(light),signal=autoSignal(light);
var lamps=['red','yellow','green'].map(function(color){return E('span',{'class':'hv-lamp hv-lamp-'+color+(signal===color?' hv-lamp-lit':''),'aria-hidden':'true'});});
var housing=E('div',{'class':'hv-light hv-light-two hv-light-three hv-light-'+(signal==='off'?'dark':working?'on':'off'),'data-signal':signal,'role':'img','aria-label':autoStateText(light)},lamps);
var legend=E('ul',{'class':'hv-light-legend','aria-label':bi('What the lamps mean','Что означают лампы')},[
E('li',{'class':signal==='yellow'?'hv-legend-current':''},[E('span',{'class':'hv-dot hv-dot-yellow','aria-hidden':'true'}),bi('Yellow: the router is checking the channels or switching. Auto keeps working; nothing is wrong yet.','Жёлтый: роутер проверяет каналы или переключает маршрут. Auto продолжает работать; сбоя нет.')]),
E('li',{'class':signal==='green'?'hv-legend-current':''},[E('span',{'class':'hv-dot hv-dot-green','aria-hidden':'true'}),bi('Green: automatic switching works. It watches the primary and moves traffic to the reserve if the primary fails.','Зелёный: автопереключение работает. Оно следит за основным и при его отказе переводит трафик на резерв.')]),
E('li',{'class':signal==='red'?'hv-legend-current':''},[E('span',{'class':'hv-dot hv-dot-red','aria-hidden':'true'}),light.hold?manualHoldText():bi('Red: a real failure: the selected channel failed its check, the controller raised an alarm, or the router has not answered for 90 s. All lamps dark: you turned Auto off.','Красный: настоящий сбой: выбранный канал не прошёл проверку, служба сообщила об аварии или роутер не отвечает 90 с. Все лампы погашены: вы выключили Auto.')]),
E('li',{},[E('span',{'class':'hv-dot hv-dot-green','aria-hidden':'true'}),' / ',E('span',{'class':'hv-dot hv-dot-red','aria-hidden':'true'}),bi(' Primary and Reserve: green works in Auto, yellow is alive; the button shows whether switching is available, grey is waiting for the router answer, red is an error.',' Основной и Резерв: зелёный — работает в автомате, жёлтый — живой, доступность переключения показана на кнопке, серый — ждём ответа роутера, красный — ошибка.')])]);
return E('div',{'class':'hv-light-block'},[countdown?E('div',{'class':'hv-light-column'},[housing,countdown]):housing,E('div',{'class':'hv-light-text'},[E('strong',{'class':'hv-auto-label hv-light-title'},light.title),E('p',autoHintLive(light.hint),light.hint),light.tunnels?E('div',{'class':'hv-ts'},light.tunnels.map(function(t,i){return E('span',{'class':'hv-tn'+(t.carrier?' hv-tc':'')},[E('span',{'class':'hv-dot hv-dot-'+t.color}),i?bi('Reserve','Резерв'):bi('Primary','Основной')]);})):null,E('small',{'class':'hv-auto-tech'},[bi('Technical state: ','Техническое состояние: ')].concat(techCodeNodes(technicalCode)).concat([light.code&&typeof errorCodeLink==='function'?' · ':null,light.code&&typeof errorCodeLink==='function'?errorCodeLink(light.code):null]).filter(Boolean)),E('details',{'class':'hv-light-help'},[E('summary',{},bi('What do the colours mean?','Что означают цвета?')),legend])])]);
}

function autoCodeNotice(code,extra){
var row=(typeof ERROR_ROWS!=='undefined'?ERROR_ROWS:[]).filter(function(r){return r[0]===code;})[0];
return E('div',{},[E('p',{},[errorCodeLink(code),row?' · '+bi(row[2],row[3]):' · '+autoBlockerText(code),extra?' · '+extra:'']),renderAutoRemedy(code)].filter(Boolean));
}
var AUTO_FAILURE_SHOWN=null;
var AUTO_HINT_LAST=null;
function autoHintLive(text){var changed=text!==AUTO_HINT_LAST;AUTO_HINT_LAST=text;return changed?{'role':'status','aria-live':'polite'}:{'aria-live':'off'};}
function autoShowError(title,node){
if(typeof ui!=='undefined'&&ui&&typeof ui.showModal==='function')ui.showModal(title,[node,E('div',{'class':'right'},E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть')))]);
else if(typeof ui!=='undefined'&&ui&&typeof ui.addNotification==='function')ui.addNotification(null,node);
}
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
function autoDurationRecord(kind,seconds){
if(!(Number.isFinite(seconds)&&seconds>0&&seconds<600))return;
var all=autoDurations();all[kind]=(Array.isArray(all[kind])?all[kind]:[]).concat([Math.round(seconds*10)/10]).slice(-5);
try{window.localStorage.setItem(AUTO_DURATION_KEY,JSON.stringify(all));}catch(error){}
}
var AUTO_CONFIRM_SECONDS=120;
function autoCountdownText(){
if(!AUTO_COUNTDOWN)return '';
var seconds=Math.floor(autoElapsedMs(AUTO_COUNTDOWN)/1000);return Math.floor(seconds/60)+':'+('0'+seconds%60).slice(-2);
}
function autoCountdownTick(){
var n=AUTO_COUNTDOWN_NODES;if(!n)return;
function hide(on){if(on){if(n.root.setAttribute)n.root.setAttribute('hidden','');}else if(n.root.removeAttribute)n.root.removeAttribute('hidden');}
if(!AUTO_COUNTDOWN){hide(true);return;}
var left=AUTO_CONFIRM_SECONDS-autoElapsedMs(AUTO_COUNTDOWN)/1000,part=Math.max(0,Math.min(1,left/AUTO_CONFIRM_SECONDS));
hide(false);n.text.textContent=autoCountdownText();
if(n.root.style&&n.root.style.setProperty)n.root.style.setProperty('--hv-countdown',String(part));
if(n.root.classList&&n.root.classList.toggle)n.root.classList.toggle('hv-auto-countdown-over',left<=0);
}
function autoCountdownBegin(kind){
if(AUTO_COUNTDOWN&&AUTO_COUNTDOWN.kind===kind)return;
AUTO_COUNTDOWN={kind:kind,t0:Date.now(),tick:autoClockTick(),estimate:autoDurationEstimate(kind)};
autoCountdownTick();
}
function autoCountdownEnd(success){
if(!AUTO_COUNTDOWN)return;
if(success)autoDurationRecord(AUTO_COUNTDOWN.kind,autoElapsedMs(AUTO_COUNTDOWN)/1000);
AUTO_COUNTDOWN=null;if(AUTO_COUNTDOWN_TIMER&&typeof clearInterval==='function'){clearInterval(AUTO_COUNTDOWN_TIMER);AUTO_COUNTDOWN_TIMER=null;}
autoCountdownTick();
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
function renderAutoPowerControl(status,inventory){
var ns=status.native_failover||{},intent=status.auto_control||{},model=autoControlModel(status,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
var light=autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),controlRevision=intent.control_revision;
var monitorReady=typeof monitorLightModel!=='function'||monitorLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000),false).key==='ok';
var actionLabel=E('span',{'class':'hv-auto-action'},'');
var countdownText=E('span',{'class':'hv-auto-countdown-text'},''),countdown=E('span',{'class':'hv-auto-countdown','aria-hidden':'true','hidden':''},[E('span',{'class':'hv-auto-countdown-ring'}),countdownText]);
var countdownNodes={root:countdown,text:countdownText};
function currentControl(){
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
model=autoControlModel(status,now);
monitorReady=typeof monitorLightModel!=='function'||monitorLightModel(status,inventory,now,false).key==='ok';
}
function syncButton(){
currentControl();
var operation=autoCommandOperation(status,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),stop=model.stop||autoStartPending||operation==='starting'||operation==='unconfirmed'||!model.fresh;
button.disabled=!!(autoStopBusy||operation==='stopping'||!stop&&(operation||autoRequestBusy||inventory.error||!model.fresh||!monitorReady));
if(button.classList&&button.classList.toggle){button.classList.toggle('hv-auto-stop-requested',operation==='stopping');
var litOn=autoEnabled(autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)));
button.classList.toggle('hv-auto-lit-on',litOn);button.classList.toggle('hv-auto-lit-off',!litOn);}
AUTO_COUNTDOWN_NODES=countdownNodes;
if(operation==='starting'||operation==='stopping')autoCountdownBegin(operation==='starting'?'start':'stop');
else if(AUTO_COUNTDOWN){var nowOn=autoWorking(autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)));autoCountdownEnd(AUTO_COUNTDOWN.kind==='start'?nowOn&&model.fresh&&!model.awaiting:model.fresh&&model.off&&!model.awaiting&&!intent.failure&&(intent.pair_phase==='STOPPED'||!intent.pair_phase&&ns.original_restored===true));}
button.setAttribute('data-auto-operation',operation||'idle');
button.setAttribute('aria-pressed',String(autoEnabled(autoLightModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)))));
var label=operation==='starting'?bi('Turning Auto on…','Включение Auto…'):operation==='stopping'?bi('Turning Auto off…','Выключение Auto…'):operation==='unconfirmed'?bi('Command not confirmed · press to stop','Команда не подтверждена · нажмите для остановки'):operation==='unknown'?bi('Awaiting controller state…','Ожидание состояния контроллера…'):stop?bi('Stop auto mode','Выключить авторежим'):bi('Start auto mode','Включить авторежим');
button.setAttribute('aria-label',label);button.setAttribute('aria-busy',operation?'true':'false');
var recovery=!operation&&(!stop||model.held)&&typeof uiRecoveryModel==='function'?uiRecoveryModel(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000):null;
actionLabel.textContent=operation?label+' ':recovery&&model.held?bi('Auto is off but the recovery is unfinished · press Stop: the program returns the original route and finishes it · ','Auto выключен, но восстановление не завершено · нажмите Stop: программа вернёт исходный маршрут и завершит восстановление · ')+recovery.code:recovery&&!stop?bi('Start is refused until recovery completes · ','Start отклоняется до завершения восстановления · ')+recovery.code:stop?(model.held?bi('Auto is off but a recovery is unfinished · press Stop: the program returns the original route and finishes the recovery','Auto выключен, но восстановление не завершено · нажмите Stop: программа вернёт исходный маршрут и завершит восстановление'):bi('Press to turn Auto off','Нажмите, чтобы выключить Auto')):bi('Press to turn Auto on','Нажмите, чтобы включить Auto');
var timed=operation==='starting'||operation==='stopping';  // switch timers live in the manual card, never under the button
if(timed&&typeof uiTimerNode==='function'&&actionLabel.appendChild){if(!operation)actionLabel.textContent+=' · ';actionLabel.appendChild(uiTimerNode(status,typeof statusNow==='function'?statusNow(status):Date.now()/1000));}
}
var button=E('button',{'type':'button','class':'hv-auto-power hv-auto-neutral'+(autoEnabled(light)?' hv-auto-lit-on':' hv-auto-lit-off')+(model.stop?' hv-auto-armed':''),'aria-label':model.stop?bi('Stop auto mode','Выключить авторежим'):bi('Start auto mode','Включить авторежим'),'aria-pressed':String(autoEnabled(light)),'disabled':(model.stop?autoStopBusy:autoRequestBusy||autoStopBusy||(inventory.error||!model.fresh))?'':null,'click':function(){
currentControl();
var operation=autoCommandOperation(status,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),stop=model.stop||autoStartPending||operation==='starting'||operation==='unconfirmed'||!model.fresh;if(autoStopBusy||operation==='stopping'||!stop&&(operation||autoRequestBusy||!monitorReady))return;
if(!stop&&(typeof controlRevision!=='string'||!/^[0-9a-f]{32}$/.test(controlRevision))){ui.addNotification(null,autoCodeNotice('CONTROL-REVISION-STALE'));window.location.reload();return;}
var command={sequence:++autoCommandSequence,stop:stop,baseline:intent.requested_at||0,acknowledged:false,t0:Date.now(),tick:autoClockTick()};autoCommandPending=command;autoCommandUnconfirmed=null;autoObservedOperation=null;autoCountdownBegin(stop?'stop':'start');
if(stop){autoStopBusy=true;autoRequestBusy=false;autoStartPending=false;}else{autoRequestBusy=true;autoStartPending=true;}autoControlRefresh();if(typeof uiOperationRefresh==='function')uiOperationRefresh(false);
var call=rpc.declare({object:'homensai-vpn',reject:true,method:stop?'native_stop':'native_start',params:stop?['request_source']:['control_revision','request_source'],expect:{}});
return (stop?call('manual'):call(controlRevision,'manual')).then(function(result){
if(autoCommandSequence!==command.sequence)return;if(autoCommandPending===command){if(autoRequestAcknowledged(result,stop))command.acknowledged=true;else autoCommandPending=null;}
if(!stop&&result&&result.accepted===false&&(result.code==='CONTROL-REVISION-STALE'||Array.isArray(result.blockers)&&result.blockers.indexOf('CONTROL-REVISION-STALE')>=0)){ui.addNotification(null,autoCodeNotice('CONTROL-REVISION-STALE'));window.location.reload();return;}
if(result&&typeof result.code==='string'&&/^[A-Z][A-Z0-9-]{2,95}$/.test(result.code)&&(result.accepted===false||result.queued===false))ui.addNotification(null,autoCodeNotice(result.code,result.settings_unverified?bi('router settings could not be read','настройки роутера не прочитаны'):''));
else if(result&&result.accepted===false){autoShowError(bi('Auto did not start','Auto не запустился'),E('div',{},[autoCodeNotice('AUTO-START-REFUSED'),E('ul',{},(result.blockers||[]).map(function(code){return E('li',{},[code+' · '+autoBlockerText(code),renderAutoRemedy(code)].filter(Boolean));}))]));}
else if(!autoRequestAcknowledged(result,stop))ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-UNVERIFIED'));
}).catch(function(){if(autoCommandSequence!==command.sequence)return;if(autoCommandPending===command){if(stop){autoCommandPending=null;autoCommandUnconfirmed=command;}else command.acknowledged=true;}ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-FAILED'));}).finally(function(){if(autoCommandSequence!==command.sequence)return;if(stop)autoStopBusy=false;else{autoRequestBusy=false;autoStartPending=false;}autoControlRefresh();if(typeof uiOperationRefresh==='function')uiOperationRefresh();});
}},[E('span',{'class':'hv-power-symbol','aria-hidden':'true'}),countdown]);
autoControlRefresh=syncButton;syncButton();
return {button:button,actionLabel:actionLabel,model:model,light:light};
}
function renderAutoControl(status,inventory,refresh){
var power=renderAutoPowerControl(status,inventory),button=power.button,actionLabel=power.actionLabel,model=power.model,light=power.light;
var ns=status.native_failover||{},intent=status.auto_control||{};
var rows=status.profiles||[],settings=inventory.settings||{};
function profile(id){return rows.filter(function(p){return p.id===id;})[0];}
var source=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'source',(typeof statusNow==='function'?statusNow(status):Date.now()/1000),ns.source):profile(ns.source||settings.plan_source),target=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'target',(typeof statusNow==='function'?statusNow(status):Date.now()/1000),ns.target):profile(ns.target||settings.plan_target);
var path=typeof heldConfirmedPath==='function'?heldConfirmedPath(status,source,target,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)):autoPathModel(status,source,target,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
var pathLabels={neutral:bi('No recent check','Нет свежей проверки'),healthy:bi('Carries your traffic','Пропускает ваш трафик'),ready:bi('Ready for automatic mode','Готов к работе в автомате'),inactive:bi('Not connected','Не подключён'),failed:bi('Not working','Не работает'),checking:bi('Checking…','Идёт проверка…')};
function nodeTone(p,key){
if(typeof manualChannelTone==='function')return manualChannelTone(p,key,path,(typeof statusNow==='function'?statusNow(status):Date.now()/1000),autoWorking(light),status);
return {color:'grey',text:bi('No recent check','Нет свежей проверки'),carrier:false};
}
function box(p,label,key){var state=path[key],tone=nodeTone(p,key);var attributes={'class':'hv-auto-node hv-node-two hv-node-'+tone.color+(tone.carrier?' hv-node-carrier':''),'data-path-node':key,'data-path-state':state,'data-node-tone':tone.color};
if(p&&p.exit_ip&&profileHealth(p,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)).state==='healthy')attributes.title=bi('Exit IP: ','Внешний IP: ')+p.exit_ip;
return E('div',attributes,[E('small',{},label),E('strong',{'class':'hv-node-protocol'},p?protocolLabel(p):'—'),E('b',{},p?countryLabel(p):bi('Choose in Settings','Выберите в настройках')),p?E('span',{'title':bi('Group: a label you can set in Settings → All application settings → 3 · Existing VPNs. It does not change how the VPN works.','Группа: метка, которую можно задать в «Настройки → Все настройки приложения → 3 · Существующие VPN». Она не влияет на работу VPN.')},(customName(p)?customName(p)+' · ':'')+bi('Group: ','Группа: ')+(p.channel||'default')):null,E('span',{'class':'hv-path-label','title':pathLabels[state]},[E('span',{'class':'hv-node-dot','aria-hidden':'true'}),tone.text])].filter(Boolean));}
var diagram=E('div',{'class':'hv-auto-diagram hv-path-diagram'+(path.moving?' hv-path-moving':'')+(path.direction==='back'?' hv-path-back':''),'aria-label':bi('Configured failover path','Настроенная схема переключения')},[box(source,bi('Primary','Основной'),'source'),E('span',{'class':'hv-auto-arrow '+(path.direction!=='none'?'hv-arrow-on':''),'aria-label':path.moving?bi('Switching in progress','Выполняется переключение'):path.direction!=='none'?bi('Reserve selected','Выбран резерв'):bi('Automatic transition inactive','Автопереход неактивен')},path.direction==='back'?'←':path.direction==='forward'?'→':'⋯'),box(target,bi('Reserve','Резерв'),'target')]);
var pairMode=settings.pair_auto_mode==='router-probed-ipv4';
var until=pairMode?0:autoWindowDeadline(intent,settings);
var readiness=autoReadiness(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
var checklist=null;
if(pairMode){
checklist=null&&E('details',{'class':'hv-auto-readiness','data-auto-explanation':'mode'},[E('summary',{},bi('How two-channel Auto works','Как работает Auto двух каналов')),E('p',{'class':'hv-step-note'},bi('Auto starts the saved primary and reserve, checks IPv4 DNS/HTTPS, switches after repeated failures and returns after stable recovery according to your settings. Stop remains available during startup. Auto needs an explicit Start after restart.','Auto запускает сохранённые основной и резервный VPN, проверяет IPv4 DNS/HTTPS, переключается после повторных отказов и возвращается после устойчивого восстановления по вашим настройкам. Stop доступен при запуске. После перезапуска нужен явный Start.'))]);
}else if(!model.on&&!model.transitioning&&!model.stop){
checklist=E('div',{'class':'hv-auto-readiness'},[E('p',{'class':'hv-step-note'},bi('Step 2 · Turn on Auto. Do it after step 1 (“Check the VPNs now”, at the top of this page) shows that your VPNs work and the list below is complete.','Шаг 2 · Включите Auto. Делайте это после шага 1 («Проверить VPN сейчас», вверху страницы), когда проверка показала, что ваши VPN работают, и список ниже выполнен.')),E('h3',{},readiness.ready?bi('Ready to start','Готово к запуску'):bi('Before you can start Auto','Что нужно перед запуском Auto')),E('ol',{'class':'hv-req-list'},readiness.steps.map(function(step){
var isNext=readiness.next&&readiness.next.key===step.key;
var extra=step.key==='router'&&!step.done&&step.codes&&step.codes.length?E('ul',{'class':'hv-req-codes'},step.codes.map(function(code){return E('li',{},[safeCode(code)?errorCodeLink(code):E('code',{},code),' · '+autoBlockerText(code),renderAutoRemedy(code)].filter(Boolean));})):null;
return E('li',{'class':'hv-req hv-req-'+(step.done?'done':isNext?'next':'todo')},[E('span',{'class':'hv-req-mark','aria-hidden':'true'},step.done?'✓':isNext?'→':'·'),E('div',{},[E('strong',{},step.title),step.done?null:E('p',{},step.hint),extra].filter(Boolean)),E('span',{'class':'hv-visually-hidden'},step.done?bi('done','выполнено'):bi('not done','не выполнено'))]);
})),E('p',{'class':'hv-req-actions'},[E('a',{'class':'cbi-button','href':'#settings'},bi('Open Settings','Открыть настройки')),' ',E('a',{'class':'cbi-button','href':L.resource('view/homensai-vpn/client-test.ps1'),'download':'homensai-vpn-client-test.ps1'},bi('Download LAN helper','Скачать LAN-помощник')),' ',E('a',{'class':'cbi-button','href':L.resource('view/homensai-vpn/start-lan-helper.ps1'),'download':'start-lan-helper.ps1'},bi('Download launcher','Скачать запуск'))])]);
}
var holdReturn=null;
if(!pairMode&&model.fresh&&['STOPPED-ON-RESERVE','DEGRADED-ON-RESERVE','COMMITTED'].indexOf(ns.state)>=0){
var answer=intent.return_result,answerText=answer&&Number.isFinite(answer.time)&&(typeof statusNow==='function'?statusNow(status):Date.now()/1000)-answer.time<600?(answer.ok?autoBlockerText('OPERATOR-RETURN'):autoBlockerText(answer.code)):'';
var returnButton=guardResume(E('button',{'type':'button','class':'cbi-button cbi-button-action','disabled':autoRequestBusy||autoStopBusy?'':null,'click':function(){
if(autoRequestBusy||autoStopBusy)return;return guardedAction(returnButton,function(){autoRequestBusy=true;
return rpc.declare({object:'homensai-vpn',reject:true,method:'native_return',expect:{}})().then(function(result){
if(result&&result.accepted===false)ui.addNotification(null,E('p',{},(result.code||'RETURN-REFUSED')+' · '+autoBlockerText(result.code)));
else if(!autoRequestAcknowledged(result,false))ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-UNVERIFIED'));
else ui.addNotification(null,E('p',{},bi('Return requested. The router checks the primary first and reports the result here.','Возврат запрошен. Роутер сначала проверит основной и покажет результат здесь.')));
}).catch(function(){ui.addNotification(null,autoCodeNotice('AUTO-CONTROL-FAILED'));}).finally(function(){autoRequestBusy=false;});},{key:'auto-return'});
}},bi('Return to primary','Вернуться на основной')),'auto-return');
holdReturn=E('details',{'class':'hv-auto-hold'},[E('summary',{},bi('Legacy-mode recovery','Восстановление прежнего режима')),returnButton,autoNoInternetLink(),answerText?E('p',{'role':'status'},answerText):null].filter(Boolean));
}
var technicalCode=ns.state?ns.state+(ns.reason?' · '+ns.reason:'')+(model.fresh?'':' · STATUS-STALE'):'UNKNOWN';
var liveChart=typeof renderAutoLive==='function'?renderAutoLive(status,inventory):null;
var dayChart=typeof renderAutoDay==='function'?renderAutoDay(status):null;
var statistics=(liveChart||dayChart)?E('details',{'class':'hv-chart-card hv-auto-details hv-auto-statistics','data-auto-disclosure':'live-statistics','data-stats-reset':'auto'},[E('summary',{},bi('Real-time channel switching','Переключение каналов в реальном времени')),liveChart,dayChart].filter(Boolean)):null;
if(statistics&&typeof rememberDisclosure==='function')rememberDisclosure(statistics,'auto-live-statistics');
var header=E('div',{'class':'hv-auto-header','id':'hv-auto-vpn'},[E('h2',{},bi('Automatic VPN failover','Автоматическое переключение VPN'))]);
var failureInfo=intent.failure&&intent.failure.code&&!model.on?intent.failure.code:null;
if(failureInfo&&typeof ui!=='undefined'&&ui&&typeof ui.showModal==='function'){
var failureKey=failureInfo+'@'+(intent.failure.time||0),shownKey=null;
try{shownKey=window.sessionStorage.getItem('homensai-vpn-auto-failure');}catch(e){shownKey=AUTO_FAILURE_SHOWN;}
if(shownKey!==failureKey&&AUTO_FAILURE_SHOWN!==failureKey){
AUTO_FAILURE_SHOWN=failureKey;try{window.sessionStorage.setItem('homensai-vpn-auto-failure',failureKey);}catch(e){}
ui.showModal(typeof UI_RECOVERY_CODES!=='undefined'&&UI_RECOVERY_CODES.indexOf(failureInfo)>=0?bi('Recovery needed','Нужно восстановление'):bi('Auto did not start','Auto не запустился'),[E('p',{},bi('Reason:','Причина:')),autoCodeNotice(failureInfo),E('div',{'class':'right'},E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть')))]);
}
}
var automatic=E('section',{'class':'hv-chart-card hv-auto-control'},[header,E('div',{'class':'hv-auto-controls'},[E('div',{'class':'hv-auto-switch'},[E('div',{'class':'hv-auto-power-unit'},[E('strong',{'class':'hv-auto-state hv-auto-state-'+autoSignal(light),'role':'status'},autoStateText(light)),button,actionLabel]),renderAutoLight(light,technicalCode,typeof probeCountdown==='function'&&autoRuns(light)&&!status.rpc_error&&!status.error?probeCountdown(status):null)]),typeof renderMonitorBlock==='function'&&typeof monitorLightModel==='function'&&monitorLightModel(status,inventory,typeof statusNow==='function'?statusNow(status):Date.now()/1000,false).key!=='ok'?renderMonitorBlock(status,inventory):null].filter(Boolean)),typeof renderConnectivityCheck==='function'&&typeof refresh==='function'?E('div',{'class':'hv-auto-step-row'},[renderConnectivityCheck(status,refresh,inventory)]):null,holdReturn,checklist,pairMode?null:E('details',{'class':'hv-auto-scope','data-auto-explanation':'scope'},[E('summary',{},bi('About these checks','Об этих проверках')),E('p',{'class':'hv-auto-limit'},(pairMode?bi('Two selected VPN channels. The router checks it itself.','Два выбранных VPN-канала. Проверку делает сам роутер.'):bi('Experimental: each automatic switch must be confirmed by the LAN helper running on a computer in your network. Without it the router goes back to the previous route after 90 seconds.','Экспериментально: каждое автоматическое переключение должен подтвердить LAN-помощник на компьютере в вашей сети. Без него роутер через 90 секунд вернётся на прежний маршрут.'))+(Number.isFinite(until)&&until>0?' '+bi('Window ends: ','Окно действует до: ')+new Date(until*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB')+'.':''))])].filter(Boolean));
var lightHelp=automatic&&automatic.querySelector?automatic.querySelector('.hv-light-help'):null;
if(lightHelp){lightHelp.classList.add('hv-light-help-wide');automatic.appendChild(lightHelp);}
return E('div',{'class':'hv-auto-sections'},[automatic,typeof renderProbeControl==='function'?renderProbeControl(status,inventory):null,statistics,typeof renderManualSwitch==='function'?renderManualSwitch(status,inventory):null].filter(Boolean));
}

var PROBE_FORCED_BOOST=[1,2];  // probe_policy.FORCED_BOOST_LEVELS
var PROBE_APPLIED=null,PROBE_LOG_KEY='homensai-vpn-probe-log-open',PROBE_LOG_ROWS=null,PROBE_RPC='homensai-vpn',PROBE_LEVELS={1:[60,300],2:[30,120],3:[20,60],4:[15,45],5:[10,30]},PROBE_DRAFT=null,PROBE_BUSY=false,PROBE_LOG_OPEN=false;
function probeLevelText(level,boost){
var v=PROBE_LEVELS[level]||PROBE_LEVELS[5],detect=v[0]*3,fast=v[0]+20;
var names={1:bi('Economy','Экономно'),2:bi('Light','Лёгкий'),3:bi('Balanced','Сбалансировано'),4:bi('Reliable','Надёжно'),5:bi('Maximum reliability','Максимальная надёжность')};
return names[level]+' · '+bi('channel check every '+v[0]+' s, websites every '+v[1]+' s (ping: its own setting in Settings). With the Previous rule a failure is confirmed in about '+(boost?fast:detect)+' s (the default model decides by probability)','проверка каналов раз в '+v[0]+' с, сайты раз в '+v[1]+' с (пинг — отдельная настройка в «Настройках»). При «Прежнем правиле» сбой подтверждается примерно за '+(boost?fast:detect)+' с (модель по умолчанию решает по вероятности)')+(boost&&fast<detect?bi(' (without boost '+detect+' s).',' (без ускорения '+detect+' с).'):'.');
}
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
function drawProbeLog(host,rows){
if(!rows.length){host.textContent=bi('No decisions recorded yet.','Решений пока не записано.');return;}
var clock=function(t){return new Date(t*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin'});};
host.textContent='';host.appendChild(E('table',{'class':'table hv-probe-log'},[E('tr',{},[bi('Time','Время'),bi('Level','Уровень'),bi('Decision','Решение'),bi('Reason','Обоснование'),bi('Code','Код')].map(function(h){return E('th',{},h);}))].concat(rows.map(function(row){
var d=probeDecision(row),code=typeof safeCode==='function'&&safeCode(row.code)?row.code:null;
return E('tr',{'data-probe-kind':row.kind},[E('td',{},clock(row.time)),E('td',{},String(row.level)),E('td',{},d[0]),E('td',{},d[1]),E('td',{'class':'hv-probe-code'},code?(typeof errorCodeLink==='function'?errorCodeLink(code):code):'—')]);
}))));
}
var PROBE_LOG_AT=0;
function renderProbeLog(host){
PROBE_LOG_AT=Date.now();
if(PROBE_LOG_ROWS)drawProbeLog(host,PROBE_LOG_ROWS);else host.textContent=bi('Loading…','Загрузка…');
var call=rpc.declare({object:PROBE_RPC,reject:true,method:'statistics',params:['kind','after','until'],expect:{}});
return call('probe',0,0).then(function(page){
var rows=(page&&page.events||[]).slice().reverse(),same=PROBE_LOG_ROWS&&JSON.stringify(rows)===JSON.stringify(PROBE_LOG_ROWS);
PROBE_LOG_ROWS=rows;if(!same)drawProbeLog(host,rows);
}).catch(function(){if(!PROBE_LOG_ROWS)host.textContent='PROBE-HISTORY-UNAVAILABLE';});
}
var PROBE_SECTION=null;
function probeSavedChoice(policy){
var saved={level:policy.level,boost:policy.boost_enabled!==false};
if(PROBE_APPLIED&&(policy.level===PROBE_APPLIED.level&&saved.boost===PROBE_APPLIED.boost||Date.now()-PROBE_APPLIED.at>180000))PROBE_APPLIED=null;
return PROBE_APPLIED?{level:PROBE_APPLIED.level,boost:PROBE_APPLIED.boost}:saved;
}
function probeBoostActiveText(policy,now){
if(!policy.boost_active||!Number.isFinite(policy.boost_until))return '';
var trigger=policy.boost_trigger||{},left=Math.max(0,Math.round((policy.boost_until-now)/60));
return bi('Boost is active: checks every 10 s for about ','Ускорение включено: проверка раз в 10 с ещё примерно ')+left+bi(' min · ',' мин · ')+(trigger.role==='source'?bi('primary channel','основной канал'):trigger.role==='target'?bi('reserve channel','резервный канал'):bi('channel','канал'))+(trigger.code?' · '+trigger.code:'');
}
function renderProbeControl(status,inventory){
var policy=status.probe_policy||{};
if(!Number.isInteger(policy.level))return PROBE_SECTION;
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
if(PROBE_SECTION){PROBE_SECTION.hvUpdate(policy,now);return PROBE_SECTION;}
var saved=probeSavedChoice(policy),draft=PROBE_DRAFT||saved,dragging=false;
var slider=E('input',{'type':'range','min':'1','max':'5','step':'1','value':String(draft.level),'class':'hv-probe-slider','list':'hv-probe-ticks','aria-label':bi('Probe level','Уровень опроса')});
var ticks=E('div',{'class':'hv-probe-ticks','aria-hidden':'true'},[1,2,3,4,5].map(function(n){return E('span',{'data-level':String(n)},String(n));}));
var levelLabel=E('strong',{'class':'hv-probe-level-label'},bi('Level ','Уровень ')+draft.level);
var box=E('input',{'type':'checkbox','class':'hv-probe-boost'});box.checked=draft.boost;
var forcedNote=E('p',{'class':'hv-probe-forced','role':'note'},bi('Levels 1 and 2 always use the boost: a rare check alone cannot confirm a short failure in time.','На уровнях 1 и 2 ускорение включено всегда: редкие проверки сами по себе не успевают подтвердить короткий сбой.'));
var text=E('p',{'class':'hv-probe-text','role':'status'},probeLevelText(draft.level,draft.boost));
var apply=E('button',{'type':'button','class':'cbi-button cbi-button-action'},bi('Apply','Применить'));
var active=E('p',{'class':'hv-probe-active','role':'status'},probeBoostActiveText(policy,now));
var refused=E('p',{'class':'hv-probe-refused','role':'status','hidden':''});
function probeRefused(choice,code){
var busy=['PROBE-SETTINGS-BUSY','SPEED-BUSY','RPC-RATE-LIMIT','SETUP-SAVE-UNCONFIRMED'].indexOf(code)>=0;
PROBE_DRAFT={level:choice.level,boost:choice.boost};refused.hidden=false;
refused.textContent=bi('Not saved yet: ','Пока не сохранено: ')+code+(busy?bi(' · a switch is running, retrying automatically',' · идёт переключение, повторяем автоматически'):'');
if(!busy)return;
choice.tries=(choice.tries||0)+1;if(choice.tries>12)return;
window.setTimeout(function(){if(PROBE_DRAFT&&PROBE_DRAFT.level===choice.level&&PROBE_DRAFT.boost===choice.boost&&!PROBE_BUSY)send(choice);},10000);
}
function paint(){
var shown=PROBE_DRAFT||saved;
if(!dragging)slider.value=String(shown.level);
var forced=PROBE_FORCED_BOOST.indexOf(shown.level)>=0;box.checked=forced||shown.boost;box.disabled=forced;forcedNote.hidden=!forced;levelLabel.textContent=bi('Level ','Уровень ')+shown.level;text.textContent=probeLevelText(shown.level,shown.boost);
for(var i=0;i<ticks.children.length;i++){var t=ticks.children[i];if(t.classList&&t.getAttribute)t.classList.toggle('hv-probe-tick-current',Number(t.getAttribute('data-level'))===shown.level);}
var same=shown.level===saved.level&&shown.boost===saved.boost;
if(PROBE_BUSY||same)apply.setAttribute('disabled','');else apply.removeAttribute('disabled');
}
function change(){var lvl=Number(slider.value);PROBE_DRAFT={level:lvl,boost:PROBE_FORCED_BOOST.indexOf(lvl)>=0||box.checked};if(PROBE_DRAFT.level===saved.level&&PROBE_DRAFT.boost===saved.boost)PROBE_DRAFT=null;paint();}
slider.addEventListener('input',change);slider.addEventListener('change',change);box.addEventListener('change',change);
slider.addEventListener('pointerdown',function(){dragging=true;});slider.addEventListener('pointerup',function(){dragging=false;});
slider.addEventListener('mousedown',function(){dragging=true;});slider.addEventListener('mouseup',function(){dragging=false;});
slider.addEventListener('touchstart',function(){dragging=true;});slider.addEventListener('touchend',function(){dragging=false;});
apply.addEventListener('click',function(){
var choice={level:Number(slider.value),boost:PROBE_FORCED_BOOST.indexOf(Number(slider.value))>=0||box.checked};  // what the owner sees, read at the click
if(PROBE_BUSY||choice.level===saved.level&&choice.boost===saved.boost)return;send(choice);
});
function send(choice){
PROBE_BUSY=true;apply.setAttribute('disabled','');
rpc.declare({object:PROBE_RPC,reject:true,method:'setup_probe',params:['level','boost'],expect:{}})(choice.level,choice.boost).then(function(result){
if(result&&result.saved){PROBE_APPLIED={level:choice.level,boost:choice.boost,at:Date.now()};PROBE_DRAFT=null;saved={level:choice.level,boost:choice.boost};refused.hidden=true;probeCheckSchedule(null);
ui.addNotification(null,E('p',{},bi('Level ','Уровень ')+choice.level+bi(' saved. The router applies it now.',' сохранён. Роутер применяет его сразу.')));}
else probeRefused(choice,(result&&result.code)||'SETUP-SAVE-FAILED');
}).catch(function(){probeRefused(choice,'SETUP-SAVE-UNCONFIRMED');}).finally(function(){PROBE_BUSY=false;paint();});
}
if(PROBE_LOG_OPEN===false){try{PROBE_LOG_OPEN=window.localStorage.getItem(PROBE_LOG_KEY)==='1';}catch(e){}}
var logHost=E('div',{'class':'hv-probe-log-host'});
var log=E('details',{'class':'hv-probe-log-details','open':PROBE_LOG_OPEN?'':null},[E('summary',{},bi('Decision log: levels and boost','Журнал решений: уровни и ускорение')),logHost]);
log.addEventListener('toggle',function(){PROBE_LOG_OPEN=log.open;try{window.localStorage.setItem(PROBE_LOG_KEY,log.open?'1':'0');}catch(e){}if(log.open)renderProbeLog(logHost);});
if(PROBE_LOG_OPEN)renderProbeLog(logHost);
var section=E('section',{'class':'hv-chart-card hv-probe-control','data-probe-level':String(policy.level)},[
E('h3',{},bi('Probe level: router load ↔ reliability','Уровень опроса: нагрузка ↔ надёжность')),
E('div',{'class':'hv-probe-scale'},[E('span',{},bi('Fewer checks, lower load','Меньше опросов, ниже нагрузка')),E('div',{'class':'hv-probe-slider-box'},[slider,ticks]),E('span',{},bi('More checks, faster switching','Больше опросов, быстрее переключение'))]),
E('p',{'class':'hv-probe-text-row'},[levelLabel,' · ',text]),
E('label',{'class':'hv-probe-boost-label'},[box,' ',E('strong',{},bi('Automatic boost','Автоматическое ускорение'))]),forcedNote,
E('p',{'class':'hv-step-note'},[bi('If a channel fails a check, the router checks every 10 s for 10 minutes, then returns to the chosen level. Rare checks at rest, a quick answer when something breaks. Every episode is written to the log below.','Если канал не прошёл проверку, роутер 10 минут проверяет раз в 10 с, затем возвращается к выбранному уровню. В покое проверок мало, при сбое ответ быстрый. Каждый эпизод записывается в журнал ниже.')+' ',typeof helpLink==='function'?helpLink('probe-boost',bi('How it works in detail','Подробно, как это работает')):null]),
active,E('p',{'class':'hv-req-actions'},[apply]),refused,log]);
section.hvUpdate=function(policyNow,nowSeconds){
saved=probeSavedChoice(policyNow);section.setAttribute('data-probe-level',String(policyNow.level));
active.textContent=probeBoostActiveText(policyNow,nowSeconds);active.hidden=!active.textContent;
if(log.open&&!PROBE_BUSY&&Date.now()-PROBE_LOG_AT>8000)renderProbeLog(logHost);
paint();
};
active.hidden=!active.textContent;paint();
PROBE_SECTION=section;return section;
}

var PROBE_TICK=null,PROBE_SCHEDULE={deadline:null,interval:null,lastStatus:null,pulseUntil:0};
function probeCheckSchedule(status){
if(!status){PROBE_SCHEDULE.deadline=null;return;}
var p=status.probe_policy||{},interval=p.effective_interval;
if(!Number.isFinite(interval)||interval<=0||!Number.isFinite(status.time))return;
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
if(PROBE_APPLIED&&PROBE_LEVELS[PROBE_APPLIED.level]&&p.boost_active!==true){interval=PROBE_LEVELS[PROBE_APPLIED.level][0];}
var deadline=Date.now()+(status.time+interval-now)*1000;
PROBE_SCHEDULE.lastStatus=status.time;PROBE_SCHEDULE.interval=interval;PROBE_SCHEDULE.deadline=deadline;PROBE_SCHEDULE.boost=p.boost_active===true;
}
var PROBE_PULSE_BEFORE=1000,PROBE_PULSE_AFTER=3000;
function probeCheckPulse(){
var s=PROBE_SCHEDULE,nowMs=Date.now();
if(!Number.isFinite(s.deadline))return false;
return nowMs>=s.deadline-PROBE_PULSE_BEFORE&&nowMs<s.deadline+PROBE_PULSE_AFTER;
}
function probePaintPulse(){
if(typeof document==='undefined'||!document.querySelectorAll)return;
var on=probeCheckPulse(),housings=document.querySelectorAll('.hv-light-three[data-signal="green"]');
for(var i=0;i<housings.length;i++){var lamps=housings[i].querySelectorAll('.hv-lamp');for(var j=0;j<lamps.length;j++){var l=lamps[j];
if(l.classList.contains('hv-lamp-green'))l.classList.toggle('hv-lamp-lit',!on);if(l.classList.contains('hv-lamp-yellow'))l.classList.toggle('hv-lamp-lit',on);}}
}
function probeCountdownText(node){
var s=PROBE_SCHEDULE;if(!Number.isFinite(s.deadline)){node.textContent='';return;}
var period=s.interval*1000,late=Date.now()-s.deadline;
if(late>=PROBE_PULSE_AFTER&&period>0)s.deadline+=Math.ceil((late-PROBE_PULSE_AFTER+1)/period)*period;
var left=Math.round((s.deadline-Date.now())/1000);
node.textContent=(probeCheckPulse()?bi('Checking','Проверка'):bi('Check in ','Проверка через ')+Math.max(0,left)+bi(' s',' с'))+(s.boost?bi(' · boost',' · ускорение'):'');
}
function probeCountdown(status){
probeCheckSchedule(status);
if(!Number.isFinite(PROBE_SCHEDULE.deadline))return null;
var node=E('small',{'class':'hv-probe-countdown','role':'timer','aria-live':'off'},'');
probeCountdownText(node);
if(!PROBE_TICK&&typeof window!=='undefined'&&window.setInterval&&typeof document!=='undefined'&&document.querySelectorAll)
PROBE_TICK=window.setInterval(function(){var nodes=document.querySelectorAll('.hv-probe-countdown');for(var i=0;i<nodes.length;i++)probeCountdownText(nodes[i]);probePaintPulse();},500);
return node;
}

var RESPONSE_CHOICES=[['icmp-1.1.1.1','Ping 1.1.1.1 (Cloudflare DNS) — recommended','Пинг 1.1.1.1 (Cloudflare DNS) — рекомендуется'],['icmp-8.8.8.8','Ping 8.8.8.8 (Google DNS)','Пинг 8.8.8.8 (Google DNS)'],['icmp-9.9.9.9','Ping 9.9.9.9 (Quad9)','Пинг 9.9.9.9 (Quad9)'],['websites','Three websites over HTTPS (Google, Cloudflare, Wikipedia)','Три сайта по HTTPS (Google, Cloudflare, Wikipedia)']];
var PING_INTERVAL_DEFAULT=60,PING_INTERVAL_CHOICES=[];
for(var pingStep=10;pingStep<=300;pingStep+=10)PING_INTERVAL_CHOICES.push(pingStep);
function pingIntervalValue(value){var n=Number(value);return Number.isInteger(n)&&n>=10&&n<=300&&n%10===0?n:PING_INTERVAL_DEFAULT;}
function pingIntervalLabel(seconds){
var m=Math.floor(seconds/60),s=seconds%60;
var text=m?(m+bi(' min',' мин')+(s?' '+s+bi(' s',' с'):'')):s+bi(' s',' с');
return seconds===PING_INTERVAL_DEFAULT?text+bi(' (default)',' (по умолчанию)'):text;
}
function responseSettings(inventory){
var current=((inventory||{}).settings||{}).response_metric||'icmp-1.1.1.1',chosen=current,busy=false;
var pingNow=pingIntervalValue(((inventory||{}).settings||{}).ping_interval);
var pingSelect=E('select',{'class':'hv-ping-interval','aria-label':bi('Ping interval','Интервал пинга')},PING_INTERVAL_CHOICES.map(function(n){
return E('option',{'value':String(n),'selected':n===pingNow?'':null},bi('every ','раз в ')+pingIntervalLabel(n));}));
pingSelect.value=String(pingNow);
var compareNow=((inventory||{}).settings||{}).response_compare===true,compareBox=E('input',{'type':'checkbox','class':'hv-response-compare'});compareBox.checked=compareNow;
var fastNow=((inventory||{}).settings||{}).fast_switch!==false,fastBox=E('input',{'type':'checkbox','class':'hv-fast-switch'});fastBox.checked=fastNow;
function dirty(){return chosen!==current||compareBox.checked!==compareNow||fastBox.checked!==fastNow||pingIntervalValue(pingSelect.value)!==pingNow;}
pingSelect.addEventListener('change',function(){if(dirty())save.removeAttribute('disabled');else save.setAttribute('disabled','');});
compareBox.addEventListener('change',function(){if(dirty())save.removeAttribute('disabled');else save.setAttribute('disabled','');});
fastBox.addEventListener('change',function(){if(dirty())save.removeAttribute('disabled');else save.setAttribute('disabled','');});
var save=E('button',{'type':'button','class':'cbi-button cbi-button-action','disabled':''},bi('Save','Сохранить'));
var list=E('div',{'class':'hv-response-choices'},RESPONSE_CHOICES.map(function(c){
var input=E('input',{'type':'radio','name':'hv-response-metric','value':c[0]});input.checked=c[0]===current;
input.addEventListener('change',function(){chosen=c[0];if(dirty())save.removeAttribute('disabled');else save.setAttribute('disabled','');});
return E('label',{'class':'hv-response-choice'},[input,' ',bi(c[1],c[2])]);}));
save.addEventListener('click',function(){
if(busy||!dirty())return;busy=true;save.setAttribute('disabled','');var compare=compareBox.checked,fast=fastBox.checked,pingEvery=pingIntervalValue(pingSelect.value);
rpc.declare({object:PROBE_RPC,reject:true,method:'setup_response',params:['metric','compare','fast_switch','ping_interval'],expect:{}})(chosen,compare,fast,pingEvery).then(function(r){
if(r&&r.saved){current=chosen;compareNow=compare;fastNow=fast;pingNow=pingEvery;ui.addNotification(null,E('p',{},bi('Saved. The router uses it from its next check.','Сохранено. Роутер применит со следующей проверки.')));}
else ui.addNotification(null,E('p',{},(r&&r.code)||'SETUP-SAVE-FAILED'));
}).catch(function(){ui.addNotification(null,E('p',{},'SETUP-SAVE-UNCONFIRMED'));}).finally(function(){busy=false;if(dirty())save.removeAttribute('disabled');});
});
return E('section',{'class':'hv-chart-card hv-response-settings'},[E('h3',{},bi('How the response is measured','Как измеряется отклик')),
E('p',{'class':'hv-step-note'},bi('Ping is a short echo through each VPN to a public DNS address. It shows which channel is faster, gives small numbers and barely loads the router; recommended. Three websites over HTTPS measure opening real pages (DNS, connection, encryption, headers); the numbers are closer to what you feel but larger, and each check costs the router three encrypted connections per channel. The response is information only: Auto decides on its own health checks either way.','Пинг — короткий запрос через каждый VPN к публичному DNS-адресу. Он показывает, какой канал быстрее, даёт небольшие числа и почти не нагружает роутер; рекомендуется. Три сайта по HTTPS измеряют открытие настоящих страниц (DNS, соединение, шифрование, заголовки): числа ближе к ощущениям, но больше, и каждая проверка стоит роутеру трёх зашифрованных соединений на канал. Отклик — только информация: Auto в любом случае решает по своим проверкам исправности.')),
list,
E('label',{'class':'hv-ping-interval-label'},[E('strong',{},bi('Ping interval','Интервал пинга')),' ',pingSelect]),
E('p',{'class':'hv-step-note hv-ping-interval-note'},bi('How often the router pings each of the two selected channels: from every 10 s to every 5 min, default once a minute. More frequent pings give fresher numbers but cost the router a little more CPU and traffic; rarer pings save both. The ping is sent during a channel check, so it is never more frequent than the checks of the probe level. Tables show the last ping with its age, for example 42 ms (12 s ago). The ping is information only: switching decides on the channel checks.','Как часто роутер пингует каждый из двух выбранных каналов: от раза в 10 с до раза в 5 мин, по умолчанию раз в минуту. Чаще числа свежее, но немного больше нагрузка на процессор роутера и трафик; реже — экономнее. Пинг отправляется во время проверки каналов, поэтому не бывает чаще проверок уровня опроса. Таблицы показывают последний пинг и его возраст, например 42 мс (12 с назад). Пинг — только информация: переключение решается по проверкам каналов.')),
E('label',{'class':'hv-response-compare-label'},[compareBox,' ',E('strong',{},bi('Measure all methods (comparison)','Мерить все способы (сравнение)'))]),
E('p',{'class':'hv-step-note'},bi('Each check also pings the other two DNS addresses and opens the three websites through both channels. The ranking on the Tests page then shows every method side by side. Switching still uses only the method chosen above. Costs a little more router load and traffic.','Каждая проверка дополнительно пингует два других DNS-адреса и открывает три сайта через оба канала. Тогда рейтинг на странице «Тесты» показывает все способы рядом. Переключение по-прежнему использует только способ, выбранный выше. Немного больше нагрузка на роутер и трафик.')),
E('label',{'class':'hv-fast-switch-label'},[fastBox,' ',E('strong',{},bi('Fast switch (without the GL rebuild)','Быстрое переключение (без перестройки GL)'))]),
E('p',{'class':'hv-step-note'},bi('On the GL-iNet MT3000 the router writes the new channel order straight into its firewall rules in one step: the change itself takes tens of milliseconds and new connections use the new channel within about half a second, without the 20-60 second GL rebuild. If anything looks unexpected it falls back to the GL rebuild on its own. With Auto on, the manual channel buttons then switch at once (a few seconds) to a channel that passed its last check, without waits or extra confirmations; Auto keeps watching that channel afterwards. Turn this off to always use the GL rebuild.','На GL-iNet MT3000 роутер записывает новый порядок каналов прямо в правила межсетевого экрана одним шагом: сама смена занимает десятки миллисекунд, а новые соединения идут по новому каналу примерно за полсекунды, без перестройки GL на 20-60 секунд. Если что-то выглядит неожиданно, роутер сам откатывается к перестройке GL. При включённом Auto ручные кнопки каналов тогда переключают сразу (за несколько секунд) на канал, прошедший последнюю проверку, без ожиданий и дополнительных подтверждений; после этого Auto продолжает следить за этим каналом. Выключите, чтобы всегда использовать перестройку GL.')),
E('p',{'class':'hv-req-actions'},[save])]);
}
function statsModeModel(source,now){
var s=(source&&source.stats_mode&&typeof source.stats_mode==='object')?source.stats_mode:null;
if(s)return {diagnostic:s.mode==='diagnostic',until:Number(s.until)||0};
var settings=(source&&source.settings)||{},until=Number(settings.stats_until)||0;
return {diagnostic:settings.stats_mode==='diagnostic'&&until>now,until:until};
}
function statsWorkNote(status){
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000,model=statsModeModel(status||{},now);
if(model.diagnostic||!(status&&status.stats_mode))return '';
return E('p',{'class':'hv-step-note hv-stats-work-note','data-stats-work':'1'},[bi('Statistics collection is off (Work mode): the router keeps only what switching needs. To record charts and statistics for 1 to 14 days, turn on Diagnostics: ','Сбор статистики выключен (режим «Работа»): роутер хранит только нужное для переключения. Чтобы записывать графики и статистику на срок от 1 до 14 дней, включите «Диагностику»: '),
E('a',{'href':'#collection'},bi('Advanced → Statistics collection','Расширенные → Сбор статистики'))]);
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
function renderCollectionStats(status){
LAZY_HELP.collectionStatus=status;var host=renderLazyPage('collection'),item=LAZY_HELP.hosts.collection;
if(LAZY_HELP.api&&item.requested&&!item.ready){while(host.firstChild)host.removeChild(host.firstChild);host.appendChild(LAZY_HELP.api.renderCollectionPage(collectionModel(status)));item.ready=true;}
return host;
}
var COMPARE_LABELS={'icmp-1.1.1.1':['Ping 1.1.1.1','Пинг 1.1.1.1'],'icmp-8.8.8.8':['Ping 8.8.8.8','Пинг 8.8.8.8'],'icmp-9.9.9.9':['Ping 9.9.9.9','Пинг 9.9.9.9'],'websites':['Three websites','Три сайта']};
function compareColumns(status){var c=(status||{}).response_compare;return c&&Array.isArray(c.methods)?c.methods.filter(function(m){return COMPARE_LABELS[m];}):[];}
function compareHeader(method){return bi(COMPARE_LABELS[method][0],COMPARE_LABELS[method][1]);}
function compareCell(status,method,id){
var r=((((status||{}).response_compare||{}).profiles||{})[id]||{})[method];
if(!r||!(r.ok+r.failed))return '—';
var loss=r.failed?' · '+Math.round(100*r.failed/(r.ok+r.failed))+'% '+bi('lost','потерь'):'';
return (r.avg_ms===null?'—':websiteMs(r.avg_ms)+' '+bi('ms','мс'))+loss;
}

function telegramTokenHelp(){
var topic=(typeof HELP_TOPICS!=='undefined'?HELP_TOPICS:[]).filter(function(t){return t.id==='telegram';})[0];
var steps=topic?topic.steps.slice(0,5):[];
return E('details',{'class':'hv-wizard-help','open':''},[E('summary',{},bi('How to get the bot token and the chat ID','Как получить токен бота и Chat ID')),
E('ol',{},steps.map(function(s){return E('li',{},richText(bi(s.t[0],s.t[1])));})),
E('p',{'class':'hv-wizard-example'},bi('Example token: 123456789:AAH… (digits, a colon, then 30–100 letters, digits, _ or -). Example chat ID: 123456789 for yourself, -1001234567890 for a group or channel, or @my_channel for a public channel.','Пример токена: 123456789:AAH… (цифры, двоеточие, затем 30–100 букв, цифр, _ или -). Пример Chat ID: 123456789 для себя, -1001234567890 для группы или канала, или @my_channel для публичного канала.'))]);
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
function tgItemsFromSetting(value){
if(typeof value!=='string'||value==='')return TG_PRESETS.maximum.slice();
if(value==='none')return [];
if(value==='brief')return ['brief'];
return value.split(',').filter(function(v){return TG_PRESETS.maximum.indexOf(v)>=0;});
}
function tgItemsToSetting(list){if(list.length===1&&list[0]==='brief')return 'brief';return list.length?TG_PRESETS.maximum.filter(function(i){return list.indexOf(i)>=0;}).join(','):'none';}
function tgItemsBlock(tg){
var boxes={};
function sync(){if(boxes.brief)boxes.brief.checked=tg.items.length===1&&tg.items[0]==='brief';TG_ITEMS.forEach(function(i){boxes[i[0]].checked=tg.items.indexOf(i[0])>=0;});}
var presets=E('div',{'class':'hv-tg-presets'},[['minimum','Minimum','Минимум'],['standard','Standard','Стандарт'],['maximum','Maximum','Максимум'],['brief','Brief (Russian)','Кратко (русский)']].map(function(p){return E('button',{'type':'button','class':'cbi-button','click':function(){tg.items=TG_PRESETS[p[0]].slice();sync();}},bi(p[1],p[2]));}));
var list=TG_ITEMS.map(function(i){var box=E('input',{'type':'checkbox','change':function(){tg.items=TG_PRESETS.maximum.filter(function(id){return id===i[0]?box.checked:tg.items.indexOf(id)>=0;});sync();}});boxes[i[0]]=box;box.checked=tg.items.indexOf(i[0])>=0;return E('label',{},[box,' ',bi(i[1],i[2]),E('small',{},bi(i[3],i[4]))]);});
var brief=E('input',{'type':'checkbox','change':function(){tg.items=brief.checked?['brief']:TG_PRESETS.maximum.slice();sync();}});boxes.brief=brief;brief.checked=tg.items.length===1&&tg.items[0]==='brief';list.unshift(E('label',{},[brief,' ',bi('Brief in Russian: errors, switches, channel reliability','Кратко по-русски: ошибки, переключения, надёжность каналов')]));
return E('div',{'class':'hv-tg-items'},[E('strong',{},bi('What to send in Telegram','Что присылать в Telegram')),E('p',{},bi('Tick only what you need. Always sent: the report header and, if the controller stops automatic switching, an ALARM line. Presets: Minimum = servers only; Standard = servers, changes, traffic, controller; Maximum = everything.','Отметьте только нужное. Всегда приходит заголовок отчёта и, если контроллер остановил автопереключение, строка ALARM. Наборы: Минимум — только серверы; Стандарт — серверы, изменения, трафик, контроллер; Максимум — всё.')),presets].concat(list));
}
function telegramTestDelivery(button){
return guardedAction(button,function(){return rpc.declare({object:'homensai-vpn',reject:true,reject:true,method:'telegram_test',expect:{}})().then(function(result){ui.addNotification(null,E('p',{},result&&safeCode(result.code)?result.code:'TELEGRAM-TEST-UNKNOWN'));});},{key:'telegram-test'});
}
var setupCheckCache=null,setupWizardGeneration=0;
function setupCheckNow(){return typeof performance!=='undefined'&&typeof performance.now==='function'?performance.now():Date.now();}
function setupCheckRequest(){
var now=setupCheckNow();
if(setupCheckCache&&(setupCheckCache.pending||now>=setupCheckCache.finished&&now-setupCheckCache.finished<10000))return setupCheckCache.promise;
var entry={pending:true,finished:0,promise:null};setupCheckCache=entry;
try{entry.promise=Promise.resolve(rpc.declare({object:'homensai-vpn',reject:true,method:'setup_check',expect:{}})());}catch(error){entry.promise=Promise.reject(error);}
entry.promise=entry.promise.then(function(result){entry.pending=false;entry.finished=setupCheckNow();return result;},function(error){entry.pending=false;entry.finished=setupCheckNow();throw error;});
return entry.promise;
}
function setupWizard(inventory,kind){
if(kind==='system'&&typeof openOnboardingSettings==='function')return openOnboardingSettings(inventory,{},'system');
if(inventory.error){ui.addNotification(null,E('p',{},'RPC-INVENTORY-UNAVAILABLE: setup is blocked.'));return;}
var setupCheck=kind==='system'?'pending':'passed',wizardGeneration=++setupWizardGeneration;
var step=0,busy=false,closed=false,settings=inventory.settings||{},profiles=Array.isArray(inventory.profiles)?inventory.profiles:[],custom=Array.isArray(inventory.servers)?inventory.servers:[];
var draft={source:settings.plan_source||'',target:settings.plan_target||'',interval:settings.interval==null?10:settings.interval,duration:settings.native_duration==null?10:settings.native_duration,session_loss:!!settings.native_session_loss,servers:profiles.map(function(p){var saved=custom.filter(function(s){return s.profile===p.id;})[0]||{};return {profile:p.id,name:saved.name||p.name,channel:saved.channel||'default',priority:saved.priority==null?100:saved.priority,enabled:saved.enabled!==false};})};
var tg={token:'',chat:settings.telegram_destination||'',enabled:!!settings.telegram_enabled,interval:settings.telegram_interval==null?60:settings.telegram_interval,schedule:settings.telegram_schedule||'interval',hour:settings.telegram_hour==null?7:settings.telegram_hour,weekly:settings.telegram_weekly!==false,monthly:settings.telegram_monthly!==false,items:tgItemsFromSetting(settings.telegram_items)};
function field(title,node){node.setAttribute('aria-label',title);return E('label',{'class':'hv-wizard-field'},[E('span',{},title),node]);}
function input(value,type){var node=E('input',{'type':type||'text'});node.value=value;return node;}
function choice(value){var node=E('select',{},[E('option',{value:''},bi('Choose existing profile','Выберите существующий профиль'))].concat(profiles.map(function(p){return E('option',{value:p.id},p.name+' · '+p.protocol);})));node.value=value;return node;}
function notify(code){ui.addNotification(null,E('p',{},code));}
function live(){return !closed&&wizardGeneration===setupWizardGeneration;}
function show(){
if(!live())return;
var body=E('div',{'class':'hv-wizard'}),read=function(){return true;},checks=[],nextButton;
function updateGate(){if(nextButton)foolGate(nextButton,checks.concat([function(){return !busy&&(kind!=='system'||setupCheck==='passed');}]));}
function numberField(title,node,key){var item=foolNumberRow(title,node,key,updateGate);checks.push(item.check);return item.row;}
function textField(title,node,key){var item=foolTextRow(title,node,key,updateGate,key==='token'&&!settings.telegram_configured);checks.push(item.check);return item.row;}
body.appendChild(E('p',{'class':'hv-eyebrow'},bi('Step ','Шаг ')+(step+1)+' / 3'));
if(kind==='system'){
body.appendChild(E('p',{'role':'status'},setupCheck==='passed'?'SETUP-CHECK-OK: installed UCI writer passed isolated check.':setupCheck==='pending'?'Checking installed UCI writer…':'SETUP-CHECK-FAILED: saving is blocked. After an upgrade, sign out and sign in to refresh application permissions.'));
if(step===0){
var primary=choice(draft.source),reserve=choice(draft.target),interval=input(draft.interval,'number'),duration=input(draft.duration,'number'),consent=input('','checkbox');consent.checked=draft.session_loss;
[field(bi('Primary VPN','Основной VPN'),primary),field(bi('Reserve VPN','Резервный VPN'),reserve),numberField(bi('How often to check each VPN, seconds (10–300)','Как часто проверять каждый VPN, секунд (10–300)'),interval,'system.interval'),numberField(bi('Test window, minutes (1–240)','Окно теста, минут (1–240)'),duration,'system.duration'),field(bi('Allow a short interruption of calls and downloads while switching','Разрешить кратковременный разрыв звонков и загрузок при переключении'),consent)].forEach(function(n){body.appendChild(n);});
body.appendChild(E('p',{},bi('Existing router profiles are reused. This wizard never imports, displays or replaces VPN keys.','Используются существующие профили роутера. Мастер не импортирует, не показывает и не заменяет VPN-ключи.')));
read=function(){draft.source=primary.value;draft.target=reserve.value;draft.interval=Number(interval.value);draft.duration=Number(duration.value);draft.session_loss=consent.checked;return !!draft.source&&!!draft.target&&draft.source!==draft.target&&Number.isInteger(draft.interval)&&draft.interval>=10&&draft.interval<=300&&Number.isInteger(draft.duration)&&draft.duration>=1&&draft.duration<=240;};
}else if(step===1){
body.appendChild(E('p',{},bi('Names and order are only for convenience; they do not affect the VPN.','Названия и порядок нужны только для удобства, на работу VPN не влияют.')));
var editors=draft.servers.map(function(row){var name=input(row.name),channel=input(row.channel),priority=input(row.priority,'number'),enabled=input('','checkbox');enabled.checked=row.enabled;body.appendChild(E('fieldset',{},[E('legend',{},row.profile),textField(bi('Display name','Название'),name,'name'),textField(bi('Channel group','Группа канала'),channel,'channel'),numberField(bi('Priority (1–1000)','Приоритет (1–1000)'),priority,'system.priority'),field(bi('Check this VPN','Проверять этот VPN'),enabled)]));return {row:row,name:name,channel:channel,priority:priority,enabled:enabled};});
read=function(){var valid=editors.every(function(e){e.row.name=e.name.value.trim();e.row.channel=e.channel.value.trim();e.row.priority=Number(e.priority.value);e.row.enabled=e.enabled.checked;return e.row.name.length>0&&e.row.name.length<=64&&!/[\x00-\x1f]/.test(e.row.name)&&e.row.channel.length>0&&e.row.channel.length<=64&&!/[\x00-\x1f]/.test(e.row.channel)&&Number.isInteger(e.row.priority)&&e.row.priority>=1&&e.row.priority<=1000;});return valid&&draft.servers.some(function(r){return r.profile===draft.source&&r.enabled;})&&draft.servers.some(function(r){return r.profile===draft.target&&r.enabled;});};
}else{
body.appendChild(E('h3',{},bi('Review monitoring configuration','Проверьте настройки мониторинга')));
var source=draft.servers.filter(function(p){return p.profile===draft.source;})[0],target=draft.servers.filter(function(p){return p.profile===draft.target;})[0];
body.appendChild(E('ul',{},[E('li',{},bi('Primary: ','Основной: ')+(source||{}).name),E('li',{},bi('Reserve: ','Резерв: ')+(target||{}).name),E('li',{},bi('Check interval: ','Интервал проверки: ')+draft.interval+' s'),E('li',{},bi('Test window: ','Окно теста: ')+draft.duration+' min'),E('li',{},bi('Profiles: ','Профилей: ')+draft.servers.length)]));
body.appendChild(E('p',{},bi('Short interruption allowed: ','Короткий разрыв допустим: ')+(draft.session_loss?bi('Allowed','Разрешено'):bi('Not allowed','Не разрешено'))));
body.appendChild(E('h3',{},bi('Server metadata to save','Данные серверов для сохранения')));
var reviewRows=[E('tr',{},[bi('Profile','Профиль'),bi('Display name','Название'),bi('Channel','Канал'),bi('Priority','Приоритет'),bi('Monitor','Наблюдать')].map(function(label){return E('th',{},label);}))].concat(draft.servers.map(function(row){return E('tr',{},[row.profile,row.name,row.channel,String(row.priority),row.enabled?bi('Yes','Да'):bi('No','Нет')].map(function(value){return E('td',{},value);}));}));
body.appendChild(E('div',{'class':'hv-table-scroll'},E('table',{'class':'hv-table'},reviewRows)));
body.appendChild(E('p',{},bi('Saving does not start Auto. Next: run the LAN trial, then press Start on the Overview.','Сохранение не запускает Auto. Дальше: пройдите LAN-тест и нажмите «Старт» на странице «Обзор».')));
}
}else{
if(step===0){var token=input(tg.token,'password');token.autocomplete='off';body.appendChild(E('p',{},bi('Create a bot with BotFather. For a channel, add it as an administrator with permission to post. A token is secret and is never returned by the router.','Создайте бота через BotFather. В канале добавьте его администратором с правом публикации. Токен секретный и не возвращается роутером.')));body.appendChild(telegramTokenHelp());body.appendChild(textField(bi('Bot token (leave blank to keep the stored token)','Токен бота (пусто — сохранить имеющийся)'),token,'token'));if(settings.telegram_configured)body.appendChild(E('p',{},E('button',{'type':'button','class':'cbi-button cbi-button-negative','click':function(ev){
var button=ev.currentTarget||ev.target;tg.token=token.value;
if(FOOL_LOCKS['telegram-forget']){guardResume(button,'telegram-forget');return;}
confirmAction(bi('Delete the stored token','Удалить сохранённый токен'),[bi('Telegram reports will be turned off.','Отчёты в Telegram будут выключены.')],bi('Delete token','Удалить токен'),function(){
return guardedAction(button,function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'telegram_forget',expect:{}})().then(function(result){
if(result&&result.saved===true){closed=true;ui.hideModal();ui.addNotification(null,E('p',{},bi('The bot token was deleted and Telegram reports are off.','Токен бота удалён, отчёты в Telegram выключены.')));window.location.reload();}
else ui.addNotification(null,E('p',{},result&&safeCode(result.code)?result.code:'SETUP-SAVE-FAILED'));
});},{key:'telegram-forget'});
},true,show);
}},bi('Delete the stored token','Удалить сохранённый токен'))));read=function(){tg.token=token.value.trim();return (!tg.token&&settings.telegram_configured)||/^[0-9]{6,15}:[A-Za-z0-9_-]{30,100}$/.test(tg.token);};
}else if(step===1){
var chat=input(tg.chat),interval=input(tg.interval,'number'),enabled=input('','checkbox'),hour=input(tg.hour,'number'),weekly=input('','checkbox'),monthly=input('','checkbox');
var schedule=E('select',{},[E('option',{value:'interval'},bi('Every interval','Через интервал')),E('option',{value:'daily'},bi('Daily at selected hour','Ежедневно в выбранный час'))]);
schedule.value=tg.schedule;enabled.checked=tg.enabled;weekly.checked=tg.weekly;monthly.checked=tg.monthly;
chat.placeholder='@channel_name or -100…';
[textField(bi('Channel / destination ID','Канал / ID получателя'),chat,'chat'),field(bi('Schedule','Расписание'),schedule),numberField(bi('Report interval, minutes (5–10080)','Интервал отчётов, минут (5–10080)'),interval,'telegram.interval'),numberField(bi('Daily hour, Europe/Berlin (0–23)','Час отчёта, Europe/Berlin (0–23)'),hour,'telegram.hour'),field(bi('Weekly summary on Monday','Недельная сводка в понедельник'),weekly),field(bi('Monthly summary on day 1','Месячная сводка первого числа'),monthly),field(bi('Enable scheduled reports','Включить отчёты по расписанию'),enabled)].forEach(function(n){body.appendChild(n);});body.appendChild(tgItemsBlock(tg));
read=function(){tg.chat=chat.value.trim();tg.interval=Number(interval.value);tg.enabled=enabled.checked;tg.schedule=schedule.value;tg.hour=Number(hour.value);tg.weekly=weekly.checked;tg.monthly=monthly.checked;return /^(?:-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$/.test(tg.chat)&&Number.isInteger(tg.interval)&&tg.interval>=5&&tg.interval<=10080&&Number.isInteger(tg.hour)&&tg.hour>=0&&tg.hour<=23;};
}else{
body.appendChild(E('h3',{},bi('Review Telegram destination','Проверьте получателя Telegram')));
body.appendChild(E('p',{},bi('Destination: ','Получатель: ')+tg.chat));
body.appendChild(E('p',{},tg.schedule==='daily'?bi('Daily at ','Ежедневно в ')+String(tg.hour).padStart(2,'0')+':00 Europe/Berlin':bi('Reports every ','Отчёты каждые ')+tg.interval+' min'));
body.appendChild(E('p',{},bi('Weekly / monthly summaries: ','Недельная / месячная сводка: ')+(tg.weekly?'✓':'—')+' / '+(tg.monthly?'✓':'—')));body.appendChild(E('p',{},bi('Contents: ','Содержимое: ')+(tg.items.length?TG_ITEMS.filter(function(i){return tg.items.indexOf(i[0])>=0;}).map(function(i){return bi(i[1],i[2]);}).join(', '):bi('header and alarms only','только заголовок и тревоги'))));
body.appendChild(E('p',{},bi('After saving, use the separate Test delivery button. The stored token is never shown.','После сохранения используйте отдельную кнопку проверки доставки. Сохранённый токен не показывается.')));
}
}
var progress=E('p',{'class':'hv-wizard-progress','role':'status','aria-live':'polite'},'');body.appendChild(progress);
var actions=E('div',{'class':'hv-wizard-actions'});
actions.appendChild(E('button',{'type':'button','class':'cbi-button','click':function(){if(busy||!live())return;closed=true;ui.hideModal();}},bi('Cancel','Отмена')));
if(step>0)actions.appendChild(E('button',{'type':'button','class':'cbi-button','click':function(){if(busy||!live()||!foolGate(null,checks))return;read();step--;show();}},bi('Back','Назад')));
actions.appendChild(nextButton=E('button',{'type':'button','class':'cbi-button cbi-button-action hv-primary-action','disabled':kind==='system'&&setupCheck!=='passed'?'':null,'click':function(ev){
if(busy||!live()||kind==='system'&&setupCheck!=='passed')return;if(!foolGate(null,checks)||!read()){notify(bi('Check the highlighted fields, choose different primary and reserve profiles, and keep both monitored.','Проверьте выделенные поля, выберите разные основной и резервный профили и включите наблюдение за обоими.'));updateGate();return;}
if(step<2){step++;show();return;}
busy=true;body.setAttribute('aria-busy','true');progress.textContent=bi('Saving settings…','Сохранение настроек…');Array.from(actions.children).forEach(function(node){node.disabled=true;});
var save=kind==='system'?rpc.declare({object:'homensai-vpn',reject:true,method:'setup_system',params:['source','target','interval','duration','session_loss','servers'],expect:{}})(draft.source,draft.target,draft.interval,draft.duration,draft.session_loss,draft.servers):rpc.declare({object:'homensai-vpn',reject:true,method:'setup_telegram',params:['token','chat','enabled','interval','schedule','hour','weekly','monthly','items'],expect:{}})(tg.token,tg.chat,tg.enabled,tg.interval,tg.schedule,tg.hour,tg.weekly,tg.monthly,tgItemsToSetting(tg.items));
return save.then(function(result){if(!result||result.saved!==true){notify(result&&typeof result.code==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(result.code)?result.code:'SETUP-SAVE-FAILED');return;}tg.token='';closed=true;ui.hideModal();notify('SETUP-SAVED: settings stored; automatic switching was not started.');window.location.reload();}).catch(function(){notify('SETUP-SAVE-FAILED: no confirmed result.');}).finally(function(){busy=false;body.setAttribute('aria-busy','false');progress.textContent='';Array.from(actions.children).forEach(function(node){node.disabled=false;});updateGate();});
}},step<2?bi('Next','Далее'):bi('Save configuration','Сохранить настройки')));
if(kind==='system'&&setupCheck!=='passed')body.querySelectorAll('input,select').forEach(function(node){node.disabled=true;});
body.appendChild(actions);updateGate();ui.showModal(kind==='system'?bi('System setup wizard','Мастер настройки системы'):bi('Telegram channel wizard','Мастер Telegram-канала'),[body]);
}
show();
if(kind==='system')setupCheckRequest().then(function(result){if(!live())return;setupCheck=result&&result.passed===true?'passed':'failed';show();}).catch(function(){if(!live())return;setupCheck='failed';show();});
}

var prioritySelections={};
function speedSettings(inventory){
var s=inventory.settings||{},enabled=E('input',{type:'checkbox'}),auto=E('input',{type:'checkbox'}),checks=[],saveButton;enabled.checked=!!s.speed_enabled;auto.checked=!!s.speed_auto_new;
function field(text,node){node.setAttribute('aria-label',text);return E('label',{'class':'hv-wizard-field'},[E('span',{},text),node]);}
var nodes=[E('h3',{},bi('Speed test settings','Настройки тестов скорости')),E('p',{},bi('Tests use HTTPS through the chosen VPN and consume bandwidth. Payload quota excludes protocol overhead. Failed attempts keep their quota reservation.','HTTPS-тесты идут через выбранный VPN и расходуют трафик. Квота полезных данных не включает служебный трафик. Резерв квоты сохраняется и при ошибке.')),field(bi('Enable speed tests (off by default)','Включить тесты скорости (по умолчанию выключено)'),enabled),field(bi('Test after a new server connects','Тестировать после подключения нового сервера'),auto)];
function updateGate(){if(saveButton)foolGate(saveButton,checks);}
function number(key,fallback,label){var node=E('input',{type:'number'});node.value=s['speed_'+key]==null?fallback:s['speed_'+key];var item=foolNumberRow(label,node,'speed.'+key,updateGate);checks.push(item.check);nodes.push(item.row);return node;}
var budget=number('budget_mib',8,bi('Payload budget per server, MiB','Лимит полезного трафика на сервер, МиБ')),duration=number('duration',5,bi('Measurement seconds per direction','Секунд измерения на направление')),streams=number('streams',2,bi('Parallel streams','Параллельные потоки')),daily=number('daily_mib',128,bi('Daily reserved quota, MiB','Суточная резервируемая квота, МиБ')),busy=number('busy_mbps',2,bi('Skip above current VPN traffic, Mbps','Не запускать при текущем VPN-трафике выше, Мбит/с'));
saveButton=E('button',{'type':'button','class':'cbi-button cbi-button-action hv-primary-action','click':function(){
if(!foolGate(saveButton,checks))return;
return guardedAction(saveButton,function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'setup_speed',params:['enabled','auto_new','budget_mib','duration','streams','daily_mib','busy_mbps'],expect:{}})(enabled.checked,auto.checked,Number(budget.value),Number(duration.value),Number(streams.value),Number(daily.value),Number(busy.value)).then(function(result){if(!result||result.saved!==true){ui.addNotification(null,E('p',{},result&&result.code||'SPEED-CONFIG-FAILED'));return;}ui.addNotification(null,E('p',{},'SPEED-CONFIG-SAVED'));window.location.reload();}).catch(function(){ui.addNotification(null,E('p',{},'SPEED-CONFIG-FAILED: no confirmed response.'));});},{key:'setup-speed'});
}},bi('Save speed settings','Сохранить настройки скорости'));
updateGate();guardResume(saveButton,'setup-speed');nodes.push(saveButton);
return E('section',{'class':'hv-chart-card hv-speed-settings'},nodes);
}
var RECOVERY_PRESETS={"fast_recovery":{"attempt_limit":3,"attempt_window":15,"cooldown":60,"failures":3,"min_dwell":60,"primary_stable":60,"primary_successes":3,"priority_member":"primary","rescue_stable":10,"return_policy":"healthy_primary","successes":2},"hold_reserve":{"attempt_limit":3,"attempt_window":15,"cooldown":180,"failures":3,"min_dwell":180,"primary_stable":60,"primary_successes":3,"priority_member":"primary","rescue_stable":10,"return_policy":"hold_reserve","successes":2},"stability":{"attempt_limit":3,"attempt_window":15,"cooldown":300,"failures":5,"min_dwell":300,"primary_stable":300,"primary_successes":5,"priority_member":"primary","rescue_stable":20,"return_policy":"healthy_primary","successes":3}};
function recoveryPresetValues(name,defaults){
if(name==='defaults')return Object.assign({},defaults);
var preset=(typeof RECOVERY_PRESETS==='object'&&RECOVERY_PRESETS)?RECOVERY_PRESETS[name]:null;
return preset?Object.assign({},defaults,preset):null;
}
function recoveryWizard(inventory){
if(inventory.error){ui.addNotification(null,E('p',{},'RPC-INVENTORY-UNAVAILABLE: setup is blocked.'));return;}
var settings=inventory.settings||{},step=0,presetName='',presetChanged=null;
var labels={interval:bi('Check interval, seconds (10–300)','Интервал проверки, секунд (10–300)'),attempt_limit:bi('Maximum switching attempts (1–10)','Максимум попыток переключения (1–10)'),attempt_window:bi('Attempt counting window, minutes (1–15)','Период подсчёта попыток, минут (1–15)'),failures:bi('Consecutive failures before switching (3–10)','Сбоев подряд до переключения (3–10)'),successes:bi('Reserve checks that must pass (2–10)','Проверок резерва, которые должны пройти (2–10)'),cooldown:bi('Pause between switch attempts, seconds (60–1800)','Пауза между попытками переключения, секунд (60–1800)'),min_dwell:bi('Minimum time to stay on a route, seconds (60–3600)','Минимальное время на маршруте, секунд (60–3600)'),primary_successes:bi('Primary checks that must pass before returning (2–10)','Проверок основного, которые должны пройти перед возвратом (2–10)'),primary_stable:bi('The primary must stay healthy for, seconds (30–600)','Основной должен оставаться исправным, секунд (30–600)'),rescue_stable:bi('If the reserve failed, seconds (0–60)','При отказе резерва, секунд (0–60)')};
var defaults={interval:10,failures:3,successes:2,cooldown:60,min_dwell:60,return_policy:'hold_reserve',priority_member:'primary',primary_successes:2,primary_stable:120,attempt_limit:3,attempt_window:15,rescue_stable:10},draft={};
Object.keys(defaults).forEach(function(key){var saved=key==='interval'?settings.interval:settings['recovery_'+key];draft[key]=saved==null?defaults[key]:saved;});
var models={hmm:bi('Standard: model (experimental: simulation only), leaves a long outage at ~25 s, stays on 15 s blips, may leave on 20 s','Стандартный: модель (экспериментально: только симуляция), уход при долгом обрыве ~25 с, сбои 15 с не уводят, на 20 с может уйти'),'hmm-fast':bi('Fast: model, ~21 s, may leave a 20 s blip','Быстрый: модель, ~21 с, может уйти на сбое 20 с'),consecutive:bi('Previous rule: failures in a row','Прежнее правило: сбои подряд')};
draft.failure_model=models[settings.failure_model]?settings.failure_model:'hmm';
if(Object.keys(defaults).every(function(key){return String(draft[key])===String(defaults[key]);}))presetName='defaults';
Object.keys(RECOVERY_PRESETS).forEach(function(name){var row=RECOVERY_PRESETS[name];if(!presetName&&Object.keys(row).every(function(key){return String(row[key])===String(draft[key]);}))presetName=name;});
function show(){
var body=E('div',{'class':'hv-wizard'}),read=function(){return true;},checks=[],nextButton;
function updateGate(){if(nextButton)foolGate(nextButton,checks);}
body.appendChild(E('p',{},bi('These rules control the selected two-channel Auto. Stop Auto before saving, review the values, then start it again. Existing VPN profiles and routes are not edited by this form.','Эти правила управляют Auto двух выбранных каналов. Перед сохранением выключите Auto, проверьте значения и затем включите его снова. Форма не изменяет VPN-профили и маршруты.')));
body.appendChild(E('p',{},bi('The attempt limit uses a rolling window; changing it does not erase earlier attempts. The separate cooldown also applies. Stop and return remain available.','Лимит попыток считается за скользящий период; изменение не стирает предыдущие попытки. Отдельная пауза также действует. Stop и возврат остаются доступны.')));
if(step===0){
var presetSelect=E('select',{'aria-label':bi('Recovery preset','Профиль восстановления')},[
E('option',{value:''},bi('Custom settings','Свои настройки')),E('option',{value:'defaults'},bi('Default values','Значения по умолчанию')),E('option',{value:'stability'},bi('Stability','Стабильность')),E('option',{value:'fast_recovery'},bi('Fast recovery','Быстрое восстановление')),E('option',{value:'hold_reserve'},bi('Hold healthy reserve','Сохранять работающий резерв'))]);
presetSelect.value=presetName;
presetSelect.addEventListener('change',function(){presetName=presetSelect.value;var preset=recoveryPresetValues(presetName,defaults);if(!preset){presetChanged=null;return;}presetChanged=[];Object.keys(defaults).forEach(function(key){if(String(draft[key])!==String(preset[key]))presetChanged.push(key);draft[key]=preset[key];});show();});
body.appendChild(E('label',{'class':'hv-wizard-field'},[E('span',{},bi('Preset (fills every field at once; Default values resets them all)','Профиль (заполняет сразу все поля; «Значения по умолчанию» сбрасывает их все)')),presetSelect]));
if(presetChanged)body.appendChild(E('p',{'class':'hv-preset-note','role':'status','aria-live':'polite'},presetChanged.length?bi('Preset applied. Changed fields: ','Профиль применён. Изменены поля: ')+presetChanged.map(function(key){return key==='return_policy'?bi('return policy','политика возврата'):key==='priority_member'?bi('priority channel','приоритетный канал'):String(labels[key]).replace(/ \(.*$/,'');}).join('; ')+'.':bi('Preset applied: all fields already had these values.','Профиль применён: все поля уже имели эти значения.')));
var editors={};Object.keys(labels).forEach(function(key){var node=E('input',{type:'number','aria-label':labels[key]});node.value=draft[key];if(presetChanged&&presetChanged.indexOf(key)>=0){node.setAttribute('data-preset-changed','1');node.setAttribute('style','outline:2px solid #2f9e6f;outline-offset:1px');}node.addEventListener('input',function(){draft[key]=node.value;presetName='';presetSelect.value='';presetChanged=null;});editors[key]=node;var item=foolNumberRow(labels[key],node,'recovery.'+key,updateGate);checks.push(item.check);body.appendChild(item.row);});
var policy=E('select',{'aria-label':bi('Return policy','Политика возврата')},[E('option',{value:'hold_reserve'},bi('Hold the working channel','Держать рабочий канал')),E('option',{value:'healthy_primary'},bi('Return to the primary when it is stable','Возвращаться на основной, когда он стабилен')),E('option',{value:'priority_channel'},bi('Priority channel — as fast as possible','Приоритетный канал — как можно быстрее'))]);policy.value=draft.return_policy;
var member=E('select',{'aria-label':bi('Priority channel','Приоритетный канал')},[E('option',{value:'primary'},bi('primary','основной')),E('option',{value:'reserve'},bi('reserve','запасной'))]);member.value=draft.priority_member;member.disabled=draft.return_policy!=='priority_channel';member.addEventListener('change',function(){draft.priority_member=member.value;});
policy.addEventListener('change',function(){draft.return_policy=policy.value;member.disabled=policy.value!=='priority_channel';presetName='';presetSelect.value='';});body.appendChild(policy);body.appendChild(member);
var model=E('select',{'aria-label':bi('Failure detector','Детектор сбоя')},Object.keys(models).map(function(key){return E('option',{value:key},models[key]);}));model.value=draft.failure_model;model.addEventListener('change',function(){draft.failure_model=model.value;});
body.appendChild(E('label',{'class':'hv-wizard-field'},[E('span',{},bi('Failure detector («failures in a row» applies to the previous rule only)','Детектор сбоя («сбоев подряд» — только для прежнего правила)')),model]));
read=function(){if(!foolGate(null,checks))return false;var limits={interval:[10,300],attempt_limit:[1,10],attempt_window:[1,15],failures:[3,10],successes:[2,10],cooldown:[60,1800],min_dwell:[60,3600],primary_successes:[2,10],primary_stable:[30,600],rescue_stable:[0,60]};var valid=Object.keys(editors).every(function(key){draft[key]=Number(editors[key].value);return Number.isInteger(draft[key])&&draft[key]>=limits[key][0]&&draft[key]<=limits[key][1];});draft.return_policy=policy.value;return valid;};
}else{
body.appendChild(E('h3',{},bi('Review recovery settings','Проверьте настройки восстановления')));
body.appendChild(E('ul',{},Object.keys(labels).map(function(key){return E('li',{},labels[key]+': '+draft[key]);})));
body.appendChild(E('p',{},bi('Return policy: ','Политика возврата: ')+draft.return_policy));
body.appendChild(E('p',{},bi('Failure detector: ','Детектор сбоя: ')+models[draft.failure_model]));
body.appendChild(E('p',{},bi('Saving does not start Auto. The router-probed mode checks its own readiness; a separate LAN trial is required only for a mode that uses it.','Сохранение не запускает Auto. Режим с проверками роутера проверяет свою готовность; отдельный LAN-тест нужен только режиму, который его использует.')));
}
var actions=[E('button',{'type':'button','class':'cbi-button','click':function(){if(FOOL_LOCKS['setup-recovery']&&FOOL_LOCKS['setup-recovery'].phase==='work')return;ui.hideModal();}},bi('Cancel','Отмена'))];
if(step)actions.push(E('button',{'type':'button','class':'cbi-button','click':function(){if(FOOL_LOCKS['setup-recovery']&&FOOL_LOCKS['setup-recovery'].phase==='work')return;step=0;show();}},bi('Back','Назад')));
actions.push(nextButton=E('button',{'type':'button','class':'cbi-button cbi-button-action','click':function(ev){if(!read()){ui.addNotification(null,E('p',{},'RECOVERY-RANGE'));return;}if(!step){step=1;show();return;}var button=ev.currentTarget;return guardedAction(button,function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'setup_recovery',params:['failures','successes','cooldown','min_dwell','return_policy','primary_successes','primary_stable','attempt_limit','attempt_window','rescue_stable','interval','failure_model','priority_member'],expect:{}})(draft.failures,draft.successes,draft.cooldown,draft.min_dwell,draft.return_policy,draft.primary_successes,draft.primary_stable,draft.attempt_limit,draft.attempt_window,draft.rescue_stable,draft.interval,draft.failure_model,draft.priority_member==='reserve'?'reserve':'primary').then(function(result){ui.addNotification(null,E('p',{},result.saved?'RECOVERY-SAVED':result.code||'RECOVERY-SAVE-FAILED'));if(result.saved){ui.hideModal();window.location.reload();}}).catch(function(){ui.addNotification(null,E('p',{},'RECOVERY-SAVE-UNCONFIRMED'));});},{key:'setup-recovery'});}},step?bi('Save recovery settings','Сохранить настройки восстановления'):bi('Next','Далее')));
updateGate();guardResume(nextButton,'setup-recovery');body.appendChild(E('div',{'class':'hv-wizard-actions'},actions));ui.showModal(bi('Recovery setup wizard','Мастер восстановления'),[body]);
}
show();
}

function monitorPreferences(inventory){
if(inventory.error){ui.addNotification(null,E('p',{},'RPC-INVENTORY-UNAVAILABLE: setup is blocked.'));return;}
var settings=inventory.settings||{},saveButton,checks=[];
var planning=E('input',{type:'checkbox','aria-label':bi('Forecast mode: show whether Auto would switch now (nothing is switched)','Режим прогноза: показывать, переключил бы Auto сейчас (ничего не переключается)')});planning.checked=!!settings.plan_enabled;
var body=E('div',{'class':'hv-wizard'},[E('p',{},bi('Only this program’s own settings change. Saving statistics more often wears the router flash memory faster. This does not start Auto or connect any VPN.','Меняются только настройки этой программы. Частое сохранение статистики быстрее изнашивает флеш-память роутера. Auto не запускается, VPN не подключаются.'))]);
function updateGate(){if(saveButton)foolGate(saveButton,checks);}
function number(label,key,value,ariaLabel){var node=E('input',{type:'number'});node.value=value;var item=foolNumberRow(label,node,key,updateGate);node.setAttribute('aria-label',ariaLabel);checks.push(item.check);body.appendChild(item.row);return node;}
var interval=number(bi('How often to check each VPN (10–300 seconds)','Как часто проверять каждый VPN (10–300 секунд)'),'monitor.interval',settings.interval==null?10:settings.interval,bi('How often to check each VPN, seconds','Как часто проверять каждый VPN, секунд')),checkpoint=number(bi('Save statistics every (300–3600 seconds)','Сохранять статистику каждые (300–3600 секунд)'),'monitor.checkpoint',settings.checkpoint==null?900:settings.checkpoint,bi('Save statistics every, seconds','Сохранять статистику каждые, секунд')),limit=number(bi('Most VPNs checked per round (1–16)','Максимум VPN за один раунд проверки (1–16)'),'monitor.probe_limit',settings.probe_limit==null?16:settings.probe_limit,bi('Most VPNs checked per round','Максимум VPN за один раунд проверки'));
var logLimit=number(bi('Live journal observations (1–2000)','Наблюдений в живом журнале (1–2000)'),'monitor.live_log_limit',settings.live_log_limit==null?2000:settings.live_log_limit,bi('Live journal observations','Наблюдений в живом журнале'));
var historyDays=number(bi('Detailed history, days (1–7)','Подробная история, дней (1–7)'),'monitor.history_days',settings.history_days==null?7:settings.history_days,bi('Detailed history, days','Подробная история, дней'));
body.appendChild(E('p',{},bi('The journal limit controls browser memory. The history period controls saved incident details and observations. Monthly and lifetime counters are kept separately. Reducing the period removes old details at the next cleanup/checkpoint; increasing it cannot recover removed history.','Лимит журнала ограничивает память браузера. Срок истории ограничивает сохранённые подробности событий и наблюдений. Месячные и общие счётчики хранятся отдельно. Уменьшение срока удаляет старые подробности при очередной очистке/checkpoint; увеличение не восстанавливает удалённую историю.')));
body.appendChild(E('label',{'class':'hv-wizard-field'},[E('span',{},bi('Forecast mode: show whether Auto would switch now (nothing is switched)','Режим прогноза: показывать, переключил бы Auto сейчас (ничего не переключается)')),planning]));
body.appendChild(E('small',{'class':'hv-fool-hint','data-plan-hint':'1'},bi('Observe only: from fresh checks the monitor works out whether Auto would move to the reserve now and shows the answer (for example "A switch is recommended"); it never switches a channel and does not turn Auto on or off (the Lua monitor does not compute this forecast yet).','Только наблюдение: по свежим проверкам монитор вычисляет, перешёл бы Auto сейчас на резерв, и показывает ответ (например «Рекомендуется переключение»); сам канал не переключается, Auto эта галочка не включает и не выключает (Lua-монитор этот прогноз пока не считает).')));
saveButton=E('button',{'type':'button','class':'cbi-button cbi-button-action','click':function(){
if(!foolGate(saveButton,checks))return;
return guardedAction(saveButton,function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'setup_monitor',params:['interval','checkpoint','probe_limit','planning_enabled','live_log_limit','history_days'],expect:{}})(Number(interval.value),Number(checkpoint.value),Number(limit.value),planning.checked,Number(logLimit.value),Number(historyDays.value)).then(function(result){ui.addNotification(null,E('p',{},result&&result.saved===true?'MONITOR-PREFERENCES-SAVED':result&&result.code||'MONITOR-PREFERENCES-FAILED'));if(result&&result.saved===true){ui.hideModal();window.location.reload();}}).catch(function(){ui.addNotification(null,E('p',{},'MONITOR-PREFERENCES-UNCONFIRMED'));});},{key:'setup-monitor'});
}},bi('Save monitoring preferences','Сохранить параметры мониторинга'));
updateGate();guardResume(saveButton,'setup-monitor');
body.appendChild(E('div',{'class':'hv-wizard-actions'},[E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Cancel','Отмена')),saveButton]));
ui.showModal(bi('Monitoring and history retention','Мониторинг и хранение истории'),[body]);
}

var FAULT_UI_CONTEXT=null;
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
function faultChannelName(profile,settings){
if(!profile)return bi('no working channel is selected now','сейчас не выбран рабочий канал');
var role=profile.id===settings.plan_source?bi('Primary channel','Основной канал'):profile.id===settings.plan_target?bi('Reserve channel','Резервный канал'):bi('Channel outside the pair','Канал вне пары');
var name=[typeof countryName==='function'?countryName(profile):null,typeof protocolLabel==='function'?protocolLabel(profile):profile.protocol].filter(Boolean).join(' · ');
var tunnel=String(profile.vendor_tunnel_id||profile.interface||'').replace(/^[a-z]+:/,'');
return role+(name?' — '+name:'')+(tunnel?' ('+tunnel+')':'');
}
function faultPanel(status,inventory,refresh){
var state=status.operator_fault||{},active=['PREPARING','ARMED','ACTIVE','TIMEOUT-ELAPSED','UNKNOWN'].indexOf(state.state)>=0||state.cleaned===false,native=status.native_failover||{},settings=inventory.settings||{},binding=faultCurrentBinding(status,inventory),source=binding.source,ready=binding.ready;
FAULT_UI_CONTEXT={status:status,inventory:inventory};
var section=E('section',{'class':'hv-chart-card hv-fault-panel'},[E('h2',{},bi('Controlled VPN tunnel traffic fault','Контролируемый сбой трафика VPN-туннеля')),E('p',{},bi('This temporarily blocks IPv4 traffic through the whole current VPN tunnel device, keeping its process connected. It cannot isolate one upstream server inside the tunnel. Router INPUT, management routes and Kill Switch are unchanged.','Временно блокируется IPv4-трафик всего устройства текущего VPN-туннеля, сам процесс остаётся подключённым. Это не позволяет изолировать один сервер внутри туннеля. INPUT роутера, маршруты управления и Kill Switch не меняются.'))]);
section.appendChild(E('p',{'role':'status'},bi('Test state: ','Состояние теста: ')+(active?bi('Testing transition to the other channel','Тестируется переход на другой канал'):state.transition_confirmed===true?bi('Transition confirmed; artificial fault removed','Переход подтверждён; искусственный сбой снят'):state.code==='FAULT-TRANSITION-NOT-CONFIRMED'?bi('Transition was not confirmed in time; artificial fault removed','Переход не подтверждён за отведённое время; искусственный сбой снят'):state.code==='FAULT-CANCELLED'?bi('Test stopped; artificial fault removed','Тест остановлен; искусственный сбой снят'):state.code?bi('Last test: ','Последний тест: ')+state.code:bi('Ready to check the current channel','Готов к проверке текущего канала'))+(state.until?' · '+bi('Remaining about ','Осталось примерно ')+(state.remaining_seconds==null?Math.max(0,Math.ceil(state.until-(typeof routerWall==='function'?routerWall():Date.now()/1000))):state.remaining_seconds)+' s':'')));
var duration=E('select',{'aria-label':bi('Fault duration','Длительность сбоя')},[30,60,120,150,180].map(function(value){return E('option',{value:String(value)},value+' s');}));duration.value='150';
section.appendChild(E('p',{},[bi('Channel to interrupt: ','Канал для имитации сбоя: '),E('strong',{},faultChannelName(source,settings))]));
section.appendChild(E('div',{'class':'hv-native-actions'},[duration,E('button',{'type':'button','class':'cbi-button cbi-button-negative hv-danger-action','disabled':active?'':null,'click':function(){
if(active)return;
if(!ready||!source){
ui.showModal(bi('Prepare the transition test','Подготовка теста перехода'),[
E('p',{},bi('The router must confirm a working current channel, a healthy alternative and running Auto before interrupting traffic.','Перед прерыванием трафика роутер должен подтвердить текущий рабочий канал, исправный второй канал и включённый Auto.')),
E('ul',{},faultBlockers(status,inventory,source).map(function(r){return E('li',{},[bi(r.en,r.ru)].concat(Array.isArray(r.link)?r.link:[r.link]).filter(Boolean));})),
E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();return refresh();}},bi('Refresh current checks','Обновить текущие проверки')),
E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть'))]);return;
}
if(['30','60','120','150','180'].indexOf(duration.value)<0)return;
var reviewedScope='channel',reviewedDuration=Number(duration.value),reviewedId=source.id,reviewedTunnel=source.vendor_tunnel_id,reviewedGeneration=source.vendor_generation,reviewedTarget=binding.target.id,reviewedTargetGeneration=binding.target.vendor_generation,reviewedCertificate=binding.certificate;
ui.showModal(bi('Review deliberate tunnel traffic interruption','Подтвердите прерывание трафика туннеля'),[E('p',{},bi('Calls and sessions can reconnect. This affects the whole tunnel device, not an isolated provider server or profiles sharing an editable label. The router checks the current channel and the healthy alternative again before applying the bounded fault. Auto must confirm the transition; a click alone is not a successful test.','Звонки и сессии могут переподключиться. Затрагивается всё устройство туннеля, а не отдельный сервер провайдера и не профили с одинаковой редактируемой меткой. Перед ограниченным сбоем роутер повторно проверяет текущий канал и исправность второго. Auto должен подтвердить переход; само нажатие не означает успешного теста.')),E('ul',{},[E('li',{},reviewedTunnel+' · '+reviewedId)]),E('p',{},bi('Maximum fault duration: ','Максимальная длительность сбоя: ')+reviewedDuration+' s'),E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Cancel','Отмена')),guardResume(E('button',{'type':'button','class':'cbi-button cbi-button-negative hv-danger-action','click':function(ev){
var current=FAULT_UI_CONTEXT&&faultCurrentBinding(FAULT_UI_CONTEXT.status,FAULT_UI_CONTEXT.inventory);
if(!current||!current.ready||current.source.id!==reviewedId||current.source.vendor_tunnel_id!==reviewedTunnel||current.source.vendor_generation!==reviewedGeneration||current.target.id!==reviewedTarget||current.target.vendor_generation!==reviewedTargetGeneration||current.certificate!==reviewedCertificate){ui.addNotification(null,E('p',{},bi('FAULT-NOT-CURRENT-SOURCE: the VPN changed while this window was open. Close it and check again.','FAULT-NOT-CURRENT-SOURCE: VPN изменился, пока окно было открыто. Закройте его и проверьте снова.')));return;}
var button=ev.currentTarget;return guardedAction(button,function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'fault_start',params:['profile','scope','duration'],expect:{}})(reviewedId,reviewedScope,reviewedDuration).then(function(result){ui.addNotification(null,E('p',{},result&&safeCode(result.code)?result.code:'FAULT-UNKNOWN'));ui.hideModal();return refresh();}).catch(function(){ui.addNotification(null,E('p',{},'FAULT-RPC-UNCONFIRMED: inspect actual test state.'));});},{key:'fault-start'});
}},bi('Start transition test','Запустить тест перехода')),'fault-start')]);
}},bi('Simulate traffic failure','Имитировать сбой трафика')),active?E('button',{'type':'button','class':'cbi-button','click':function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'fault_cancel',expect:{}})().then(function(result){ui.addNotification(null,E('p',{},result.code||'FAULT-CANCEL-UNKNOWN'));return refresh();});}},bi('Stop test and restore traffic','Остановить тест и снять сбой')):null].filter(Boolean)));
section.appendChild(E('small',{},bi('Inactive profiles are not started. This is a traffic fault, not a VPN service stop. Auto mode Stop also requests fault cleanup.','Неактивные профили не запускаются. Это сбой трафика, а не остановка VPN-службы. Остановка авторежима также запрашивает очистку сбоя.')));
if(state.history&&state.history.length){var table=E('table',{'class':'table'},[E('tr',{},[bi('Time · Berlin','Время · Берлин'),bi('Code','Код'),bi('Profiles','Профили'),bi('Scope','Область')].map(function(text){return E('th',{},text);} ))]);state.history.slice().reverse().forEach(function(row){table.appendChild(E('tr',{},[new Date(row.time*1000).toLocaleString('en-GB',{timeZone:'Europe/Berlin'}),(safeCode(row.code)?errorCodeLink(row.code):row.code),(row.profiles||[]).join(', '),row.scope].map(function(value){return E('td',{},value);})));});section.appendChild(E('div',{'data-stats-reset':'faults'},[E('h4',{},bi('Test history','История тестов')),table]));}
return section;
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
if(keys.some(function(k){return k==='__proto__'||k==='constructor'||k==='prototype';}))return;  // semgrep 01.11.2026: no prototype writes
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
function uiOperationRefresh(refresh){UI_OPERATION_REFRESH();if(refresh!==false)UI_STATUS_REFRESH();}
function uiStateSignature(status,inventory,now){
var light=autoLightModel(status,inventory,now),manual=manualControlModel(status,now),op=autoCommandOperation(status,now),path=channelPathSelection(status,now);
var transition=uiTransitionModel(status,now),recovery=uiRecoveryModel(status,now);
return JSON.stringify([light.key,light.title,light.code,op,transition.phase,recovery&&recovery.code,manual.busy,manual.uncertain,manual.direction,manual.primary.allowed,manual.reserve.allowed,manual.hold,manual.resume.allowed,path.selected,path.code,path.moving,Array.from(MANUAL_RESULT_SEEN.values()).map(function(t){return manualClockTick()-t<=300000;}),
(status.profiles||[]).map(function(p){var ping=channelPingModel(p,status,now);return [p.id,profileHealth(p,now).state,ping.state,ping.code,ping.rtt_ms];})]);
}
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
function channelCheckText(profile,now){
if(!profile)return bi('No VPN selected','VPN не выбран');
if(!Number.isFinite(profile.time))return bi('The first router check is being collected','Первая проверка роутера выполняется');
var when=new Date(profile.time*1000).toLocaleTimeString(typeof locale!=='undefined'&&locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin'}),age=Math.max(0,Math.round(now-profile.time));
var old=age>90?' · '+bi(age+' s ago',age+' с назад'):'',https=Number.isInteger(profile.https_success)?profile.https_success:0;
if(!profile.interface||profile.code==='VPN-001')return bi('Tunnel is not connected','Туннель не подключён')+' · '+when+old;
if(profile.code==null&&profile.dns_ok===true&&https>=2)return bi('Check passed: HTTPS ','Проверка пройдена: HTTPS ')+https+'/3'+' · '+when+old;
return bi('Check failed: ','Проверка не прошла: ')+'HTTPS '+https+'/3'+(profile.dns_ok===false?', '+bi('DNS failed','DNS не прошёл'):'')+' · '+when+old;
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
function pingCellText(p,status,now){var r=pingReading(p,status,now);return r?r.text:'—';}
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
function renderChannelPing(profile,status,now){
var model=channelDelayModel(profile,status,now),detail=(model.kind==='ping'?bi('Ping: one ICMP echo through this channel to ','Пинг: один ICMP-запрос через этот канал к ')+(model.target||String((status||{}).response_metric).slice(5))+bi('. The value is the last answer and its age; an old ping does not mean the VPN is down.','. Значение — последний ответ и его возраст; старый пинг не означает, что VPN не работает.'):bi('Mean response of Google, Cloudflare and Wikipedia, all 3 required. Fresh DNS+TCP+TLS+HTTP headers; not a full page.','Средний ответ Google, Cloudflare и Wikipedia, нужны все 3. Новый DNS+TCP+TLS+HTTP-заголовки, не полная страница.'))+' '+model.text+(model.code?' · '+model.code:'');
var labels={checking:bi('Checking','Проверяется'),stale:bi('Check is out of date','Проверка устарела'),partial:bi('Incomplete check','Неполная проверка'),failed:bi('Check failed','Проверка не прошла'),inactive:bi('Tunnel is off','Туннель отключён'),unavailable:bi('No current result','Нет актуального результата')};
var shown=model.rtt_ms==null?'— · '+(labels[model.state]||labels.unavailable)+(model.kind==='ping'?'':' · '+model.successes+'/3'):model.text;
return E('small',{'class':'hv-channel-ping','data-ping-state':model.state,'data-latency-metric':WEBSITE_METRIC,'data-latency-state':model.state,'data-coverage':model.successes+'/3','title':detail,'aria-label':detail},shown);
}
function responseHistoryKind(h){return !h?null:h.metric===WEBSITE_METRIC&&h.target_set===WEBSITE_TARGET_SET?'websites':h.metric==='icmp-rtt-ms'&&h.target_set==='icmp-echo'?'ping':null;}
function websiteSamples(status,inventory){
var h=status.website_response_history||{},out=[];
latencyHistoryRows(status,inventory||{},routerWall()).forEach(function(r){[0,1].forEach(function(i){if(r[i+1]!==null)out.push({id:h.pair[i],time:r[0],rtt_ms:r[i+1],count:r[i+3],metric:WEBSITE_METRIC});});});out.stats_since=Number.isFinite(h.stats_since)?h.stats_since:0;out.kind=responseHistoryKind(h);return out;
}
function websiteQuality(status){
var h=status.website_response_history||{},rank={};
if(!responseHistoryKind(h))return rank;
Object.keys(h.profile_statistics||{}).forEach(function(id){var s=h.profile_statistics[id];if(s.metric===h.metric&&s.target_set===h.target_set&&Number.isInteger(s.cycles)&&Number.isInteger(s.complete)&&s.cycles>=s.complete&&s.complete>=0&&Number.isFinite(s.sum_ms)&&s.sum_ms>=0)rank[id]={n:s.cycles,good:s.complete,sum:s.sum_ms};});return rank;
}
var UI_DATA_CAUSE=null;
function dataCause(status,now){
if(!status||status.rpc_error)return {code:'STATUS-REQUEST-FAILED',text:bi('the page got no answer from the router program','страница не получила ответ от программы на роутере')};
if(!observationFresh(status,now)&&status.served_code==='STATUS-SNAPSHOT-OLD'&&Number.isFinite(status.served_age))return {code:'STATUS-SNAPSHOT-OLD',text:bi('the router program has not refreshed its status snapshot for '+Math.round(status.served_age)+' s','программа роутера не обновляла снимок состояния уже '+Math.round(status.served_age)+' с')};
if(!observationFresh(status,now))return {code:'MONITOR-DATA-STALE',text:bi('the router has not sent fresh data'+(Number.isFinite(status.time)?' for '+Math.round(now-status.time)+' s':''),'роутер не присылает свежие данные'+(Number.isFinite(status.time)?' уже '+Math.round(now-status.time)+' с':''))};
return {code:'VENDOR-OBSERVATION-PENDING',text:bi('the monitor has not finished observing this channel yet (up to a minute after a start or change)','мониторинг ещё не закончил наблюдение этого канала (до минуты после запуска или изменения)')};
}
function dataCauseText(prefix){var c=UI_DATA_CAUSE||dataCause(null,0);return (prefix||bi('Not available: ','Нет данных: '))+c.text+' ('+c.code+')';}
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
var UI_SWITCH_AVG=null,UI_SWITCH_MEASURED=56;  // 30 Oct 2026 tests, 19 switches: switch 63 s, return 48 s
var UI_INSTANT_EXPECTED=4;  // instant owner switch (router reports manual_switch_control.instant): click to done, seconds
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

function selectedProfile(status,now){
var native=status.native_failover||{};
var path=channelPathSelection(status,now,native.source,native.target);
if(path.authoritative)return path.selected;
if(status.rpc_error||!Number.isFinite(native.time)||now-native.time<0||now-native.time>30)return null;
if(['COMMITTED','DEGRADED-ON-RESERVE'].indexOf(native.state)>=0)return native.target||null;
if(native.state==='OBSERVING'&&native.certified===true)return native.source||null;
return null;
}
function sortServerCards(rows,selected,now,roles){
var ranks={healthy:1,checking:2,unknown:3,inactive:4,failed:5};roles=roles||[];
return rows.map(function(row,index){var role=roles.indexOf(row.id);return {row:row,index:index,rank:role>=0&&row.id?role-10:ranks[profileHealth(row,now).state]};}).sort(function(a,b){return a.rank-b.rank||a.index-b.index;}).map(function(entry){return entry.row;});
}
function healthBadge(profile){
var health=profileHealth(profile,routerWall());
var linked=profile.code&&typeof errorCodeLink==='function'&&typeof safeCode==='function'&&safeCode(profile.code);
return E('strong',{'class':'hv-badge hv-health-'+health.state,'title':profile.code||health.label},linked?[health.label+' · ',errorCodeLink(profile.code)]:health.label+(profile.code?' · '+profile.code:''));
}
function compareTableValues(a,b,direction){
var unknown=function(value){return value==null||/^(?:\s*|—|No data|Нет данных)$/.test(String(value).trim());};
if(unknown(a)!==unknown(b))return unknown(a)?1:-1;
var x=String(a==null?'':a).trim(),y=String(b==null?'':b).trim(),nx=Number(x.replace(/%$/,'')),ny=Number(y.replace(/%$/,''));
var result=Number.isFinite(nx)&&Number.isFinite(ny)?nx-ny:x.localeCompare(y,locale,{numeric:true,sensitivity:'base'});
return direction==='desc'?-result:result;
}
function rankEnough(count){return count>=20?1:0;}
function rankConfidence(count){return count+' · '+(count>=100?bi('good','высокая'):count>=20?bi('fair','средняя'):bi('too few to rank','мало для рейтинга'));}
function channelLampPair(status,inventory){
var path=status.channel_path||{},ns=status.native_failover||{},settings=(inventory||{}).settings||{},rows=status.profiles||[];
var sourceId=settings.plan_source||path.source_profile_id||ns.source,targetId=settings.plan_target||path.target_profile_id||ns.target;
return {source:rows.filter(function(p){return p.id===sourceId;})[0],target:rows.filter(function(p){return p.id===targetId;})[0]};
}
function channelLampRole(status,inventory,profile){
var pair=channelLampPair(status,inventory);
return profile&&pair.source&&profile.id===pair.source.id?'source':profile&&pair.target&&profile.id===pair.target.id?'target':null;
}
function channelLampTone(status,inventory,role,now,light){
var pair=channelLampPair(status,inventory);
if(status.rpc_error||status.error||!observationFresh(status,now))return {color:'grey',text:typeof dataCause==='function'?dataCause(status,now).text:bi('no router data','нет данных роутера'),carrier:false};
light=light||(typeof autoLightModel==='function'?autoLightModel(status,inventory,now):null);
var confirmed=(typeof heldConfirmedPath==='function'?heldConfirmedPath:manualConfirmedPath)(status,pair.source,pair.target,now);
return manualChannelTone(pair[role],role,confirmed,now,!light||(typeof autoRuns==='function'?autoRuns(light):autoWorking(light)),status);
}
function autoLampColor(light,paused){var signal=autoSignal(light);return signal==='off'?'grey':signal;}

/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE */
function cascadePathModel(status,now){
var fresh=!status.rpc_error&&Number.isFinite(status.time)&&now>=status.time&&now-status.time<=90;
var selected=fresh?selectedProfile(status,now):null,rows=status.profiles||[];
var current=rows.find(function(p){return p.id===selected;});
if(!current)selected=null;
var groups=[],candidates=[];
rows.forEach(function(p){
var protocol=p.protocol==='wireguard'?'WireGuard':p.protocol==='openvpn'?'OpenVPN':'Unknown';
var channel=String(p.channel||'default');
var group=groups.find(function(g){return g.protocol===protocol&&g.channel===channel;});
if(!group){group={protocol:protocol,channel:channel,servers:[]};groups.push(group);}
var state=fresh?profileHealth(p,now).state:'unknown';
var enabled=p.enabled!==false&&p.enabled!=='0';
var reason=p.id===selected?'SELECTED-BY-CONTROLLER':!enabled?'DISABLED':state==='healthy'?'EDGE-NOT-CERTIFIED':state.toUpperCase();
group.servers.push({id:p.id,name:p.name||p.id,state:state,selected:p.id===selected,reason:reason,profile:p});
if(current&&p.id!==selected&&enabled&&state==='healthy')candidates.push({id:p.id,
tier:p.protocol!==current.protocol?2:p.channel!==current.channel?1:0,
priority:Number.isFinite(Number(p.priority))?Number(p.priority):Infinity});
});
candidates.sort(function(a,b){return a.tier-b.tier||a.priority-b.priority||String(a.id).localeCompare(String(b.id));});
groups.forEach(function(g){g.servers.sort(function(a,b){return Number(b.selected)-Number(a.selected);});});
groups.sort(function(a,b){return Number(b.servers.some(function(s){return s.selected;}))-Number(a.servers.some(function(s){return s.selected;}));});
return {selected:selected,groups:groups,next:candidates.length?candidates[0].id:null,fresh:fresh};
}
var CASCADE_NOTES={
'SELECTED-BY-CONTROLLER':['Carries your traffic now.','Сейчас пропускает ваш трафик.'],
'EDGE-NOT-CERTIFIED':['Works and could take over, but switching to it is not certified on this router yet (the LAN trial has not passed).','Работает и мог бы подхватить трафик, но переключение на него на этом роутере ещё не подтверждено (LAN-тест не пройден).'],
'DISABLED':['Switched off in Settings, so it is not monitored and will not be used.','Выключен в «Настройках», поэтому не проверяется и использоваться не будет.'],
'FAILED':['Failed its last check.','Не прошёл последнюю проверку.'],
'CHECKING':['Being checked right now.','Проверяется прямо сейчас.'],
'INACTIVE':['The VPN tunnel is not connected in GL.iNet.','VPN-туннель не подключён в GL.iNet.'],
'UNKNOWN':['No fresh result yet.','Свежего результата пока нет.']
};
function renderCascadePath(status,inventory){
if(typeof renderCompactCascade==='function')return renderCompactCascade(status,inventory);
var model=cascadePathModel(status,(typeof routerWall==='function'?routerWall():Date.now()/1000));
var rows=status.profiles||[],nextRow=rows.filter(function(p){return p.id===model.next;})[0];
var legendKeys=[];
var groups=model.groups.map(function(g){
return E('section',{'class':'hv-auto-node hv-cascade-group'},[
E('div',{'class':'hv-cascade-head'},[E('strong',{},g.protocol),E('span',{},bi('Group: ','Группа: ')+g.channel)]),
E('ul',{'class':'hv-cascade-list'},g.servers.map(function(s){
var p=s.profile,h=profileHealth(p,(typeof routerWall==='function'?routerWall():Date.now()/1000));
var kind=s.state==='healthy'?'green':s.state==='checking'?'yellow':s.state==='failed'?'red':'grey';
if(legendKeys.indexOf(s.reason)<0)legendKeys.push(s.reason);
var note=ownGet(CASCADE_NOTES,s.reason)||CASCADE_NOTES.UNKNOWN;
return E('li',{'class':'hv-cascade-item'+(s.selected?' hv-cascade-selected':'')},[
E('span',{'class':'hv-check-lamp hv-check-'+kind,'role':'img','aria-label':h.label}),
E('div',{},[
E('div',{'class':'hv-cascade-line'},[E('b',{},serverTitle(p)),s.selected?E('span',{'class':'hv-chip-note hv-chip-now'},bi('Carries traffic','Пропускает трафик')):null,s.id===model.next?E('span',{'class':'hv-chip-note hv-chip-next'},bi('Next in line','Следующий в очереди')):null].filter(Boolean)),
E('div',{'class':'hv-cascade-note'},[bi(note[0],note[1]),(p&&safeCode(p.code))?' ':null,(p&&safeCode(p.code))?errorCodeLink(p.code):null].filter(Boolean))])]);
}))]);
});
return E('section',{'class':'hv-chart-card hv-cascade'},[
E('h2',{},bi('Which VPN carries your traffic and which one is next','Какой VPN пропускает ваш трафик и какой следующий')),
E('p',{},bi('If the VPN in use fails, Auto looks for a replacement in this order: first another server of the same group and protocol, then another group, and only then another VPN protocol. There is never an automatic exit straight to the provider (no VPN).','Если используемый VPN откажет, Auto ищет замену в таком порядке: сначала другой сервер той же группы и протокола, потом другая группа и только затем другой протокол VPN. Автоматического выхода напрямую к провайдеру (без VPN) никогда не бывает.')),
E('p',{'class':'hv-cascade-next'},[E('strong',{},bi('Next in line: ','Следующий в очереди: ')),nextRow?serverTitle(nextRow):bi('nobody yet (no other working VPN)','пока никого (нет другого работающего VPN)'),bi('. This only shows who would be chosen; it does not switch anything.','. Это лишь показывает, кого выберут; ничего не переключается.')]),
E('div',{'class':'hv-cascade-grid'},groups),
E('details',{'class':'hv-cascade-legend'},[E('summary',{},bi('What the notes mean','Что означают пометки')),E('ul',{},legendKeys.map(function(k){var n=ownGet(CASCADE_NOTES,k)||CASCADE_NOTES.UNKNOWN;return E('li',{},[E('b',{},bi(n[0],n[1]))]);}).concat([E('li',{},bi('A code such as DNS-001 next to a server is a real error: press it to read what it means and how to fix it.','Код вроде DNS-001 рядом с сервером — настоящая ошибка: нажмите на него, чтобы прочитать, что он значит и как исправить.'))]))])
]);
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
function recoveryOutcomeText(row){
if(recoveryPreparation(row))return row.close_reason==='next-attempt'?bi('Preparation ended; a new attempt followed','Подготовка завершена; началась новая попытка'):row.close_reason?bi('Preparation record interrupted','Запись подготовки прервана'):bi('Waiting for the VPN pair and checks','Ожидание пары VPN и проверок');
if(row.outcome==='committed')return row.transition_metadata_present?bi('Channel selection confirmed','Выбор канала подтверждён'):bi('Switch confirmed','Переключение подтверждено');
if(row.outcome==='refused')return bi('Request refused; no switch confirmed','Запрос отклонён; переключение не подтверждено');
if(row.outcome==='restored')return bi('VPN rule restoration confirmed','Восстановление правил VPN подтверждено');
if(row.outcome==='trial_passed')return bi('Test passed; original channel restored','Тест пройден; исходный канал восстановлен');
if(row.outcome==='rolled_back')return row.transition_metadata_present?bi('VPN rule restoration confirmed','Восстановление правил VPN подтверждено'):bi('Returned to the original channel','Возврат на исходный канал');
if(row.outcome==='held')return row.terminal_state==='STOPPED-ON-RESERVE'?bi('Reserve retained after Stop','После остановки оставлен резерв'):row.terminal_state==='BLOCKED'?bi('Switch blocked','Переключение заблокировано'):row.terminal_state==='EXPIRED'?bi('Attempt expired','Срок попытки истёк'):bi('Attempt stopped','Попытка остановлена');
if(row.outcome==='pending')return bi('Awaiting completion confirmation','Ожидается подтверждение завершения');
var reasons={'missing-events':['Result not recorded: missing history events','Результат не записан: пропуск событий истории'],'pair-changed':['Record interrupted by a VPN pair change','Запись прервана сменой пары VPN'],'clock-order':['Record interrupted by clock order mismatch','Запись прервана нарушением порядка времени'],'next-attempt':['Completion not recorded before the next attempt','Завершение не записано до следующей попытки']},reason=reasons[row.close_reason];
return reason?bi(reason[0],reason[1]):bi('Completion absent from saved history','В сохранённой истории нет завершения');
}
function recoveryChannelText(row,key,profiles,inventory){
var id=row[key];if(!id||id==='unknown')return recoveryPreparation(row)?bi('Pair not selected during preparation','На этапе подготовки пара ещё не выбрана'):bi('Channel profile absent from event','Профиль канала не записан в событии');
var identity=recoveryIdentity(id,profiles,inventory);
var channel=recoveryEventRole(row,key)||(identity.channel===bi('Channel not recorded','Канал не записан')?(key==='source'?bi('Original channel','Исходный канал'):bi('Destination channel','Канал назначения')):identity.channel);
return channel+' · '+identity.server;
}
function recoveryEventRole(row,key){
if(row.transition_metadata_present){var role=row[key+'_role'];return role==='source'?bi('Primary channel','Основной канал'):role==='target'?bi('Reserve channel','Резервный канал'):null;}
var valid=function(id){return typeof id==='string'&&/^(openvpn:[0-9]+_[0-9]+|wireguard:peer_[0-9]+)$/.test(id);};
if(!valid(row.source)||!valid(row.target)||row.source===row.target)return null;
return key==='source'?bi('Primary channel','Основной канал'):key==='target'?bi('Reserve channel','Резервный канал'):null;
}
function recoveryIdentity(identifier,profiles,inventory){
profiles=Array.isArray(profiles)?profiles:[];
var valid=typeof identifier==='string'&&identifier!=='unknown'&&identifier!=='default',p=valid?profiles.find(function(p){return p.id===identifier;}):null;
var configured=((inventory||{}).profiles||[]);if(!Array.isArray(configured))configured=[];
if(!p&&valid)p=configured.find(function(p){return p.id===identifier;});p=p||{};
function meaningful(value){return typeof value==='string'&&value.trim()&&['unknown','default','null','undefined'].indexOf(value.trim().toLowerCase())<0;}
var protocol=valid&&identifier.indexOf('openvpn:')===0?'openvpn':valid&&identifier.indexOf('wireguard:')===0?'wireguard':p.protocol==='openvpn'||p.protocol==='wireguard'?p.protocol:null;
var protocolName=protocol==='openvpn'?'OpenVPN':protocol==='wireguard'?'WireGuard':bi('Protocol not recorded','Протокол не записан');
var name=meaningful(p.router_name)?p.router_name:meaningful(p.name)&&p.name!==identifier?p.name:null;
var server=name?name+' · '+protocolName+' · '+bi('current profile','текущий профиль'):valid?bi('Archived profile: ','Архивный профиль: ')+identifier+' · '+protocolName:bi('Server not recorded in event','Сервер не записан в событии');
if(name&&typeof endpointText==='function'){var endpoint=endpointText(p,(typeof routerWall==='function'?routerWall():Date.now()/1000));if(endpoint!==bi('Server address: not observed','Адрес сервера: не получен'))server+=' · '+endpoint;}
var settings=(inventory||{}).settings||{},role=valid&&identifier===settings.plan_source?bi('Primary channel (current pair)','Основной канал (текущая пара)'):valid&&identifier===settings.plan_target?bi('Reserve channel (current pair)','Резервный канал (текущая пара)'):meaningful(p.channel)?bi('Current group: ','Текущая группа: ')+p.channel:bi('Channel not recorded','Канал не записан');
return {server:server,channel:role,protocol:protocolName};
}
function recoveryGroups(rows,profiles,start,end,inventory){
var result={server:{},channel:{},protocol:{}};
rows.filter(function(row){return row.start>=start&&row.start<end;}).forEach(function(row){var identity=recoveryIdentity(row.target,profiles,inventory);
var role=recoveryEventRole(row,'target');if(role){identity.server=role+' · '+identity.server;identity.channel=role;identity.protocol=role+' · '+identity.protocol;}
[['server',identity.server],['channel',identity.channel],['protocol',identity.protocol]].forEach(function(pair){
var key='group:'+pair[1];if(!result[pair[0]][key])result[pair[0]][key]={name:pair[1],rows:[]};result[pair[0]][key].rows.push(row);
});
});
Object.keys(result).forEach(function(kind){result[kind]=Object.keys(result[kind]).map(function(key){var g=result[kind][key];return {name:g.name,metrics:recoverySummary(g.rows,start,end)};});});
return result;
}
function recoveryTableWrap(table){return E('div',{'class':'hv-recovery-scroll'},table);}
var exportSchemas={
ranking:['server','name','protocol','channel','latency_ms','metric','state'],
traffic:['month','rx_bytes','tx_bytes','scope'],
failures:['start_utc','source','target','source_role','target_role','outcome','codes','attempt_id','retry_episode_id'],
transitions:['start_utc','source','target','source_role','target_role','kind','outcome','duration_seconds','trial','attempt_id','retry_episode_id','source_streak_met','reserve_streak_met','required_failures','required_successes']
};
function analyticsCSV(kind,rows){
var columns=exportSchemas[kind];if(!columns)throw new Error('EXPORT-KIND');
function cell(value){var text=value==null?'':String(value);
if(/^[\s\u0000-\u001f\u007f\ufeff\u200b-\u200f\u202a-\u202e\u2060-\u206f]*[=+@-]/.test(text)||/^[\t\r\n]/.test(text))text="'"+text;
return '"'+text.replace(/"/g,'""')+'"';}
return '\ufeff'+[columns.map(cell).join(',')].concat(rows.map(function(row){return columns.map(function(key){return cell(row[key]);}).join(',');})).join('\r\n')+'\r\n';
}
function analyticsExportRows(kind,status,transitions){
if(kind==='ranking')return (status.profiles||[]).map(function(p){return {server:p.id,name:p.name,protocol:p.protocol,channel:p.role==='source'?'primary':p.role==='target'?'reserve':p.channel,
latency_ms:channelPingModel(p,status,routerWall()).rtt_ms,metric:WEBSITE_METRIC,state:status.rpc_error?'unknown':profileHealth(p,(typeof routerWall==='function'?routerWall():Date.now()/1000)).state};});
if(kind==='traffic')return Object.keys((status.accounting||{}).months||{}).sort().map(function(month){var r=status.accounting.months[month];return {month:month,rx_bytes:r.rx,tx_bytes:r.tx,scope:'Observed interface counters; partial collection; overhead included'};});
var rows=kind==='failures'?transitions.filter(function(r){return ['rolled_back','held'].indexOf(r.outcome)>=0;}):transitions;
return rows.map(function(r){return {start_utc:new Date(r.start*1000).toISOString(),source:r.source,target:r.target,kind:r.kind,
source_role:recoveryEventRole(r,'source')?(r.transition_metadata_present?(r.source_role==='source'?'primary':'reserve'):'primary'):null,target_role:recoveryEventRole(r,'target')?(r.transition_metadata_present?(r.target_role==='source'?'primary':'reserve'):'reserve'):null,
outcome:r.outcome,duration_seconds:r.duration,trial:r.trial,codes:r.codes.join(' | '),attempt_id:r.id,retry_episode_id:r.retry_episode_id,
source_streak_met:r.probe_evidence.source_streak_met,reserve_streak_met:r.probe_evidence.reserve_streak_met,
required_failures:r.probe_evidence.required_failures,required_successes:r.probe_evidence.required_successes};});
}
var recoveryAnalyticsPeriod='day';
try {var savedRecoveryPeriod=localStorage.getItem('homensai-vpn-recovery-period');if(['day','week','month'].indexOf(savedRecoveryPeriod)>=0)recoveryAnalyticsPeriod=savedRecoveryPeriod;}catch(error){}
function storedStatisticsRows(status){
var history=status.native_history||{},health=(status.accounting||{}).reliability||{};
var months=Array.from(new Set(Object.keys(history.months||{}).concat(Object.keys(health.months||{})))).sort().reverse();
function row(period,checks,control){return {period:period,outages:checks.outages,failed_checks:checks.failed_checks,
attempts:control.attempts,switches:control.committed,automatic:control.automatic_committed,manual:control.manual_committed,returns:control.returns,
auto_seconds:checks.auto_observed_seconds};}
return [row(bi('All recorded time','За всё время записи'),health.totals||{},history.totals||{}),
row(bi('Retained detailed period','Сохранённый подробный период'),health.weekly||{},history.weekly||{})].concat(months.map(function(month){
return row(month,(health.months||{})[month]||{},(history.months||{})[month]||{});
}));
}
async function fetchStoredStatistics(kind,call){
var after=0,until=0,events=[],summary=null,asOf=null,notice=null;
for(var page=0;page<101;page++){
var response=await call(kind,after,until);
if(!response||response.kind!==kind||!Array.isArray(response.events)||response.events.length>100||
!Number.isSafeInteger(response.until)||response.until<0||typeof response.has_more!=='boolean')throw new Error('STATISTICS-REPLY');
if(summary===null){summary=response.summary;until=response.until;asOf=response.as_of;}
if(response.until!==until||!Number.isSafeInteger(response.next_after)||response.next_after<after||response.next_after>until)throw new Error('STATISTICS-CURSOR');
var previous=after;
response.events.forEach(function(event){if(!Number.isSafeInteger(event.sequence)||event.sequence<=previous||event.sequence>until)throw new Error('STATISTICS-SEQUENCE');previous=event.sequence;});
if(response.events.length&&response.next_after!==previous)throw new Error('STATISTICS-CURSOR');
events=events.concat(response.events);if(response.storage_notice)notice=response.storage_notice;
if(!response.has_more)return {kind:kind,as_of:asOf,detail_days:7,summary:summary,events:events,storage_notice:notice};
if(response.next_after<=after)throw new Error('STATISTICS-CURSOR');after=response.next_after;
}
throw new Error('STATISTICS-PAGE-LIMIT');
}
function renderStoredStatistics(status){
var history=status.native_history||{},health=(status.accounting||{}).reliability||{},rows=storedStatisticsRows(status);
var headings=[bi('Period','Период'),bi('Outages','Эпизоды отказа'),bi('Failed checks','Неудачные проверки'),
bi('Attempts','Попытки'),bi('Confirmed switches','Подтверждённые переключения'),bi('Automatic','Автоматические'),bi('Manual','Ручные'),bi('Returns since update','Возвраты с обновления'),bi('Auto observed, hours','Наблюдение Auto, часов')];
var table=E('table',{'class':'table hv-recovery-table hv-recovery-counters'},[E('tr',{},headings.map(function(label){return E('th',{'scope':'col'},label);}))].concat(rows.map(function(row){
var values=[row.period,row.outages,row.failed_checks,row.attempts,row.switches,row.automatic,row.manual,row.returns,
Number.isFinite(row.auto_seconds)?(row.auto_seconds/3600).toFixed(2):null];
return E('tr',{},values.map(function(value){return E('td',{},value==null?'—':String(value));}));
})));
var note=E('p'),button=E('button',{'type':'button','class':'cbi-button','click':async function(){
button.disabled=true;note.textContent=bi('Reading saved weekly detail…','Чтение сохранённых событий недели…');
try{
var call=rpc.declare({object:'homensai-vpn',method:'statistics',params:['kind','after','until'],expect:{}});
var failures=await fetchStoredStatistics('failures',call),controller=await fetchStoredStatistics('controller',call);
var data={schema:1,failures:failures,controller:controller};
var url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json;charset=utf-8'}));
var link=document.createElement('a');link.href=url;link.download='homensai-vpn-week-and-months.json';link.click();setTimeout(function(){URL.revokeObjectURL(url);},1000);
note.textContent=bi('Saved detail downloaded. Unobserved intervals remain unknown.','Сохранённые события выгружены. Интервалы без наблюдений остаются неизвестными.');
}catch(error){note.textContent=bi('Statistics could not be read. Try again; counters were not reset.','Не удалось прочитать статистику. Повторите выгрузку; счётчики не сброшены.');}
finally{button.disabled=false;}
}},bi('Download weekly detail and monthly summaries (JSON)','Скачать подробности недели и сводки по месяцам (JSON)'));
return E('section',{'class':'hv-chart-card','data-stats-reset':'auto'},[E('h3',{},bi('Saved outage and switching statistics','Сохранённая статистика сбоев и переключений')),typeof statsWorkNote==='function'?statsWorkNote(status):'',
E('p',{},bi('Detailed incidents: configured retention of 1–7 days. Monthly and lifetime counters survive detail expiry and service restart. A repeated status of one transaction is counted once. Missing data is shown as —.','Подробные события: выбранный срок хранения 1–7 дней. Месячные и общие счётчики сохраняются после удаления старых подробностей и перезапуска службы. Повторные статусы одной транзакции считаются один раз. Нет данных — прочерк.')),
E('p',{},bi('Outages are observed failure episodes; several failed probes may belong to one outage. Auto time includes only observed intervals. Old missing events and outage durations are not reconstructed.','Сбой — наблюдаемый эпизод отказа; в нём может быть несколько неудачных проверок. Время Auto включает только наблюдавшиеся интервалы. Утраченные старые события и длительность сбоев не восстанавливаются.')),
E('p',{},bi('Counter coverage: ','Покрытие счётчиков: ')+(history.counter_accuracy||bi('No saved controller counters','Нет сохранённых счётчиков контроллера'))),
(health.details_dropped||history.detail_budget_dropped)?E('p',{'role':'status'},bi('Detail storage limit was reached; aggregate counters are retained.','Достигнут предел подробных событий; сводные счётчики сохранены.')):null,
E('div',{'class':'hv-dv-tablewrap'},[table]),button,note].filter(Boolean));
}
function renderTransitionAnalytics(status,inventory){
var history=status.native_history||{},allRows=retainedTransitions(history),preparations=allRows.filter(recoveryPreparation),rows=allRows.filter(function(r){return !recoveryPreparation(r);}),now=Date.now()/1000;
var summaryHost=E('div',{'class':'hv-recovery-scroll'}),groupHost=E('div',{'class':'hv-recovery-scroll'}),period=E('select',{'aria-label':bi('Recovery period','Период восстановления')},[
E('option',{'value':'day'},bi('Day','Сутки')),E('option',{'value':'week'},bi('Week','Неделя')),E('option',{'value':'month'},bi('Month','Месяц'))]);
var selectedRows=rows,table;
period.value=recoveryAnalyticsPeriod;
function update(){var window;
try {window=recoveryWindow(period.value||'day',now,history.timezone||'Europe/Berlin');}
catch(error){summaryHost.textContent='RECOVERY-TIMEZONE-UNKNOWN: metrics unavailable';return;}
var s=recoverySummary(rows,window.start,window.end);
selectedRows=rows.filter(function(r){return r.start>=window.start&&r.start<window.end;});
if(table)table.querySelectorAll('tr[data-recovery-start]').forEach(function(row){var at=Number(row.getAttribute('data-recovery-start'));row.hidden=!(at>=window.start&&at<window.end);});
var fmt=function(v){return v==null?'—':v.toFixed(1);};
while(summaryHost.firstChild)summaryHost.removeChild(summaryHost.firstChild);
summaryHost.appendChild(E('table',{'class':'table hv-recovery-table'},[
E('tr',{'class':'tr table-titles'},[E('th',{'scope':'col'},bi('Measure','Показатель')),E('th',{'scope':'col'},bi('Value','Значение'))]),
[[bi('Attempts','Попытки'),s.attempts],
[bi('Known outcome','Известный результат'),s.known_outcomes],
[bi('No result','Без итога'),s.unknown_or_pending],
[bi('Trial attempts','Тестовые попытки'),s.trial_attempts],
[bi('Automatic attempts','Автоматические попытки'),s.automatic_attempts],
[bi('Manual attempts (started by you)','Ручные попытки (запущены вами)'),s.manual_attempts],
[bi('Other or unrecorded source','Другой или не записанный источник'),s.other_attempts],
[bi('Verified outcome ratio (including trials)','Доля подтверждённых результатов (включая тесты)'),s.success_ratio==null?'—':(s.success_ratio*100).toFixed(1)+'%'],
[bi('Recovery time, median (s)','Время восстановления, медиана (с)'),fmt(s.median)],
[bi('Recovery time, P95 estimate (s)','Время восстановления, P95 — оценка (с)'),p95Text(s.p95,s.recovered_samples,fmt)],
[bi('Recovery time, P95 upper bound, 95 % confidence (s)','Время восстановления, верхняя граница P95, уверенность 95 % (с)'),p95UpperText(s.p95_upper,s.recovered_samples,fmt)],
[bi('Recovery time, worst (s)','Время восстановления, максимум (с)'),p95MaxText(s.worst,s.recovered_samples,fmt)],
[bi('Samples with a known recovery time','Измерений времени восстановления'),s.recovered_samples]].map(function(r){return E('tr',{'class':'tr'},[E('td',{'class':'td'},r[0]),E('td',{'class':'td'},String(r[1]))]);})].reduce(function(a,b){return a.concat(b);},[])));
var claim=p95MaxClaim(s.worst,s.recovered_samples,fmt);if(claim)summaryHost.appendChild(E('p',{'class':'hv-recovery-claim','role':'note'},claim));
while(groupHost.firstChild)groupHost.removeChild(groupHost.firstChild);
var groups=recoveryGroups(rows,status.profiles||[],window.start,window.end,inventory);
var kindTitle={server:bi('By server','По серверам'),channel:bi('By group (channel)','По группам (каналам)'),protocol:bi('By protocol','По протоколам')};
Object.keys(groups).forEach(function(kind){
if(!groups[kind].length)return;
groupHost.appendChild(E('h4',{},ownGet(kindTitle,kind)||kind));
groupHost.appendChild(E('table',{'class':'table hv-recovery-table'},[E('tr',{'class':'tr table-titles'},[kind==='server'?bi('VPN server / protocol','VPN-сервер / протокол'):kind==='channel'?bi('Channel','Канал'):bi('Protocol','Протокол'),bi('Successful / known','Удачных / известных'),bi('P95 estimate, s','P95 — оценка, с'),bi('Failures in a row','Сбоев подряд')].map(function(t){return E('th',{'scope':'col'},t);}))].concat(groups[kind].map(function(g){var m=g.metrics;
return E('tr',{'class':'tr'},[E('td',{'class':'td hv-recovery-identity'},g.name),E('td',{'class':'td'},(m.committed+m.trials_passed)+' / '+m.known_outcomes),E('td',{'class':'td'},p95Text(m.p95,m.recovered_samples,function(v){return v.toFixed(1);})),E('td',{'class':'td'},String(m.max_consecutive_failures))]);}))));
});
groupHost.appendChild(E('div',{'class':'hv-recovery-legend'},[E('strong',{},bi('How to read these tables','Как читать эти таблицы')),E('p',{},bi('There is one table per kind of grouping (server, group of servers, protocol). Example row: b · 1 / 1 · 5.0 · 0.','Для каждого вида группировки своя таблица (сервер, группа серверов, протокол). Пример строки: b · 1 / 1 · 5.0 · 0.')),
E('ul',{},[
E('li',{},bi('Name (b, Main, openvpn): the server, the group (channel) or the protocol these numbers belong to.','Имя (b, Main, openvpn): сервер, группа (канал) или протокол, к которым относятся цифры.')),
E('li',{},bi('1/1: successful switches / switches whose result is known. 1/1 = every known switch to it succeeded; 0/1 = the only known switch failed; 1/2 = one of two worked. Pending or unknown results are not counted.','1/1: удачные переключения / переключения с известным результатом. 1/1 — все известные переключения на него удались; 0/1 — единственное известное не удалось; 1/2 — одно из двух удалось. Ожидающие и неизвестные результаты не считаются.')),
E('li',{},bi('P95 5.0 s (an estimate): in the recorded sample 95 % of recoveries on this server took no longer than 5 seconds (the slowest 5 % are excluded). It is the sample’s own 95th percentile, not a promise for future recoveries. “—” means no timing yet. Smaller is better. “≈P95” means too few samples (fewer than 59). The separate “P95 upper bound” appears from 59 samples: with 95 % confidence the true P95 is not above it. With fewer samples the maximum comes with “(≥k %)”: with 95 % confidence at least k % of cases are no slower than that maximum (k = 100·0.05^(1/n)).','P95 5.0 с (оценка): в записанной выборке 95 % восстановлений на этом сервере заняли не больше 5 секунд (самые медленные 5 % не учитываются). Это собственный 95-й процентиль выборки, а не обещание для будущих восстановлений. «—» — времени ещё нет. Чем меньше, тем лучше. «≈P95» — мало данных (меньше 59 измерений). Отдельная строка «верхняя граница P95» появляется от 59 измерений: с 95 % уверенностью настоящий P95 её не превышает. При меньшем числе у максимума стоит «(≥k %)»: с 95 % уверенностью не менее k % случаев не медленнее этого максимума (k = 100·0,05^(1/n)).')),
E('li',{},bi('Consecutive failures: the longest run of failed attempts one after another in the chosen period. 0 = none; 1 = one failure, 2 or more = the server repeatedly failed to take over and deserves attention.','Сбоев подряд: самая длинная серия неудачных попыток подряд за выбранный период. 0 — не было; 1 — одна неудача; 2 и больше — сервер несколько раз подряд не смог принять трафик, на него стоит обратить внимание.'))]),
E('p',{},bi('Example: “d · 0/1 · P95 8.0 s · consecutive failures: 1” = the only known switch to d failed (took 8 s), so d is a weak reserve for now; “b · 1/1” is a reliable one.','Пример: «d · 0/1 · P95 8.0 с · сбоев подряд: 1» — единственное известное переключение на d не удалось (8 с), значит d пока слабый резерв; «b · 1/1» — надёжный.'))]));
}
period.addEventListener('change',function(){recoveryAnalyticsPeriod=period.value;try{localStorage.setItem('homensai-vpn-recovery-period',recoveryAnalyticsPeriod);}catch(error){}update();});update();
var exports=E('div',{'class':'hv-wizard-launch'},Object.keys(exportSchemas).map(function(kind){return E('button',{'type':'button','class':'cbi-button','click':function(){
var text=analyticsCSV(kind,analyticsExportRows(kind,status,selectedRows)),url=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));
var link=document.createElement('a');link.href=url;link.download='homensai-vpn-'+kind+'.csv';link.click();setTimeout(function(){URL.revokeObjectURL(url);},1000);
}},'CSV · '+kind);}));
exports.appendChild(E('button',{'type':'button','class':'cbi-button','click':function(){downloadIncidentReport(selectedRows);}},bi('Printable incident report','Отчёт об инцидентах для печати')));
function stamp(t){return new Date(t*1000).toISOString().replace('T',' ').replace(/\.[0-9]+Z$/,'');}
table=E('table',{'class':'table hv-recovery-table'},[E('tr',{},[bi('Time (UTC)','Время (UTC)'),'№',bi('Original channel','Исходный канал'),bi('Destination channel','Канал назначения'),bi('Outcome','Итог'),bi('Seconds','Секунд'),bi('Stages','Этапы'),bi('Codes','Коды'),''].map(function(h){return E('th',{'scope':'col'},h);}))]);
rows.forEach(function(r){
var detail=E('button',{'type':'button','class':'cbi-button','click':function(){showIncident(r,status,inventory);}},bi('Details','Подробности'));
var evidence=r.probe_evidence&&typeof r.probe_evidence==='object'&&Object.keys(r.probe_evidence).length?' · '+Object.keys(r.probe_evidence).map(function(k){return k+'='+String(r.probe_evidence[k]);}).join(', '):'';
table.appendChild(E('tr',{'data-recovery-start':String(r.start)},[stamp(r.start),String(r.id),recoveryChannelText(r,'source',status.profiles||[],inventory),recoveryChannelText(r,'target',status.profiles||[],inventory),recoveryOutcomeText(r),r.duration==null?'—':r.duration.toFixed(1),
r.phases.map(function(p){return p.state;}).join(' → ')||'—',(r.codes.join(' · ')||'—')+evidence].map(function(v){return E('td',{},v);}).concat([E('td',{},detail)])));
});
update();
var stamps=(history.events||[]).map(function(e){return e.time;}).filter(function(at){return Number.isFinite(at)&&at>=0&&at<=253402300799;});
var latest=stamps.length?Math.max.apply(null,stamps):null;
var age=latest==null?bi('No retained event timestamp','Нет сохранённых отметок времени событий'):latest>now?'UNKNOWN-FUTURE-TIMESTAMP':Math.floor(now-latest)+' '+bi('s since the latest retained event','с прошло с последнего сохранённого события');
return E('section',{'class':'hv-chart-card','data-stats-reset':'auto'},[E('h2',{},bi('Transition evidence and recovery','Подтверждения переходов и восстановления')),
E('p',{},bi('Based only on the events the router kept. Gaps are shown as unknown, never guessed.','Основано только на событиях, которые сохранил роутер. Пропуски показываются как неизвестные, а не угадываются.')),
E('p',{},bi('Not all history for this period was saved.','Сохранена не вся история за этот период.')),
E('p',{},age),
E('p',{'class':'hv-ready-intro'},bi('Calendar boundaries: ','Границы дней: ')+(history.timezone||'Europe/Berlin')+bi('. Event times are in UTC. Durations are measured from the retained APPLYING event to the event that confirmed the outcome, not the full outage. Retry episode numbers describe what the controller saw, not certified LAN outages. Categories overlap and must not be added up.','. Время событий указано в UTC. Длительность считается от сохранённого события APPLYING до события, подтвердившего результат, а не как полный простой. Номера повторных эпизодов описывают то, что видел контроллер, а не подтверждённые сбои LAN. Категории пересекаются, их нельзя суммировать.')),
renderStoredStatistics(status),period,summaryHost,groupHost,E('p',{'class':'hv-muted'},bi('Names and channel roles marked current refer to today’s saved profiles. Older events without a profile cannot be assigned a server.','Названия и роли с пометкой «текущий» относятся к сохранённым сейчас профилям. Старым событиям без профиля нельзя достоверно назначить сервер.')),exports,recoveryTableWrap(table),preparations.length?E('details',{'class':'hv-recovery-preparations'},[E('summary',{},bi('Preparation before channel selection','Подготовка до выбора каналов')+' ('+preparations.length+')'),E('p',{},bi('No route application was recorded for these entries. They are separate from the switch-attempt table.','Для этих записей не зафиксировано применение маршрута. Они вынесены отдельно от таблицы попыток переключения.')),E('ul',{},preparations.map(function(r){return E('li',{},stamp(r.start)+' · '+recoveryOutcomeText(r)+' · '+r.codes.join(' · '));}))]):null].filter(Boolean));
}


var SERVER_PAIR_SHOW_ALL=false;
function serverPairPeriodKeep(day,period,today,weekStart){return period==='day'?day===today:period==='week'?day>=weekStart&&day<=today:day.slice(0,7)===today.slice(0,7);}
function serverPairActivity(accounting,period,settings,status,now){
var activity=(accounting||{}).activity||{},native=(status||{}).native_failover||{},pair={};
[settings&&settings.plan_source,settings&&settings.plan_target,native.source,native.target].forEach(function(id){if(id)pair[id]=true;});
function key(date){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit',day:'2-digit'}).format(date);}
var today=key(now||new Date()),p=today.split('-').map(Number),weekStart=new Date(Date.UTC(p[0],p[1]-1,p[2]-6)).toISOString().slice(0,10);
var shown={},hidden=0;
Object.keys(activity).forEach(function(id){
var days=(activity[id]||{}).days||{},used=pair[id];
Object.keys(days).forEach(function(day){var d=days[day]||{};if(serverPairPeriodKeep(day,period,today,weekStart)&&((d.up||0)>0||(d.down||0)>0||(d.failures||0)>0))used=true;});
if(used)shown[id]=activity[id];else hidden++;
});
return {shown:shown,hidden:hidden};
}
function serverPairHistogram(accounting,onPeriod,period,settings,status,redraw){
var picked=serverPairActivity(accounting,period,settings,status),all=SERVER_PAIR_SHOW_ALL;
var section=histogram(all?accounting:Object.assign({},accounting,{activity:picked.shown}),onPeriod,period);
section.setAttribute('data-stats-reset','quality');  // accounting.activity: the 'quality' reset scope
if(picked.hidden)section.appendChild(E('p',{'class':'hv-server-filter'},[
all?bi('All servers are shown. ','Показаны все серверы. '):bi('Shown: the Auto pair and servers with hours or failures in this period. Hidden: ','Показаны: пара Auto и серверы с часами работы или сбоями за период. Скрыто: ')+picked.hidden+'. ',
E('button',{'type':'button','class':'cbi-button','data-server-filter':all?'pair':'all','click':function(){SERVER_PAIR_SHOW_ALL=!all;if(redraw)redraw();}},
all?bi('Only the pair and active servers','Только пара и активные'):bi('Show all (','Показать все (')+(Object.keys(picked.shown).length+picked.hidden)+')')]));
return section;
}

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
function connectivityProfiles(status){return (status.profiles||[]).filter(function(p){return p.interface&&p.administrative_state!=='disabled';});}
function connectivityRoleId(rows,settings,role,fallback){
var anchor=settings['plan_'+role+'_tunnel'];
if(anchor){var matches=rows.filter(function(p){return p.vendor_tunnel_id===anchor;});return matches.length===1?matches[0].id:null;}
return settings['plan_'+role]||fallback;
}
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
function updateConnectivityCheck(status){
connectivityLatest=status;
if(!connectivityControl)return;
var model=connectivityModel(status,connectivityRequest,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
if(connectivityFailure)model={state:'UNAVAILABLE',busy:false};
var clock=function(seconds){return new Date(seconds*1000).toLocaleTimeString(locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin'});};
var rows=connectivityProfiles(status),working=rows.filter(function(p){return profileHealth(p,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)).state==='healthy';}).length;
var stale=rows.filter(function(p){return profileHealth(p,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)).state==='unknown';}).length;
var latest=rows.reduce(function(newest,p){return Number.isFinite(p.time)&&p.time>newest?p.time:newest;},0);
var summary=function(time,total,ok){return bi('Last check ','Последняя проверка ')+clock(time)+'\n'+(stale&&!ok?bi('Waiting for fresh router data','Ждём свежие данные роутера'):ok+' '+bi('of','из')+' '+total+' '+bi('VPNs work','VPN работают'));};
var text;
if(model.state==='EMPTY')text=bi('No VPN is connected right now, so there was nothing to check.','Сейчас ни один VPN не подключён, проверять нечего.');
else if(model.state==='COMPLETED'&&model.checked!=null&&model.time)text=latest>=model.time?summary(latest,rows.length,working):model.checked!==rows.length?bi('Channels changed. Check the VPNs again.','Состав каналов изменился. Повторите проверку VPN.'):summary(model.time,model.checked,model.checked-model.failed);
else if(model.state==='IDLE')text=rows.length&&latest?summary(latest,rows.length,working):bi('No VPN is connected right now.','Сейчас ни один VPN не подключён.');
else text={QUEUED:bi('Request sent. Waiting for the router…','Запрос отправлен. Ждём роутер…'),RUNNING:bi('Checking now…','Идёт проверка…'),FAILED:bi('The check could not run. Make sure the monitor is running.','Проверку выполнить не удалось. Убедитесь, что мониторинг запущен.'),UNAVAILABLE:bi('No answer from the router, so no result.','Роутер не ответил, результата нет.')}[model.state]||'';
connectivityControl.button.disabled=connectivityBusy||model.busy||status.error==='SERVICE-STOPPED';
connectivityControl.message.textContent=text+(model.code?' · '+model.code:'');
connectivityControl.message.setAttribute('data-check-state',model.state);
if(connectivityControl.bar){
var bar=connectivityControl.bar;while(bar.firstChild)bar.removeChild(bar.firstChild);
var ids=connectivityControl.settings||{},native=status.native_failover||{},path=status.channel_path||{};
var primary=connectivityRoleId(rows,ids,'source',path.source_profile_id||native.source),reserve=connectivityRoleId(rows,ids,'target',path.target_profile_id||native.target);
var cells=rows.slice(0,16).map(function(p,index){return {profile:p,label:p.id===primary?bi('Primary channel','Основной канал'):p.id===reserve?bi('Reserve channel','Резервный канал'):bi('VPN channel ','VPN-канал ')+(index+1)};});
cells.sort(function(a,b){return (a.profile.id===primary?0:a.profile.id===reserve?1:2)-(b.profile.id===primary?0:b.profile.id===reserve?1:2);});
cells.forEach(function(cell){var healthy=profileHealth(cell.profile,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)).state==='healthy';bar.appendChild(E('span',{'class':'hv-check-channel'},[E('small',{},cell.label),E('span',{'class':'hv-check-cell'+(healthy?' hv-check-cell-ok':''),'title':cell.label+' · '+(healthy?bi('Internet available','Интернет доступен'):bi('Internet check not passed','Проверка Интернета не пройдена'))})]));});
bar.hidden=!cells.length;bar.setAttribute('aria-label',working+' '+bi('of','из')+' '+rows.length+' '+bi('VPNs work','VPN работают'));
}
if(connectivityControl.next){
connectivityControl.next.hidden=!rows.length;
connectivityControl.next.textContent=!working&&stale?bi('The router data is being refreshed; this is not a VPN failure.','Данные роутера обновляются; это не сбой VPN.'):working?bi('Use the Auto button to control automatic switching.','Управляйте автоматическим переключением кнопкой Auto.'):bi('No VPN works right now. Check the VPN profiles in GL.iNet, then press the button again.','Сейчас ни один VPN не работает. Проверьте VPN-профили в GL.iNet и нажмите кнопку ещё раз.');
}
connectivityControl.button.setAttribute('aria-busy',model.busy?'true':'false');
}
function renderConnectivityCheck(status,refresh,inventory){
var message=E('p',{'role':'status','aria-live':'polite'});
var button=E('button',{'type':'button','class':'hv-connectivity-action','click':function(){
if(connectivityBusy||button.disabled)return;
connectivityBusy=true;connectivityFailure=false;button.disabled=true;message.textContent=bi('Sending the request…','Отправляется запрос…');
return scanCall().then(function(result){
if(!result||result.queued!==true||!/^([a-f0-9]{32})$/.test(result.request_id)||!Number.isFinite(result.requested_at))throw new Error('SCAN-ACK-UNCONFIRMED');
connectivityRequest={request_id:result.request_id,requested_at:result.requested_at};
message.textContent=bi('Request sent; waiting for the router to measure','Запрос отправлен; роутер выполняет измерение');
return refresh();
}).catch(function(){connectivityFailure=true;message.textContent=bi('The router did not confirm the request. Make sure the monitor is running (Settings → Start monitor) and try again.','Роутер не подтвердил запрос. Убедитесь, что мониторинг запущен («Настройки» → «Запустить мониторинг»), и повторите.');}).finally(function(){connectivityBusy=false;updateConnectivityCheck(connectivityLatest);});
}},E('span',{'class':'hv-check-icon','aria-hidden':'true'},'↻'));
button.setAttribute('aria-label',bi('Step 1 · Check the VPNs now','Шаг 1 · Проверить VPN сейчас'));button.setAttribute('title',bi('Step 1 · Check the VPNs now','Шаг 1 · Проверить VPN сейчас'));
var bar=E('div',{'class':'hv-check-bar','role':'img'}),next=E('p',{'class':'hv-check-next'});
connectivityControl={button:button,message:message,bar:bar,next:next,settings:(inventory||{}).settings||{}};
var node=E('section',{'class':'hv-connectivity-control'},[button,E('div',{'class':'hv-check-text'},[E('strong',{},bi('Step 1 · Check the VPNs now','Шаг 1 · Проверить VPN сейчас')),E('small',{},bi('To check the VPNs by hand, press the button.','Для ручной проверки VPN нажмите кнопку.')),message,bar,next])]);
updateConnectivityCheck(status);return node;
}

function sidebarGeometry(height,top,header,width){
if(width<=760)return {mobile:true,top:0,height:0,tiny:false};
var sticky=Math.max(12,Math.ceil(header)+12);
var available=Math.max(80,Math.floor(height-Math.max(sticky,top)-12));
return {mobile:false,top:sticky,height:available,tiny:available<320};
}
var SIDEBAR_MENU_SEQUENCE=0;
function sidebarMenuViewport(event,root){
var sequence=++SIDEBAR_MENU_SEQUENCE;
if(typeof PAGE_BACK_GOING!=='undefined'&&PAGE_BACK_GOING||event&&event.isTrusted===false)return;
var target=event&&event.target,link=target&&typeof target.closest==='function'?target.closest('[data-hv-tab]'):null,nav=root&&root.querySelector('.hv-sidebar nav');
if(!link||!nav||!nav.contains(link))return;
var page=link.getAttribute('data-hv-tab');
if(typeof LAZY_HELP!=='undefined'){LAZY_HELP.pendingCode=null;LAZY_HELP.pendingTopic=null;}
function top(){if(sequence!==SIDEBAR_MENU_SEQUENCE||typeof pageKeyNow==='function'&&pageKeyNow()!==page)return;if(typeof resetPageViewport==='function')resetPageViewport(root,page);window.scrollTo(0,0);if(document.scrollingElement)document.scrollingElement.scrollTop=0;}
top();setTimeout(top,120);
}
function updateSidebarLayout(root,reveal){
if(!root||!root.isConnected)return;
var sidebar=root.querySelector('.hv-sidebar'),nav=sidebar&&sidebar.querySelector('nav');if(!nav)return;
var headerBottom=0;
document.querySelectorAll('header,.navbar,#fixture-banner').forEach(function(el){
if(root.contains(el))return;
var style=getComputedStyle(el),r=el.getBoundingClientRect();
if((style.position==='fixed'||style.position==='sticky')&&r.top<=2&&r.bottom>0&&r.height<window.innerHeight*.5)headerBottom=Math.max(headerBottom,r.bottom);
});
var geometry=sidebarGeometry(window.innerHeight,sidebar.getBoundingClientRect().top,headerBottom,window.innerWidth);
if(geometry.mobile){sidebar.style.removeProperty('--hv-sidebar-top');sidebar.style.removeProperty('--hv-sidebar-height');}
else{sidebar.style.setProperty('--hv-sidebar-top',geometry.top+'px');sidebar.style.setProperty('--hv-sidebar-height',geometry.height+'px');}
sidebar.classList.toggle('hv-sidebar-tiny',geometry.tiny);
if(reveal&&!geometry.mobile){var active=nav.querySelector('[aria-current=page]');if(active){var scroller=geometry.tiny?sidebar:nav,a=active.getBoundingClientRect(),n=scroller.getBoundingClientRect();if(a.bottom>n.bottom)scroller.scrollTop+=a.bottom-n.bottom+4;if(a.top<n.top)scroller.scrollTop-=n.top-a.top+4;}}
}
function initSidebarLayout(root){
var scheduled=false,reveal=false;
var menu=root.querySelector('.hv-sidebar nav');
if(menu&&!menu.hvMenuViewport){menu.hvMenuViewport=true;menu.addEventListener('click',function(event){sidebarMenuViewport(event,root);});}
function schedule(event){reveal=reveal||!!(event&&event.type==='resize');if(scheduled)return;scheduled=true;requestAnimationFrame(function(){scheduled=false;var show=reveal;reveal=false;updateSidebarLayout(root,show);});}
window.addEventListener('resize',schedule,{passive:true});window.addEventListener('scroll',schedule,{passive:true});
if(window.ResizeObserver){var observer=new ResizeObserver(function(){schedule({type:'resize'});});document.querySelectorAll('.navbar,#fixture-banner').forEach(function(el){if(!root.contains(el))observer.observe(el);});var nav=root.querySelector('.hv-sidebar nav');if(nav)observer.observe(nav);}
setTimeout(function(){updateSidebarLayout(root,true);},0);
}

function incidentText(value){
return String(value==null?'unknown':value)
.replace(/-----BEGIN[\s\S]*?(?:-----END[^-]*-----|$)/g,'[REDACTED]')
.replace(/\b\d{6,12}:[A-Za-z0-9_-]{20,}\b/g,'[REDACTED]')
.replace(/\b(?:ghp_|github_pat_)[A-Za-z0-9_]+/g,'[REDACTED]')
.replace(/\bBearer\s+[A-Za-z0-9._~+\/=-]+/gi,'Bearer [REDACTED]')
.replace(/https?:\/\/[^\s]+/g,'[URL REDACTED]')
.replace(/[A-Za-z0-9_]*(?:token|password|passwd|passphrase|secret|authorization|auth|api[_-]?key|private[_ -]?key)\s*[:=]\s*[^\s,;]+/gi,'[REDACTED]')
.slice(0,1000);
}
function incidentFields(row){
return {attempt:incidentText(row.id),source:incidentText(row.source),target:incidentText(row.target),
outcome:incidentText(row.outcome),codes:(row.codes||[]).slice(0,32).map(incidentText),
phases:(row.phases||[]).slice(0,64).map(function(p){return incidentText(p.state)+' @ '+(Number.isFinite(p.time)&&p.time>=0&&p.time<=253402300799?new Date(p.time*1000).toISOString():'unknown');}),
scope:'Retained controller evidence; gaps and missing client/DNS evidence remain unknown. This is not measured LAN outage duration.'};
}
function incidentHTML(rows){
function esc(v){return incidentText(v).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>HomenSAI incident report</title><style>body{font:16px sans-serif;max-width:900px;margin:2rem auto;padding:1rem}section{break-inside:avoid;border:1px solid #aaa;padding:1rem;margin:1rem 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}@media print{body{margin:0}}</style></head><body><h1>HomenSAI incident report</h1><p>Print this document and choose Save as PDF. No external resources or scripts.</p>'+rows.slice(0,100).map(function(row){var f=incidentFields(row);return '<section><h2>Attempt '+esc(f.attempt)+'</h2><p>'+esc(f.source)+' → '+esc(f.target)+' · '+esc(f.outcome)+'</p><pre>'+esc(f.codes.join(' | '))+'\n'+esc(f.phases.join('\n'))+'</pre><p>'+esc(f.scope)+'</p></section>';}).join('')+'</body></html>';
}
function downloadIncidentReport(rows){
var url=URL.createObjectURL(new Blob([incidentHTML(rows)],{type:'text/html;charset=utf-8'}));
var link=document.createElement('a');link.href=url;link.download='homensai-incidents.html';link.click();setTimeout(function(){URL.revokeObjectURL(url);},1000);
}
function showIncident(row,status,inventory){
var f=incidentFields(row);ui.showModal(bi('Incident evidence','Подтверждения инцидента'),[
E('p',{},(status&&typeof recoveryChannelText==='function'?recoveryChannelText(row,'source',status.profiles||[],inventory):f.source)+' → '+(status&&typeof recoveryChannelText==='function'?recoveryChannelText(row,'target',status.profiles||[],inventory):f.target)+' · '+(typeof recoveryOutcomeText==='function'?recoveryOutcomeText(row):f.outcome)),E('p',{},f.codes.join(' · ')||bi('No reason recorded','Причина не записана')),
E('ol',{},f.phases.map(function(phase){return E('li',{},phase);})),E('p',{},f.scope),
E('button',{'type':'button','class':'cbi-button','click':function(){downloadIncidentReport([row]);}},bi('Download printable report','Скачать отчёт для печати')),
E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть'))
]);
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
function readinessAge(seconds){return seconds<90?Math.round(seconds)+bi(' s ago',' с назад'):Math.round(seconds/60)+bi(' min ago',' мин назад');}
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
var READINESS_TESTED_FIRMWARE='4.11.0';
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
function readinessCheckState(state){return state==='pass'?'ok':state==='fail'?'bad':state==='waiting'?'waiting':'unknown';}
function readinessTile(code,state,note){
var r=Object.prototype.hasOwnProperty.call(READINESS_CHECKS,code)?READINESS_CHECKS[code]:[code,code,'',' ','•'];
var st=readinessCheckState(state);
var word=st==='ok'?bi('OK','Есть'):st==='bad'?bi('Missing','Нет'):st==='waiting'?bi('Waiting…','Ожидается…'):bi('Not reported by the router','Роутер не сообщил');
var mark=st==='ok'?'✓':st==='bad'?'✗':st==='waiting'?'…':'?';
return E('div',{'class':'hv-rd-tile hv-rd-'+st},[E('span',{'class':'hv-rd-mark','aria-hidden':'true'},mark),E('div',{'class':'hv-rd-tile-text'},[E('strong',{},bi(r[0],r[1])),E('small',{},bi(r[2],r[3])),note?E('small',{'class':'hv-rd-note'},note):null,typeof helpLink==='function'?helpLink('dependency-'+code,bi('Help','Помощь')):null].filter(Boolean)),E('b',{'class':'hv-rd-word'},word)]);
}
function readinessInfo(icon,label,value,waiting){
return E('div',{'class':'hv-rd-info'+(waiting?' hv-rd-info-waiting':'')},[E('span',{'class':'hv-rd-info-icon','aria-hidden':'true'},icon),E('small',{},label),waiting?E('span',{'class':'hv-rd-skeleton'},bi('waiting for data…','ожидаются данные…')):E('strong',{},value)]);
}
var PREPARATION_CHECKS={
'PREP-HNAT-CONFIG':['Hardware acceleration stays disabled','Аппаратное ускорение остаётся выключенным'],
'PREP-WGCLIENT1-AUTOSTART':['WireGuard startup control','Управление запуском WireGuard'],
'PREP-OVPNCLIENT1-AUTOSTART':['OpenVPN startup control','Управление запуском OpenVPN'],
'PREP-STOCK-VPN-BOOT':['Stock VPN startup does not compete','Штатный автозапуск VPN не конкурирует'],
'PREP-SFE-BOOT':['SFE startup is disabled','Автозапуск SFE выключен'],
'PREP-SFE-AUTOLOAD':['SFE autoload is preserved outside startup','Автозагрузка SFE сохранена вне запуска'],
'PREP-SFE-RUNTIME':['Software acceleration is not loaded','Программное ускорение не загружено']
};
var PREPARATION_ROLE_CHECKS={'PREP-SOURCE-AUTOSTART':['Primary VPN startup control','Управление автозапуском основного VPN'],'PREP-TARGET-AUTOSTART':['Reserve VPN startup control','Управление автозапуском резервного VPN']};
function preparationModel(status,now){
var ready=readinessModel(status,now),data=(status&&status.system_readiness||{}).preparation;
if(!ready.environmentFresh||!data||data.scope!=='persistent-mt3000-preparation')return {state:'unknown',checks:[]};
var rows=Array.isArray(data.checks)?data.checks:[],seen={},valid=true;
rows.forEach(function(row){if(!row||!(Object.prototype.hasOwnProperty.call(PREPARATION_CHECKS,row.code)||Object.prototype.hasOwnProperty.call(PREPARATION_ROLE_CHECKS,row.code))||seen[row.code]||['pass','fail','unknown'].indexOf(row.state)<0)valid=false;else seen[row.code]=row.state;});
if(data.state==='unsupported'&&!rows.length)return {state:'unsupported',checks:[]};
var roles=seen['PREP-SOURCE-AUTOSTART']!==undefined||seen['PREP-TARGET-AUTOSTART']!==undefined;
var expected=Object.keys(PREPARATION_CHECKS).filter(function(code){return !roles||code!=='PREP-WGCLIENT1-AUTOSTART'&&code!=='PREP-OVPNCLIENT1-AUTOSTART';}).concat(roles?Object.keys(PREPARATION_ROLE_CHECKS):[]);
if(!valid||rows.length!==expected.length||expected.some(function(code){return seen[code]===undefined;}))return {state:'unknown',checks:[]};
return {state:Object.keys(seen).every(function(code){return seen[code]==='pass';})?'pass':'incomplete',checks:rows};
}
function renderPreparation(status,now){
var m=preparationModel(status,now);
var explanation=m.state==='unsupported'?bi('These persistent checks apply to the tested MT3000 setup. This is not a compatibility verdict for another model.','Эти постоянные настройки проверяются для испытанной конфигурации MT3000. Это не заключение о совместимости другой модели.'):
m.state==='unknown'&&readinessProof(status,now,readinessModel(status,now).fresh)['DEPENDENCY-IP']?bi('Auto is running: its start check found every preparation item ready. The detailed table appears with the next router report.','Auto работает: при запуске он проверил подготовку, все пункты были готовы. Подробная таблица появится со следующим отчётом роутера.'):
m.state==='unknown'?bi('Fresh preparation evidence is not available.','Свежие сведения о подготовке отсутствуют.'):
bi('These settings keep the tested MT3000 preparation across reboot. A passing check does not start a VPN or authorize Auto.','Эти настройки сохраняют проверенную подготовку MT3000 после перезагрузки. Успешная проверка не запускает VPN и не разрешает Auto.');
var meaning={
'PREP-HNAT-CONFIG':['Keeps hardware acceleration from bypassing the checked path.','Не даёт аппаратному ускорению обходить проверяемый путь.'],
'PREP-WGCLIENT1-AUTOSTART':['Auto starts the selected WireGuard VPN. Independent startup at router boot is disabled so the two mechanisms do not compete.','Выбранный WireGuard VPN запускает Auto. Отдельный запуск при загрузке роутера отключён, чтобы два механизма не мешали друг другу.'],
'PREP-OVPNCLIENT1-AUTOSTART':['Auto starts the selected OpenVPN VPN. Independent startup at router boot is disabled so the two mechanisms do not compete.','Выбранный OpenVPN VPN запускает Auto. Отдельный запуск при загрузке роутера отключён, чтобы два механизма не мешали друг другу.'],
'PREP-STOCK-VPN-BOOT':['Avoids two competing VPN startup controllers.','Предотвращает конкуренцию двух механизмов запуска VPN.'],
'PREP-SFE-BOOT':['Prevents software acceleration restarting at boot.','Не позволяет программному ускорению вернуться при загрузке.'],
'PREP-SFE-AUTOLOAD':['Keeps original autoload bytes available for deliberate recovery.','Сохраняет исходный файл автозагрузки для осознанного восстановления.'],
'PREP-SFE-RUNTIME':['Checks loaded software acceleration separately from saved settings.','Проверяет загруженное ускорение отдельно от сохранённых настроек.']
};
var rows=m.checks.map(function(row){
var label=PREPARATION_CHECKS[row.code]||PREPARATION_ROLE_CHECKS[row.code],detail=meaning[row.code]||['Auto manages startup of the selected VPN; independent boot startup must not compete.','Auto управляет запуском выбранного VPN; отдельный запуск при загрузке не должен конкурировать.'],pass=row.state==='pass';
return E('tr',{'data-preparation-code':row.code},[
E('td',{},[E('strong',{},bi(label[0],label[1])),E('small',{'style':'display:block;overflow-wrap:anywhere'},row.code)]),
E('td',{},[E('span',{'class':'hv-check-lamp hv-check-'+(pass?'green':row.state==='fail'?'red':'grey'),'aria-hidden':'true'}),' '+(pass?bi('Ready','Готово'):row.state==='fail'?bi('Needs preparation','Нужна подготовка'):bi('Not verified','Не проверено'))]),
E('td',{},bi(detail[0],detail[1])),
E('td',{},[typeof helpLink==='function'?helpLink('router-preparation',bi('Help','Помощь')):bi('See router preparation instructions.','См. инструкцию подготовки роутера.'),!pass&&typeof renderAutoRemedy==='function'?renderAutoRemedy(row.code):null].filter(Boolean))]);
});
var table=E('div',{'class':'hv-dv-tablewrap','style':'overflow-x:auto'},E('table',{'class':'table hv-preparation-table','data-preparation-table':'1'},[
E('thead',{},E('tr',{},[bi('Check','Проверка'),bi('State','Состояние'),bi('Meaning','Что означает'),bi('Help','Помощь')].map(function(label){return E('th',{'scope':'col'},label);}))),E('tbody',{},rows)]));
return E('section',{'class':'hv-chart-card'},[E('h3',{},bi('Persistent router preparation','Постоянная подготовка роутера')),E('p',{},explanation),table,E('p',{'class':'hv-ready-note'},bi('Review DNS, runtime acceleration, supported firmware and recovery instructions before changing settings. Restoring stock startup or acceleration invalidates native readiness.','Перед изменениями проверьте DNS, текущее ускорение, поддерживаемую прошивку и инструкцию восстановления. Возврат штатного автозапуска или ускорения отменяет готовность к переключению.'))]);
}
function renderReadiness(status,inventory){
var now=(typeof routerWall==='function'?routerWall():Date.now()/1000),m=readinessModel(status,now),b=m.board||{};
function known(v){return v&&v!=='unknown';}
var order=Object.keys(READINESS_CHECKS),byCode={},rowOf={};
m.checks.forEach(function(c){byCode[c.code]=c.state;rowOf[c.code]=c;});
var waiting=!m.checks.length;
function note(code){var c=rowOf[code];return !c?null:c.proof==='auto'?bi('Proven by the running Auto','Подтверждено работающим Auto'):c.proof?bi('Proven: this page works through it','Подтверждено: страница работает через него'):c.stale?bi('Last report ','Последний отчёт ')+readinessAge(m.age):null;}
var passCount=order.filter(function(code){return byCode[code]==='pass';}).length;
var failCount=order.filter(function(code){return byCode[code]==='fail';}).length;
var auto=autoReadiness(status,inventory||{},now);
var share=waiting?0:Math.round(100*passCount/order.length);
var verdictKey=waiting?'waiting':failCount?'bad':passCount===order.length?(auto.ready?'ready':'parts'):'partial';
var verdict={
waiting:[bi('Waiting for the router','Ожидаем ответ роутера'),bi('The router has not reported its parts yet. This appears by itself within a minute after monitoring starts; reload the page if it does not.','Роутер ещё не прислал сведения о своих частях. Это появится само в течение минуты после запуска мониторинга; если нет, обновите страницу.')],
bad:[bi('Something is missing','Чего-то не хватает'),bi('At least one required part is missing on the router (red below). Monitoring may still work, but Auto needs all of them.','На роутере не хватает хотя бы одной нужной части (красным ниже). Мониторинг может работать, но Auto нужны все.')],
partial:[bi('Almost there','Почти готово'),bi('The router is still checking some items — wait a minute.','Роутер ещё проверяет часть пунктов — подождите минуту.')],
parts:[bi('The router has everything it needs','У роутера есть всё необходимое'),bi('All required parts are present. Auto still needs the steps below.','Все нужные части есть. Для Auto ещё нужны шаги ниже.')],
ready:[bi('Ready for Auto','Готово к запуску Auto'),bi('Everything is in place. The router will still check it again when you press Start.','Всё на месте. Роутер всё равно проверит ещё раз при нажатии «Старт».')]
}[verdictKey];
var ring=E('div',{'class':'hv-rd-ring hv-rd-ring-'+verdictKey,'style':'--share:'+share+'%','role':'img','aria-label':waiting?bi('waiting','ожидается'):passCount+' / '+order.length},[E('div',{'class':'hv-rd-ring-inner'},[E('strong',{},waiting?'…':passCount+'/'+order.length),E('small',{},waiting?bi('waiting','ожидается'):bi('parts ready','частей готово'))])]);
var hero=E('section',{'class':'hv-chart-card hv-rd-hero'},[ring,E('div',{'class':'hv-rd-hero-text'},[E('h2',{},verdict[0]),E('p',{},verdict[1]),E('p',{'class':'hv-ready-intro'},bi('This page only reads; it changes nothing.','Эта страница только читает и ничего не меняет.'))])]);
var tested=known(b.firmware)?(String(b.firmware).indexOf(READINESS_TESTED_FIRMWARE)===0||String(b.firmware)===READINESS_TESTED_FIRMWARE):null;
var router=E('section',{'class':'hv-chart-card'},[E('h3',{},bi('Your router','Ваш роутер')),E('div',{'class':'hv-rd-info-grid'},[
readinessInfo('▣',bi('Model','Модель'),b.model,!known(b.model)),
readinessInfo('▦',bi('Board','Плата'),b.board_name,!known(b.board_name)),
readinessInfo('⚑',bi('GL.iNet firmware','Прошивка GL.iNet'),b.firmware,!known(b.firmware)),
readinessInfo('⚑','OpenWrt',b.openwrt,!known(b.openwrt))]),
m.reported?E('p',{'class':'hv-ready-intro','data-readiness-age':String(Math.round(m.age))},bi('Checked by the router ','Проверено роутером ')+readinessAge(m.age)):E('p',{'class':'hv-ready-intro'},bi('Waiting for router information.','Ожидаются данные роутера.'))
].filter(Boolean));
var monitor=E('section',{'class':'hv-chart-card'},[E('h3',{},bi('Data from the monitor','Данные от мониторинга')),E('div',{'class':'hv-rd-tile hv-rd-'+(m.fresh?'ok':'waiting')},[E('span',{'class':'hv-rd-mark','aria-hidden':'true'},m.fresh?'✓':'…'),E('div',{'class':'hv-rd-tile-text'},[E('strong',{},m.fresh?bi('Fresh data','Свежие данные'):bi('Waiting for data','Ожидаем данные')),E('small',{},m.fresh?bi('The monitor is running and sends data.','Мониторинг работает и присылает данные.'):bi('Monitoring starts by itself; wait a minute and reload the page.','Мониторинг запускается сам; подождите минуту и обновите страницу.'))]),E('b',{'class':'hv-rd-word'},m.fresh?bi('OK','Есть'):bi('Waiting…','Ожидается…'))])]);
var parts=E('section',{'class':'hv-chart-card'},[E('h3',{},bi('Required parts on the router','Нужные части на роутере')+(waiting?'':' ('+passCount+' / '+order.length+')')),
E('div',{'class':'hv-rd-grid'},order.map(function(code){return readinessTile(code,byCode[code]||(m.reported?'unknown':'waiting'),note(code));}))]);
var stepper=E('ol',{'class':'hv-rd-steps'},auto.steps.map(function(step,i){
var current=auto.next&&auto.next.key===step.key;
var state=step.done?'done':current?'next':'todo';
var codes=(step.codes&&step.codes.length&&!step.done)?E('div',{'class':'hv-rd-codes'},step.codes.map(function(code){return E('span',{},[errorCodeLink(code),' · '+autoBlockerText(code)]);})):null;
return E('li',{'class':'hv-rd-step hv-rd-step-'+state},[E('span',{'class':'hv-rd-step-mark','aria-hidden':'true'},step.done?'✓':current?'→':String(i+1)),E('div',{},[E('strong',{},step.title),step.done?null:E('p',{},step.hint),codes].filter(Boolean))]);
}));
var autoCard=E('section',{'class':'hv-chart-card'},[E('h3',{},bi('What Auto still needs','Чего ещё не хватает для Auto')),stepper,
E('p',{'class':'hv-ready-note'},bi('A tick here does not give permission to switch. At Start the router checks the current device, the time window, your computer’s confirmation, the safe return and the transaction lease again. The router never restarts by itself to enable Auto.','Галочка здесь не разрешает переключение. При запуске роутер заново проверит текущее устройство, окно времени, подтверждение вашего компьютера, безопасный возврат и блокировку транзакции. Роутер сам никогда не перезагружается ради включения Auto.'))]);
return E('div',{'class':'hv-rd'},[hero,router,monitor,parts,renderPreparation(status,now),autoCard]);
}

function readinessIntro(){
return E('section',{'class':'hv-chart-card hv-rd-intro'},[
E('h3',{},bi('Is the router ready for Auto VPN?','Готов ли роутер к работе Auto VPN?')),
E('p',{},bi('Here the router checks by itself whether it has everything Auto VPN needs: the required programs, the VPN settings, both channels (primary and reserve) and fresh measurements. You do not need to press anything: the page only shows the result and updates by itself.','Здесь роутер сам проверяет, есть ли у него всё, что нужно Auto VPN: нужные программы, настройки VPN, оба канала (основной и резервный) и свежие измерения. Нажимать ничего не нужно: страница только показывает результат и обновляется сама.')),
E('p',{},bi('All lines green: everything is in order, turn Auto on with the button on the Overview page. Some red lines (VPN start and acceleration settings) are fixed by the Auto button itself when you turn it on. If a line stays red, press its code: you will see what happened and what to do.','Все строки зелёные — всё в порядке, включайте Auto кнопкой на странице «Обзор». Часть красных строк (настройки запуска VPN и ускорения) кнопка Auto исправит сама при включении. Если строка остаётся красной, нажмите на её код: откроется объяснение, что случилось и что сделать.')),
E('ul',{'class':'hv-plan-legend'},[
E('li',{},[E('span',{'class':'hv-check-lamp hv-check-green','aria-hidden':'true'}),bi(' Green ✓: checked, everything is in order.',' Зелёная ✓ — проверено, всё в порядке.')]),
E('li',{},[E('span',{'class':'hv-check-lamp hv-check-grey','aria-hidden':'true'}),bi(' Grey …: the check is still running, the router has not sent the result yet. Usually up to a minute after the router or monitoring starts.',' Серая … — проверка ещё идёт, роутер пока не прислал результат. Обычно это до минуты после включения роутера или запуска мониторинга.')]),
E('li',{},[E('span',{'class':'hv-check-lamp hv-check-red','aria-hidden':'true'}),bi(' Red ✗: a problem was found. Press the code next to it to see the cause and how to fix it.',' Красная ✗ — найдена проблема. Нажмите на код рядом, чтобы увидеть причину и как её исправить.')])])]);
}


var SETUP_GUIDES={
system:{
what:['Tells the program which two of your router VPN profiles are the main one and the reserve, and how they are named.','Говорит программе, какие два из ваших VPN-профилей роутера основной и резервный, и как они называются.'],
why:['Auto and the reports need to know which VPN is preferred and which one takes over when the preferred one fails.','Auto и отчёты должны знать, какой VPN предпочтителен и какой подхватывает работу, когда он отказывает.'],
fields:[
[['Primary profile','Основной профиль'],['The VPN you normally want to use. Pick it from the list; the list comes from GL.iNet → VPN.','VPN, которым вы обычно хотите пользоваться. Выберите из списка; список берётся из GL.iNet → VPN.'],['Germany · WireGuard','Германия · WireGuard']],
[['Reserve profile','Резервный профиль'],['The VPN used when the primary does not work. Choose a different country or provider, so one outage does not stop both.','VPN на случай, когда основной не работает. Выберите другую страну или другого провайдера, чтобы один сбой не остановил оба.'],['Netherlands · OpenVPN','Нидерланды · OpenVPN']],
[['Name','Название'],['Your own short name shown in the tables and in reports. Optional.','Ваше короткое название в таблицах и отчётах. Необязательно.'],['Main (home)','Основной (дом)']],
[['Priority','Приоритет'],['1 is the most preferred. The reserve gets a larger number.','1 — самый предпочтительный. У резерва число больше.'],['Primary 1, reserve 2','Основной 1, резерв 2']],
[['Allow a brief drop of calls and downloads when switching','Разрешить короткий обрыв звонков и загрузок при переключении'],['Switching to another VPN breaks open connections for a few seconds (calls, downloads). Tick it only if you accept that.','При переходе на другой VPN открытые соединения рвутся на несколько секунд (звонки, загрузки). Отметьте, только если вас это устраивает.'],['Tick it','Отметить']]
]},
recovery:{
what:['The rules for when the router switches to the reserve and when it goes back.','Правила: когда роутер переходит на резерв и когда возвращается обратно.'],
why:['Too sensitive rules switch on every short glitch; too lazy rules leave you without internet for long. Presets are tested starting points.','Слишком чувствительные правила переключаются при каждом сбое; слишком ленивые надолго оставляют без интернета. Пресеты — проверенные точки старта.'],
fields:[
[['Preset “Stability”','Пресет «Стабильность»'],['Recommended. Switches only after 5 failed checks in a row, waits 5 minutes between switches, returns after 5 good checks and 2 minutes of calm.','Рекомендуется. Переключается только после 5 неудачных проверок подряд, ждёт 5 минут между переключениями, возвращается после 5 удачных проверок и 2 минут спокойствия.'],['failures 5 · pause 300 s','сбоев 5 · пауза 300 с']],
[['Preset “Fast recovery”','Пресет «Быстрое восстановление»'],['Switches after 3 failures, pause 1 minute, returns after 3 good checks. Reacts quickly, but may switch more often.','Переключается после 3 сбоев, пауза 1 минута, возврат после 3 удачных проверок. Реагирует быстро, но может переключаться чаще.'],['failures 3 · pause 60 s','сбоев 3 · пауза 60 с']],
[['Preset “Hold reserve”','Пресет «Держать резерв»'],['After a switch stays on the reserve until you press “Return to primary”. Fewer surprises, but you return by hand.','После переключения остаётся на резерве, пока вы не нажмёте «Вернуться на основной». Меньше неожиданностей, но возвращаться нужно вручную.'],['pause 180 s · stay on reserve','пауза 180 с · остаться на резерве']],
[['Failures before switching','Сбоев до переключения'],['How many failed checks in a row count as a real outage. Range 3–10.','Сколько неудачных проверок подряд считать настоящим сбоем. Диапазон 3–10.'],['5','5']],
[['Good checks on the reserve','Удачных проверок резерва'],['How many good checks the reserve needs before the switch. Range 2–10.','Сколько удачных проверок нужно резерву перед переключением. Диапазон 2–10.'],['3','3']],
[['Attempt limit and window','Лимит попыток и период'],['Maximum forward attempts in a rolling window of 1–15 minutes. The pause between attempts still applies; changing the values does not erase the recorded history.','Максимум попыток перехода за скользящий период 1–15 минут. Отдельная пауза между попытками сохраняется; изменение значений не стирает историю.'],['3 attempts · 15 min','3 попытки · 15 минут']],
[['Cooldown, seconds','Пауза, секунд'],['Minimum time between two switches. Range 60–1800.','Минимальное время между двумя переключениями. Диапазон 60–1800.'],['300','300']],
[['Minimum stay, seconds','Минимальное пребывание, секунд'],['How long to stay on the new VPN before another switch is allowed. Range 60–3600.','Сколько оставаться на новом VPN, прежде чем разрешить следующее переключение. Диапазон 60–3600.'],['300','300']],
[['Return rule and checks','Правило возврата и проверки'],['Return when the primary is healthy (needs 2–10 good checks and 30–600 s of calm), or hold the reserve.','Возвращаться, когда основной исправен (нужно 2–10 удачных проверок и 30–600 с спокойствия), или держать резерв.'],['5 checks · 120 s','5 проверок · 120 с']]
]},
monitoring:{
what:['How often the program checks your VPNs and how much it keeps.','Как часто программа проверяет ваши VPN и сколько хранит.'],
why:['Checks are what the statistics and Auto rely on. More frequent checks react faster but use a little more traffic and router time.','На проверках основаны статистика и Auto. Частые проверки реагируют быстрее, но чуть больше нагружают трафик и роутер.'],
fields:[
[['Check interval, seconds','Интервал проверок, секунд'],['Pause between checks of each connected VPN. Range 10–300.','Пауза между проверками каждого подключённого VPN. Диапазон 10–300.'],['10 (default)','10 (по умолчанию)']],
[['Statistics saving, seconds','Сохранение статистики, секунд'],['How often the collected data is written to the router’s storage. Range 300–3600. Rarer saves wear flash less.','Как часто собранные данные пишутся в память роутера. Диапазон 300–3600. Реже — меньше износ флеш-памяти.'],['900','900']],
[['Profile limit','Лимит профилей'],['How many connected VPNs are checked at one time. Range 1–16.','Сколько подключённых VPN проверяется одновременно. Диапазон 1–16.'],['4','4']]
]},
telegram:{
what:['Sends reports and alerts about your VPNs to a Telegram chat.','Отправляет отчёты и уведомления о ваших VPN в чат Telegram.'],
why:['You learn about a switch or an outage without opening the router page. Optional.','Вы узнаёте о переключении или сбое, не открывая страницу роутера. Необязательно.'],
fields:[
[['Bot token','Токен бота'],['A secret from @BotFather (https://t.me/BotFather): send /newbot, choose a name, copy the line it gives you. It never leaves the router and is never shown again.','Секрет от @BotFather (https://t.me/BotFather): отправьте /newbot, выберите имя, скопируйте выданную строку. Он остаётся на роутере и больше не показывается.'],['123456789:AAH… (digits, colon, 30–100 characters)','123456789:AAH… (цифры, двоеточие, 30–100 символов)']],
[['Chat ID','ID чата'],['Where to send. For yourself: write to @userinfobot (https://t.me/userinfobot) and copy “Id”. For a group the number starts with −. A public channel can be @channelname.','Куда слать. Для себя: напишите @userinfobot (https://t.me/userinfobot) и скопируйте «Id». Для группы число начинается с −. Публичный канал можно указать как @имя_канала.'],['123456789 · -1001234567890 · @my_channel','123456789 · -1001234567890 · @my_channel']],
[['Report every, minutes','Отчёт каждые, минут'],['How often a report is sent. Range 5–10080 (one week).','Как часто слать отчёт. Диапазон 5–10080 (неделя).'],['1440 (once a day)','1440 (раз в сутки)']],
[['Daily hour','Час суток'],['The hour of the day for daily reports, 0–23 router time.','Час суток для ежедневных отчётов, 0–23 по времени роутера.'],['9','9']]
],
tail:['Then press “Test Telegram delivery”. If nothing arrives, open Help → “Telegram reports do not arrive”.','Затем нажмите «Проверить доставку Telegram». Если ничего не пришло, откройте «Помощь» → «Отчёты в Telegram не приходят».']},
speed:{
what:['A speed test downloads and uploads a small amount of data through one VPN and shows how fast it is.','Тест скорости скачивает и отдаёт небольшой объём данных через один VPN и показывает его скорость.'],
why:['It helps to compare servers. It is not needed for failover, uses your traffic, and is off by default. Run it when you choose a server, not all the time.','Помогает сравнить серверы. Для переключения не нужен, расходует трафик и по умолчанию выключен. Запускайте при выборе сервера, а не постоянно.'],
fields:[
[['Enable speed tests','Включить тесты скорости'],['Master switch. Nothing is measured while it is off.','Главный выключатель. Пока он выключен, ничего не измеряется.'],['Off (default)','Выключено (по умолчанию)']],
[['Test after a new server connects','Тестировать после подключения нового сервера'],['Measures a server once when it first appears connected.','Один раз измеряет сервер, когда он впервые оказался подключён.'],['On, if you often add servers','Включить, если часто добавляете серверы']],
[['Payload budget per server, MiB','Лимит на сервер, МиБ'],['The most data one test of one server may use.','Максимум данных на один тест одного сервера.'],['8','8']],
[['Seconds per direction · Parallel streams','Секунд на направление · Потоки'],['How long to measure download and upload, and how many connections to use.','Сколько измерять скачивание и отдачу и сколько соединений использовать.'],['5 s · 2 streams','5 с · 2 потока']],
[['Daily quota, MiB','Суточная квота, МиБ'],['The total data all tests together may use in a day.','Сколько данных могут использовать все тесты вместе за сутки.'],['128','128']],
[['Skip above current VPN traffic, Mbps','Не запускать при трафике выше, Мбит/с'],['No test starts while you are actively using the VPN above this speed.','Тест не стартует, пока вы активно пользуетесь VPN быстрее этого значения.'],['2','2']]
]}
};
function setupGuide(key){
var g=SETUP_GUIDES[key];if(!g)return null;
var fields=g.fields.map(function(f){return E('li',{},[E('strong',{},bi(f[0][0],f[0][1])),E('span',{},' — '+bi(f[1][0],f[1][1])),E('em',{'class':'hv-guide-example'},' '+bi('Example: ','Пример: ')+bi(f[2][0],f[2][1]))]);});
return E('details',{'class':'hv-setup-guide'},[E('summary',{},bi('What is this and how to fill it in','Что это и как заполнить')),
E('p',{},[E('strong',{},bi('What it is. ','Что это. ')),bi(g.what[0],g.what[1])]),
E('p',{},[E('strong',{},bi('What it is for. ','Для чего. ')),bi(g.why[0],g.why[1])]),
E('ul',{'class':'hv-guide-fields'},fields),
g.tail?E('p',{},bi(g.tail[0],g.tail[1])):null].filter(Boolean));
}

var monitorBlockHost=null,monitorBusy=false;
var MONITOR_LAMPS=['green','yellow','red'];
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
function monitorNumbers(status,now){
var samples=Array.isArray(status.samples)?status.samples:[];
var recent=samples.filter(function(s){return Number.isFinite(s.time)&&now-s.time<=3600&&now-s.time>=-5;});
var failed=recent.filter(function(s){return s.code;}).length;
return {checks:recent.length,failed:failed,percent:recent.length?Math.round(100*(recent.length-failed)/recent.length):null};
}
function fillMonitorBlock(host,status,inventory){
while(host.firstChild)host.removeChild(host.firstChild);
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),light=monitorLightModel(status,inventory,now,monitorStartedRecently(now)),n=monitorNumbers(status,now);
var tone=light.key==='ok'?'green':light.key==='transition'?'yellow':light.key==='problem'?'red':'grey';
var title=light.key==='ok'?bi('Monitoring is on','Мониторинг включён'):light.title;
var stats=light.key==='ok'||n.checks
?bi(n.checks+' checks in the last hour · '+n.failed+' failed'+(n.percent==null?'':' · '+n.percent+'% passed'),n.checks+' проверок за час · не прошло '+n.failed+(n.percent==null?'':' · прошло '+n.percent+'%'))
:light.hint;
var button=null,serviceNote=null;
if(light.serviceOff&&light.key!=='problem')serviceNote=E('small',{'class':'hv-check-status','data-monitor-service-off':'1'},monitorServiceOffText());
if(light.key==='problem'||light.key==='off'||serviceNote){
button=E('button',{'type':'button','class':'cbi-button cbi-button-action','click':function(){
if(monitorBusy)return;monitorBusy=true;button.disabled=true;
return rpc.declare({object:'homensai-vpn',reject:true,method:'monitor_control',params:['enabled'],expect:{}})(true).then(function(result){
if(result&&result.accepted===true){try{window.sessionStorage.setItem('homensai-vpn-monitor-requested',String((typeof statusNow==='function'?statusNow(status):Date.now()/1000)));}catch(e){}window.location.reload();return;}
ui.addNotification(null,E('p',{},(result&&result.code)||'MONITOR-UNKNOWN'));
}).catch(function(){ui.addNotification(null,E('p',{},'MONITOR-RPC-UNCONFIRMED'));}).finally(function(){monitorBusy=false;button.disabled=false;});
}},serviceNote?bi('Switch the Auto service on','Включить службу Auto'):bi('Restore monitoring','Восстановить мониторинг'));
}
host.appendChild(E('span',{'class':'hv-monitor-lamp hv-monitor-lamp-'+tone,'role':'img','aria-label':title}));
host.appendChild(E('div',{'class':'hv-check-text'},[E('strong',{},title),E('small',{},stats),light.key==='ok'?E('small',{'class':'hv-check-status'},bi('Checks every '+(Number(((status||{}).probe_policy||{}).effective_interval)||Number((inventory.settings||{}).interval)||10)+' s · last data '+Math.max(0,Math.round(now-status.time))+' s ago','Проверка каждые '+(Number(((status||{}).probe_policy||{}).effective_interval)||Number((inventory.settings||{}).interval)||10)+' с · последние данные '+Math.max(0,Math.round(now-status.time))+' с назад')):null,serviceNote,button].filter(Boolean)));
}
function renderMonitorBlock(status,inventory){
monitorBlockHost=E('section',{'class':'hv-connectivity-control hv-monitor-block'});
fillMonitorBlock(monitorBlockHost,status,inventory);
return monitorBlockHost;
}
function renderMonitorInfo(status,inventory){
var settings=(inventory||{}).settings||{};
var every=Number(settings.checkpoint)>0?Math.round(Number(settings.checkpoint)/60):null;
return E('section',{'class':'hv-chart-card'},[
E('h3',{},bi('Where this statistics comes from','Откуда эта статистика')),
E('p',{},bi('Monitoring is always on. About every '+(Number(settings.interval)||10)+' seconds it checks each connected VPN (can it open a website and resolve a name through it). From these checks the charts above are built: how fast each server answers, and how long each one worked or failed. History starts when monitoring first started; nothing is guessed for earlier time.','Мониторинг всегда включён. Примерно каждые '+(Number(settings.interval)||10)+' с он проверяет каждый подключённый VPN (может ли он открыть сайт и найти адрес). Из этих проверок построены графики выше: как быстро отвечает каждый сервер и сколько времени он работал или не работал. История начинается с первого запуска мониторинга; за более раннее время ничего не придумывается.')),
E('p',{'class':'hv-ready-intro'},bi('Where it is stored: on the router itself, in /etc/homensai-vpn (saved '+(every?'about every '+every+' min':'periodically')+'; the interval can be changed in Settings → Advanced settings → Monitoring parameters). Nothing leaves the router.','Где хранится: на самом роутере, в /etc/homensai-vpn (сохраняется '+(every?'примерно раз в '+every+' мин':'периодически')+'; интервал можно изменить в «Настройки» → «Расширенные настройки» → «Параметры мониторинга»). Ничего не уходит с роутера.'))]);
}
function renderMonitorPage(status,inventory){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),head=E('div',{'class':'hv-monitor-page-head'});
fillMonitorBlock(head,status,inventory);
var samples=Array.isArray(status.samples)?status.samples:[],ids=typeof rolePairIds==='function'?rolePairIds(status,inventory||{},now):[];
var rows=ids.map(function(id,i){
var mine=samples.filter(function(s){return s.id===id&&Number.isFinite(s.time)&&now-s.time<=3600&&now-s.time>=-5;}),bad=mine.filter(function(s){return s.code;}).length;
var last=mine.length?mine[mine.length-1]:null;
return E('tr',{},[E('th',{'scope':'row'},i===0?bi('Primary','Основной'):bi('Reserve','Резервный')),E('td',{},String(mine.length)),E('td',{},String(bad)),
E('td',{},mine.length?Math.round(100*(mine.length-bad)/mine.length)+'%':'—'),E('td',{},last?new Date(last.time*1000).toLocaleTimeString():'—'),E('td',{},last&&last.code?last.code:bi('OK','OK'))]);
});
var p=status.probe_policy||{};
return E('section',{'class':'hv-chart-card hv-monitor-page','data-monitor-page':'1','data-stats-reset':'samples'},[
E('h3',{},bi('Monitoring','Мониторинг')),head,
E('p',{'class':'hv-step-note'},bi('Probe level ','Уровень опроса ')+(p.level||'—')+' · '+bi('channel check every ','проверка каналов раз в ')+(p.effective_interval||'—')+bi(' s',' с')+' · '+bi('ping every ','пинг раз в ')+(p.effective_ping_interval||p.ping_interval||'—')+bi(' s',' с')+' · '+bi('websites every ','сайты раз в ')+(p.measure_interval||'—')+bi(' s',' с')+(p.boost_active?' · '+bi('boost active','идёт ускорение'):'')),
E('table',{'class':'table hv-monitor-table','data-hv-no-sort':'1'},[E('tr',{},[bi('Channel','Канал'),bi('Checks in the last hour','Проверок за час'),bi('Failed','Не прошло'),bi('Passed','Прошло'),bi('Last check','Последняя проверка'),bi('Last result','Последний результат')].map(function(c){return E('th',{'scope':'col'},c);}))].concat(rows))]);
}

var ADVANCED_KEYS=['tests','statistics','traffic','services','events','switches','collection'];
var PAGE_SUBTITLES={
overview:['Your VPNs, how healthy they are, and what the router did about it.','Ваши VPN, насколько они исправны и что сделал роутер.'],
channels:['Every VPN profile on the router and whether it works right now.','Все VPN-профили роутера и работают ли они прямо сейчас.'],
statistics:['How your VPNs behaved over time.','Как вели себя ваши VPN со временем.'],
settings:['Set up the monitor, your two VPNs, reports and recovery rules.','Настройка мониторинга, двух VPN, отчётов и правил восстановления.'],
start:['Setup, training and checks. The simplified interface is available whenever Auto is on.','Настройка, обучение и проверки. При включённом Auto упрощённый интерфейс доступен всегда.'],
learn:['A short interactive training: what the system is, how to use it and what to do when something goes wrong.','Короткое интерактивное обучение: что это за система, как ею пользоваться и что делать, если что-то пошло не так.'],
help:['What to do when something is wrong.','Что делать, если что-то не так.'],
tests:['How the failover decides, and a test that simulates a failure.','Как принимается решение о переключении, и тест с имитацией сбоя.'],
ranking:['Which servers worked best over the last days.','Какие серверы работали лучше всего за последние дни.'],
traffic:['How much data went through each VPN.','Сколько данных прошло через каждый VPN.'],
services:['A live log of what the router sees.','Живой журнал того, что видит роутер.'],
events:['Everything that happened: switches, failures, recoveries.','Всё, что происходило: переключения, сбои, восстановления.'],
collection:['Choose Work or Diagnostics: what the router records, where and how often.','Выберите «Работу» или «Диагностику»: что роутер записывает, где и как часто.'],
switches:['How long it took to notice a failure, switch to the reserve and return, measured from the router events.','Сколько времени заняло обнаружение сбоя, переключение на резерв и возврат — по событиям роутера.'],
readiness:['Look at the items below: when all of them are green, your system is ready for Auto.','Посмотрите на пункты ниже: когда все они зелёные, ваша система готова к Auto.']
};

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
function countryLabel(profile){return bi('Country: ','Страна: ')+(countryName(profile)||bi('unknown','не определена'));}
function protocolLabel(profile){return profile&&profile.protocol==='wireguard'?'WireGuard':'OpenVPN';}
function customName(profile){return profile&&profile.router_name&&profile.name&&profile.name!==profile.router_name?String(profile.name):'';}
function serverTitle(profile){
var country=countryName(profile);
return country?country+' · '+protocolLabel(profile)+(customName(profile)?' · '+customName(profile):''):(customName(profile)||(profile&&profile.name)||'—');
}

function serverCounts(status,inventory,rows,now){
var onRouter=Array.isArray((inventory||{}).profiles)?inventory.profiles.length:rows.length;
var shown=rows.length;
var connected=rows.filter(function(p){return p.interface;});
var working=connected.filter(function(p){return profileHealth(p,now).state==='healthy';}).length;
var stale=connected.filter(function(p){return profileHealth(p,now).state==='unknown';}).length;
return {onRouter:Math.max(onRouter,shown),shown:shown,connected:connected.length,working:working,stale:stale,hidden:Math.max(0,onRouter-shown)};
}
function renderServerSummary(status,inventory,rows){
var c=serverCounts(status,inventory,rows,(typeof statusNow==='function'?statusNow(status):Date.now()/1000));
function tile(value,label,hint){return E('div',{'class':'hv-count'},[E('strong',{},String(value)),E('span',{},label),hint?E('small',{},hint):null].filter(Boolean));}
var tiles=[
tile(c.onRouter,bi('VPN profiles on the router','VPN-профилей на роутере'),bi('Added in GL.iNet → VPN','Добавлены в GL.iNet → VPN')),
tile(c.connected,bi('Connected now','Подключено сейчас'),bi('Only these are checked','Проверяются только они')),
tile(c.working+' / '+c.connected,bi('Work (internet passes)','Работают (интернет проходит)'),bi('From the latest check','По последней проверке'))
];
var note=bi('This list is read from your router. A VPN profile you add in GL.iNet (VPN → VPN Dashboard) appears here by itself within about a minute, and a removed one disappears, so the numbers can change at any time. Profiles that are not connected are listed so you can see them; this program never connects them. To add, remove or connect servers use the router’s VPN page (button below).','Список берётся с вашего роутера. VPN-профиль, добавленный в GL.iNet (VPN → VPN Dashboard), появляется здесь сам примерно за минуту, а удалённый исчезает, поэтому числа могут меняться в любой момент. Неподключённые профили показаны, чтобы вы их видели; эта программа их никогда не подключает. Чтобы добавить, убрать или подключить серверы, используйте страницу VPN на роутере (кнопка ниже).');
var hidden=c.hidden>0?E('p',{'class':'hv-count-note'},c.hidden+' '+bi('profile(s) are hidden because you chose which servers to monitor (Settings → All application settings → 3 · Existing VPNs).','профилей скрыто, потому что вы выбрали, какие серверы наблюдать («Настройки → Все настройки приложения → 3 · Существующие VPN»).')):null;
return E('section',{'class':'hv-chart-card hv-server-summary'},[E('h3',{},bi('Your VPN servers','Ваши VPN-серверы')),E('div',{'class':'hv-counts'},tiles),E('p',{},note),hidden].filter(Boolean));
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
function vendorDisplaySelected(status,inventory,now){
if(typeof channelPathSelection==='function'){
var source=vendorDisplayMember(status,inventory,'source',now),target=vendorDisplayMember(status,inventory,'target',now);
var proof=channelPathSelection(status,now,source&&source.id,target&&target.id);
if(proof.authoritative)return proof.selected;
}
var route=(status||{}).channel_path;
if(route)return null;
var native=(status||{}).native_failover||{},role=null;
if(native.mode==='continuous-pair'||native.proof_scope==='router-probed-ipv4')return null;
if((status||{}).rpc_error||!vendorFresh(native.time,now,30))return null;
if(['COMMITTED','DEGRADED-ON-RESERVE'].indexOf(native.state)>=0)role='target';
else if(native.state==='OBSERVING'&&native.certified===true)role='source';
var row=role?vendorDisplayMember(status,inventory,role,now,native[role]):null;
return row?row.id:null;
}
function renderVendorChannels(){return E([]);}
function renderVendorEvents(status,inventory){
var m=vendorDiagnosticsModel(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),names={'VENDOR-PROFILE-CHANGED':bi('VPN profile changed','VPN-профиль изменился'),'VENDOR-BINDING-CHANGED':bi('VPN settings changed','Настройки VPN изменились'),'VENDOR-BINDING-UNKNOWN':bi('VPN profile changed or removed on the router','VPN-профиль изменён или удалён на роутере'),'VENDOR-FIRST-OBSERVATION':bi('VPN seen for the first time','VPN замечен впервые')};
var content=m.events.length?E('ol',{},m.events.map(function(event){return E('li',{'data-vendor-event':event.code},[E('strong',{},names[event.code]),E('span',{},' · '+new Date(event.time*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin'})+' · '+event.tunnel),E('p',{},(event.before||'—')+' → '+(event.after||'—')),E('small',{},bi('Reason for the change was not observed.','Причина смены не наблюдалась.'))]);})):E('p',{},bi('No recorded profile identity changes yet. This does not prove that the firmware made no attempts.','Записей о смене конфигурации профиля пока нет. Это не доказывает отсутствие попыток штатной прошивки.'));
return E('details',{'class':'hv-chart-card','data-vendor-diagnostics':'events','style':'min-width:0;overflow-wrap:anywhere'},[E('summary',{},bi('Recent router configuration observations','Последние наблюдения конфигурации роутера')),!m.fresh?E('p',{},bi('Retained observations only; current router tunnel state is unknown.','Показаны только сохранённые наблюдения; текущее состояние туннеля роутера неизвестно.')):null,content,E('small',{},bi('At most 8 recent observations. Profile identity changes are not proof of automatic failover, its cause, or a verified LAN outcome.','Не более 8 последних наблюдений. Изменение профиля не доказывает автоматическое переключение, его причину или подтверждённый результат в LAN.'))].filter(Boolean));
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

function openHelpTopic(id){
var link=document.querySelector('[data-hv-tab="help"]');if(link)link.click();
LAZY_HELP.pendingTopic=id;return ensureLazyPage('help').then(function(){lazyHelpDeepLink('help');});
}
function helpLink(id,label){return E('a',{'href':'#help','class':'hv-help-link','click':function(ev){ev.preventDefault();openHelpTopic(id);}},label);}
function lanHelperExplain(){
return E('div',{'class':'hv-lan-explain'},[
E('h4',{},bi('Optional check from a LAN device','Дополнительная проверка с устройства в LAN')),
E('p',{},bi('Prepared MT3000 two-channel Auto checks DNS/HTTPS on the router and does not require a continuously running LAN helper. A separate LAN test measures what a real computer receives through the router. An AI agent can run the same test if it has tools on that computer; a hosted chat alone cannot replace this measurement.','Auto двух каналов на подготовленном MT3000 проверяет DNS/HTTPS самим роутером и не требует постоянно запущенного LAN-помощника. Отдельный LAN-тест проверяет связь реального компьютера через роутер. ИИ-агент может выполнить тот же тест, если у него есть инструменты на этом компьютере; облачный чат сам по себе это измерение не заменяет.')),
E('p',{},bi('Choose manual instructions or an AI prompt below. Start with check-only mode. A full client-confirmed trial is a separate bounded mode that can interrupt sessions; it is not a prerequisite for router-probed IPv4 Auto.','Выберите ручную инструкцию или промпт для ИИ ниже. Начните с режима проверки без переключения. Полный тест с подтверждением клиента — отдельный ограниченный режим с возможным обрывом сеансов; для router-probed IPv4 Auto он не обязателен.')),
E('p',{},[helpLink('helper-what',bi('Manual LAN check instructions','Проверить LAN самостоятельно')),' · ',helpLink('ai-lan-prompt',bi('Copy an AI testing prompt','Промпт для проверки с ИИ')),' · ',helpLink('ai-prompt',bi('AI installation and setup','Установка и настройка с ИИ')),' · ',helpLink('helper',bi('Help with a failed check','Помощь при ошибке проверки'))])]);
}

var LAZY_HELP_NAME='homensai-vpn.help346';
var LAZY_HELP={api:null,promise:null,failed:false,attempt:0,hosts:Object.create(null),inventory:null,pendingTopic:null,pendingCode:null};
var helpNode=null,learnNode=null,errorTable=null,ERROR_GROUP_OF={},ERROR_GROUPS=[],ERROR_TABLE_STATE={query:'',open:Object.create(null),selected:null};
var ERROR_FAMILIES=ERROR_ROWS.filter(function(row){return row[0].endsWith('*');}).map(function(row){return [row[0].slice(0,-1)].concat(row.slice(1));});
ERROR_ROWS.forEach(function(row){ERROR_GROUP_OF[row[0]]=row[1];if(!ERROR_GROUPS.some(function(g){return g[0]===row[1];}))ERROR_GROUPS.push([row[1],[row[1],row[1]]]);});
function errorFamilyOf(code){if(typeof code!=='string')return null;var row=ERROR_ROWS.find(function(r){return r[0].endsWith('*')&&code.indexOf(r[0].slice(0,-1))===0;});return row?[row[0].slice(0,-1)].concat(row.slice(1)):null;}
function persistErrorTableState(){try{sessionStorage.setItem('homensai-vpn-error-table',JSON.stringify(ERROR_TABLE_STATE));}catch(error){}}
function lazyHelpRoute(route){
if(typeof route!=='string')return;
if(route.indexOf('help/topic/')===0&&/^[a-zA-Z0-9_-]{1,96}$/.test(route.slice(11)))LAZY_HELP.pendingTopic=route.slice(11);
}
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
function renderLazyPage(key,inventory){
if(inventory)LAZY_HELP.inventory=inventory;
if(!LAZY_HELP.hosts[key]){var host=E('div',{'data-hv-lazy-page':key});LAZY_HELP.hosts[key]={node:host,ready:false,requested:false};lazyHelpStatus(host,LAZY_HELP.failed);}
return LAZY_HELP.hosts[key].node;
}
function renderHelp(inventory){return renderLazyPage('help',inventory);}
function renderLearn(){return renderLazyPage('learn');}
function renderErrorTable(){return renderLazyPage('events');}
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
function ensureLazyPage(key,inventory){
if(['help','learn','events','switches','collection'].indexOf(key)<0)return Promise.resolve(null);
renderLazyPage(key,inventory);LAZY_HELP.hosts[key].requested=true;return loadLazyHelp(false);
}

var TERMS_VERSION='2';
var TERMS_FULL_EN="# Experimental software: operational terms and licensing\n\n[Русский](DISCLAIMER.ru.md)\n\n**HomenS.AI Auto VPN is experimental software.** Read this before installation or use. A versioned acknowledgement is shown at first run; automatic switching cannot start until the current terms are accepted. These operational terms supplement, and do not replace, the [software LICENSE](LICENSE).\n\n1. **Experimental and device-specific.** This software is under development, and testing/qualification applies only to the exact configurations documented in the current test and readiness guides. Do not assume that every GL-MT6000, GL-MT3000, firmware revision, or operating mode is qualified.\n2. **Possible network interruption.** VPN switching may disconnect calls, downloads, devices or sessions. A bug or unexpected state may require manual recovery. Maintain an independent way to reach the router and internet; check your encrypted backup and recovery procedure before upgrading.\n3. **Changes to router settings.** The application can reorder existing VPN routing rules and temporarily adjust firewall rules. It is not GL.iNet firmware. Stop Auto and follow documented recovery/lifecycle steps before upgrading or uninstalling; removal may be refused while a transaction is active.\n4. **License and payment.** The current source distribution is governed, where applicable, by the **HomenSAI Personal & Commercial Source License v1.0**. Unmodified personal non-commercial use is free; use by or for any business or organization requires a separate **paid written license**. Code changes, redistribution, resale and integration need the rightsholder's **prior written consent**. Keep the developer notice **Serhii Khomenko — https://homensai.com**. See [LICENSE](LICENSE), [LICENSING.md](LICENSING.md), and [commercial licensing](COMMERCIAL-LICENSING.md). Copies released earlier under their original licence terms keep those terms (see LICENSING.md).\n5. **No warranty and limitations.** The software is supplied \"AS IS\" to the maximum extent permitted by applicable law. Use it at your own risk; the license contains the applicable liability limitations and non-excludable exceptions.\n6. **User responsibility.** You are responsible for your network, VPN accounts, VPN provider rules, and applicable laws. Never rely on this experimental system where network interruption could threaten life, health or physical safety.\n7. **Optional reports.** Telegram reporting, if enabled, sends summaries through Telegram servers with a bot token stored locally. Nothing is sent through Telegram unless you configure this feature.\n8. **No guaranteed support.** Support, maintenance, uninterrupted operation and compatibility are not promised. Future releases and operational terms may change; updated terms may require another acknowledgement.\n\nThese operational terms do not replace third-party licenses or statutory rights. They are not legal advice.\n\n## How acknowledgement works\n\nOn first use, the LuCI screen presents these operational terms and two confirmations. The version/time are stored on the router. Until accepted, Auto switching is refused (`TERMS-NOT-ACCEPTED`). A changed terms version requires acknowledgement again.\n\nAcceptance here does **not** grant Commercial Use, modification or redistribution rights; obtain a separate agreement with the rightsholder first where applicable. If you disagree, do not start Auto, and use the normal documented safe uninstall procedure.\n\nOperational terms version: **2**. License text version: **1.0**.\n";
var TERMS_FULL_RU="# Экспериментальное ПО: условия эксплуатации и лицензирования\n\n[English](DISCLAIMER.md)\n\n**HomenS.AI Auto VPN — экспериментальная программа.** Прочитайте условия перед установкой и использованием. При первом запуске показывается соглашение; автоматическое переключение невозможно до подтверждения актуальной версии условий. Эти условия дополняют [лицензию](LICENSE), но не заменяют её.\n\n1. **Экспериментальность и совместимость.** Программа разрабатывается и проверена только в конфигурациях, указанных в актуальных документах и отчётах. Не считайте автоматически поддерживаемыми любые версии GL-MT6000, GL-MT3000, прошивки или режимы.\n2. **Возможный обрыв интернета.** Переключение VPN может прервать звонки, загрузки и соединения. Ошибка может потребовать ручного восстановления. До обновления подготовьте независимый доступ и проверенную зашифрованную резервную копию.\n3. **Изменения настроек роутера.** Приложение может менять порядок правил маршрутизации и временно настройки firewall. Это не прошивка GL.iNet. Перед обновлением или удалением выключите Auto и следуйте штатной процедуре восстановления; активная операция может блокировать удаление.\n4. **Лицензия и оплата.** Новые поставки исходников, на которые распространяется лицензия, регулируются **HomenSAI Personal & Commercial Source License v1.0**. Неизменённую программу можно бесплатно использовать лично и некоммерчески; компаниям, предпринимателям при работе и иным организациям требуется **отдельная платная письменная лицензия**. Изменение кода, распространение, перепродажа и интеграция требуют **предварительного письменного разрешения** автора. Сохраняйте указание **Serhii Khomenko — https://homensai.com**. См. [LICENSE](LICENSE), [LICENSING.md](LICENSING.md), [коммерческие условия](COMMERCIAL-LICENSING.md). Старые выпуски, опубликованные ранее на своих первоначальных условиях лицензии, сохраняют эти условия (см. LICENSING.md).\n5. **Гарантии и ответственность.** ПО поставляется «КАК ЕСТЬ» в пределах, допускаемых законодательством. Использование — на ваш риск; ответственность и обязательные исключения описаны в тексте лицензии.\n6. **Ваша ответственность.** Вы отвечаете за роутер, сеть, VPN-аккаунты, условия провайдера и законность использования. Не полагайтесь на экспериментальную систему там, где обрыв связи угрожает жизни, здоровью или имуществу.\n7. **Необязательные отчёты.** При настройке Telegram отчёты отправляются через серверы Telegram; токен бота хранится на роутере. Без настройки функция не активна.\n8. **Поддержка не гарантируется.** Не обещаются поддержка, обновления, совместимость или бесперебойность. Новые версии и условия могут требовать повторного подтверждения.\n\nЭти эксплуатационные условия не отменяют лицензии сторонних компонентов и обязательные права по закону. Текст не является юридической консультацией.\n\n## Как работает подтверждение\n\nПри первом запуске в LuCI показываются условия и два флажка. Версия и время подтверждения сохраняются на роутере. Пока подтверждения нет, Auto не запускается (`TERMS-NOT-ACCEPTED`). При изменении версии подтверждение запрашивается снова.\n\nНажатие «Принять» **не даёт** права на коммерческое использование, изменение или распространение — для этого заранее нужен отдельный договор. Если вы не согласны, не запускайте Auto и следуйте процедуре безопасного удаления.\n\nВерсия эксплуатационных условий: **2**. Версия лицензии: **1.0**.\n";
var TERMS_POINTS=[
{h:["Experimental and device-specific","Экспериментальность и совместимость"],t:["This software is under development, and testing/qualification applies only to the exact configurations documented in the current test and readiness guides. Do not assume that every GL-MT6000, GL-MT3000, firmware revision, or operating mode is qualified.","Программа разрабатывается и проверена только в конфигурациях, указанных в актуальных документах и отчётах. Не считайте автоматически поддерживаемыми любые версии GL-MT6000, GL-MT3000, прошивки или режимы."]},
{h:["Possible network interruption","Возможный обрыв интернета"],t:["VPN switching may disconnect calls, downloads, devices or sessions. A bug or unexpected state may require manual recovery. Maintain an independent way to reach the router and internet; check your encrypted backup and recovery procedure before upgrading.","Переключение VPN может прервать звонки, загрузки и соединения. Ошибка может потребовать ручного восстановления. До обновления подготовьте независимый доступ и проверенную зашифрованную резервную копию."]},
{h:["Changes to router settings","Изменения настроек роутера"],t:["The application can reorder existing VPN routing rules and temporarily adjust firewall rules. It is not GL.iNet firmware. Stop Auto and follow documented recovery/lifecycle steps before upgrading or uninstalling; removal may be refused while a transaction is active.","Приложение может менять порядок правил маршрутизации и временно настройки firewall. Это не прошивка GL.iNet. Перед обновлением или удалением выключите Auto и следуйте штатной процедуре восстановления; активная операция может блокировать удаление."]},
{h:["License and payment","Лицензия и оплата"],t:["The current source distribution is governed, where applicable, by the HomenSAI Personal & Commercial Source License v1.0. Unmodified personal non-commercial use is free; use by or for any business or organization requires a separate paid written license. Code changes, redistribution, resale and integration need the rightsholder's prior written consent. Keep the developer notice Serhii Khomenko — https://homensai.com. See LICENSE, LICENSING.md, and commercial licensing. Copies released earlier under their original licence terms keep those terms (see LICENSING.md).","Новые поставки исходников, на которые распространяется лицензия, регулируются HomenSAI Personal & Commercial Source License v1.0. Неизменённую программу можно бесплатно использовать лично и некоммерчески; компаниям, предпринимателям при работе и иным организациям требуется отдельная платная письменная лицензия. Изменение кода, распространение, перепродажа и интеграция требуют предварительного письменного разрешения автора. Сохраняйте указание Serhii Khomenko — https://homensai.com. См. LICENSE, LICENSING.md, коммерческие условия. Старые выпуски, опубликованные ранее на своих первоначальных условиях лицензии, сохраняют эти условия (см. LICENSING.md)."]},
{h:["No warranty and limitations","Гарантии и ответственность"],t:["The software is supplied \"AS IS\" to the maximum extent permitted by applicable law. Use it at your own risk; the license contains the applicable liability limitations and non-excludable exceptions.","ПО поставляется «КАК ЕСТЬ» в пределах, допускаемых законодательством. Использование — на ваш риск; ответственность и обязательные исключения описаны в тексте лицензии."]},
{h:["User responsibility","Ваша ответственность"],t:["You are responsible for your network, VPN accounts, VPN provider rules, and applicable laws. Never rely on this experimental system where network interruption could threaten life, health or physical safety.","Вы отвечаете за роутер, сеть, VPN-аккаунты, условия провайдера и законность использования. Не полагайтесь на экспериментальную систему там, где обрыв связи угрожает жизни, здоровью или имуществу."]},
{h:["Optional reports","Необязательные отчёты"],t:["Telegram reporting, if enabled, sends summaries through Telegram servers with a bot token stored locally. Nothing is sent through Telegram unless you configure this feature.","При настройке Telegram отчёты отправляются через серверы Telegram; токен бота хранится на роутере. Без настройки функция не активна."]},
{h:["No guaranteed support","Поддержка не гарантируется"],t:["Support, maintenance, uninterrupted operation and compatibility are not promised. Future releases and operational terms may change; updated terms may require another acknowledgement.","Не обещаются поддержка, обновления, совместимость или бесперебойность. Новые версии и условия могут требовать повторного подтверждения."]}
];
if(typeof HELP_TOPICS!=='undefined'){HELP_TOPICS.push({id:'terms',title:["Terms of use (experimental software)","Условия использования (экспериментальное ПО)"],when:["What you accepted on the first screen. The full text is DISCLAIMER.md in the project repository.","Что вы приняли на первом экране. Полный текст — DISCLAIMER.ru.md в репозитории проекта."],steps:[],custom:renderTermsReference});}
var TERMS_CHECKS=[
["I understand that this software is experimental and may interrupt my internet connection.","Я понимаю, что это ПО экспериментальное и может прервать моё подключение к интернету."],
["I have read the license and terms. I will use this only privately and non-commercially unless I hold a separate paid written license.","Я прочитал лицензию и условия. Я использую программу лично и некоммерчески либо имею отдельную платную письменную лицензию."]
];
function renderTermsReference(){
return E('section',{'class':'hv-terms-reference'},[
E('p',{'class':'hv-terms-note'},bi('The current versioned operational terms are reproduced below. Their early test description is historical; current hardware/mode qualification is determined by Router readiness and the current guide. Removing the package still requires normal lifecycle/recovery checks.','Ниже приведены актуальные эксплуатационные условия этой версии. Описание первоначальных испытаний в них — исторический контекст; текущий допуск модели/режима определяют «Готовность роутера» и актуальное руководство. Удаление пакета по-прежнему требует штатных проверок восстановления.')),
E('div',{'class':'hv-terms-fulltext','style':'white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.6'},locale==='ru'?TERMS_FULL_RU:TERMS_FULL_EN)
]);
}
function termsAccepted(inventory){
return !!inventory&&!inventory.error&&!!inventory.settings&&inventory.settings.terms_version===TERMS_VERSION;
}
function renderTermsGate(inventory,status){
var boxes=TERMS_CHECKS.map(function(){return E('input',{'type':'checkbox'});});
var busy=false,button=E('button',{'type':'button','class':'cbi-button cbi-button-action hv-terms-accept','click':function(){
if(busy||!boxes.every(function(box){return box.checked===true;}))return;
busy=true;button.disabled=true;
return rpc.declare({object:'homensai-vpn',method:'terms_accept',params:['version'],expect:{}})(TERMS_VERSION).then(function(result){
if(result&&result.saved===true){window.location.reload();return;}
busy=false;sync();ui.addNotification(null,E('p',{},(result&&typeof result.code==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(result.code))?result.code:'TERMS-SAVE-FAILED'));
}).catch(function(){busy=false;sync();ui.addNotification(null,E('p',{},'TERMS-SAVE-UNCONFIRMED'));});
}},bi('Accept and continue','Принять и продолжить'));
function sync(){button.disabled=busy||!boxes.every(function(box){return box.checked===true;});}
boxes.forEach(function(box){box.addEventListener('change',sync);});
button.disabled=true;
var other=locale==='ru'?'en':'ru';
var language=E('a',{'href':'#','click':function(ev){ev.preventDefault();var next=new URL(window.location.href);next.searchParams.set('lang',other);window.location.assign(next.toString());}},other==='ru'?'Русский':'English');
var model=identityModel(status||{});
var versionBadge=E('span',{'class':'hv-version','aria-label':bi('Program version','Версия программы')},'v'+(model.agent||model.uiAgent));
var attribution=E('div',{'class':'hv-terms-attribution'},[renderAttribution(status||{})]);
var footer=E('footer',{'class':'hv-brand-footer'});window.HomenS.brandUi.renderFooter(footer,locale,'platform');
applyTheme(storedTheme());
var gate=E('div',{'class':'hv-app hv-terms','data-terms-gate':TERMS_VERSION,'data-hv-design':currentDesign(),'style':'width:100%;box-sizing:border-box;overflow-wrap:anywhere'},[
E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/tokens.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/fonts.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/author.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/ui312.css')}),
E('section',{'class':'hv-chart-card hv-terms-card'},[
E('header',{'class':'hv-page-header','style':'flex-wrap:wrap;gap:12px'},[E('p',{'class':'hv-eyebrow'},bi('HomenS.AI Auto VPN · first start','HomenS.AI Auto VPN · первый запуск')),versionBadge]),
E('h1',{},bi('Experimental software: please read','Экспериментальное ПО: прочитайте, пожалуйста')),
E('p',{'class':'hv-terms-license'},bi('HomenSAI Personal & Commercial License · private use free · commercial license required','Личное использование бесплатно · коммерческое — по лицензии')),
E('p',{},bi('Read the agreement, tick both confirmations and press Accept and continue. Next comes a short illustrated explanation, then the eight-step setup.','Прочитайте соглашение, отметьте оба подтверждения и нажмите «Принять и продолжить». Затем откроется краткое объяснение со схемами, а после него — настройка из восьми шагов.')),
E('p',{},[bi('Language: ','Язык: '),language]),
E('p',{'class':'hv-terms-note'},bi('The accepted terms are retained. Their test-device description is historical; use current System readiness for supported mode/hardware, and normal lifecycle checks before removal.','Принятые условия сохраняются. Описание первоначальных испытаний историческое; допуск модели/режима проверяйте по актуальной готовности, а удаление — по штатным условиям восстановления.')),
E('ol',{'class':'hv-terms-list'},TERMS_POINTS.map(function(point){return E('li',{},[E('strong',{},bi(point.h[0],point.h[1])),E('p',{},bi(point.t[0],point.t[1]))]);})),
E('p',{'class':'hv-terms-note'},bi('This is not legal advice. The complete license is in LICENSE, with operational terms in DISCLAIMER.md and the Help page.','Это не юридическая консультация. Полная лицензия — в LICENSE, эксплуатационные условия — в DISCLAIMER.ru.md и «Помощи».')),
E('div',{'class':'hv-terms-checks'},TERMS_CHECKS.map(function(text,index){return E('label',{'class':'hv-terms-check'},[boxes[index],' ',bi(text[0],text[1])]);})),
E('p',{},button),
E('div',{'class':'hv-terms-note'},[E('p',{},bi('If you do not accept, remove the package and your router stays as it was:','Если вы не принимаете условия, удалите пакет, и роутер останется как был:')),helpCommand('opkg remove homensai-auto-vpn')])
]),attribution,footer
]);
return gate;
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
function onboardingPairChannelLabel(p){return (p.protocol==='wireguard'?'WireGuard':'OpenVPN')+' · '+(p.name||p.id);}
var ONBOARDING_DEFER_USED=false;
function onboardingAutoControl(status,inventory){
var power=renderAutoPowerControl(status||{},inventory).button;
power.setAttribute('data-onboarding-action','auto-power');
return E('div',{'class':'hv-onboarding-auto'},[power,E('span',{},bi('Auto · press to stop or cancel startup','Auto · нажмите для остановки или отмены запуска'))]);
}
var ONBOARDING_STEPS=['appearance','monitor','system','servers','recovery','speed','telegram','review'];
function onboardingGroup(step){return step<2?0:step<7?1:2;}
function onboardingGroupLabel(step){var labels=[bi('Compatibility and preferences','Совместимость и предпочтения'),bi('VPN pair and optional settings','Пара VPN и дополнительные настройки'),bi('Review and save','Проверка и сохранение')];return labels[onboardingGroup(step)];}
FOOL_RANGES['onboarding.probe_limit']=[1,32,'',''];
function onboardingComplete(inventory){
var s=inventory&&inventory.settings;
return !!s&&!inventory.error&&s.onboarding_complete===true&&s.onboarding_version===ONBOARDING_VERSION;
}
function onboardingDisplayDefaults(inventory){
var s=inventory&&inventory.settings||{};
HV_DETECTED_ROUTER_MODEL=s.detected_router_model||'unknown';
HV_ROUTER_DISPLAY={language:s.appearance_language,theme:s.appearance_theme,design:'b'};
var browserLanguage=null;
try{browserLanguage=window.localStorage.getItem('homensai-vpn-language');}catch(e){}
if(!requestedLanguage&&browserLanguage!=='en'&&browserLanguage!=='ru'&&/^(en|ru)$/.test(s.appearance_language||''))locale=s.appearance_language;
}
function onboardingDraft(inventory){
var s=inventory.settings||{},profiles=Array.isArray(inventory.profiles)?inventory.profiles:[],servers=Array.isArray(inventory.servers)?inventory.servers:[];
function value(key,fallback){return s[key]==null?fallback:s[key];}
var recovery={},speed={enabled:!!s.speed_enabled,auto_new:!!s.speed_auto_new};
var recoveryDefaults={failures:3,successes:2,cooldown:60,min_dwell:60,return_policy:'hold_reserve',priority_member:'primary',primary_successes:2,primary_stable:120,attempt_limit:3,attempt_window:15};
Object.keys(recoveryDefaults).forEach(function(k){recovery[k]=value('recovery_'+k,recoveryDefaults[k]);});
var speedDefaults={budget_mib:8,duration:5,streams:2,daily_mib:128,busy_mbps:2};
Object.keys(speedDefaults).forEach(function(k){speed[k]=value('speed_'+k,speedDefaults[k]);});
return {
appearance:{language:s.appearance_language||locale,theme:s.appearance_theme||storedTheme(),design:'b',router_model:s.router_model||'auto'},
monitor:{interval:value('interval',10),checkpoint:value('checkpoint',900),probe_limit:value('probe_limit',16),planning_enabled:!!s.plan_enabled,live_log_limit:value('live_log_limit',2000),history_days:value('history_days',7)},
system:{defer_pair:!!s.onboarding_pair_deferred,source:s.plan_source||'',target:s.plan_target||'',duration:value('native_duration',10),session_loss:!!s.native_session_loss,
servers:profiles.map(function(p){var row=servers.filter(function(r){return r.profile===p.id;})[0]||{};return {profile:p.id,name:row.name==null?p.name:row.name,channel:row.channel==null?'default':row.channel,priority:row.priority==null?100:row.priority,enabled:row.enabled!==false};})},
recovery:recovery,speed:speed,
telegram:{configure:false,token:'',chat:s.telegram_destination||'',enabled:!!s.telegram_enabled,interval:value('telegram_interval',60),schedule:value('telegram_schedule','interval'),hour:value('telegram_hour',7),weekly:s.telegram_weekly!==false,monthly:s.telegram_monthly!==false,items:tgItemsFromSetting(s.telegram_items)}
};
}
function onboardingPayload(draft){
var system={defer_pair:draft.system.defer_pair,source:draft.system.defer_pair?'':draft.system.source,target:draft.system.defer_pair?'':draft.system.target,duration:Number(draft.system.duration),session_loss:draft.system.session_loss,
servers:draft.system.servers.map(function(s){return {profile:s.profile,name:s.name,channel:s.channel,priority:Number(s.priority),enabled:s.enabled};})};
var monitor={interval:Number(draft.monitor.interval),checkpoint:Number(draft.monitor.checkpoint),probe_limit:Number(draft.monitor.probe_limit),planning_enabled:draft.monitor.planning_enabled,live_log_limit:Number(draft.monitor.live_log_limit),history_days:Number(draft.monitor.history_days)};
var recovery={},speed={},telegram={configure:false};
['failures','successes','cooldown','min_dwell','primary_successes','primary_stable','attempt_limit','attempt_window'].forEach(function(k){recovery[k]=Number(draft.recovery[k]);});recovery.return_policy=draft.recovery.return_policy;recovery.priority_member=draft.recovery.priority_member==='reserve'?'reserve':'primary';
['enabled','auto_new'].forEach(function(k){speed[k]=draft.speed[k];});['budget_mib','duration','streams','daily_mib','busy_mbps'].forEach(function(k){speed[k]=Number(draft.speed[k]);});
if(draft.telegram.configure){telegram={configure:true,token:draft.telegram.token,chat:draft.telegram.chat,enabled:draft.telegram.enabled,interval:Number(draft.telegram.interval),schedule:draft.telegram.schedule,hour:Number(draft.telegram.hour),weekly:draft.telegram.weekly,monthly:draft.telegram.monthly,items:tgItemsToSetting(draft.telegram.items)};}
return [system,monitor,recovery,speed,telegram,{language:draft.appearance.language,theme:draft.appearance.theme,design:'b',router_model:draft.appearance.router_model}];
}
function onboardingApplyAppearance(appearance){
HV_ROUTER_DISPLAY=appearance;locale=appearance.language;
try{window.localStorage.setItem('homensai-vpn-language',appearance.language);window.localStorage.setItem('homensai-vpn-theme',appearance.theme);}catch(e){}
saveDesign(appearance.design);applyTheme(appearance.theme);
try{var url=new URL(window.location.href);if(url.searchParams.has('lang')){url.searchParams.set('lang',appearance.language);window.history.replaceState(null,'',url.toString());}}catch(e){}
}
function renderOnboardingIntro(proceed){
function diagram(mode){
var primary=mode==='failover'?'#bd152b':'#12833b',reserve=mode==='failover'?'#12833b':'#a16a00';
var picture=E('div',{'class':'hv-intro-diagram','role':'img','aria-label':mode==='observe'?bi('Monitoring checks both channels without changing routes','Мониторинг проверяет оба канала без изменения маршрутов'):mode==='failover'?bi('Primary failure: traffic uses the healthy reserve','Отказ основного: трафик идёт через исправный резерв'):bi('Primary restored: traffic can return according to settings','Основной восстановлен: возврат выполняется по настройкам')});
picture.innerHTML='<svg viewBox="0 0 340 168" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'+
'<rect x="8" y="65" width="38" height="26" rx="3"/><path d="M27 91v9m-11 0h22M47 78h24"/>'+
'<rect x="72" y="66" width="40" height="25" rx="5"/><path d="M102 66V51M79 79h3m5 0h3"/>'+
'<path d="M113 78h20V36h33" stroke="'+primary+'"'+(mode==='failover'?' stroke-dasharray="5 4"':'')+'/>'+
'<path d="M113 78h20v43h33" stroke="'+reserve+'"'+(mode==='failover'?'':' stroke-dasharray="3 4"')+'/>'+
'<rect x="167" y="19" width="88" height="34" rx="7" fill="'+primary+'" fill-opacity=".13" stroke="'+primary+'"/>'+
'<rect x="167" y="104" width="88" height="34" rx="7" fill="'+reserve+'" fill-opacity=".13" stroke="'+reserve+'"/>'+
'<path d="M256 36h24v42h12" stroke="'+primary+'"'+(mode==='failover'?' stroke-dasharray="5 4"':'')+'/>'+
'<path d="M256 121h24V78h12" stroke="'+reserve+'"'+(mode==='failover'?'':' stroke-dasharray="3 4"')+'/>'+
'<circle cx="310" cy="78" r="17"/><path d="M294 78h32m-16-17c-9 9-9 25 0 34m0-34c9 9 9 25 0 34"/>'+
'<g fill="currentColor" stroke="none" font-family="inherit" font-size="15" text-anchor="middle">'+
'<text x="27" y="121">'+bi('PC','ПК')+'</text><text x="92" y="121">'+bi('Router','Роутер')+'</text>'+
'<text x="211" y="42">'+bi('Primary','Основной')+'</text><text x="211" y="127">'+bi('Reserve','Резерв')+'</text>'+
'<text x="307" y="112">'+bi('Internet','Интернет')+'</text></g>'+
(mode==='failover'?'<path d="M141 27l14 16m0-16l-14 16" stroke="#bd152b" stroke-width="3"/>':'')+'</svg>';
return picture;
}
var modes=[['observe',bi('1 · Monitoring','1 · Наблюдение'),bi('Checks only; routes stay unchanged','Только проверки, без изменения маршрута')],['failover',bi('2 · Switch to reserve','2 · Переход на резерв'),bi('Primary failed; healthy reserve carries traffic','Основной отказал; трафик идёт через исправный резерв')],['return',bi('3 · Return to primary','3 · Возврат на основной'),bi('Primary is stable again; return follows settings','Основной снова стабилен; возврат — по настройкам')]];
return E('section',{'class':'hv-chart-card hv-intro','data-onboarding-intro':'1'},[
E('h1',{},bi('How Auto VPN works','Как работает Auto VPN')),
E('p',{},bi('Monitoring checks the primary and reserve VPN channels and shows Internet availability. With Auto off, it only observes and never changes the channel on its own. With Auto on, ordinary traffic uses one selected channel while the other stays ready.','Мониторинг проверяет основной и резервный VPN-каналы и показывает доступность Интернета. При выключенном Auto он только наблюдает и самостоятельно не меняет канал. При включённом Auto обычный трафик идёт через один выбранный канал, а второй остаётся готовым.')),
E('p',{},bi('Repeated primary failures can trigger a switch to a healthy reserve. After stable primary recovery, return follows your settings. A brief failure need not cause a switch. You can also choose a channel manually: Auto stays on, keeps watching the chosen channel and moves traffic to the other one if it fails. After an Auto restart it returns to the primary when that is healthy.','Повторные отказы основного могут вызвать переход на исправный резерв. После устойчивого восстановления основного возврат выполняется по вашим настройкам. Краткий сбой не обязательно вызывает переключение. Канал можно выбрать и вручную: Auto остаётся включённым, следит за выбранным каналом и переносит трафик на другой, если этот откажет. После перезапуска Auto возвращается на основной, когда он исправен.')),
E('div',{'class':'hv-intro-grid'},modes.map(function(row){return E('figure',{'class':'hv-intro-mode','data-intro-mode':row[0]},[E('h2',{},row[1]),diagram(row[0]),E('figcaption',{},row[2])]);})),
E('button',{'type':'button','class':'cbi-button cbi-button-action','data-onboarding-action':'intro-ok','click':proceed},bi('OK — open setup','OK — перейти к настройке'))
]);
}
function renderOnboarding(inventory,status,firstRun,requestedStep){
var profiles=Array.isArray(inventory.profiles)?inventory.profiles:[],settings=inventory.settings||{};
var identity=JSON.stringify([settings,inventory.servers||[],profiles]);
if(!ONBOARDING_SESSION||ONBOARDING_SESSION.identity!==identity&&!ONBOARDING_SESSION.busy)ONBOARDING_SESSION={identity:identity,draft:onboardingDraft(inventory),step:0,paused:false,busy:false,error:''};
var session=ONBOARDING_SESSION,draft=session.draft,host=E('div',{'class':'hv-app hv-onboarding','data-hv-onboarding':'1','data-hv-design':currentDesign(),'style':'width:100%;min-width:0;box-sizing:border-box;overflow-wrap:anywhere'});
if(!firstRun&&!session.busy&&ONBOARDING_STEPS.indexOf(requestedStep)>=0){session.step=ONBOARDING_STEPS.indexOf(requestedStep);session.paused=false;}
function notify(code){ui.addNotification(null,E('p',{},code));}
function clear(){while(host.firstChild)host.removeChild(host.firstChild);}
function show(){
var headings=[bi('Language and appearance','Язык и оформление'),bi('Monitoring','Мониторинг'),bi('Existing VPN profiles and trial preferences','Существующие VPN и параметры теста'),bi('Server names and priorities','Названия и приоритеты серверов'),bi('Recovery rules','Правила восстановления'),bi('Optional speed tests','Необязательные тесты скорости'),bi('Optional Telegram reports','Необязательные отчёты Telegram'),bi('Review all settings','Проверьте все настройки')];
var recoveryLabels={attempt_limit:bi('Maximum attempts','Максимум попыток'),attempt_window:bi('Attempt window, minutes','Период попыток, минут'),failures:bi('Failures before switching','Сбоев до переключения'),successes:bi('Reserve successes required','Успешных проверок резерва'),cooldown:bi('Cooldown, seconds','Пауза, секунд'),min_dwell:bi('Minimum dwell, seconds','Минимальное время работы, секунд'),primary_successes:bi('Primary successes before return','Успешных проверок основного перед возвратом'),primary_stable:bi('Primary stable interval, seconds','Период стабильности основного, секунд')};
var speedLabels={enabled:bi('Speed-test feature enabled','Функция тестов скорости включена'),auto_new:bi('Automatic tests for new profiles','Автоматические тесты новых профилей'),budget_mib:bi('Traffic per test, MiB','Трафик на тест, МиБ'),duration:bi('Test duration, seconds','Длительность теста, секунд'),streams:bi('Parallel streams','Параллельных потоков'),daily_mib:bi('Daily traffic budget, MiB','Суточный лимит трафика, МиБ'),busy_mbps:bi('Busy threshold, Mbps','Порог занятости, Мбит/с')};
clear();host.setAttribute('data-step',session.paused?'paused':ONBOARDING_STEPS[session.step]);
if(firstRun&&!session.introSeen&&!onboardingComplete(inventory)){
host.setAttribute('data-step','intro');host.appendChild(renderOnboardingIntro(function(){session.introSeen=true;show();}));host.appendChild(renderAttribution(status||{}));
var introFooter=E('footer',{'class':'hv-brand-footer'});window.HomenS.brandUi.renderFooter(introFooter,locale,'platform');host.appendChild(introFooter);return;
}
var card=E('section',{'class':'hv-chart-card hv-terms-card','style':'min-width:0;max-width:100%;box-sizing:border-box'}),checks=[],captures=[],next;
function capture(){captures.forEach(function(f){f();});}
function valid(){capture();return foolGate(null,checks);}
function gate(){if(next)next.disabled=session.busy||!valid();}
function field(title,node){return E('label',{'class':'hv-wizard-field'},[E('span',{},title),node]);}
function input(obj,key,path,type){var n=E('input',{'type':type||'text','data-onboarding-field':path,'style':'max-width:100%;box-sizing:border-box'});n.value=obj[key];n.setAttribute('aria-label',path);captures.push(function(){obj[key]=n.value;});n.addEventListener('input',gate);n.addEventListener('change',gate);return n;}
function number(title,obj,key,path,range){var n=input(obj,key,path,'number'),row=foolNumberRow(title,n,range,gate);checks.push(row.check);card.appendChild(row.row);return n;}
function text(title,obj,key,path,kind,required){
var n=input(obj,key,path,kind==='token'?'password':'text'),row=foolTextRow(title,n,kind,gate,required);
n.setAttribute('autocomplete',kind==='token'?'new-password':'off');
if(kind==='name'||kind==='channel'){
n.setAttribute('maxlength','128');
checks.push(function(){
var length=Array.from(n.value).length,forbidden=/[\p{C}\p{Zl}\p{Zp}]/u.test(n.value),message='';
if(forbidden)message=bi('Invisible, formatting and private-use characters are not allowed.','Невидимые, форматирующие и служебные символы не допускаются.');
else if(!n.value.trim()||length>64)message=bi('Enter 1 to 64 characters, with at least one non-space character.','Введите от 1 до 64 символов, включая хотя бы один непробельный символ.');
row.error.textContent=message;n.setAttribute('aria-invalid',message?'true':'false');
if(n.classList){if(message)n.classList.add('hv-fool-invalid');else n.classList.remove('hv-fool-invalid');}
return !message;
});
}else checks.push(row.check);
card.appendChild(row.row);return n;
}
function toggle(title,obj,key,path,after){var n=E('input',{'type':'checkbox','data-onboarding-field':path,'aria-label':title});n.checked=obj[key]===true;captures.push(function(){obj[key]=n.checked;});n.addEventListener('change',function(){obj[key]=n.checked;if(after)after(n.checked);gate();});card.appendChild(E('label',{'class':'hv-wizard-field hv-wizard-toggle'},[n,E('span',{},title)]));return n;}
function select(title,obj,key,path,options){var n=E('select',{'data-onboarding-field':path,'aria-label':title,'style':'max-width:100%'});options.forEach(function(o){n.appendChild(E('option',{value:o[0]},o[1]));});if(!options.some(function(o){return o[0]===obj[key];}))n.appendChild(E('option',{value:obj[key]},bi('Saved value needs review: ','Сохранённое значение требует проверки: ')+obj[key]));n.value=obj[key];captures.push(function(){obj[key]=n.value;});n.addEventListener('change',gate);checks.push(function(){return options.some(function(o){return o[0]===n.value;});});card.appendChild(field(title,n));return n;}
function note(en,ru){card.appendChild(E('p',{},bi(en,ru)));}
function action(key,label,fn){return E('button',{'type':'button','class':'cbi-button'+(key==='next'||key==='save'?' cbi-button-action':''),'data-onboarding-action':key,'click':fn},label);}
var model=identityModel(status||{});
card.appendChild(E('header',{'class':'hv-page-header','style':'flex-wrap:wrap;gap:12px'},[E('p',{'class':'hv-eyebrow'},bi('HomenS.AI Auto VPN · complete setup','HomenS.AI Auto VPN · общая настройка')),E('span',{'class':'hv-version'},'v'+(model.agent||model.uiAgent))]));
card.appendChild(E('h1',{},session.paused?bi('Setup paused — draft kept','Настройка приостановлена — черновик сохранён'):headings[session.step]));
var helpUrl=new URL(window.location.href);helpUrl.searchParams.set('onboarding','defer');helpUrl.searchParams.set('lang',locale);helpUrl.searchParams.set('setup_help','1');helpUrl.hash='help';
card.appendChild(E('p',{},E('a',{'href':helpUrl.toString(),'target':'_blank','rel':'noopener noreferrer','data-onboarding-action':'setup-help','class':'cbi-button'},bi('Setup help: steps 1–8 with examples','Помощь по настройке: шаги 1–8 с примерами'))));
if(session.paused||session.step!==0)card.appendChild(onboardingAutoControl(status,inventory));
if(session.paused){
note('Nothing was saved. This draft stays in this page only; closing or reloading the page discards it. Setup will open again until a complete reviewed save succeeds.','Ничего не сохранено. Черновик остаётся только на этой странице; закрытие или обновление страницы удалит его. Мастер откроется снова до успешного сохранения всех настроек.');
card.appendChild(action('resume',bi('Resume setup','Продолжить настройку'),function(){session.paused=false;show();}));
}else{
card.appendChild(E('p',{'class':'hv-eyebrow','data-onboarding-group':String(onboardingGroup(session.step)+1)},bi('Group ','Группа ')+(onboardingGroup(session.step)+1)+' / 3 · '+onboardingGroupLabel(session.step)));
card.appendChild(E('small',{'class':'hv-onboarding-substep'},bi('Section ','Раздел ')+(session.step+1)+' / '+ONBOARDING_STEPS.length));
if(session.step===0){
select(bi('Router model','Модель роутера'),draft.appearance,'router_model','appearance.router_model',[['auto',bi('Automatic detection (recommended)','Автоопределение (рекомендуется)')],['mt6000','GL-MT6000 · Flint 2'],['mt3000','GL-MT3000 · Beryl AX']]);
var detected=settings.detected_router_model||'unknown',modelLabels={mt6000:'GL-MT6000 · Flint 2',mt3000:'GL-MT3000 · Beryl AX'};
card.appendChild(E('p',{'data-onboarding-device':'detected'},bi('Detected router: ','Обнаружен роутер: ')+(modelLabels[detected]||bi('Unknown','Не определён'))));
var modelError=E('p',{'role':'alert','data-onboarding-device':'error'});card.appendChild(modelError);
checks.push(function(){var ok=draft.appearance.router_model==='auto'||draft.appearance.router_model===detected;modelError.textContent=ok?'':bi('The selected model does not match this router. Choose automatic detection or the detected model.','Выбранная модель не соответствует роутеру. Выберите автоопределение или обнаруженную модель.');return ok;});
note('The model choice is checked against the router hardware. It does not enable Auto or change network settings.','Модель сверяется с оборудованием роутера. Выбор не включает Auto и не меняет сеть.');
note('These defaults are saved on the router. The language and theme controls in Settings can override them in one browser. Language is previewed immediately. Theme, router defaults apply after the final save.','Эти значения сохраняются на роутере. Отдельные переключатели языка и темы в настройках могут переопределить их в одном браузере. Язык отображается сразу. Тема и настройки роутера применяются после общего сохранения.');
var languagePreview=select(bi('Default language','Язык по умолчанию'),draft.appearance,'language','appearance.language',[['en','English'],['ru','Русский']]);
languagePreview.addEventListener('change',function(){if(session.busy)return;capture();locale=draft.appearance.language==='ru'?'ru':'en';show();});
select(bi('Default theme','Тема по умолчанию'),draft.appearance,'theme','appearance.theme',[['system',bi('Follow system','Как в системе')],['light',bi('Light','Светлая')],['dark',bi('Dark','Тёмная')]]);
draft.appearance.design='b'; // One accepted design; language/theme remain configurable.
note('Reporting timezone: Europe/Berlin. Router WAN, Wi-Fi and VPN keys are edited on the router VPN/network pages.','Часовой пояс отчётов: Europe/Berlin. WAN, Wi-Fi и ключи VPN изменяются на страницах сети и VPN роутера.');
}else if(session.step===1){
note('Monitoring service on/off remains a separate action. These preferences do not start Auto, a speed test or an inactive VPN. Checkpoints write statistics to flash.','Включение службы мониторинга остаётся отдельным действием. Эти параметры не запускают Auto, тест скорости или неактивный VPN. Checkpoint записывает статистику во flash.');
number(bi('How often to check each VPN, seconds','Как часто проверять каждый VPN, секунд'),draft.monitor,'interval','monitor.interval','monitor.interval');
number(bi('Save statistics every, seconds','Сохранять статистику каждые, секунд'),draft.monitor,'checkpoint','monitor.checkpoint','monitor.checkpoint');
number(bi('Most VPNs checked per round','Максимум VPN за один раунд проверки'),draft.monitor,'probe_limit','monitor.probe_limit','onboarding.probe_limit');
number(bi('Live journal observations (1–2000)','Наблюдений в живом журнале (1–2000)'),draft.monitor,'live_log_limit','monitor.live_log_limit','monitor.live_log_limit');
number(bi('Detailed history, days (1–7)','Подробная история, дней (1–7)'),draft.monitor,'history_days','monitor.history_days','monitor.history_days');
note('Reducing retention removes old detail during normal cleanup. Increasing it cannot restore deleted observations; monthly and lifetime counters remain separate.','Уменьшение срока удаляет старые подробности при штатной очистке. Увеличение не возвращает удалённые наблюдения; месячные и общие счётчики хранятся отдельно.');
toggle(bi('Forecast mode: show whether Auto would switch now (nothing is switched)','Режим прогноза: показывать, переключил бы Auto сейчас (ничего не переключается)'),draft.monitor,'planning_enabled','monitor.planning_enabled');
note('Observe only: from fresh checks the monitor works out whether Auto would move to the reserve now and shows the answer (for example "A switch is recommended"); it never switches a channel and does not turn Auto on or off (the Lua monitor does not compute this forecast yet).','Только наблюдение: по свежим проверкам монитор вычисляет, перешёл бы Auto сейчас на резерв, и показывает ответ (например «Рекомендуется переключение»); сам канал не переключается, Auto эта галочка не включает и не выключает (Lua-монитор этот прогноз пока не считает).');
}else if(session.step===2){
note('Choose the roles of two configured VPN client tunnels, not arbitrary saved server profiles. Primary is preferred; reserve is a different client. Saving this step changes only Auto VPN settings and does not switch traffic.','Выберите роли двух настроенных VPN-клиентов, а не произвольные профили из каталога серверов. Основной — предпочтительный, резервный — другой клиент. Сохранение этого шага меняет только настройки Auto VPN и не переключает трафик.');
card.appendChild(E('details',{'data-onboarding-pair-help':'1'},[E('summary',{},bi('How this relates to the router VPN application','Как это связано с VPN-приложением роутера')),E('p',{},bi('On the supported MT3000 pair, one client is WireGuard and the other OpenVPN. Either can be primary. Create/edit profiles and assign a server to each client in the stock router VPN application; this selector does not change server addresses or VPN keys. Auto later starts/stops prepared tunnels and changes the selected traffic policy, with rollback on Stop.','В поддерживаемой паре MT3000 один клиент — WireGuard, другой — OpenVPN. Любой из них может быть основным. Профили и назначение сервера клиенту меняются в штатном VPN-приложении роутера; этот список не меняет адреса серверов и ключи VPN. Auto затем включает/выключает подготовленные туннели и выбирает политику трафика, с восстановлением при остановке.')),E('p',{},bi('Trial preferences do not run a trial or certify Auto. Configured does not mean connected or healthy.','Параметры теста не запускают тест и не подтверждают Auto. Настроен не означает подключён или исправен.'))]));
var vpnUrl=resolveRouterVpnUrl(window.location.href,window.HOMENSAI_PREVIEW_ROUTER_ORIGIN);
if(vpnUrl)card.appendChild(E('p',{},[E('a',{'href':vpnUrl,'target':'_blank','rel':'noopener noreferrer','data-onboarding-link':'router-vpn'},bi('Open router VPN settings ↗','Открыть настройки VPN роутера ↗')),bi(' · Add profiles there, then reload this page. Reloading discards this unsaved draft.',' · Добавьте профили там, затем обновите эту страницу. При обновлении несохранённый черновик будет удалён.')]));
var pairChannels=onboardingPairChannels(profiles,settings);
if(pairChannels.length<2)note('Fewer than two distinct configured clients were found. Saved server profiles alone are not enough. Assign profiles to clients in the stock VPN application or defer this pair. A configured client is not yet proof of connection or Auto readiness.','Найдено меньше двух разных настроенных клиентов. Одного наличия серверов в каталоге недостаточно. Назначьте профили клиентам в штатном VPN-приложении или отложите пару. Настроенный клиент ещё не означает подключение или готовность Auto.');
card.appendChild(E('p',{'data-onboarding-pair-count':'1'},bi('Configured client choices: ','Доступно настроенных клиентов: ')+pairChannels.length+' · '+bi('Saved profiles in catalog: ','Профилей в каталоге: ')+profiles.length));
var pairNote=E('p',{'role':'status'});card.appendChild(pairNote);
toggle(bi('Defer the VPN pair and turn off read-only planning','Отложить пару VPN и выключить планирование'),draft.system,'defer_pair','system.defer_pair',function(on){if(on)draft.monitor.planning_enabled=false;pairNote.textContent=on?bi('Pair deferred; planning will be off. Existing router profiles are retained.','Пара отложена; планирование будет выключено. Существующие профили роутера сохраняются.'):'';});
var placeholder=['',bi('Choose a configured VPN client','Выберите настроенный VPN-клиент')],choices=[placeholder].concat(pairChannels.map(function(p){return [p.id,onboardingPairChannelLabel(p)];}));
var sourceSelect=select(bi('Primary VPN client','Основной VPN-клиент'),draft.system,'source','system.source',choices);
var reserveChoices=choices.filter(function(o){return !o[0]||o[0]!==draft.system.source;});
var targetSelect=select(bi('Reserve VPN client','Резервный VPN-клиент'),draft.system,'target','system.target',reserveChoices);
sourceSelect.addEventListener('change',function(){
var keep=targetSelect.value;reserveChoices.splice(0,reserveChoices.length,placeholder);
pairChannels.forEach(function(p){if(p.id!==sourceSelect.value)reserveChoices.push([p.id,onboardingPairChannelLabel(p)]);});
while(targetSelect.firstChild)targetSelect.removeChild(targetSelect.firstChild);
reserveChoices.forEach(function(o){targetSelect.appendChild(E('option',{value:o[0]},o[1]));});
targetSelect.value=reserveChoices.some(function(o){return o[0]===keep;})?keep:'';draft.system.target=targetSelect.value;gate();
});
checks.push(function(){var ok=draft.system.defer_pair?draft.monitor.planning_enabled===false:!!draft.system.source&&draft.system.source!==draft.system.target&&pairChannels.some(function(p){return p.id===draft.system.source;})&&pairChannels.some(function(p){return p.id===draft.system.target;});pairNote.textContent=ok?'':bi('Choose two different configured clients, or defer the pair. A saved but unassigned server cannot be a channel in this pair.','Выберите два разных настроенных клиента или отложите пару. Сохранённый сервер, не назначенный клиенту, не является каналом этой пары.');return ok;});
checks=checks.slice(-1);
number(bi('Bounded trial duration, minutes','Длительность ограниченного теста, минут'),draft.system,'duration','system.duration','system.duration');
toggle(bi('Allow calls/sessions to reconnect during a later trial','Разрешить переподключение звонков/сессий при будущем тесте'),draft.system,'session_loss','system.session_loss');
}else if(session.step===3){
note('These names, groups and priorities are application metadata. They do not alter live VPN routes. Every installed profile is listed.','Эти названия, группы и приоритеты — метаданные приложения. Они не изменяют текущие маршруты VPN. Показаны все установленные профили.');
if(!draft.system.servers.length)note('No profiles yet. Metadata can be edited here after profiles are added on the router.','Профилей пока нет. Метаданные можно будет изменить здесь после добавления профилей на роутере.');
draft.system.servers.forEach(function(row,i){
card.appendChild(E('h3',{},row.profile));
text(bi('Display name','Название'),row,'name','servers.'+i+'.name','name');text(bi('Display group (not a VPN client)','Группа списка (не VPN-клиент)'),row,'channel','servers.'+i+'.channel','channel');
number(bi('Priority','Приоритет'),row,'priority','servers.'+i+'.priority','system.priority');toggle(bi('Monitor this profile','Наблюдать этот профиль'),row,'enabled','servers.'+i+'.enabled');
});
var metadataError=E('p',{'role':'alert'});card.appendChild(metadataError);checks.push(function(){var ok=(!draft.system.defer_pair?draft.system.servers.some(function(r){return r.profile===draft.system.source&&r.enabled;})&&draft.system.servers.some(function(r){return r.profile===draft.system.target&&r.enabled;}):true);metadataError.textContent=ok?'':bi('Both selected profiles must be enabled for monitoring. Go Back to defer or change the pair.','Оба выбранных профиля должны участвовать в мониторинге. Вернитесь назад, чтобы изменить или отложить пару.');return ok;});
}else if(session.step===4){
Object.keys(recoveryLabels).forEach(function(k){number(recoveryLabels[k],draft.recovery,k,'recovery.'+k,'recovery.'+k);});
select(bi('Return policy','Политика возврата'),draft.recovery,'return_policy','recovery.return_policy',[['hold_reserve',bi('Hold the working channel','Держать рабочий канал')],['healthy_primary',bi('Return to the primary when it is stable','Возвращаться на основной, когда он стабилен')],['priority_channel',bi('Priority channel — as fast as possible','Приоритетный канал — как можно быстрее')]]);
note('Changing recovery preferences may require a fresh LAN certification before Auto can be started separately.','После изменения правил восстановления может потребоваться новая проверка LAN перед отдельным запуском Auto.');
}else if(session.step===5){
note('Optional future speed tests consume traffic. Enabling these preferences does not run a test now.','Необязательные будущие тесты скорости расходуют трафик. Эти настройки не запускают тест сейчас.');
toggle(bi('Enable speed-test feature','Включить функцию тестов скорости'),draft.speed,'enabled','speed.enabled');toggle(bi('Allow automatic tests for new profiles','Разрешить автоматические тесты новых профилей'),draft.speed,'auto_new','speed.auto_new');
['budget_mib','duration','streams','daily_mib','busy_mbps'].forEach(function(k){number(speedLabels[k],draft.speed,k,'speed.'+k,'speed.'+k);});
var budgetError=E('p',{'role':'alert'});card.appendChild(budgetError);checks.push(function(){var ok=Number(draft.speed.budget_mib)<=Number(draft.speed.daily_mib);budgetError.textContent=ok?'':bi('The daily budget must cover at least one test.','Суточный лимит должен быть не меньше трафика на один тест.');return ok;});
}else if(session.step===6){
note('Telegram is optional. Keep existing settings to leave all saved reporting settings and the stored token unchanged. Tokens are never returned or included in the review.','Telegram необязателен. Сохраните существующие параметры, чтобы не менять отчёты и сохранённый токен. Токены не возвращаются и не включаются в обзор.');
var configure=toggle(bi('Configure Telegram in this save','Настроить Telegram при этом сохранении'),draft.telegram,'configure','telegram.configure',function(){capture();show();});
if(draft.telegram.configure){
toggle(bi('Enable Telegram reporting','Включить отчёты Telegram'),draft.telegram,'enabled','telegram.enabled');
text(bi('Bot token (blank keeps stored token)','Токен бота (пустое поле сохраняет токен)'),draft.telegram,'token','telegram.token','token',false);
var chat=input(draft.telegram,'chat','telegram.chat');card.appendChild(field(bi('Chat ID or @channel_name','Chat ID или @channel_name'),chat));
var telegramError=E('p',{'role':'alert'});card.appendChild(telegramError);checks.push(function(){var tg=draft.telegram,empty=!tg.enabled&&tg.chat===''&&tg.token==='',ok=empty||foolCheckText('chat',tg.chat).ok&&(!tg.enabled||tg.token!==''||settings.telegram_configured===true);telegramError.textContent=ok?'':bi('Enter a valid chat and a new or stored token for enabled reports. To skip setup, disable reports and leave both fields empty.','Для включённых отчётов укажите корректный чат и новый или сохранённый токен. Для пропуска выключите отчёты и оставьте оба поля пустыми.');return ok;});
number(bi('Report interval, minutes','Интервал отчётов, минут'),draft.telegram,'interval','telegram.interval','telegram.interval');
select(bi('Report schedule','Расписание отчётов'),draft.telegram,'schedule','telegram.schedule',[['interval',bi('At intervals','По интервалу')],['daily',bi('Daily','Ежедневно')]]);
number(bi('Daily report hour (Europe/Berlin)','Час ежедневного отчёта (Europe/Berlin)'),draft.telegram,'hour','telegram.hour','telegram.hour');
toggle(bi('Weekly summary','Недельная сводка'),draft.telegram,'weekly','telegram.weekly');toggle(bi('Monthly summary','Месячная сводка'),draft.telegram,'monthly','telegram.monthly');
toggle(bi('Brief in Russian','Кратко по-русски'),{on:draft.telegram.items[0]==='brief'},'on','telegram.brief',function(on){capture();draft.telegram.items=on?['brief']:TG_PRESETS.maximum.slice();captures=[];show();});
if(draft.telegram.items[0]!=='brief')TG_ITEMS.forEach(function(item){var ref={on:draft.telegram.items.indexOf(item[0])>=0};toggle(bi(item[1],item[2]),ref,'on','telegram.items.'+item[0],function(on){draft.telegram.items=draft.telegram.items.filter(function(id){return id!==item[0];});if(on)draft.telegram.items.push(item[0]);});captures.push(function(){draft.telegram.items=draft.telegram.items.filter(function(id){return id!==item[0];});if(ref.on)draft.telegram.items.push(item[0]);});});
card.appendChild(telegramTokenHelp());
}
}else{
note('Review every section. One save writes application preferences and the first-run completion marker together on the router. This does not start Auto; legal terms remain a separate decision.','Проверьте каждый раздел. Одно сохранение записывает параметры приложения и отметку первого запуска вместе на роутере. Это не запускает Auto; условия использования принимаются отдельно.');
function review(title,rows){card.appendChild(E('h3',{},title));card.appendChild(E('dl',{'style':'margin:0;overflow-wrap:anywhere'},rows.reduce(function(nodes,row){return nodes.concat([E('dt',{},row[0]),E('dd',{},String(row[1]))]);},[])));}
function yes(v){return v?bi('Yes','Да'):bi('No','Нет');}
review(headings[0],[[bi('Router model / detected','Модель роутера / обнаружено'),draft.appearance.router_model+' / '+(settings.detected_router_model||bi('Unknown','Не определён'))],[bi('Language / theme','Язык / тема'),draft.appearance.language+' / '+draft.appearance.theme],[bi('Reporting timezone','Часовой пояс отчётов'),'Europe/Berlin']]);
review(headings[1],[[bi('Probe / checkpoint (seconds) / profiles per round','Проверка / checkpoint (секунд) / профилей за раунд'),draft.monitor.interval+' / '+draft.monitor.checkpoint+' / '+draft.monitor.probe_limit],[bi('Live observations / detail days','Наблюдений в журнале / дней истории'),draft.monitor.live_log_limit+' / '+draft.monitor.history_days],[bi('Forecast mode (no switching)','Режим прогноза (без переключения)'),yes(draft.monitor.planning_enabled)]]);
review(headings[2],[[bi('Primary / reserve','Основной / резерв'),draft.system.defer_pair?bi('Deferred; planning off','Отложено; планирование выключено'):draft.system.source+' / '+draft.system.target],[bi('Trial minutes / sessions may reconnect','Тест, минут / сессии могут переподключаться'),draft.system.duration+' / '+yes(draft.system.session_loss)]]);
review(headings[3],draft.system.servers.map(function(s){return [s.profile,s.name+' / '+s.channel+' / '+s.priority+' / '+yes(s.enabled)];}));
review(headings[4],Object.keys(recoveryLabels).map(function(k){return [recoveryLabels[k],draft.recovery[k]];}).concat([[bi('Return policy','Политика возврата'),draft.recovery.return_policy==='healthy_primary'?bi('Return to the primary when it is stable','Возвращаться на основной, когда он стабилен'):draft.recovery.return_policy==='priority_channel'?bi('Priority channel — as fast as possible','Приоритетный канал — как можно быстрее'):bi('Hold the working channel','Держать рабочий канал')]]));
review(headings[5],Object.keys(speedLabels).map(function(k){return [speedLabels[k],typeof draft.speed[k]==='boolean'?yes(draft.speed[k]):draft.speed[k]];}));
review(headings[6],!draft.telegram.configure?[[bi('Telegram','Telegram'),bi('Keep all existing settings and token','Сохранить все существующие настройки и токен')]]:[[bi('Reports enabled','Отчёты включены'),yes(draft.telegram.enabled)],[bi('Destination','Получатель'),draft.telegram.chat||bi('Not configured','Не настроен')],[bi('Token','Токен'),draft.telegram.token?bi('New token entered (hidden)','Введён новый токен (скрыт)'):settings.telegram_configured?bi('Stored token retained (hidden)','Сохранённый токен остаётся (скрыт)'):bi('No new token','Новый токен не задан')],[bi('Interval (minutes) / schedule / daily hour','Интервал (минут) / расписание / час'),draft.telegram.interval+' / '+(draft.telegram.schedule==='daily'?bi('Daily','Ежедневно'):bi('At intervals','По интервалу'))+' / '+draft.telegram.hour],[bi('Weekly / monthly','Недельная / месячная'),yes(draft.telegram.weekly)+' / '+yes(draft.telegram.monthly)],[bi('Contents','Содержимое'),draft.telegram.items[0]==='brief'?bi('Brief in Russian','Кратко по-русски'):TG_ITEMS.filter(function(i){return draft.telegram.items.indexOf(i[0])>=0;}).map(function(i){return bi(i[1],i[2]);}).join(', ')||bi('None','Ничего')]]);
}
if(session.error)card.appendChild(E('p',{'role':'alert','data-onboarding-error':'1'},session.error));
var actions=[action('cancel',bi('Cancel — keep draft','Отмена — оставить черновик'),function(){if(session.busy)return;capture();if(firstRun){session.paused=true;show();}else ui.hideModal();})];
if(session.step)actions.push(action('back',bi('Back','Назад'),function(){if(session.busy)return;capture();session.step--;session.error='';show();}));
next=action(session.step===7?'save':'next',session.step===7?bi('Save all settings','Сохранить все настройки'):bi('Next','Далее'),function(){
if(session.busy||!valid())return;
if(session.step<7){session.step++;session.error='';show();return;}
session.busy=true;gate();actions.forEach(function(n){n.disabled=true;});
var payload=onboardingPayload(draft),request;
try{request=rpc.declare({object:'homensai-vpn',reject:true,method:'setup_onboarding',params:['system','monitor','recovery','speed','telegram','appearance'],expect:{}}).apply(null,payload);}catch(e){request=Promise.reject(e);}
return Promise.resolve(request).then(function(result){
if(result&&result.saved===true&&result.onboarding_complete===true&&result.onboarding_version===ONBOARDING_VERSION){
draft.telegram.token='';onboardingApplyAppearance(draft.appearance);ONBOARDING_SESSION=null;if(!firstRun)ui.hideModal();window.location.reload();return;
}
session.error=(result&&typeof result.code==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(result.code)?result.code:'ONBOARDING-SAVE-UNCONFIRMED')+' · '+bi('Settings were not confirmed. Your draft remains open. Review or refresh the current state before retrying.','Сохранение не подтверждено. Черновик остаётся открытым. Проверьте настройки или обновите текущее состояние перед повтором.');
}).catch(function(){session.error='ONBOARDING-SAVE-UNCONFIRMED · '+bi('No confirmation received. Your draft remains open; refresh to check the router before retrying.','Подтверждение не получено. Черновик остаётся открытым; обновите страницу, чтобы проверить состояние роутера перед повтором.');}).then(function(){session.busy=false;if(ONBOARDING_SESSION===session)show();});
});
actions.push(next);gate();actions.forEach(function(n){if(session.busy)n.disabled=true;});card.appendChild(E('div',{'class':'hv-wizard-actions','style':'display:flex;flex-wrap:wrap;gap:8px'},actions));
}
if(firstRun){
var dashboardUrl=new URL(window.location.href);dashboardUrl.searchParams.set('onboarding','defer');dashboardUrl.searchParams.set('lang',locale);dashboardUrl.searchParams.delete('setup_help');dashboardUrl.hash='overview';
card.appendChild(E('div',{'class':'hv-onboarding-skip','data-onboarding-skip':'1'},[
E('a',{'href':dashboardUrl.toString(),'target':'_blank','rel':'noopener noreferrer','class':'cbi-button hv-onboarding-recovery-link','data-onboarding-action':'open-dashboard','style':'white-space:normal;display:inline-block;max-width:100%;box-sizing:border-box'},bi('Open dashboard and recovery controls — setup remains incomplete','Открыть панель и средства восстановления — настройка не завершена')),
E('p',{},bi('Continue with the router’s existing settings and saved defaults. This button saves no draft, resets nothing and does not enable Auto. You can finish the eight steps here, or open Settings → All application settings later. The dashboard opens in a new tab and this draft stays here.','Перейти с текущими настройками роутера и сохранёнными значениями по умолчанию. Кнопка не сохраняет черновик, ничего не сбрасывает и не включает Auto. Вы можете пройти восемь шагов здесь либо позже открыть «Настройки → Все настройки приложения». Панель откроется в новой вкладке; черновик останется здесь.'))
]));
}
host.appendChild(card);host.appendChild(renderAttribution(status||{}));
var footer=E('footer',{'class':'hv-brand-footer'});window.HomenS.brandUi.renderFooter(footer,locale,'platform');host.appendChild(footer);
}
applyTheme(storedTheme());
if(firstRun){['style/css/tokens.css','style/css/fonts.css','style/css/author.css','ui312.css'].forEach(function(path){host.appendChild(E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/'+path)}));});}
var shell=firstRun?E('div',{},[]):host;
if(firstRun){while(host.firstChild)shell.appendChild(host.firstChild);shell.appendChild(host);}
show();return shell;
}
function openOnboardingSettings(inventory,status,requestedStep){
if(inventory.error){ui.addNotification(null,E('p',{},'RPC-INVENTORY-UNAVAILABLE'));return;}
if(ONBOARDING_SESSION&&ONBOARDING_SESSION.busy)return;
if(ONBOARDING_SESSION)ONBOARDING_SESSION.paused=false;
ui.showModal(bi('All application settings','Все настройки приложения'),[renderOnboarding(inventory,status,false,requestedStep)]);
}


var UI_BUILD='dashboard346',UI_AGENT='2.1.0-alpha13';
var HV_DETECTED_ROUTER_MODEL='unknown';
function routerModelLabel(){
return {mt6000:'GL.iNet GL-MT6000 · Flint 2',mt3000:'GL.iNet GL-MT3000 · Beryl AX'}[HV_DETECTED_ROUTER_MODEL]||'GL.iNet GL-MT6000 · Flint 2 / GL-MT3000 · Beryl AX';
}
function identityModel(status){
var agent=typeof status.version==='string'&&/^[0-9A-Za-z.+~_-]{1,48}$/.test(status.version)?status.version:null;
var pkg=typeof status.package==='string'&&/^[0-9A-Za-z.+~_-]{1,48}$/.test(status.package)?status.package:null;
var known=!status.rpc_error&&!!agent;
return {agent:agent,pkg:pkg,ui:UI_BUILD,uiAgent:UI_AGENT,
pageOld:known&&agent!==UI_AGENT,
packageMismatch:known&&!!pkg&&pkg.indexOf(agent)!==0};
}
function renderIdentityNotice(status){
var model=identityModel(status);
if(!model.pageOld&&!model.packageMismatch)return null;
var text=model.packageMismatch
?bi('The installed package ('+model.pkg+') and the running program ('+model.agent+') differ. The upgrade may be unfinished: reload the page and wait a minute, or see Help → “The page is old, empty or says the monitor is not running”.','Установленный пакет ('+model.pkg+') и работающая программа ('+model.agent+') различаются. Возможно, обновление не завершено: обновите страницу и подождите минуту или откройте «Помощь» → «Страница старая, пустая или пишет, что мониторинг не работает».')
:bi('This page belongs to version '+model.uiAgent+' but the router runs '+model.agent+'. Press Ctrl+F5 to reload the page. If it stays, sign out of LuCI and in again; then see Help.','Эта страница относится к версии '+model.uiAgent+', а на роутере работает '+model.agent+'. Нажмите Ctrl+F5, чтобы обновить страницу. Если не помогло, выйдите из LuCI и войдите снова; затем см. «Помощь».');
return E('p',{'class':'alert-message warning','role':'status'},text);
}
function identityLine(status){
var model=identityModel(status);
return bi('Version ','Версия ')+(model.agent||model.uiAgent);
}



function learnDone(){try{return window.localStorage.getItem('homensai-vpn-learn-done')==='1';}catch(e){return false;}}
function summaryTone(light){return light.lamp==='green'?'ok':(light.lamp==='yellow'||light.lamp==='orange')?'warn':light.lamp==='red'?'bad':'off';}
function startSteps(status,inventory,now){
var settings=(inventory||{}).settings||{},monitor=monitorLightModel(status,inventory,now,false),ready=autoReadiness(status,inventory,now),model=autoControlModel(status,now);
return [
{key:'terms',done:true,title:bi('Accept the terms','Принять условия'),hint:bi('Done on the first screen.','Сделано на первом экране.')},
{key:'learn',done:learnDone(),title:bi('Take the 5-minute training','Пройти обучение на 5 минут'),hint:bi('What the system is, how to use it and what to do if the internet is gone.','Что это за система, как ею пользоваться и что делать, если пропал интернет.'),href:'#learn',action:bi('Open training','Открыть обучение')},
{key:'monitor',done:monitor.key==='ok',title:bi('Monitoring is on','Мониторинг включён'),hint:bi('It starts by itself. Look at the Monitoring block at the top of this page: the lamp must be green. If it is not, press “Start monitoring” there.','Он запускается сам. Посмотрите на блок «Мониторинг» вверху этой страницы: лампа должна быть зелёной. Если нет, нажмите там «Запустить мониторинг».')},
{key:'profiles',done:!!(settings.setup_complete&&settings.plan_source&&settings.plan_target),title:bi('Choose the primary and the reserve VPN','Выбрать основной и резервный VPN'),hint:bi('Primary is your preferred everyday VPN. Reserve is a different saved VPN used when the primary fails. Open the pair fields directly, or Settings → All application settings → 3 · Existing VPNs.','Основной — предпочитаемый VPN для обычной работы. Резервный — другой сохранённый VPN на случай отказа основного. Кнопка откроет нужные поля; они также доступны: «Настройки → Все настройки приложения → 3 · Существующие VPN».'),href:'#settings',action:bi('Choose the VPN pair','Выбрать пару VPN')},
{key:'auto',done:!!model.on,title:bi('Check the VPNs and start Auto','Проверить VPN и включить Auto'),hint:ready.ready?bi('Everything is ready: press the Auto button below.','Всё готово: нажмите кнопку Auto ниже.'):bi('The list under the Auto button shows what is still missing. A separate LAN test checks a real client; it is not required for prepared-MT3000 router-probed IPv4 mode.','Список под кнопкой Auto показывает, чего ещё не хватает. Отдельный LAN-тест проверяет реального клиента; для проверки самого роутера на подготовленном MT3000 он не обязателен.')}
];
}
function renderSummary(status,inventory){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),rows=status.profiles||[],light=autoLightModel(status,inventory,now),tone=summaryTone(light),c=serverCounts(status,inventory,rows,now);
var headline=status.rpc_error?bi('No data from the router','Нет данных от роутера'):light.title;
var line=c.connected?(c.working+' / '+c.connected+' '+bi('VPNs work','VPN работают')):bi('No VPN is connected','Ни один VPN не подключён');
var steps=startSteps(status,inventory,now),open=steps.filter(function(s){return !s.done;}),next=open[0];
var hero=E('section',{'class':'hv-summary hv-summary-'+tone,'role':'status'},[
E('div',{'class':'hv-summary-mark','aria-hidden':'true'},tone==='ok'?'✓':tone==='warn'?'⇄':tone==='bad'?'!':'○'),
E('div',{'class':'hv-summary-text'},[E('small',{},bi('Right now','Прямо сейчас')),E('h2',{},headline),E('p',{},light.hint)]),
E('div',{'class':'hv-summary-count'},[E('strong',{},c.connected?String(c.working)+'/'+String(c.connected):'—'),E('span',{},line)])]);
var list=E('ol',{'class':'hv-start-list'},steps.map(function(s,i){
var current=next&&next.key===s.key;
return E('li',{'class':'hv-start-step hv-start-'+(s.done?'done':current?'next':'todo')},[E('span',{'class':'hv-start-mark','aria-hidden':'true'},s.done?'✓':String(i+1)),E('div',{},[E('strong',{},s.title),s.done?null:E('p',{},s.hint)].filter(Boolean)),(!s.done&&current&&s.href)?E('a',{'class':'cbi-button cbi-button-action','href':s.href},s.action):null].filter(Boolean));
}));
var guide=E('details',{'class':'hv-chart-card hv-start-card'+(open.length?'':' hv-start-complete'),'open':open.length?'open':null},[E('summary',{},open.length?bi('Getting started: ','Начало работы: ')+(steps.length-open.length)+' / '+steps.length:bi('Getting started: all steps done','Начало работы: все шаги выполнены')),list]);
return E('div',{'class':'hv-summary-wrap'},[hero]);
}

function metricInfo(label,value,detail,explain){
return E('details',{'class':'hv-metric hv-metric-info'},[E('summary',{},[E('span',{},label),E('strong',{},text(value)),E('small',{},detail)]),E('p',{'class':'hv-metric-explain'},explain)]);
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
var PLAN_FAILURE_CODES={
'GL-ADAPTER-UNVERIFIED':['UNSUPPORTED-BOARD','UNSUPPORTED-FIRMWARE','FIRMWARE-UNKNOWN','VENDOR-CODE-CHANGED','VENDOR-CODE-UNVERIFIED','VENDOR-APPLY-FAILED','POLICY-READ-FAILED'],
'WORKER-COORDINATION-UNVERIFIED':['VENDOR-WORKER-BUSY'],
'LAN-PATH-UNVERIFIED':['LAN-LAYOUT-UNSUPPORTED','CLIENT-CONFIRMATION-TIMEOUT','LAN-BASELINE-NOT-SOURCE'],
'DNS-POLICY-UNVERIFIED':['TARGET-HTTPS-DNS-FAILED'],
'KILLSWITCH-UNVERIFIED':['KILLSWITCH-NOT-ENABLED','DIRECT-WAN-FALLBACK'],
'IPV6-POLICY-UNVERIFIED':['IPV6-NOT-EXPLICITLY-DISABLED'],
'WATCHDOG-UNVERIFIED':['NFT-GUARD-UNAVAILABLE','LEASE-INTEGRITY-FAILED','LEASE-STORAGE-FAILED'],
'SCOPED-CONNTRACK-UNVERIFIED':[]
};
function pageKeyNow(){var p=document.querySelector('[data-hv-page]:not([hidden])');return p?p.getAttribute('data-hv-page'):null;}
function goToSection(tab,id){
var link=document.querySelector('[data-hv-tab="'+tab+'"]');if(link&&pageKeyNow()!==tab)link.click();
setTimeout(function(){var n=id&&document.getElementById(id);if(!n){window.scrollTo(0,0);return;}n.scrollIntoView({block:'start'});n.classList.add('hv-errflash');setTimeout(function(){n.classList.remove('hv-errflash');},3000);},160);
}
var errorReturn=null,errorBackButton=null,errorBackTimer=null;
var UI_RENDER_FAILED_AT=0;
function uiRenderFailed(error){
if(typeof console!=='undefined'&&console.error)console.error('UI-RENDER-FAILED',error);
if(Date.now()-UI_RENDER_FAILED_AT<60000)return;UI_RENDER_FAILED_AT=Date.now();
if(typeof ui!=='undefined'&&ui&&typeof ui.addNotification==='function')ui.addNotification(null,typeof autoCodeNotice==='function'?autoCodeNotice('UI-RENDER-FAILED'):E('p',{},'UI-RENDER-FAILED'));
}
var STATS_RESET_NAMES={latency:['latency chart and table','график и таблицу задержки'],auto:['switching charts and outage statistics','графики переключений и статистику сбоев'],traffic:['traffic chart and counters','график и счётчики трафика'],ranking:['speed tests and server ranking','тесты скорости и рейтинг серверов'],quality:['server quality statistics','статистику качества серверов'],speed:['speed test history','историю тестов скорости'],all:['all charts and statistics','все графики и статистику'],samples:['monitor check samples','выборки проверок мониторинга'],faults:['transition test history','историю тестов перехода']};
function statsResetError(code){
var node=typeof autoCodeNotice==='function'?autoCodeNotice(code):E('p',{},code);
if(typeof ui!=='undefined'&&ui&&typeof ui.showModal==='function')ui.showModal(bi('Reset did not complete','Сброс не выполнен'),[node,E('div',{'class':'right'},E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть')))]);
}
function statsResetRun(scope,button){
var call=rpc.declare({object:'homensai-vpn',method:'stats_reset',params:['scope'],expect:{}}),status=rpc.declare({object:'homensai-vpn',method:'status',expect:{}});
button.disabled=true;var label=button.textContent;button.textContent=bi('Resetting…','Сбрасываю…');
function done(){button.disabled=false;button.textContent=label;}
return Promise.resolve(call(scope)).then(function(result){
if(!result||result.queued!==true){done();statsResetError(result&&result.code||'STATS-RESET-FAILED');return;}
var deadline=Date.now()+45000;
function wait(){
return Promise.resolve(status()).then(function(s){
var r=s&&s.stats_reset;
if(r&&r.nonce===result.nonce){
done();
if(r.done!==true){statsResetError(r.code||'STATS-RESET-FAILED');return;}
if((scope==='auto'||scope==='all')&&typeof autoLivePoints!=='undefined')autoLivePoints=[];
if(typeof ui!=='undefined'&&ui&&typeof ui.addNotification==='function')ui.addNotification(null,E('p',{},bi('Reset done: the old data is archived on the router, measurements start again from zero.','Сброс выполнен: старые данные сохранены в архив на роутере, измерения начались заново.')),'info');
return;
}
if(Date.now()>deadline){done();statsResetError('STATS-RESET-UNCONFIRMED');return;}
return new Promise(function(resolve){setTimeout(resolve,3000);}).then(wait);
},function(){if(Date.now()>deadline){done();statsResetError('STATS-RESET-UNCONFIRMED');return;}return new Promise(function(resolve){setTimeout(resolve,3000);}).then(wait);});
}
return wait();
},function(){done();statsResetError('STATUS-REQUEST-FAILED');});
}
function statsResetButton(scope){
var name=STATS_RESET_NAMES[scope]||STATS_RESET_NAMES.all;
var button=E('button',{'type':'button','class':'cbi-button hv-stats-reset','data-stats-reset-button':scope,'click':function(event){
if(event&&event.preventDefault)event.preventDefault();
var self=event&&event.currentTarget||button;
if(typeof ui==='undefined'||!ui||typeof ui.showModal!=='function')return statsResetRun(scope,self);
ui.showModal(bi('Reset the chart?','Сбросить график?'),[
E('p',{},bi('This resets the ','Будет сброшено: ')+bi(name[0],name[1])+'. '+bi('The current data is first saved to an archive on the router (the last 10 resets are kept), then measurements start again from zero.','Текущие данные сначала сохраняются в архив на роутере (хранятся 10 последних сбросов), затем измерения начинаются заново с нуля.')),
E('div',{'class':'right'},[E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Cancel','Отмена')),' ',
E('button',{'type':'button','class':'cbi-button cbi-button-negative','click':function(){ui.hideModal();statsResetRun(scope,self);}},bi('Reset','Сбросить'))])]);
}},bi('Reset statistics','Сброс статистики'));
return button;
}
function attachStatsResets(root){
if(!root||typeof root.querySelectorAll!=='function')return 0;var added=0;
root.querySelectorAll('[data-stats-reset]').forEach(function(card){
if(card.querySelector('[data-stats-reset-button]'))return;
var row=E('div',{'class':'hv-stats-reset-row'},statsResetButton(card.getAttribute('data-stats-reset'))),h=card.firstElementChild;
if(h&&/^(H[2-4]|SUMMARY)$/.test(h.tagName)&&card.insertBefore)card.insertBefore(row,h.nextSibling);else card.appendChild(row);added++;
});
return added;
}
function overviewToAuto(){
var anchor=document.getElementById('hv-auto-vpn');if(!anchor)return false;
var card=anchor.closest?anchor.closest('.hv-auto-control')||anchor:anchor,bar=document.querySelector('header');
var offset=bar&&bar.getBoundingClientRect?Math.max(0,bar.getBoundingClientRect().bottom):0;
window.scrollTo(0,Math.max(0,card.getBoundingClientRect().top+(window.pageYOffset||0)-offset-12));return true;
}
var PAGE_BACK_STACK=[],PAGE_BACK_GOING=false,pageBackButton=null;
function pageBackRemember(page,y){
if(PAGE_BACK_GOING||typeof page!=='string'||!page)return;
var last=PAGE_BACK_STACK[PAGE_BACK_STACK.length-1];
if(last&&last.page===page)last.y=y;else PAGE_BACK_STACK.push({page:page,y:y});
if(PAGE_BACK_STACK.length>30)PAGE_BACK_STACK.shift();
}
function pageBackGo(){
var previous=PAGE_BACK_STACK.pop();
if(!previous){var home=document.querySelector('[data-hv-tab="overview"]');if(home&&typeof pageKeyNow==='function'&&pageKeyNow()!=='overview'){home.click();return true;}if(typeof overviewToAuto==='function')overviewToAuto();return false;}
var link=document.querySelector('[data-hv-tab="'+previous.page+'"]');if(!link){PAGE_BACK_STACK.push(previous);return false;}
PAGE_BACK_GOING=true;try{link.click();}finally{PAGE_BACK_GOING=false;}
setTimeout(function(){window.scrollTo(0,previous.y||0);},60);return true;
}
function pageBackPlace(root,page){
var host=typeof document!=='undefined'&&document.body?document.body:root&&root.querySelector('[data-hv-page="'+page+'"]');if(!host)return null;
if(!pageBackButton)pageBackButton=E('button',{'type':'button','class':'hv-back-float','click':function(){pageBackGo();}},bi('← Go back','← Вернуться назад'));
if(pageBackButton.parentNode!==host)host.appendChild(pageBackButton);
return pageBackButton;
}
function hideErrorBack(){errorReturn=null;if(errorBackButton)errorBackButton.setAttribute('hidden','');if(errorBackTimer){clearInterval(errorBackTimer);errorBackTimer=null;}}
function showErrorBack(){
if(!document.querySelector('.hv-app')||!errorReturn)return;
if(!errorBackButton||!errorBackButton.isConnected){errorBackButton=E('button',{'type':'button','class':'hv-errback-button','click':function(){
var r=errorReturn;hideErrorBack();if(!r||!r.tab)return;
var l=document.querySelector('[data-hv-tab="'+r.tab+'"]');if(l&&pageKeyNow()!==r.tab)l.click();
setTimeout(function(){window.scrollTo(0,r.y||0);},120);}},[E('span',{'aria-hidden':'true'},'←'),E('span',{},bi('Back to where you were','Вернуться назад'))]);document.body.appendChild(errorBackButton);}
errorBackButton.removeAttribute('hidden');
if(errorBackTimer)clearInterval(errorBackTimer);
errorBackTimer=setInterval(function(){if(pageKeyNow()!=='events')hideErrorBack();},700);
}
function showErrorCode(code){
if(pageKeyNow()&&pageKeyNow()!=='events')errorReturn={tab:pageKeyNow(),y:window.pageYOffset||0};
if(typeof ensureLazyPage==='function'&&!LAZY_HELP.api){LAZY_HELP.pendingCode=code;var lazyLink=document.querySelector('[data-hv-tab="events"]');if(lazyLink)lazyLink.click();return ensureLazyPage('events').then(function(){lazyHelpDeepLink('events');});}
if(!errorReturn&&pageKeyNow())errorReturn={tab:pageKeyNow(),y:window.pageYOffset||0};
var link=document.querySelector('[data-hv-tab="events"]');if(link&&pageKeyNow()!=='events')link.click();
setTimeout(showErrorBack,300);
setTimeout(function(){
var key=Object.prototype.hasOwnProperty.call(ERROR_GROUP_OF,code)?code:((typeof errorFamilyOf==='function'&&errorFamilyOf(code))?errorFamilyOf(code)[0]+'*':code);
if(!/^[A-Z][A-Z0-9*-]{1,95}$/.test(key))return;
if(typeof ERROR_TABLE_STATE!=='undefined'){ERROR_TABLE_STATE.selected=key;persistErrorTableState();}
var search=errorTable&&errorTable.querySelector('input[type="search"]');
if(search){search.value=key;search.dispatchEvent(new Event('input',{bubbles:true}));}
var row=document.querySelector('[data-error-code="'+key+'"]');if(!row)return;
var fix=row.nextElementSibling;if(fix&&fix.classList&&fix.classList.contains('hv-errfix')&&fix.hidden){var b=row.querySelector('button');if(b)b.click();}
document.querySelectorAll('.hv-err-selected').forEach(function(old){old.classList.remove('hv-err-selected');});row.classList.add('hv-err-selected');row.scrollIntoView({block:'center'});
},150);
}

function ownGet(map,key){return typeof key==='string'&&Object.prototype.hasOwnProperty.call(map,key)?map[key]:undefined;}
function safeCode(code){return typeof code==='string'&&/^[A-Z][A-Z0-9-]{1,95}$/.test(code);}
function errorCodeLink(code){return E('a',{'href':'#events','class':'hv-errlink','click':function(ev){ev.preventDefault();showErrorCode(code);}},code);}

var START_DONE_KEY='homensai-vpn-start-done',SETUP_STATE_KEY='homensai-vpn-setup-state';
var SIDEBAR_SETUP_ORDER=['start','readiness','overview','channels','settings','help','learn'],SIDEBAR_WORK_ORDER=['overview','channels','settings','help','learn','readiness','start'];
function systemSetUp(status,inventory,now){
var s=(inventory||{}).settings||{},ac=status.auto_control||{},h=status.native_history||{};
if((inventory||{}).error||!(s.setup_complete&&s.plan_source&&s.plan_target))return false;
return ac.requested==='on'||ac.requested_at>0||h.retained_events>0||typeof autoControlModel==='function'&&autoControlModel(status,now).on;
}
function sidebarSetUp(status,inventory){
var done;
if(!status||status.rpc_error||(inventory||{}).error){try{done=window.localStorage.getItem(SETUP_STATE_KEY)==='work';}catch(e){done=false;}return done;}
done=systemSetUp(status,inventory,typeof statusNow==='function'?statusNow(status):Date.now()/1000);
try{window.localStorage.setItem(SETUP_STATE_KEY,done?'work':'setup');}catch(e){}
return done;
}
function sidebarOrder(status,inventory){return sidebarSetUp(status,inventory)?SIDEBAR_WORK_ORDER:SIDEBAR_SETUP_ORDER;}
function applySidebarOrder(root,order){
var nav=root&&root.querySelector('#hv-expanded-nav');if(!nav)return;
var links=Array.prototype.filter.call(nav.children,function(n){return n.getAttribute('data-hv-tab');});
nav.setAttribute('data-hv-order',order[0]==='overview'?'work':'setup');
if(links.map(function(n){return n.getAttribute('data-hv-tab');}).join()===order.filter(function(k){return links.some(function(n){return n.getAttribute('data-hv-tab')===k;});}).join())return;
var before=links.length?links[links.length-1].nextSibling:null;
order.forEach(function(key){var link=links.filter(function(n){return n.getAttribute('data-hv-tab')===key;})[0];if(link)nav.insertBefore(link,before);});
}
function startAllDone(steps){return steps.every(function(s){return s.done;});}
function startLanding(status,inventory){return sidebarSetUp(status,inventory)?'overview':'start';}
function renderStartPage(status,inventory){
var steps=startSteps(status,inventory,(typeof statusNow==='function'?statusNow(status):Date.now()/1000)),open=steps.filter(function(s){return !s.done;}),next=open[0];
if(!open.length){try{window.localStorage.setItem(START_DONE_KEY,'1');}catch(e){}}
var targets={learn:['#learn',bi('Open training','Открыть обучение')],monitor:['#overview',bi('Open the Overview','Открыть «Обзор»')],profiles:['#settings',bi('Choose the VPN pair','Выбрать пару VPN')],auto:['#overview',bi('Open the Overview','Открыть «Обзор»')]};
var list=E('ol',{'class':'hv-start-list hv-start-page-list'},steps.map(function(s,i){
var current=next&&next.key===s.key,target=targets[s.key];
return E('li',{'class':'hv-start-step hv-start-'+(s.done?'done':current?'next':'todo')},[
E('span',{'class':'hv-start-mark','aria-hidden':'true'},s.done?'✓':String(i+1)),
E('div',{},[E('strong',{},s.title),E('p',{},s.done?bi('Done.','Готово.'):s.hint)]),
(!s.done&&target)?E('a',{'class':'cbi-button'+(current?' cbi-button-action':''),'href':target[0],'click':s.key==='profiles'?function(ev){ev.preventDefault();openOnboardingSettings(inventory,status,'system');}:null},target[1]):E('span',{'class':'hv-visually-hidden'},s.done?bi('done','выполнено'):bi('not done','не выполнено'))]);
}));
return E('section',{'class':'hv-chart-card hv-start-page'},[
E('h3',{},open.length?bi('Step ','Шаг ')+(steps.indexOf(next)+1)+bi(' of ',' из ')+steps.length:bi('All steps are done','Все шаги выполнены')),
E('p',{},open.length?bi('The simplified interface is available whenever Auto is on, even if steps remain here. If Auto cannot start, complete system setup.','Упрощённый интерфейс доступен всегда, когда включён Auto, даже если здесь остались незавершённые шаги. Если Auto не включается, завершите настройку системы.'):bi('Use the simplified interface whenever Auto is on, or continue in the full Overview.','При включённом Auto можно перейти в упрощённый интерфейс или продолжить работу в полном «Обзоре».')),
list,
E('p',{},E('a',{'class':'cbi-button'+(open.length?'':' cbi-button-action'),'href':'#overview'},bi('Go to the Overview','Перейти на «Обзор»')))]);
}

function applyTheme(mode){
var root=document.documentElement;
if(mode==='light'||mode==='dark')root.setAttribute('data-theme',mode);else root.removeAttribute('data-theme');
}
function storedTheme(){var fallback=typeof HV_ROUTER_DISPLAY!=='undefined'&&HV_ROUTER_DISPLAY&&HV_ROUTER_DISPLAY.theme;fallback=fallback==='light'||fallback==='dark'?fallback:'system';try{var v=window.localStorage.getItem('homensai-vpn-theme');return v==='light'||v==='dark'||v==='system'?v:fallback;}catch(e){return fallback;}}
function renderThemeSelect(){
var mode=storedTheme();applyTheme(mode);
var select=E('select',{'aria-label':bi('Colour theme','Цветовая тема'),'change':function(){var v=select.value;try{window.localStorage.setItem('homensai-vpn-theme',v);}catch(e){}applyTheme(v);}},[
E('option',{'value':'system'},bi('Theme: system','Тема: как в системе')),E('option',{'value':'light'},bi('Theme: light','Тема: светлая')),E('option',{'value':'dark'},bi('Theme: dark','Тема: тёмная'))]);
select.value=mode;
return select;
}





var HV_DESIGNS=[
{key:'a',name:['A · Control room','A · Пульт'],
about:['Sections as tabs across the top, full width for the content. Status, failover path and servers stay where they are now.','Разделы вкладками сверху, вся ширина отдана содержимому. Статус, путь переключения и серверы на привычных местах.'],
suits:['Everyone who prefers the full control-room layout.','Всем, кто предпочитает полный вид пульта.']},
{key:'b',name:['B · Calm','B · Спокойный'],
about:['Larger text and more space. Administrator sections are hidden behind “Advanced”; on a phone the sections sit at the bottom of the screen.','Крупнее текст и больше воздуха. Разделы для администратора спрятаны за «Расширенные настройки»; на телефоне разделы внизу экрана.'],
suits:['The default. People who only want to know that the internet works, and phone users.','Вариант по умолчанию. Тем, кому важно только знать, что интернет работает, и для телефона.']},
{key:'c',name:['C · Instrument panel','C · Приборная панель'],
about:['A narrow icon column, compact cards, numbers and tables in a monospaced font. All sections, including administrator ones, are always visible.','Узкая колонка иконок, компактные карточки, цифры и таблицы моноширинным шрифтом. Все разделы, включая администраторские, видны всегда.'],
suits:['The owner and testers: diagnostics, error codes, router tests.','Владельцу и тестировщикам: диагностика, коды ошибок, тесты на роутере.']}
];
var HV_DESIGN_KEY='homensai-vpn-design';
function validDesign(key){return HV_DESIGNS.some(function(d){return d.key===key;});}
function storedDesign(){var fallback=typeof HV_ROUTER_DISPLAY!=='undefined'&&HV_ROUTER_DISPLAY&&HV_ROUTER_DISPLAY.design;fallback=validDesign(fallback)?fallback:'b';try{var v=window.localStorage.getItem(HV_DESIGN_KEY);return validDesign(v)?v:fallback;}catch(e){return fallback;}}
var HV_DESIGN_NOW=null;
function currentDesign(){return validDesign(HV_DESIGN_NOW)?HV_DESIGN_NOW:storedDesign();}
function saveDesign(key){if(!validDesign(key))return false;HV_DESIGN_NOW=key;try{window.localStorage.setItem(HV_DESIGN_KEY,key);return true;}catch(e){return false;}}
function applyDesign(root,key){if(!root)return;root.setAttribute('data-hv-design',validDesign(key)?key:'b');}
function renderDesignPicker(getRoot,onApplied){
var current=currentDesign(),note=E('p',{'class':'hv-design-note','role':'status','aria-live':'polite'},'');
var options=HV_DESIGNS.map(function(d){
var input=E('input',{'type':'radio','name':'hv-design','value':d.key,'id':'hv-design-'+d.key,'checked':d.key===current?'':null,'change':function(){
var stored=saveDesign(d.key);applyDesign(getRoot(),d.key);if(onApplied)onApplied(d.key);
note.textContent=stored?bi(d.name[0]+' is on. It opens again next time in this browser.',d.name[1]+' включён. Он откроется и в следующий раз в этом браузере.'):bi(d.name[0]+' is on for now. This browser does not allow saving it, so it resets after a reload.',d.name[1]+' включён сейчас. Этот браузер не разрешает его сохранить, после перезагрузки он сбросится.');
}});
input.checked=d.key===current;
return E('label',{'class':'hv-design-option','for':'hv-design-'+d.key},[
input,
E('span',{'class':'hv-design-preview hv-design-preview-'+d.key,'aria-hidden':'true'},[E('i'),E('i'),E('i'),E('i')]),
E('strong',{},bi(d.name[0],d.name[1])),
E('span',{'class':'hv-design-about'},bi(d.about[0],d.about[1])),
E('span',{'class':'hv-design-suits'},[E('b',{},bi('Suits: ','Подходит: ')),bi(d.suits[0],d.suits[1])])
]);
});
return E('section',{'class':'hv-chart-card hv-design-card'},[
E('h3',{},bi('Page design','Оформление страницы')),
E('p',{},bi('Choose how this page looks. The data and the buttons are the same in every design. The choice is kept in this browser and opens every time you come back.','Выберите, как выглядит эта страница. Данные и кнопки одинаковые во всех вариантах. Выбор хранится в этом браузере и открывается при каждом входе.')),
E('div',{'class':'hv-design-options','role':'radiogroup','aria-label':bi('Page design','Оформление страницы')},options),
note
]);
}

function installModalStyle(){
if(typeof ui==='undefined'||!ui||ui.__hvModalStyle||typeof ui.showModal!=='function')return;
var original=ui.showModal;ui.__hvModalStyle=true;
ui.showModal=function(){
var node=original.apply(ui,arguments);
try{var dialog=node&&node.classList?node:document.querySelector('#modal_overlay .modal')||document.getElementById('qa-modal');if(dialog){dialog.classList.add('hv-app','hv-modal');dialog.setAttribute('data-hv-design',currentDesign());}}catch(e){}
return node;
};
}

function installTopButton(root){
var button=E('button',{'type':'button','class':'hv-top-button','hidden':'','aria-label':bi('Back to top','Наверх'),'click':function(){
try{window.scrollTo({top:0,behavior:window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}catch(e){window.scrollTo(0,0);}
try{if(document.scrollingElement)document.scrollingElement.scrollTop=0;}catch(e){}
}},[E('span',{'aria-hidden':'true'},'↑'),E('span',{'class':'hv-top-label'},bi('Top','Вверх'))]);
Array.prototype.slice.call(document.querySelectorAll('.hv-top-button')).forEach(function(old){if(old.parentNode)old.parentNode.removeChild(old);});
document.body.appendChild(button);  /* on the body: an ancestor with a transform would otherwise become the containing block of a fixed button */
function update(){
if(!root.isConnected){button.setAttribute('hidden','');return;}  /* not attached yet (or gone): stay hidden, keep listening */
var y=window.pageYOffset||(document.scrollingElement&&document.scrollingElement.scrollTop)||0;
if(y>240)button.removeAttribute('hidden');else button.setAttribute('hidden','');
}
window.addEventListener('scroll',update,{passive:true});update();
return button;
}

var HV_STYLE_VERSION='HomenS.AI Style 1.14.3';
function renderAttribution(status){
return E('div',{'class':'hv-attribution','data-hv-attribution':'1','aria-label':bi('About this program','О программе')},[
E('strong',{},['HomenS',E('span',{'class':'ai'},'.AI'),' Auto VPN']),
E('span',{},routerModelLabel()),
E('a',{'href':'https://homensai.com','target':'_blank','rel':'noopener noreferrer'},bi('Developer · Serhii Khomenko','Разработчик · Serhii Khomenko')),
E('span',{'class':'hv-attribution-version'},identityLine(status||{})),
attributionVersionWarning(status)
].filter(Boolean));
}
function attributionVersionWarning(status){
var model=identityModel(status||{});
if(!model.pageOld&&!model.packageMismatch)return null;
return E('span',{'class':'hv-attribution-warn'},[helpLink('stale',bi('Page and router versions differ: press Ctrl+F5 (details)','Версии страницы и роутера различаются: нажмите Ctrl+F5 (подробнее)'))]);
}

function refreshAttribution(status){
var root=typeof document!=='undefined'&&typeof document.querySelector==='function'?document.querySelector('[data-hv-attribution]'):null;if(!root)return;
var version=root.querySelector('.hv-attribution-version');if(version)version.textContent=identityLine(status||{});
var old=root.querySelector('.hv-attribution-warn'),warning=attributionVersionWarning(status);
if(old&&!warning)old.parentNode.removeChild(old);else if(!old&&warning)root.appendChild(warning);
}


var DV_STATE_TEXT={
'APPLYING':['Switching to the reserve','Переключение на резерв'],'WAIT-CLIENT':['Waiting for a LAN computer to confirm','Ожидание подтверждения с компьютера в сети'],
'COMMITTED':['Reserve confirmed','Резерв подтверждён'],'ROLLED-BACK':['Rolled back to the previous route','Откат на прежний маршрут'],
'ARMED':['Ready to switch','Готов к переключению'],'STOPPED':['Auto stopped','Auto остановлен'],'OBSERVING':['Watching the primary','Слежу за основным'],
'BLOCKED':['Switch blocked','Переключение заблокировано'],'RESTORING':['Returning to the previous route','Возврат на прежний маршрут'],
'DEGRADED-ON-RESERVE':['The reserve is failing too','Резерв тоже не работает'],'DISABLED':['Auto disabled','Auto выключен'],'EXPIRED':['Test window ended','Окно теста закончилось']
};
function dvStateText(state){var t=ownGet(DV_STATE_TEXT,state);return t?bi(t[0],t[1]):String(state==null?'—':state);}
function dvLocale(){return locale==='ru'?'ru-RU':'en-GB';}
function dvClock(time,seconds){return Number.isFinite(time)?new Date(time*1000).toLocaleTimeString(dvLocale(),seconds?{timeZone:'Europe/Berlin',hour:'2-digit',minute:'2-digit',second:'2-digit'}:{timeZone:'Europe/Berlin',hour:'2-digit',minute:'2-digit'}):'—';}
function dvDay(time){if(!Number.isFinite(time))return '';var d=new Date(time*1000),n=new Date(),f=function(x){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin'}).format(x);};return f(d)===f(n)?bi('today','сегодня'):new Intl.DateTimeFormat(dvLocale(),{timeZone:'Europe/Berlin',day:'2-digit',month:'2-digit'}).format(d);}
function dvProfile(rows,id){return rows.filter(function(p){return p.id===id;})[0]||null;}
function dvShortName(rows,id){var p=dvProfile(rows,id);return p?(countryName(p)||customName(p)||protocolLabel(p)):'—';}
function dvSvg(name,attrs){var n=document.createElementNS('http://www.w3.org/2000/svg',name);Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,attrs[k]);});return n;}
function dvSeries(status,id,count){var points=websiteSamples(status).filter(function(s){return s.id===id;}).slice(-count);return points.some(function(s,i){return i&&s.time-points[i-1].time>90;})?[]:points.map(function(s){return s.rtt_ms;});}
function dvSpark(values){
var svg=dvSvg('svg',{'class':'hv-dv-spark','viewBox':'0 0 110 28','role':'img','aria-label':bi('Recent response times','Последние времена ответа')});
if(values.length<2){svg.appendChild(dvSvg('line',{x1:4,x2:106,y1:14,y2:14,stroke:'var(--dv-line)','stroke-dasharray':'3 4'}));return svg;}
var lo=Math.min.apply(null,values),hi=Math.max.apply(null,values);if(hi-lo<10){var mid=(hi+lo)/2;lo=mid-5;hi=mid+5;}
var pts=values.map(function(v,i){return [4+i*102/(values.length-1),25-(v-lo)/(hi-lo)*22];});
var d=pts.map(function(p,i){return (i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1);}).join(' ');
svg.appendChild(dvSvg('path',{d:d+' L'+pts[pts.length-1][0].toFixed(1)+' 28 L4 28 Z',fill:'var(--dv-accent)',opacity:'.12'}));
svg.appendChild(dvSvg('path',{d:d,fill:'none',stroke:'var(--dv-accent)','stroke-width':'1.6','stroke-linejoin':'round'}));
var e=pts[pts.length-1];svg.appendChild(dvSvg('circle',{cx:e[0].toFixed(1),cy:e[1].toFixed(1),r:'2.6',fill:'var(--dv-accent)'}));
return svg;
}
function dvRank(status){return websiteQuality(status);}
function dvConfidence(n){return n>=100?bi('good','высокая'):n>=20?bi('fair','средняя'):n>0?bi('low','низкая'):bi('none','нет');}
function dvPercent(r){return r&&r.n?(100*r.good/r.n):null;}
function dvPercentText(value){return value==null?'—':(value>=99.95?'100':value.toFixed(1))+'%';}
function dvEvents(status,rows,limit){
return ((status.native_history||{}).events||[]).slice().sort(function(a,b){return b.time-a.time;}).slice(0,limit).map(function(e){
var t=savedTransition(e),from=t.present?t.changed&&!t.reapply&&t.from:null,to=t.present?t.changed&&!t.reapply&&t.to:null;
var route=t.present?(from&&to?': '+dvShortName(rows,e[from])+' → '+dvShortName(rows,e[to]):''):(e.source&&e.target?': '+dvShortName(rows,e.source)+' → '+dvShortName(rows,e.target):'');
return {time:e.time,text:dvStateText(e.state)+(e.trial?' ('+bi('trial','тест')+')':'')+route,codes:(e.codes||[]).slice(0,3)};
});
}
function dvLamp(profile,now){var h=profileHealth(profile,now);return E('span',{'class':'hv-server-lamp hv-lamp-'+h.state,'role':'img','aria-label':h.label,'title':h.label});}
function dvChannelUse(profile,m,status){
var h=profileHealth(profile,m.now),settings=m.settings||{},primary=m.primary&&m.primary.id===profile.id||settings.plan_source===profile.id||settings.plan_source_tunnel&&settings.plan_source_tunnel===profile.vendor_tunnel_id;
var reserve=m.reserve&&m.reserve.id===profile.id||settings.plan_target===profile.id||settings.plan_target_tunnel&&settings.plan_target_tunnel===profile.vendor_tunnel_id;
var role=primary?bi('Primary channel','Основной канал'):reserve?bi('Reserve channel','Резервный канал'):bi('Other VPN','Другой VPN');
var result={role:role,label:h.label,kind:'grey',state:'unknown'};
var lampRole=typeof channelLampTone==='function'&&typeof manualChannelTone==='function'&&typeof manualConfirmedPath==='function'&&m.inventory?channelLampRole(status,m.inventory,profile):null;
if(lampRole){
var tone=channelLampTone(status,m.inventory,lampRole,m.now,m.light);
result.kind=tone.color;result.label=tone.text;result.state={green:'selected',yellow:'standby',red:'failed',grey:'waiting'}[tone.color]||'waiting';
if(tone.color==='yellow')result.badgeLabel=tone.text;
return result;
}
if(status.rpc_error||status.error||!observationFresh(status,m.now)){result.kind='red';result.state='failed';result.kind='grey';result.state='waiting';result.label=status.rpc_error?bi('No answer from the router','Нет ответа от роутера'):bi('Router data is old','Данные роутера устарели');result.code=status.rpc_error?'STATUS-REQUEST-FAILED':'MONITOR-DATA-STALE';return result;}
var pending=typeof manualOperationModel==='function'?manualOperationModel(status,m.now):null;
if(pending&&pending.busy&&(primary||reserve)){result.kind='grey';result.state='switching';result.label=pending.uncertain?bi('Request not confirmed','Запрос не подтверждён'):bi('Switching, waiting for the router','Переключение, ждём роутер');return result;}
var rel=typeof channelReliability==='function'&&profile.interface&&profile.code!=='VPN-001'?channelReliability(profile,status,m.now):null;
if(h.state==='failed'){
result.kind='red';result.state='failed';
if(rel&&rel.unreliable){result.label=bi('Reliability problem: ','Проблема с надёжностью: ')+reliabilityText(rel);result.code='CHANNEL-UNRELIABLE';result.reliability=rel;}
return result;
}
if(h.state==='inactive'){result.label=bi('Off','Отключён');result.kind='red';result.state='off';return result;}
if(h.state==='checking'){result.kind='grey';result.state='checking';result.label=bi('Waiting for the router\'s answer','Ждём ответа роутера');return result;}
var route=channelPathSelection(status,m.now,m.primary&&m.primary.id||settings.plan_source,m.reserve&&m.reserve.id||settings.plan_target);
if(route.authoritative&&!route.selected&&!route.moving&&route.code){result.kind='grey';result.state='waiting';result.label=bi('Traffic selection is not verified','Выбор канала трафика не подтверждён');result.code=route.code;return result;}
var ns=status.native_failover||{};
if(['ARMED','APPLYING','WAIT-CLIENT','RESTORING'].indexOf(ns.state)>=0&&Number.isFinite(ns.time)&&m.now-ns.time>=0&&m.now-ns.time<=30){result.kind='grey';result.state='switching';result.label=bi('Switching, waiting for the router','Переключение, ждём роутер');return result;}
var autoRuns=!m.light||typeof autoWorking!=='function'||autoWorking(m.light);
if(h.state==='healthy'&&!autoRuns){result.kind='yellow';result.state='ready';result.label=m.settings&&profile.id!==m.settings.plan_source&&profile.id!==m.settings.plan_target?bi('Other VPN: works, Auto does not use it','Другой VPN: работает, Auto его не использует'):channelAliveText(m.settings&&profile.id===m.settings.plan_target?'reserve':'primary',status,m.now);}
else if(h.state==='healthy'){
if(m.selected===profile.id){result.kind='green';result.state='selected';result.label=bi('Working','Работает');}
else if(m.selected){result.kind='yellow';result.state='standby';result.label=m.settings&&profile.id!==m.settings.plan_source&&profile.id!==m.settings.plan_target?bi('Other VPN: works, Auto does not use it','Другой VPN: работает, Auto его не использует'):channelAliveText(m.settings&&profile.id===m.settings.plan_source?'primary':'reserve',status,m.now);}
else{result.kind='grey';result.state='waiting';result.label=bi('Waiting for the router\'s answer which channel carries traffic','Ждём ответа роутера, какой канал несёт трафик');}
}
if(h.state==='unknown'){result.kind='grey';result.state='waiting';result.label=bi('Waiting for the router\'s answer','Ждём ответа роутера');}
if(h.state==='healthy'&&rel&&rel.unreliable){result.kind='yellow';result.label=bi('Works, but reliability problem: ','Работает, но проблема с надёжностью: ')+reliabilityText(rel);result.code='CHANNEL-UNRELIABLE';result.reliability=rel;}
if((result.state==='ready'||result.state==='standby')&&!result.reliability)result.badgeLabel=primary||reserve?result.label:bi('Works; Auto does not use it','Работает; Auto его не использует');
return result;
}
function dvChannelLamp(use){return E('span',{'class':'hv-check-lamp hv-check-'+use.kind,'role':'img','aria-label':use.label,'title':use.label});}
function channelDisplayUse(profile,status,inventory){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),settings=(inventory||{}).settings||{},m={now:now,settings:settings,inventory:inventory||{},
primary:vendorDisplayMember(status,inventory,'source',now),reserve:vendorDisplayMember(status,inventory,'target',now),selected:vendorDisplaySelected(status,inventory,now),
light:typeof autoLightModel==='function'?autoLightModel(status,inventory,now):null};
return dvChannelUse(profile,m,status);
}
function renderChannelHeader(profile,status,inventory){
var use=channelDisplayUse(profile,status,inventory);
return E('div',{'class':'hv-server-top'},[E('div',{'class':'hv-channel-heading'},[dvChannelLamp(use),E('div',{'class':'hv-channel-heading-text'},[E('strong',{'class':'hv-protocol'},use.role),E('span',{'class':'hv-channel-protocol'},protocolLabel(profile))])]),
E('span',{'class':'hv-route-badge hv-route-'+use.kind+(use.reliability||String(use.badgeLabel||use.label).length>24?' hv-route-badge-long':''),'data-route-state':use.state},(use.badgeLabel||use.label)+(safeCode(use.code)?' · '+use.code:safeCode(profile.code)?' · '+profile.code:'')),
typeof renderChannelPing==='function'?renderChannelPing(profile,status,typeof statusNow==='function'?statusNow(status):Date.now()/1000):null,
E('span',{'class':'hv-profile-detail'},(use.code==='STATUS-REQUEST-FAILED'||use.code==='MONITOR-DATA-STALE')?bi('The page shows nothing as working until the router answers again. Reload the page (Ctrl+F5); if it repeats, check Monitoring in Settings.','Пока роутер не ответит, страница ничего не считает рабочим. Обновите страницу (Ctrl+F5); если повторяется, проверьте мониторинг в «Настройках».'):(profile.interface?bi('VPN server connection: established','Соединение с VPN-сервером: установлено'):bi('VPN server connection: none','Соединение с VPN-сервером: нет'))+' · '+(use.state==='selected'?bi('your internet goes through this channel','ваш интернет идёт через этот канал'):use.state==='standby'?bi('spare channel, your internet does not use it now','запасной канал, ваш интернет сейчас через него не идёт'):use.state==='failed'?bi('router checks fail: internet through this channel does not work','проверки роутера не проходят: интернет через этот канал не работает'):use.state==='switching'?bi('the route is being switched','маршрут переключается'):use.state==='ready'?bi('internet works through it; it takes over as soon as Auto is on','интернет через него работает; включится в работу, как только вы включите Auto'):profileHealth(profile,typeof statusNow==='function'?statusNow(status):Date.now()/1000).state==='healthy'?bi('router checks pass','проверки роутера проходят'):bi('waiting for the router check','ждём проверку роутера')))]);
}
function dvCodes(codes){codes=codes.filter(safeCode);return codes.length?E('code',{'class':'hv-dv-code'},codes.join(' · ')):null;}
function dvModel(status,inventory,rows,month){
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),settings=(inventory||{}).settings||{},light=autoLightModel(status,inventory,now),counts=serverCounts(status,inventory,rows,now);
var selected=typeof vendorDisplaySelected==='function'?vendorDisplaySelected(status,inventory,now):selectedProfile(status,now),selectedRow=dvProfile(rows,selected),primary=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'source',now):dvProfile(rows,settings.plan_source),reserve=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,'target',now):dvProfile(rows,settings.plan_target);
var active=rows.filter(function(p){return p.interface;}),good=0,total=0;
var rank=dvRank(status);active.forEach(function(p){var r=rank[p.id];if(r){good+=r.good;total+=r.n;}});
var tone,headline;
if(status.rpc_error){tone='bad';headline=bi('No data from the router','Нет данных от роутера');}
else if(!counts.connected){tone='off';headline=bi('No VPN is connected','Ни один VPN не подключён');}
else if(light.key==='problem'){tone='bad';headline=light.title;}
else if(light.key==='reserve'){tone='warn';headline=bi('Working on the reserve','Работаю на резерве');}
else if(counts.working===counts.connected){tone='ok';headline=bi('Everything works.','Всё работает.');}
else if(counts.working===0&&counts.stale){tone='off';headline=bi('Waiting for fresh router data.','Ждём свежие данные роутера.');}
else if(counts.working===0){tone='bad';headline=bi('No VPN works right now.','Сейчас ни один VPN не работает.');}
else{tone='warn';headline=bi('Some VPNs do not work.','Часть VPN не работает.');}
var age=Number.isFinite(status.time)?Math.max(0,Math.round(now-status.time)):null;
var via=selectedRow?bi('Traffic goes through ','Трафик идёт через сервер ')+serverTitle(selectedRow)+'. ':'';
var sub=via+(age==null?bi('No fresh check.','Нет свежей проверки.'):bi('Last check '+age+' s ago.','Последняя проверка '+age+' с назад.'));
return {now:now,settings:settings,light:light,counts:counts,selected:selected,selectedRow:selectedRow,primary:primary,reserve:reserve,active:active,tone:tone,headline:headline,sub:sub,
passPercent:total?100*good/total:null,traffic:month?bytes(month.rx+month.tx):bi('No data','Нет данных'),rank:rank};
}
function dvKpi(label,value){return E('div',{},[E('small',{},label),E('b',{},value)]);}
function dvCard(title,children,cls){return E('section',{'class':'hv-dv-card'+(cls?' '+cls:'')},[title?E('h3',{},title):null].concat(children).filter(Boolean));}

function dvServerRows(status,rows,m){
var sorted=sortServerCards(rows,m.selected,m.now,[m.primary&&m.primary.id,m.reserve&&m.reserve.id]);
if(!sorted.length)return E('p',{'class':'hv-dv-empty'},bi('No VPN profiles found on the router.','На роутере не найдено VPN-профилей.'));
return E('div',{'class':'hv-dv-rows'},sorted.map(function(p){
var h=profileHealth(p,m.now),use=dvChannelUse(p,m,status),r=m.rank[p.id],pct=dvPercent(r);
return E('div',{'class':'hv-dv-row','data-profile':p.id,'data-route-state':use.state},[dvChannelLamp(use),
E('div',{'class':'hv-dv-name'},[E('b',{},countryName(p)||customName(p)||protocolLabel(p)),E('small',{},use.role+' · '+protocolLabel(p)+' · '+use.label)]),
dvSpark(dvSeries(status,p.id,12)),
E('span',{'class':'hv-dv-num'},renderChannelPing(p,status,m.now)),
E('span',{'class':'hv-dv-num'},dvPercentText(pct))]);
}));
}
function dvEventList(status,rows,limit){
var list=dvEvents(status,rows,limit);
if(!list.length)return E('p',{'class':'hv-dv-empty'},bi('No switches or failures are recorded on the router.','На роутере не записано ни переключений, ни сбоев.'));
return E('ul',{'class':'hv-dv-events'},list.map(function(e){return E('li',{},[E('time',{},dvDay(e.time)+' '+dvClock(e.time)),E('span',{},e.text),dvCodes(e.codes)].filter(Boolean));}));
}
function renderDesignA(ctx,m){
var strip=E('section',{'class':'hv-dv-strip hv-dv-tone-'+m.tone,'role':'region','aria-label':bi('Status summary','Сводка состояния')},[
E('div',{},[E('strong',{},m.headline),E('p',{},m.sub)]),
E('div',{'class':'hv-dv-kpis'},[dvKpi(bi('VPN links ready','Доступные VPN-подключения'),m.counts.connected?m.counts.working+bi(' of ',' из ')+m.counts.connected:'—'),
dvKpi(bi('Checks passed','Проверок успешно'),dvPercentText(m.passPercent)),dvKpi(bi('Traffic this month','Трафик за месяц'),m.traffic)])]);
var control=E('div',{'class':'hv-dv-control'},[ctx.controlCard]);
var servers=dvCard(bi('Servers','Серверы'),[E('div',{'class':'hv-dv-rowhead','aria-hidden':'true'},[E('span'),E('span',{},bi('Server','Сервер')),E('span'),E('span',{'class':'hv-dv-num'},bi('Websites, ms','Сайты, мс')),E('span',{'class':'hv-dv-num'},bi('Passed','Успех'))]),dvServerRows(ctx.status,ctx.rows,m)]);
var events=dvCard(bi('Recent events','Последние события'),[dvEventList(ctx.status,ctx.rows,6),E('a',{'class':'hv-dv-more','href':'#events'},bi('All events and errors','Все события и ошибки'))]);
return E('div',{'class':'hv-dv hv-dv-a'},[control,strip,E('div',{'class':'hv-dv-cols'},[E('div',{'class':'hv-dv-stack'},[servers]),events])]);
}

var DV_OTHER_VPNS_EXPANDED=false;
function renderDesignB(ctx,m){
var stats=E('div',{'class':'hv-dv-three'},[dvKpi(bi('VPN links ready','Доступные VPN-подключения'),m.counts.connected?m.counts.working+bi(' of ',' из ')+m.counts.connected:'—'),
dvKpi(bi('Problems today','Проблемы сегодня'),m.passPercent==null?bi('No data','Нет данных'):m.passPercent>=99.5?bi('None','Нет'):bi('Some','Есть')),dvKpi(bi('Used this month','Использовано за месяц'),m.traffic)]);
var links=E('p',{'class':'hv-dv-links'},[E('a',{'href':'#statistics'},bi('Statistics','Статистика')),E('a',{'href':'#help'},bi('Help','Помощь')),E('a',{'href':'#learn'},bi('Training','Обучение')),E('a',{'href':'#events'},bi('Details for technicians →','Подробности для техников →'))]);
return E('div',{'class':'hv-dv hv-dv-b'},[E('div',{'class':'hv-dv-control'},[ctx.controlCard]),stats,links].filter(Boolean));
}

function dvKv(key,value,cls){return E('span',{},[key+' ',E('b',{'class':cls||null},value)]);}
function dvLogLine(time,kind,text,codes){
return E('div',{'class':'hv-dv-log-line hv-dv-log-'+kind},[E('time',{},dvClock(time,true)),E('b',{},kind==='ok'?'OK  ':kind==='warn'?'WARN':'FAIL'),E('span',{},text),codes&&codes.length?E('code',{'class':'hv-dv-code'},codes.join(' '))
:null].filter(Boolean));
}
function renderDesignC(ctx,m){
var ns=ctx.status.native_failover||{},agentVersion=(ctx.status.version||'—'),pkg=ctx.status.package||'—';
var autoOn=m.light.key==='ok'||m.light.key==='reserve'||m.light.key==='switching';
var bar=E('div',{'class':'hv-dv-status'},[dvKv('ctrl',String(ns.state||'UNKNOWN'),'hv-dv-k'),dvKv('auto',autoOn?'ON':'OFF'),dvKv('monitor',ctx.status.rpc_error?'?':(m.tone==='bad'&&!m.counts.connected?'?':'ON')),
dvKv('active',m.selectedRow?(m.selectedRow.interface||m.selectedRow.id):'—'),dvKv('reserve',m.reserve?(m.reserve.interface||m.reserve.id):'—'),dvKv('pkg',String(pkg)),dvKv('ui',UI_BUILD)]);
var chartCard=dvCard(bi('Three-site response, ms','Ответ трёх сайтов, мс'),[chart(websiteSamples(ctx.status,ctx.inventory),m.active)],'hv-dv-chart');
var lines=[];
(ctx.status.samples||[]).filter(function(s){return Number.isFinite(s.time);}).forEach(function(s){var failed=!!s.code&&s.code!=='CHECK-001';lines.push({time:s.time,kind:failed?'fail':(s.code?'warn':'ok'),text:dvShortName(ctx.rows,s.id)+' '+(Number.isFinite(s.rtt_ms)&&!s.code?bi('technical HTTPS ','тех. HTTPS ')+Math.round(s.rtt_ms)+'ms '+(s.dns_ok?'dns ok':'dns fail'):(s.code?'':'dns '+(s.dns_ok?'ok':'fail'))),codes:s.code?[s.code]:[]});});
dvEvents(ctx.status,ctx.rows,10).forEach(function(e){lines.push({time:e.time,kind:'warn',text:e.text,codes:e.codes});});
lines.sort(function(a,b){return b.time-a.time;});
var log=dvCard(bi('Event log','Журнал'),[lines.length?E('div',{'class':'hv-dv-log'},lines.slice(0,10).map(function(l){return dvLogLine(l.time,l.kind,l.text,l.codes);})):E('p',{'class':'hv-dv-empty'},bi('No checks recorded yet.','Проверок пока нет.'))],'hv-dv-logcard');
var head=['Channel','Status','Proto','Group','Websites ms','Passed','Checks','Confidence'].map(function(h,i){return E('th',{'scope':'col','class':i>=4&&i<=6?'n':null},[bi(h,{'Channel':'Канал','Status':'Статус','Proto':'Прот.','Group':'Группа','Websites ms':'Сайты, мс','Passed':'Успех','Checks':'Проверок','Confidence':'Достоверность'}[h])]);});
var body=sortServerCards(ctx.rows,m.selected,m.now,[m.primary&&m.primary.id,m.reserve&&m.reserve.id]).map(function(p){
var h=profileHealth(p,m.now),use=dvChannelUse(p,m,ctx.status),r=m.rank[p.id]||{n:0},mark=use.label;
return E('tr',{'class':m.selected===p.id?'hv-dv-active':null,'data-profile':p.id,'data-route-state':use.state},[E('td',{'data-channel-role':use.role},[E('b',{},use.role),E('small',{},countryName(p)||customName(p)||'—')]),E('td',{'class':'hv-dv-st'},[dvChannelLamp(use),mark]),E('td',{},p.protocol==='wireguard'?'wg':'ovpn'),E('td',{},p.channel||'—'),
E('td',{'class':'n'},renderChannelPing(p,ctx.status,m.now)),E('td',{'class':'n'},dvPercentText(dvPercent(r))),E('td',{'class':'n'},String(r.n||0)),E('td',{},dvConfidence(r.n||0))]);});
var table=dvCard(bi('Servers','Серверы'),[E('div',{'class':'hv-dv-tablewrap'},E('table',{},[E('thead',{},E('tr',{},head)),E('tbody',{},body)]))],'hv-dv-servers');
var keys=E('div',{'class':'hv-dv-keys'},[E('span',{},[E('kbd',{},'1'),'–',E('kbd',{},'9'),bi('sections','разделы')]),E('span',{},[E('kbd',{},'/'),bi('search','поиск')]),E('span',{},bi('Error codes are links to the error table','Коды ошибок — ссылки на таблицу ошибок'))]);
return E('div',{'class':'hv-dv hv-dv-c'},[E('div',{'class':'hv-dv-control'},[ctx.controlCard]),bar,E('div',{'class':'hv-dv-grid'},[chartCard,log]),table,keys]);
}
function renderDesignOverview(design,ctx){
var m=dvModel(ctx.status,ctx.inventory,ctx.rows,ctx.month);
return design==='a'?renderDesignA(ctx,m):design==='c'?renderDesignC(ctx,m):renderDesignB(ctx,m);
}
function installDesignKeys(root,keys,go){
if(!root||root.getAttribute('data-hv-keys'))return;root.setAttribute('data-hv-keys','1');
document.addEventListener('keydown',function(event){
if(root.getAttribute('data-hv-design')!=='c'||!root.isConnected||event.ctrlKey||event.metaKey||event.altKey)return;
var el=event.target||{},tag=(el.tagName||'').toLowerCase();if(tag==='input'||tag==='textarea'||tag==='select'||el.isContentEditable)return;
if(event.key==='/'){var box=root.querySelector('.hv-page:not([hidden]) .hv-search')||root.querySelector('.hv-search');if(box){event.preventDefault();box.focus();}return;}
var n=Number(event.key);if(n>=1&&n<=keys.length&&/^[1-9]$/.test(event.key)){event.preventDefault();go(keys[n-1]);}
});
}

function checkLampCell(p,status,inventory){
var h=profileHealth(p,Date.now()/1000),rank={healthy:1,checking:2,unknown:3,inactive:4,failed:5}[h.state]||9;
var use=channelDisplayUse(p,status,inventory),kind=use.kind;h.label=use.label;
return E('td',{'class':'hv-check-status','data-sort-value':String(rank)},[E('span',{'class':'hv-check-lamp hv-check-'+kind,'role':'img','aria-label':h.label,'title':h.label})]);
}
var speedCardNode=null;
function fillSideStatus(host,status,inventory){
while(host.firstChild)host.removeChild(host.firstChild);
var now=(typeof statusNow==='function'?statusNow(status):Date.now()/1000),model=autoControlModel(status,now),id=identityModel(status);
var monitorFresh=!status.rpc_error&&!status.error&&observationFresh(status,now);
var light=typeof autoLightModel==='function'?autoLightModel(status,inventory,now):null;
var signal=autoSignal(light),state={green:'on',yellow:'switching',red:'off',off:'dark'}[signal];
var autoText=autoStateText(light),autoHint=[light.title,light.hint].filter(Boolean).join(' · ');
var monText=bi('Monitoring','Мониторинг');
var monHint=monitorFresh?bi('Monitoring works: fresh data from the router.','Мониторинг работает: свежие данные от роутера.'):status.rpc_error?bi('The router does not answer.','Роутер не отвечает.'):bi('Monitoring is not sending data.','Мониторинг не присылает данные.');
function go(tab,anchor){return function(event){if(event&&event.type==='keydown'&&event.key!=='Enter'&&event.key!==' ')return;if(event&&event.preventDefault)event.preventDefault();
var link=document.querySelector('[data-hv-tab="'+tab+'"]');if(link&&(typeof pageKeyNow!=='function'||pageKeyNow()!==tab))link.click();
if(anchor)setTimeout(function(){var node=document.querySelector(anchor);if(node&&node.getBoundingClientRect){var top=node.getBoundingClientRect().top+(window.pageYOffset||0)-180;window.scrollTo({top:Math.max(0,top),behavior:'smooth'});}},120);};}
function lampLink(kind,text,hint,tab,anchor,more){var open=go(tab,anchor),title=hint+' '+more;return E('span',{'class':'hv-side-lamp hv-side-lamp-link','role':'link','tabindex':'0','title':title,'click':open,'keydown':open},[E('span',{'class':'hv-auto-pill-knob hv-lamp-'+kind,'aria-hidden':'true'}),E('span',{'class':'hv-auto-pill-text'},text),E('span',{'class':'hv-visually-hidden'},' — '+title)]);}
function lamp(kind,text,hint){return E('span',{'class':'hv-side-lamp','role':'status','title':hint},[E('span',{'class':'hv-auto-pill-knob hv-lamp-'+kind,'aria-hidden':'true'}),E('span',{'class':'hv-auto-pill-text'},text),E('span',{'class':'hv-visually-hidden'},' — '+hint)]);}
function openAuto(event){if(event&&event.type==='keydown'&&event.key!=='Enter'&&event.key!==' ')return;if(event&&event.preventDefault)event.preventDefault();var link=document.querySelector('[data-hv-tab="overview"]');if(link&&typeof pageKeyNow==='function'&&pageKeyNow()!=='overview')link.click();else if(typeof overviewToAuto==='function')overviewToAuto();else if(typeof goToSection==='function')goToSection('overview','hv-auto-vpn');}
var autoTitle=autoHint+' '+bi('Click to open Automatic VPN failover.','Нажмите, чтобы открыть «Автоматическое переключение VPN».');
var autoLamp=E('span',{'class':'hv-side-lamp hv-side-lamp-link','role':'link','tabindex':'0','title':autoTitle,'click':openAuto,'keydown':openAuto},[E('span',{'class':'hv-auto-pill-knob hv-lamp-'+state,'aria-hidden':'true'}),E('span',{'class':'hv-auto-pill-text'},autoText),E('span',{'class':'hv-visually-hidden'},' — '+autoTitle)]);
host.appendChild(E('div',{'class':'hv-side-lamps'},[autoLamp,lampLink(monitorFresh?'on':'off',monText,monHint,'services','[data-monitor-page]',bi('Click to open the monitoring statistics.','Нажмите, чтобы открыть статистику мониторинга.'))]));
function channel(role,label){
var tone=channelLampTone(status,inventory,role,now,light);
return lampLink({green:'on',yellow:'switching',grey:'unknown',red:'off'}[tone.color]||'unknown',label,label+': '+tone.text,'channels','.hv-server-grid',bi('Click to open the channel cards.','Нажмите, чтобы открыть карточки каналов.'));
}
host.appendChild(E('div',{'class':'hv-side-channel-lamps'},[channel('source',bi('Primary','Основной')),channel('target',bi('Reserve','Резерв'))]));
host.appendChild(E('p',{'class':'hv-side-version'},[bi('Version ','Версия '),E('strong',{},id.agent||id.uiAgent)]));
}



var CHART_COLORS=['#2a6fd0','#e0832b','#2e9d4f','#d64545','#8b5cf6','#0ea5b7','#b8960b','#e0529c'];
function chart(samples,rows){
var ns='http://www.w3.org/2000/svg';
function svgNode(name,attrs,content){var n=document.createElementNS(ns,name);Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,attrs[k]);});if(content)n.textContent=content;return n;}
var good=samples.filter(function(s){return s.metric===WEBSITE_METRIC&&Number.isFinite(s.rtt_ms)&&!s.code&&s.time;});
if(good.length<2)return E('div',{'class':'hv-empty'},bi('The chart appears after two successful measurements. There is no artificial data here.','График появится после двух успешных измерений. Искусственных данных здесь нет.'));
var end=Math.max.apply(null,good.map(function(s){return s.time;})),start=Math.max(end-3600,Math.min.apply(null,good.map(function(s){return s.time;})));
good=good.filter(function(s){return s.time>=start;});
var max=Math.max(100,Math.ceil(Math.max.apply(null,good.map(function(s){return s.rtt_ms;}))/100)*100);
var svg=svgNode('svg',{viewBox:'0 0 820 260',role:'img','class':'hv-latency','aria-label':bi('Three-site response time through VPN, milliseconds','История среднего ответа трёх сайтов через VPN в миллисекундах')});
[0,0.5,1].forEach(function(f){var y=215-f*180;svg.appendChild(svgNode('line',{x1:55,x2:800,y1:y,y2:y,stroke:'var(--line)'}));svg.appendChild(svgNode('text',{x:5,y:y+4,fill:'var(--muted)','font-size':12},String(Math.round(max*f))+' '+(f===1?bi('ms','мс'):'')));});
var tip=E('div',{'class':'hv-chart-tip','hidden':'hidden','role':'status'});
var legend=E('div',{'class':'hv-legend hv-legend-interactive'});
var wrap=E('div',{'class':'hv-chart'},[]);
var entries=[];
function focus(id){
entries.forEach(function(e){var on=id===null||id===e.id;e.path.setAttribute('class',on?'hv-line hv-line-on':'hv-line hv-line-off');e.dot.setAttribute('class',on?'hv-dot-end':'hv-dot-end hv-line-off');e.item.className='hv-legend-item'+(id===e.id?' hv-legend-active':id!==null?' hv-legend-dim':'');});
}
rows.filter(function(p){return good.some(function(s){return s.id===p.id;});}).forEach(function(p,i){
var color=CHART_COLORS[i%CHART_COLORS.length],name=serverTitle(p);
var points=good.filter(function(s){return s.id===p.id;}).sort(function(a,b){return a.time-b.time;}),path='',previous;
var latencyChartJoin=(function(){var g=[];for(var i=1;i<points.length;i++)if(points[i].time>points[i-1].time)g.push(points[i].time-points[i-1].time);g.sort(function(a,b){return a-b;});return Math.max(90,2.5*(g.length?g[Math.floor(g.length/2)]:60));})();
points.forEach(function(s){var x=55+(s.time-start)/Math.max(1,end-start)*745,y=215-s.rtt_ms/max*180;path+=(previous&&s.time-previous<=latencyChartJoin?' L':' M')+x.toFixed(1)+','+y.toFixed(1);previous=s.time;});
var line=svgNode('path',{d:path,fill:'none',stroke:color,'stroke-width':3,'stroke-linecap':'round','stroke-linejoin':'round','class':'hv-line hv-line-on'});
var title=svgNode('title',{},name);line.appendChild(title);
var hit=svgNode('path',{d:path,fill:'none',stroke:'transparent','stroke-width':16,'class':'hv-line-hit'});
var last=points[points.length-1],lx=55+(last.time-start)/Math.max(1,end-start)*745,ly=215-last.rtt_ms/max*180;
var dot=svgNode('circle',{cx:lx.toFixed(1),cy:ly.toFixed(1),r:4.5,fill:color,'class':'hv-dot-end'});
var measured=points.filter(function(s){return s.time>=(samples.stats_since||0);}),weight=measured.reduce(function(a,s){return a+(s.count||1);},0),avg=weight?measured.reduce(function(a,s){return a+Math.round(s.rtt_ms*(s.count||1)*10);},0)/(weight*10):null;
var item=E('button',{'type':'button','class':'hv-legend-item','mouseenter':function(){focus(p.id);},'mouseleave':function(){focus(null);},'focus':function(){focus(p.id);},'blur':function(){focus(null);}},[E('i',{'style':'background:'+color}),E('span',{},name),E('small',{},(avg===null?'—':websiteMs(avg))+' '+bi('ms avg','мс в среднем'))]);
function showTip(ev){
var box=wrap.getBoundingClientRect(),x=ev.clientX-box.left,y=ev.clientY-box.top;
var rect=svg.getBoundingClientRect(),vx=(ev.clientX-rect.left)/rect.width*820,t=start+Math.max(0,Math.min(1,(vx-55)/745))*(end-start);
var near=points.reduce(function(b,s){return Math.abs(s.time-t)<Math.abs(b.time-t)?s:b;},points[0]);
tip.hidden=false;tip.style.left=Math.min(Math.max(8,x+12),Math.max(8,box.width-190))+'px';tip.style.top=Math.max(4,y-48)+'px';
tip.textContent=name+' · '+websiteMs(near.rtt_ms)+' '+bi('ms','мс')+' · '+new Date(near.time*1000).toLocaleTimeString();
tip.style.borderColor=color;
}
hit.addEventListener('mousemove',function(ev){focus(p.id);showTip(ev);});
hit.addEventListener('mouseleave',function(){focus(null);tip.hidden=true;});
line.addEventListener('mouseenter',function(){focus(p.id);});
svg.appendChild(hit);svg.appendChild(line);svg.appendChild(dot);
legend.appendChild(item);entries.push({id:p.id,path:line,dot:dot,item:item});
});
svg.appendChild(svgNode('text',{x:55,y:247,fill:'var(--muted)','font-size':12},new Date(start*1000).toLocaleTimeString()));
svg.appendChild(svgNode('text',{x:800,y:247,fill:'var(--muted)','font-size':12,'text-anchor':'end'},new Date(end*1000).toLocaleTimeString()));
[svg,tip,legend,E('small',{},(samples&&samples.kind==='ping'?bi('Ping, ms','Пинг, мс'):bi('Three-site mean, ms','Среднее трёх сайтов, мс'))+bi(' · last hour. Each server has its own colour; point at a line or at a name to highlight it. Points are joined unless a gap is longer than 2.5 measurement periods.',' · последний час. У каждого сервера свой цвет; наведите курсор на линию или на название, чтобы выделить. Точки соединяются, если пропуск не длиннее 2,5 интервалов замера.'))].forEach(function(n){wrap.appendChild(n);});
return wrap;
}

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
function speedLiveAccept(raw){
var data=speedLiveSnapshot(raw);if(!data)return false;
if(SPEED_LIVE_REQUESTED&&data.run_id!==SPEED_LIVE_REQUESTED.run_id)return false;
if(SPEED_LIVE_CACHE&&data.server_time<SPEED_LIVE_CACHE.server_time)return false;
SPEED_LIVE_CACHE=data;
if(SPEED_LIVE_REQUESTED&&data.run_id===SPEED_LIVE_REQUESTED.run_id&&!speedLiveRunning(data))SPEED_LIVE_REQUESTED=null;
SPEED_LIVE_HOSTS=SPEED_LIVE_HOSTS.filter(function(host){return host.isConnected;});
SPEED_LIVE_HOSTS.forEach(function(host){host.updateSpeedLive(data);if(host.setSpeedConnection)host.setSpeedConnection(true);});return true;
}
function speedLiveQueued(result,ids){
if(!result||result.accepted!==true||typeof result.run_id!=='string'||!/^[a-f0-9]{32}$/.test(result.run_id))return;
SPEED_LIVE_REQUESTED={run_id:result.run_id,state:'QUEUED',server_time:Date.now()/1000,profiles:ids.map(function(id){return {id:id,phase:'waiting',samples:[]};})};
SPEED_LIVE_CACHE=null;SPEED_LIVE_HOSTS.filter(function(h){return h.isConnected;}).forEach(function(h){h.updateSpeedLive(SPEED_LIVE_REQUESTED);});
}
function speedLivePhase(row,data){
if(!row)return bi('Not selected for this test','Не выбран для этого теста');
if(data.state==='CANCELLED'&&row.phase!=='done')return bi('Test cancelled','Тест отменён');
if(data.state==='FAILED'&&row.phase!=='done')return bi('Test interrupted','Тест прерван');
var names={waiting:bi('Waiting for its turn','Ожидает своей очереди'),resolving:bi('Connecting to the test endpoint','Подключение к тестовому серверу'),latency:bi('Checking latency','Проверка задержки'),download:bi('Measuring download','Измеряется скачивание'),upload:bi('Measuring upload','Измеряется отдача'),done:bi('Test completed','Тест завершён'),failed:bi('Test failed','Ошибка теста'),cancelled:bi('Test cancelled','Тест отменён')};
return names[row.phase]||bi('Waiting for progress','Ожидание результатов');
}
function speedLiveGraph(row,name){
var points=row&&row.samples||[],values=[];points.forEach(function(p){p.slice(1).forEach(function(v){if(v!==null)values.push(v);});});
if(!values.length)return E('p',{'class':'hv-speed-live-empty'},bi('Measured transfer rates will appear when this channel is tested.','Замеры скорости появятся, когда начнётся тест этого канала.'));
var end=Math.max(2,Math.ceil(points[points.length-1][0])),maximum=Math.max(1,Math.ceil(Math.max.apply(null,values)*1.12));
var x=function(t){return 55+t/end*520;},y=function(v){return 205-v/maximum*170;};
var svg=speedChartSvg('svg',{'viewBox':'0 0 610 250','role':'img','aria-label':name+' · '+bi('Live download and upload, Mbps','Скачивание и отдача в реальном времени, Мбит/с'),'class':'hv-speed-live-svg'});
for(var i=0;i<=4;i++){var value=maximum*i/4,line=y(value);svg.appendChild(speedChartSvg('line',{x1:55,y1:line,x2:575,y2:line,stroke:'#b8c3cd','stroke-width':.6}));svg.appendChild(speedChartSvg('text',{x:48,y:line+4,'text-anchor':'end',fill:'currentColor','font-size':11},value.toFixed(value<10?1:0)));}
svg.appendChild(speedChartSvg('text',{x:55,y:18,fill:'currentColor','font-size':11},bi('Mbps','Мбит/с')));
[0,.5,1].forEach(function(k){svg.appendChild(speedChartSvg('text',{x:x(end*k),y:229,'text-anchor':'middle',fill:'currentColor','font-size':11},(end*k).toFixed(1)+' '+bi('s','с')));});
[[1,'download','#139c75',bi('Download','Скачивание')],[2,'upload','#386af2',bi('Upload','Отдача')]].forEach(function(series){
var segment=[];
function flush(){if(segment.length>1)svg.appendChild(speedChartSvg('polyline',{points:segment.join(' '),fill:'none',stroke:series[2],'stroke-width':2.5,'data-speed-live-series':series[1]}));segment=[];}
points.forEach(function(p){var v=p[series[0]];if(v===null){flush();return;}segment.push(x(p[0])+','+y(v));var dot=speedChartSvg('circle',{cx:x(p[0]),cy:y(v),r:2.5,fill:series[2],'data-speed-live-point':series[1]});dot.appendChild(speedChartSvg('title',{},series[3]+': '+v.toFixed(2)+' '+bi('Mbps','Мбит/с')+' · '+p[0].toFixed(1)+' '+bi('s since channel test started','с от начала теста канала')));svg.appendChild(dot);});flush();
});return svg;
}
function renderSpeedLive(status,inventory,onLive){
var profiles=status.profiles||[],settings=inventory.settings||{},now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
var ids=typeof rolePairIds==='function'?rolePairIds(status,inventory,now):[settings.native_source,settings.native_target];
var root=E('section',{'class':'hv-speed-live','data-speed-live-root':'1'}),cards=E('div',{'class':'hv-speed-live-grid'}),state=E('p',{'class':'hv-speed-live-state','role':'status'}),connection=E('p',{'class':'hv-speed-live-connection','role':'status'});
connection.hidden=true;root.setSpeedConnection=function(ok){connection.hidden=ok;connection.textContent=ok?'':bi('Progress unavailable; last received measurements are retained.','Обновление недоступно; показаны последние полученные замеры.');};
root.appendChild(E('h4',{},bi('Current test · download and upload','Текущий тест · скачивание и отдача')));root.appendChild(state);root.appendChild(connection);root.appendChild(cards);
var panels=['source','target'].map(function(role,index){
var id=ids[index],p=profiles.find(function(p){return p.id===id;}),label=index===0?bi('Primary channel','Основной канал'):bi('Reserve channel','Резервный канал'),phase=E('p',{'class':'hv-speed-live-phase'}),rates=E('div',{'class':'hv-speed-live-rates'}),plot=E('div',{'class':'hv-speed-live-plot'});
cards.appendChild(E('article',{'class':'hv-speed-live-channel','data-speed-live-role':role},[E('h4',{},label),E('strong',{},p?serverTitle(p):bi('Select a VPN pair in Settings','Выберите пару VPN в настройках')),p&&typeof endpointText==='function'?E('small',{'class':'hv-server-address'},endpointText(p,now)):null,phase,rates,plot].filter(Boolean)));
return {id:id,profile:p,label:label,phase:phase,rates:rates,plot:plot};
});
root.appendChild(E('small',{},bi('Channels are measured in sequence. Download is green, upload is blue. The horizontal axis is seconds since that channel test started. Each point is measured test payload transferred during an interval; missing directions and errors are not zero speed.','Каналы измеряются по очереди. Скачивание — зелёным, отдача — синим. По горизонтали — секунды от начала теста канала. Точки показывают скорость передачи тестовых данных за интервал; отсутствие измерения и ошибки не означают нулевую скорость.')));
root.updateSpeedLive=function(data){
data=data||{state:'IDLE',profiles:[]};root.setAttribute('data-speed-live-state',data.state);
state.textContent=speedLiveRunning(data)?bi('Live test · refresh every second','Текущий тест · обновление каждую секунду'):data.state==='DONE'?bi('Latest test completed · measured interval rates below','Последний тест завершён · ниже скорости измеренных интервалов'):data.state==='CANCELLED'?bi('Test cancelled · received measurements retained','Тест отменён · полученные замеры сохранены'):data.state==='FAILED'?bi('Test interrupted · see the diagnostic code','Тест прерван · смотрите код диагностики'):bi('Press Test speed to see live measurements for the selected channels.','Нажмите «Тестировать скорость», чтобы увидеть текущие замеры выбранных каналов.');
panels.forEach(function(panel){
var row=(data.profiles||[]).find(function(r){return r.id===panel.id;});panel.phase.textContent=panel.profile?speedLivePhase(row,data):bi('Channel is not configured','Канал не настроен');if(row&&row.code)panel.phase.appendChild(E('span',{},' · '+row.code));
while(panel.rates.firstChild)panel.rates.removeChild(panel.rates.firstChild);
['download','upload'].forEach(function(key){var value=row&&row[key+'_mbps'];panel.rates.appendChild(E('span',{'class':'hv-speed-live-'+key},[E('b',{},key==='download'?bi('Download: ','Скачивание: '):bi('Upload: ','Отдача: ')),value!=null&&Number.isFinite(value)?value.toFixed(2)+' '+bi('Mbps','Мбит/с'):'—']));});
while(panel.plot.firstChild)panel.plot.removeChild(panel.plot.firstChild);panel.plot.appendChild(speedLiveGraph(row,panel.label));
});if(onLive)onLive(data);
};
var snapshot=speedLiveSnapshot((status.speed_tests||{}).live);
if(snapshot&&(!SPEED_LIVE_REQUESTED||snapshot.run_id===SPEED_LIVE_REQUESTED.run_id)&&(!SPEED_LIVE_CACHE||snapshot.server_time>=SPEED_LIVE_CACHE.server_time))SPEED_LIVE_CACHE=snapshot;
root.updateSpeedLive(SPEED_LIVE_REQUESTED||SPEED_LIVE_CACHE||snapshot||{state:(status.speed_tests||{}).state||'IDLE',profiles:[]});SPEED_LIVE_HOSTS=SPEED_LIVE_HOSTS.filter(function(h){return h.isConnected;});SPEED_LIVE_HOSTS.push(root);return root;
}
function installSpeedLive(root,getPage){
var call=rpc.declare({object:'homensai-vpn',method:'speed_live',expect:{}}),timer=window.setInterval(function(){
if(!root.isConnected){window.clearInterval(timer);return;}
if(SPEED_LIVE_BUSY||!['tests','ranking'].includes(getPage())||!SPEED_LIVE_REQUESTED&&!speedLiveRunning(SPEED_LIVE_CACHE))return;
SPEED_LIVE_BUSY=true;
Promise.resolve().then(call).then(speedLiveAccept).catch(function(){SPEED_LIVE_HOSTS.filter(function(h){return h.isConnected;}).forEach(function(h){h.setSpeedConnection(false);});}).finally(function(){SPEED_LIVE_BUSY=false;});
},1000);
}


var speedSelected={};
var speedFeedback=null;
function speedStartRequest(s,selected,mib,duration,streams){
function start(){return rpc.declare({object:'homensai-vpn',method:'speed_start',params:['profiles','budget_mib','duration','streams'],expect:{}})(selected,mib,duration,streams);}
if(s.speed_enabled)return start();
return rpc.declare({object:'homensai-vpn',method:'setup_speed',params:['enabled','auto_new','budget_mib','duration','streams','daily_mib','busy_mbps'],expect:{}})(true,false,mib,duration,streams,s.speed_daily_mib==null?128:s.speed_daily_mib,s.speed_busy_mbps==null?2:s.speed_busy_mbps).then(function(result){
if(!result||result.saved!==true)return {accepted:false,code:result&&result.code||'SPEED-CONFIG-UNCONFIRMED'};
s.speed_enabled=true;s.speed_auto_new=false;return start();
});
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
function speedStateText(history){
var state=history.state||'IDLE';
if(state==='QUEUED'&&history.preparation==='pausing')return bi('Pausing Auto and monitoring before the test…','Приостанавливаем Auto и мониторинг перед тестом…');
if(state==='IDLE'||state==='COMPLETED'||state==='COMPLETE'||state==='DONE')return bi('No test is running.','Сейчас тест не идёт.');
if(state==='RUNNING'||state==='QUEUED'||state==='STARTING')return bi('A test is running; the table fills in as results arrive.','Идёт тест; таблица заполняется по мере поступления результатов.');
return bi('State: ','Состояние: ')+state;
}
function speedPanel(status,inventory,period,onPeriod){
var history=status.speed_tests||{},s=inventory.settings||{},profiles=status.profiles||[];
var active=profiles.filter(function(p){return p.interface;}).slice(0,8);
var running=['RUNNING','QUEUED','STARTING'].indexOf(history.state)>=0||!!SPEED_LIVE_REQUESTED||speedLiveRunning(SPEED_LIVE_CACHE);
if(!Object.keys(speedSelected).length)active.forEach(function(p){speedSelected[p.id]=true;});
var now=Date.now()/1000;
function dateKey(t){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(t*1000));}
var today=dateKey(now);
var rows=(history.results||[]).filter(function(row){return Number.isFinite(row.time)&&row.time<=now+5;});
rows=rows.filter(function(row){return period==='latest'||period==='day'&&dateKey(row.time)===today||period==='week'&&row.time>=now-7*86400||period==='month'&&dateKey(row.time).slice(0,7)===today.slice(0,7);});
var grouped={};
rows.sort(function(a,b){return b.time-a.time;}).forEach(function(row){var g=grouped[row.id]||(grouped[row.id]={last:row,good:[],count:0});g.count++;if(!row.code&&Number.isFinite((row.download||{}).mbps)&&Number.isFinite((row.upload||{}).mbps))g.good.push(row);});
function mean(good,key){return good.length?good.reduce(function(sum,row){return sum+(row[key]||{}).mbps;},0)/good.length:null;}
var ids=active.map(function(p){return p.id;});
Object.keys(grouped).forEach(function(id){if(ids.indexOf(id)<0)ids.push(id);});
ids=ids.map(function(id,i){return {id:id,i:i,time:grouped[id]&&grouped[id].last.time||0};}).sort(function(a,b){return b.time-a.time||a.i-b.i;}).map(function(row){return row.id;});
var section=E('section',{'class':'hv-chart-card hv-speed-panel','data-stats-reset':'ranking'},[
E('h3',{},bi('VPN server speed tests','Тесты скорости VPN-серверов')),
E('p',{},bi('Tick the servers you want to measure and press “Test speed”. The same table fills in with the results. A test downloads and uploads a small amount of data through the VPN to Cloudflare; it is a sample of what the application sees, not an Ookla score. VPNs that are not connected cannot be ticked: this program never connects them.','Отметьте серверы, которые хотите измерить, и нажмите «Тестировать скорость». Эта же таблица заполнится результатами. Тест скачивает и отдаёт небольшой объём данных через VPN до Cloudflare; это выборочный результат на уровне приложения, а не оценка Ookla. Неподключённые VPN отметить нельзя: эта программа их не подключает.'))]);
var table=E('table',{'class':'table hv-speed-table'},[]);
var boxes=[];
var all=E('input',{'type':'checkbox','aria-label':bi('Select all connected servers','Выбрать все подключённые серверы'),'change':function(){boxes.forEach(function(b){if(!b.disabled){b.checked=all.checked;speedSelected[b.getAttribute('data-id')]=all.checked;}});}});
table.appendChild(E('tr',{},[E('th',{},all),E('th',{},bi('Server','Сервер')),E('th',{},bi('Download, Mbps','Скачивание, Мбит/с')),E('th',{},bi('Upload, Mbps','Отдача, Мбит/с')),E('th',{},bi('Last test','Последний тест')),E('th',{},bi('Successful / all','Успешных / всего'))]));
ids.forEach(function(id){
var p=profiles.filter(function(x){return x.id===id;})[0],g=grouped[id],connected=!!(p&&p.interface);
var good=g?(period==='latest'?(g.good[0]===g.last?[g.last]:[]):g.good):[];
var box=E('input',{'type':'checkbox','data-id':id,'aria-label':bi('Test ','Тестировать ')+(p?serverTitle(p):id),'disabled':connected?null:'','change':function(){speedSelected[id]=box.checked;}});
box.checked=connected&&!!speedSelected[id];boxes.push(box);
var down=mean(good,'download'),up=mean(good,'upload');
var lastCell=g?[g.last.code?E('a',{'href':'#events','class':'hv-errlink','click':function(ev){ev.preventDefault();showErrorCode(g.last.code);}},g.last.code):E('span',{'class':'hv-speed-ok'},'✓ OK'),E('small',{},' '+new Date(g.last.time*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin'}))]:[E('span',{'class':'hv-muted'},bi('not tested yet','ещё не тестировался'))];
table.appendChild(E('tr',{'class':connected?'':'hv-speed-off'},[E('td',{},box),E('td',{},[E('strong',{},p?serverTitle(p):id),typeof endpointText==='function'?E('small',{'class':'hv-server-address'},endpointText(p,now)):null,connected?null:E('small',{},' '+bi('(not connected)','(не подключён)'))].filter(Boolean)),E('td',{},down==null?'—':down.toFixed(1)),E('td',{},up==null?'—':up.toFixed(1)),E('td',{},lastCell),E('td',{},g?good.length+' / '+(period==='latest'?1:g.count):'—')]));
});
if(!ids.length)table.appendChild(E('tr',{},[E('td',{'colspan':'6'},bi('No connected VPN servers yet. Connect one in the GL.iNet VPN Dashboard.','Подключённых VPN-серверов пока нет. Подключите сервер в GL.iNet → VPN Dashboard.'))]));
var test=E('button',{'type':'button','class':'cbi-button cbi-button-action hv-primary-action','disabled':running?'':null,'click':function(){
var selected=active.filter(function(p){return speedSelected[p.id];}).map(function(p){return p.id;}),mib=s.speed_budget_mib==null?8:s.speed_budget_mib,duration=s.speed_duration==null?5:s.speed_duration,streams=s.speed_streams==null?2:s.speed_streams;
if(running)return;
if(!selected.length){ui.addNotification(null,E('p',{},bi('Tick at least one connected server in the table first.','Сначала отметьте в таблице хотя бы один подключённый сервер.')));return;}
if(![['speed.budget_mib',mib],['speed.duration',duration],['speed.streams',streams]].every(function(row){return foolCheckNumber(row[0],row[1]).ok;})){ui.addNotification(null,E('p',{},bi('Check the speed test limits in the settings first.','Сначала проверьте ограничения теста скорости в настройках.')));return;}
ui.showModal(bi('Review speed test','Проверьте запуск теста'),[!s.speed_enabled?E('p',{},bi('This will enable manual speed tests with the current limits and run the selected test. Automatic tests after connection remain off.','Будут включены ручные тесты с текущими лимитами и запущено выбранное измерение. Автотесты после подключения останутся выключены.')):null,E('p',{},bi('Payload quota reservation: ','Резервируемая квота полезного трафика: ')+(selected.length*mib)+' MiB'),E('p',{},bi('Protocol overhead adds traffic; tests may slow other applications.','Служебный трафик расходуется дополнительно; тесты могут замедлить другие приложения.')),E('p',{'data-speed-pause-review':'1'},bi('Auto and background monitoring pause for the test. VPN connections remain up. Afterwards monitoring resumes before Auto; a manual Stop is respected.','На время теста Auto и фоновый мониторинг приостанавливаются. VPN остаются подключёнными. Затем возобновляется мониторинг и после него Auto; ручной Stop учитывается.')),E('ul',{},selected.map(function(id){var q=profiles.filter(function(p){return p.id===id;})[0];return E('li',{},q?serverTitle(q):id);})),E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Cancel','Отмена')),guardResume(E('button',{'type':'button','class':'cbi-button cbi-button-action hv-primary-action','click':function(ev){var button=ev.currentTarget;return guardedAction(button,function(){return speedStartRequest(s,selected,mib,duration,streams).then(function(result){speedLiveQueued(result,selected);speedFeedback=result&&result.accepted===true?null:(result&&safeCode(result.code)?result.code:'SPEED-START-FAILED');ui.addNotification(null,E('p',{},result&&result.accepted===true?bi('The test is queued; results appear in the table.','Тест поставлен в очередь; результаты появятся в таблице.'):(result&&safeCode(result.code)?result.code:'SPEED-START-FAILED')));ui.hideModal();}).catch(function(){speedFeedback='SPEED-START-FAILED';ui.addNotification(null,E('p',{},'SPEED-START-FAILED'));});},{key:'speed-start'});}},(s.speed_enabled?bi('Run test','Запустить тест'):bi('Enable and run test','Включить и запустить тест'))),'speed-start')].filter(Boolean));
}},bi('Test speed','Тестировать скорость'));
var cancel=E('button',{'type':'button','class':'cbi-button','disabled':running?null:'','click':function(){return rpc.declare({object:'homensai-vpn',method:'speed_cancel',expect:{}})().then(function(result){ui.addNotification(null,E('p',{},result.queued?bi('Cancel requested.','Отмена запрошена.'):bi('No test is running.','Сейчас тест не идёт.')));});}},bi('Cancel current test','Отменить текущий тест'));
var periodSelect=E('select',{'aria-label':bi('Show results for','Показать результаты за'),'change':function(ev){onPeriod(ev.target.value);}},[['latest',bi('Latest test','Последний тест')],['day',bi('Today','Сегодня')],['week',bi('Last 7 days','Последние 7 дней')],['month',bi('Current calendar month','Текущий календарный месяц')]].map(function(row){return E('option',{value:row[0]},row[1]);}));periodSelect.value=period;
section.appendChild(E('div',{'class':'hv-native-actions'},[test,cancel,E('label',{'class':'hv-speed-period'},[bi('Results for: ','Результаты за: '),periodSelect])]));
section.appendChild(E('p',{'role':'status'},speedStateText(history)+' '+bi('Finished tests: ','Завершено тестов: ')+(history.completed||0)));
if(!s.speed_enabled)section.appendChild(E('p',{'class':'hv-muted'},bi('Press Test speed to review enabling manual tests and their traffic budget.','Нажмите «Тестировать скорость»: откроется проверка включения ручных тестов и расхода трафика.')));
if(speedFeedback)section.appendChild(E('p',{'class':'alert-message warning','role':'status'},speedReason(speedFeedback)+' · '+speedFeedback));
section.appendChild(typeof limitTableRows==='function'?limitTableRows(table,5,'speed-other'):table);
section.appendChild(renderSpeedLive(status,inventory,function(data){running=speedLiveRunning(data);test.disabled=running;cancel.disabled=!running;}));
var oldChart=E('details',{'class':'hv-speed-completed-history','data-auto-disclosure':'speed-completed-history'},[E('summary',{},bi('Completed test history','История завершённых тестов')),renderSpeedChart(rows,profiles,period)]);
if(typeof rememberDisclosure==='function')rememberDisclosure(oldChart,'speed-completed-history');section.appendChild(oldChart);
section.appendChild(E('small',{},bi('Mean of successful tests; failed or cancelled tests are not counted as zero speed. History is sampled and bounded.','Среднее по успешным тестам; ошибки и отмены не считаются нулевой скоростью. История выборочная и ограниченная.')));
if(history.history_error)section.appendChild(E('p',{},history.history_error));
if(history.history_truncated)section.appendChild(E('p',{},'SPEED-HISTORY-TRUNCATED: '+history.history_truncated));
return section;
}
var SPEED_CHART_PROFILE=null;
function speedChartSamples(rows,id,period){
var result=rows.filter(function(r){return r&&r.id===id&&Number.isFinite(r.time)&&r.time>0;}).slice().sort(function(a,b){return a.time-b.time;});
return period==='latest'?result.slice(-1):result;
}
function speedChartValue(row,key){
var value=row&&row[key]&&row[key].mbps;
return !row.code&&Number.isFinite(value)&&value>=0&&value<=10000000?value:null;
}
function speedChartSvg(tag,attrs,text){
var n=document.createElementNS('http://www.w3.org/2000/svg',tag);
Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,String(attrs[k]));});
if(text!==undefined)n.textContent=text;return n;
}
function renderSpeedChart(rows,profiles,period){
var ids=[];profiles.filter(function(p){return p.interface;}).forEach(function(p){if(ids.indexOf(p.id)<0)ids.push(p.id);});
rows.forEach(function(r){if(r&&typeof r.id==='string'&&ids.indexOf(r.id)<0)ids.push(r.id);});
if(ids.indexOf(SPEED_CHART_PROFILE)<0)SPEED_CHART_PROFILE=ids[0]||null;
function name(id){var p=profiles.find(function(p){return p.id===id;}),last=rows.find(function(r){return r.id===id;});return p?serverTitle(p):last&&last.name||id;}
var host=E('div',{'class':'hv-speed-chart-plot','style':'width:100%;overflow:hidden'}),summary=E('p',{'class':'hv-muted','role':'status'});
function draw(){
while(host.firstChild)host.removeChild(host.firstChild);
var samples=speedChartSamples(rows,SPEED_CHART_PROFILE,period),values=[];
samples.forEach(function(r){['download','upload'].forEach(function(k){var v=speedChartValue(r,k);if(v!==null)values.push(v);});});
summary.textContent=bi('Measured tests only; gaps and errors are not zero speed.','Только выполненные измерения; пропуски и ошибки не означают нулевую скорость.');
if(!values.length){host.appendChild(E('p',{},bi('Run a test: its download and upload results will appear here.','Запустите тест: здесь появятся результаты скачивания и отдачи.')));return;}
var start=samples[0].time,end=samples[samples.length-1].time;
if(end===start){start-=30;end+=30;}
var maximum=Math.max(1,Math.ceil(Math.max.apply(null,values)*1.15));
var x=function(t){return 65+(t-start)/(end-start)*810;},y=function(v){return 240-v/maximum*205;};
var svg=speedChartSvg('svg',{'viewBox':'0 0 910 290','role':'img','aria-label':bi('Download and upload speed history in Mbps','История скорости скачивания и отдачи в Мбит/с'),'style':'display:block;width:100%;height:auto;min-height:180px'});
for(var i=0;i<=4;i++){
var value=maximum*i/4,lineY=y(value);
svg.appendChild(speedChartSvg('line',{x1:65,y1:lineY,x2:875,y2:lineY,stroke:'#b8c3cd','stroke-width':.6}));
svg.appendChild(speedChartSvg('text',{x:57,y:lineY+4,'text-anchor':'end',fill:'currentColor','font-size':12},value.toFixed(value<10?1:0)));
}
svg.appendChild(speedChartSvg('text',{x:65,y:18,fill:'currentColor','font-size':12},bi('Mbps','Мбит/с')));
[0,.5,1].forEach(function(part){var t=start+(end-start)*part;svg.appendChild(speedChartSvg('text',{x:x(t),y:268,'text-anchor':'middle',fill:'currentColor','font-size':12},new Date(t*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})));});
[['download','#139c75',bi('Download','Скачивание')],['upload','#386af2',bi('Upload','Отдача')]].forEach(function(series){
var segment=[];
function flush(){if(segment.length>1)svg.appendChild(speedChartSvg('polyline',{points:segment.join(' '),fill:'none',stroke:series[1],'stroke-width':2.5,'data-speed-series':series[0]}));segment=[];}
samples.forEach(function(row){var v=speedChartValue(row,series[0]);if(v===null){flush();return;}segment.push(x(row.time)+','+y(v));
var dot=speedChartSvg('circle',{cx:x(row.time),cy:y(v),r:4,fill:series[1],'data-speed-point':series[0]});
dot.appendChild(speedChartSvg('title',{},name(row.id)+' · '+series[2]+': '+v.toFixed(2)+' '+bi('Mbps','Мбит/с')+' · '+new Date(row.time*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',{timeZone:'Europe/Berlin'})));svg.appendChild(dot);
});flush();
});
host.appendChild(svg);
}
var choose=E('select',{'aria-label':bi('Server for speed graph','Сервер графика скорости'),'style':'max-width:100%;min-height:42px;','change':function(ev){SPEED_CHART_PROFILE=ev.target.value;draw();}},ids.map(function(id){return E('option',{value:id},name(id));}));choose.value=SPEED_CHART_PROFILE||'';
draw();
return E('section',{'class':'hv-speed-history','style':'margin-top:24px;border-top:1px solid #d9dfe5;padding-top:16px;'},[
E('h4',{},bi('Completed test averages','Средние скорости завершённых тестов')),choose,
E('p',{},[E('span',{'style':'color:#139c75'},'● '+bi('Download','Скачивание')),' · ',E('span',{'style':'color:#386af2'},'● '+bi('Upload','Отдача'))]),host,summary
]);
}


var trafficScope='vpn';
function trafficUnit(maxBytes){return maxBytes>=1e9?{div:1e9,name:'GB'}:{div:1e6,name:'MB'};}
function trafficDayChart(vpnDays,wanDays,days,scope,onScope){
var ns='http://www.w3.org/2000/svg';
function svgNode(name,attrs,content){var n=document.createElementNS(ns,name);Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,attrs[k]);});if(content)n.textContent=content;return n;}
var source=scope==='wan'?wanDays:vpnDays;
var series=days.map(function(day){var row=source[day];var ok=row&&row.observed===true;return {day:day,ok:ok,rx:ok?Number(row.rx||0):0,tx:ok?Number(row.tx||0):0};});
var maxBytes=Math.max.apply(null,[1].concat(series.map(function(d){return Math.max(d.rx,d.tx);})));
var unit=trafficUnit(maxBytes),top=maxBytes/unit.div;
var nice=top<=1?1:top<=2?2:top<=5?5:top<=10?10:Math.ceil(top/10)*10;
var W=820,H=260,left=55,right=800,base=215,height=180,n=series.length,slot=(right-left)/Math.max(1,n),bar=Math.max(2,Math.min(9,slot/2-1));
var svg=svgNode('svg',{viewBox:'0 0 '+W+' '+H,role:'img','class':'hv-latency','aria-label':bi('Daily traffic by day','Суточный трафик по дням')});
[0,0.5,1].forEach(function(f){var y=base-f*height;svg.appendChild(svgNode('line',{x1:left,x2:right,y1:y,y2:y,stroke:'var(--line)'}));svg.appendChild(svgNode('text',{x:5,y:y+4,fill:'var(--muted)','font-size':12},(nice*f).toFixed(f&&nice<5?1:0)+' '+(f===1?unit.name:'')));});
var wrap=E('div',{'class':'hv-chart'},[]),tip=E('div',{'class':'hv-chart-tip','hidden':'hidden','role':'status'});
var DOWN='#2a6fd0',UP='#e0832b';
series.forEach(function(d,i){
var cx=left+slot*(i+0.5);
var group=svgNode('g',{'class':'hv-bar-group'});
if(d.ok){
var hd=Math.max(1,d.rx/unit.div/nice*height),hu=Math.max(1,d.tx/unit.div/nice*height);
group.appendChild(svgNode('rect',{x:(cx-bar).toFixed(1),y:(base-hd).toFixed(1),width:bar.toFixed(1),height:hd.toFixed(1),fill:DOWN,rx:2}));
group.appendChild(svgNode('rect',{x:cx.toFixed(1),y:(base-hu).toFixed(1),width:bar.toFixed(1),height:hu.toFixed(1),fill:UP,rx:2}));
}else group.appendChild(svgNode('rect',{x:(cx-bar).toFixed(1),y:base-3,width:(2*bar).toFixed(1),height:3,fill:'var(--line)',rx:1}));
var hit=svgNode('rect',{x:(left+slot*i).toFixed(1),y:base-height,width:slot.toFixed(1),height:height+4,fill:'transparent'});
hit.addEventListener('mousemove',function(ev){
var box=wrap.getBoundingClientRect(),x=ev.clientX-box.left,y=ev.clientY-box.top;
tip.hidden=false;tip.style.left=Math.min(Math.max(8,x+12),Math.max(8,box.width-230))+'px';tip.style.top=Math.max(4,y-52)+'px';
tip.textContent=d.day+' · '+(d.ok?'↓ '+bytes(d.rx)+' · ↑ '+bytes(d.tx):bi('no valid data','нет достоверных данных'));
group.setAttribute('class','hv-bar-group hv-bar-hot');
});
hit.addEventListener('mouseleave',function(){tip.hidden=true;group.setAttribute('class','hv-bar-group');});
svg.appendChild(group);svg.appendChild(hit);
if((i%Math.max(1,Math.ceil(n/7))===0&&(n-1-i)>=Math.ceil(n/7)/2)||i===n-1)svg.appendChild(svgNode('text',{x:cx.toFixed(1),y:240,fill:'var(--muted)','font-size':11,'text-anchor':'middle'},d.day.slice(5)));
});
var legend=E('div',{'class':'hv-legend hv-legend-interactive'},[E('span',{'class':'hv-legend-item'},[E('i',{'style':'background:'+DOWN}),bi('Download ↓','Скачивание ↓')]),E('span',{'class':'hv-legend-item'},[E('i',{'style':'background:'+UP}),bi('Upload ↑','Отдача ↑')])]);
var select=E('select',{'class':'hv-traffic-scope','aria-label':bi('Traffic to show','Какой трафик показать'),'change':function(ev){onScope(ev.target.value);}},[E('option',{value:'vpn'},bi('Through the VPNs','Через VPN')),E('option',{value:'wan'},bi('Provider uplink (WAN), including encrypted VPN','Канал провайдера (WAN), включая зашифрованный VPN'))]);select.value=scope;
[svg,tip,legend].forEach(function(node){wrap.appendChild(node);});
return E('div',{},[E('div',{'class':'hv-native-actions'},[select]),wrap,E('p',{'class':'hv-step-note'},bi('WAN is everything sent over the provider link: the encrypted VPN tunnel packets plus the router\'s own service traffic. It is not LAN traffic outside the VPN; with the Kill Switch on (System readiness checks it) such traffic is blocked.','WAN — всё, что прошло по каналу провайдера: зашифрованные пакеты VPN-туннелей и служебный трафик самого роутера. Это не трафик устройств мимо VPN: при включённом Kill Switch (его проверяет «Готовность роутера») такой трафик блокируется.')),E('small',{},bi('Last '+n+' days, Europe/Berlin. A grey dash means there was no valid data that day (not zero traffic). Point at a day to see the numbers.','Последние '+n+' дней, Europe/Berlin. Серая черта означает, что за этот день нет достоверных данных (это не нулевой трафик). Наведите курсор на день, чтобы увидеть числа.'))]);
}
function trafficHistoryPanel(accounting){
function dateKey(date){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit',day:'2-digit'}).format(date);}
var today=dateKey(new Date()),section=E('section',{'class':'hv-chart-card','data-stats-reset':'traffic'},[E('h3',{},bi('Daily WAN and VPN traffic','Суточный трафик WAN и VPN'))]);
var wan=accounting.wan||{},vpnDays=accounting.days||{},wanDays=wan.days||{},days=Array.from(new Set(Object.keys(vpnDays).concat(Object.keys(wanDays)))).filter(function(day){return day<=today;}).sort().reverse();
var parts=today.split('-').map(Number),span=[];
for(var back=29;back>=0;back--)span.push(new Date(Date.UTC(parts[0],parts[1]-1,parts[2]-back)).toISOString().slice(0,10));
var chartHost=E('div',{});
function drawChart(){while(chartHost.firstChild)chartHost.removeChild(chartHost.firstChild);chartHost.appendChild(trafficDayChart(vpnDays,wanDays,span,trafficScope,function(value){trafficScope=value;drawChart();}));}
if(days.length){drawChart();section.appendChild(chartHost);}
var table=E('table',{'class':'table'},[E('tr',{},[bi('Date','Дата'),'WAN ↓','WAN ↑','VPN ↓','VPN ↑',bi('Observation gaps','Пропуски измерений')].map(function(title){return E('th',{},title);}))]);
function value(row,key){return row&&row.observed===true?E('td',{'data-sort-value':Number(row[key]||0)},bytes(Number(row[key]||0))):E('td',{},'—');}
days.slice(0,90).forEach(function(day){var w=wanDays[day],v=vpnDays[day];table.appendChild(E('tr',{},[E('td',{},day),value(w,'rx'),value(w,'tx'),value(v,'rx'),value(v,'tx'),E('td',{},String((w&&w.gaps||0)+(v&&v.gaps||0)))]));});
section.appendChild(table);
if(!days.length)section.appendChild(E('p',{},bi('No daily observations yet. Missing measurements are not zero traffic.','Суточных измерений пока нет. Отсутствие измерений не означает нулевой трафик.')));
section.appendChild(E('p',{},bi('WAN and VPN counters overlap, so do not add them together. A dash means there was no valid data that day. Up to 90 days are kept.','Счётчики WAN и VPN пересекаются, их нельзя складывать. Прочерк означает, что за этот день нет достоверных данных. Хранится до 90 дней.')));
if(accounting.rpc_aggregated||accounting.retention&&Object.keys(accounting.retention).length)section.appendChild(E('p',{'class':'alert-message warning'},[bi('Older measurements were aggregated or pruned to limit storage and RPC size. ','Старые измерения объединены или удалены, чтобы ограничить объём хранилища. '),errorCodeLink('HISTORY-PARTIAL')]));
return section;
}


var liveLogTimer=null;
function liveLampKind(profile,now){var s=profileHealth(profile,now).state;return s==='healthy'?'green':s==='checking'?'yellow':s==='failed'?'red':'grey';}
function renderLiveLog(status,rows,ns,inventory,stateNames){stateNames=stateNames||{};
if(typeof renderLiveTerminal==='function')return renderLiveTerminal(status,inventory);
var now=(typeof routerWall==='function'?routerWall():Date.now()/1000),interval=Number(((inventory||{}).settings||{}).interval)||10;
var fresh=!status.rpc_error&&!status.error&&Number.isFinite(status.time)&&now-status.time>=-5&&now-status.time<=90;
var light=autoLightModel(status,inventory||{},now);
function lamp(kind,title){return E('span',{'class':'hv-live-lamp hv-live-lamp-'+kind,'role':'img','aria-label':title,'title':title});}
function time(t,fallback){return E('span',{'class':'hv-log-time'},t?new Date(t*1000).toLocaleTimeString():fallback);}
var counter=E('span',{'class':'hv-live-age'}),bar=E('span',{'class':'hv-live-bar-fill'}),next=E('span',{'class':'hv-live-next'});
var head=E('div',{'class':'hv-live-head'},[E('span',{'class':'hv-live-dot hv-live-dot-'+(fresh?'on':'off'),'aria-hidden':'true'}),E('strong',{},fresh?bi('LIVE','В ЭФИРЕ'):bi('NO DATA','НЕТ ДАННЫХ')),counter,E('span',{'class':'hv-live-bar','aria-hidden':'true'},bar),next]);
function tick(){
var t=(typeof routerWall==='function'?routerWall():Date.now()/1000),age=Number.isFinite(status.time)?Math.max(0,t-status.time):null;
counter.textContent=age==null?'':bi('updated '+Math.round(age)+' s ago','обновлено '+Math.round(age)+' с назад');
var share=age==null?0:Math.min(1,age/interval);bar.style.width=Math.round(share*100)+'%';
next.textContent=age==null?'':(age>=interval?bi('check is due…','проверка вот-вот…'):bi('next check in about '+Math.max(1,Math.round(interval-age))+' s','следующая проверка через ~'+Math.max(1,Math.round(interval-age))+' с'));
}
tick();if(liveLogTimer)clearInterval(liveLogTimer);liveLogTimer=setInterval(function(){if(!document.body.contains(head)){clearInterval(liveLogTimer);liveLogTimer=null;return;}tick();},1000);
var monitorKind=fresh?'green':status.rpc_error?'red':'yellow';
function pill(kind,text){return E('strong',{'class':'hv-badge hv-health-'+kind},text);}
function row(cls,t,fallback,lampNode,name,status){return E('div',{'class':cls||'notice'},[time(t,fallback),lampNode,E('strong',{'class':'hv-log-name'},name),E('span',{'class':'hv-log-status'},status)]);}
var monitorKind=fresh?'green':status.rpc_error?'red':'yellow';
var kindToHealth={green:'healthy',yellow:'checking',red:'failed',grey:'unknown'};
var autoKind=autoLampColor(light,false);
var terminal=E('pre',{'class':'hv-live-terminal'},[
E('div',{'class':'hv-live-colnames','aria-hidden':'true'},[E('span',{},bi('Time','Время')),E('span',{},''),E('span',{},bi('What','Что')),E('span',{},bi('Status','Статус'))]),
row('notice',status.time,'—',lamp(monitorKind,fresh?bi('Monitoring works','Мониторинг работает'):bi('No fresh data','Нет свежих данных')),'HomenS.AI monitor',status.error?badge(status.error):pill(kindToHealth[monitorKind],fresh?'OK':bi('No fresh data','Нет свежих данных'))),
row('notice',ns.time,'—',lamp(autoKind,light.title),'Auto VPN',pill(kindToHealth[autoKind]||'unknown',autoStateText(light)))]);
rows.slice(0,20).forEach(function(p){
terminal.appendChild(row(p.code?'error':'notice',p.time,'—:—:—',lamp(liveLampKind(p,now),profileHealth(p,now).label),p.protocol+' / '+serverTitle(p),healthBadge(p)));
});
return E('div',{'class':'hv-live'},[head,terminal]);
}

var errorLinkObserver=null,errorLinkTimer=null;
var ERROR_LINK_SKIP='a,button,script,style,textarea,input,select,option,.hv-errtable,.hv-ai-prompt,.hv-cmd,.hv-errlink';
function findErrorCodes(text){
var pattern=/\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*\b/g,match,found=[];
while((match=pattern.exec(text))){
var code=match[0];
if(code.length<5||!(Object.prototype.hasOwnProperty.call(ERROR_GROUP_OF,code)||(typeof errorFamilyOf==='function'&&errorFamilyOf(code))))continue;
found.push({code:code,index:match.index});
}
return found;
}
function linkifyErrorCodes(root){
if(!root||typeof ERROR_GROUP_OF==='undefined')return;
var walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,null),nodes=[],node;
while((node=walker.nextNode())){
if(!node.nodeValue||node.nodeValue.length<5)continue;
var parent=node.parentElement;if(!parent||parent.closest(ERROR_LINK_SKIP))continue;
if(findErrorCodes(node.nodeValue).length)nodes.push(node);
}
if(!nodes.length)return;
if(errorLinkObserver)errorLinkObserver.disconnect();
nodes.forEach(function(textNode){
var text=textNode.nodeValue,last=0,frag=document.createDocumentFragment(),changed=false;
findErrorCodes(text).forEach(function(hit){
var code=hit.code;
if(hit.index>last)frag.appendChild(document.createTextNode(text.slice(last,hit.index)));
var link=document.createElement('a');link.href='#events';link.className='hv-errlink hv-errlink-inline';link.textContent=code;link.title=bi('Open the description of this code','Открыть описание этого кода');
(function(c){link.addEventListener('click',function(ev){ev.preventDefault();showErrorCode(c);});})(code);
frag.appendChild(link);last=hit.index+code.length;changed=true;
});
if(!changed)return;
if(last<text.length)frag.appendChild(document.createTextNode(text.slice(last)));
textNode.parentNode.replaceChild(frag,textNode);
});
if(errorLinkObserver)errorLinkObserver.observe(root,{childList:true,subtree:true});
}
function installErrorLinks(root){
if(!root||typeof MutationObserver==='undefined')return;
if(errorLinkObserver)errorLinkObserver.disconnect();
errorLinkObserver=new MutationObserver(function(){if(errorLinkTimer)clearTimeout(errorLinkTimer);errorLinkTimer=setTimeout(function(){linkifyErrorCodes(root);},120);});
errorLinkObserver.observe(root,{childList:true,subtree:true});
linkifyErrorCodes(root);
}

var pageViewportStates=Object.create(null);
function capturePageViewport(root,page){
if(!root||!root.isConnected)return null;
var section=root.querySelector('[data-hv-page="'+page+'"]')||root;
var saved={page:page,x:window.scrollX||0,y:window.scrollY||window.pageYOffset||0,anchor:null,details:[]};
var candidates=section.querySelectorAll('#hv-auto-live-chart,#hv-auto-day-chart,[data-error-code]');
for(var i=0;i<candidates.length;i++){
var node=candidates[i],rect=node.getBoundingClientRect();
if(rect.bottom>0&&rect.top<(window.innerHeight||800)){
saved.anchor={id:node.id||null,code:node.getAttribute('data-error-code'),top:rect.top};break;
}
}
section.querySelectorAll('details').forEach(function(node,index){saved.details.push({index:index,key:typeof node.getAttribute==='function'?node.getAttribute('data-auto-disclosure'):null,open:node.open});});
return saved;
}
function restorePageViewport(root,saved){
if(!root||!root.isConnected||!saved||!Number.isFinite(saved.y))return;
var section=root.querySelector('[data-hv-page="'+saved.page+'"]')||root;
var details=section.querySelectorAll('details');
(Array.isArray(saved.details)?saved.details.slice(0,1000):[]).forEach(function(item){
if(!item)return;var node=null;
if(typeof item.key==='string'&&/^[a-z][a-z0-9-]{0,63}$/.test(item.key))node=section.querySelector('details[data-auto-disclosure="'+item.key+'"]');
else if(Number.isSafeInteger(item.index)&&item.index>=0)node=details[item.index];
if(node)node.open=item.open===true;
});
var top=saved.y,anchor=saved.anchor,node=null;
if(anchor&&Number.isFinite(anchor.top)){
if(anchor.id==='hv-auto-live-chart'||anchor.id==='hv-auto-day-chart')node=section.querySelector('#'+anchor.id);
else if(typeof anchor.code==='string'&&/^[A-Z0-9*-]{1,96}$/.test(anchor.code))node=section.querySelector('[data-error-code="'+anchor.code+'"]');
if(node)top=(window.scrollY||window.pageYOffset||0)+node.getBoundingClientRect().top-anchor.top;
}
window.scrollTo({left:Number.isFinite(saved.x)?saved.x:0,top:Math.max(0,top),behavior:'instant'});
}
function rememberPageViewport(root,page){var saved=capturePageViewport(root,page);if(saved)pageViewportStates[page]=saved;return saved;}
function revisitPageViewport(root,page){restorePageViewport(root,pageViewportStates[page]||{page:page,x:0,y:0,details:[]});}
var PAGE_FOCUS_SELECTOR='button,a[href],summary,input[type=checkbox],input[type=radio],input[type=range],select';
function restorePageControlFocus(pages,saved){
if(!saved||!pages[saved.page])return;
var page=pages[saved.page],node=saved.node;
if(!node||!page.contains(node))node=Array.from(page.querySelectorAll(PAGE_FOCUS_SELECTOR)).find(function(el){return el.tagName===saved.tag&&el.getAttribute('aria-label')===saved.label&&el.textContent===saved.text;});
if(node)node.focus({preventScroll:true});
}
function installViewportPersistence(root,getPage){
window.addEventListener('pagehide',function(){
try{rememberPageViewport(root,getPage());sessionStorage.setItem('homensai-vpn-viewports',JSON.stringify({path:window.location.pathname,time:Date.now(),pages:pageViewportStates}));}catch(error){}
});
try{
var navigation=performance.getEntriesByType('navigation')[0];
if(!navigation||['reload','back_forward'].indexOf(navigation.type)<0)return;
var old=JSON.parse(sessionStorage.getItem('homensai-vpn-viewports')||'null');
if(!old||old.path!==window.location.pathname||Date.now()-old.time>86400000)return;
Object.keys(old.pages||{}).slice(0,20).forEach(function(key){
var value=old.pages[key];
if(/^[a-z]+$/.test(key)&&value&&value.page===key&&Number.isFinite(value.y)&&value.y>=0&&value.y<10000000)pageViewportStates[key]=value;
});
requestAnimationFrame(function(){revisitPageViewport(root,getPage());});
}catch(error){}
}

function resetPageViewport(root,page){
pageViewportStates[page]={page:page,x:0,y:0,details:[]};
revisitPageViewport(root,page);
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
Object.assign(JOURNAL_TYPES,{"CANCELLED": {"code": "EVENT-COMMAND-CANCELLED", "label": ["Command cancelled", "Команда отменена"], "message": ["The requested operation was cancelled", "Запрошенная операция отменена"], "meaning": ["Cancellation was recorded. The resulting route or cleanup still requires its own confirmation.", "Зафиксирована отмена. Итоговый маршрут или завершение очистки подтверждаются отдельно."], "level": "warning"}, "CLAIMED": {"code": "EVENT-COMMAND-ACCEPTED", "label": ["Command accepted", "Команда принята"], "message": ["The controller accepted the command for processing", "Контроллер принял команду в обработку"], "meaning": ["The worker accepted this command. It has not yet proved that the routing action completed.", "Исполнитель принял команду. Это ещё не доказывает завершение действия с маршрутом."], "level": "warning"}, "QUEUED": {"code": "EVENT-COMMAND-QUEUED", "label": ["Command queued", "Команда в очереди"], "message": ["The command is waiting in the queue", "Команда ожидает выполнения в очереди"], "meaning": ["Queue acceptance is separate from execution and verified completion.", "Принятие в очередь отличается от выполнения и подтверждённого завершения."], "level": "warning"}, "IDLE": {"code": "EVENT-CONTROLLER-IDLE", "label": ["Waiting for a command", "Ожидание команды"], "message": ["The operation handler is idle", "Исполнитель операций ожидает команду"], "meaning": ["This handler has no active operation. It does not alone prove that global Auto is off or either channel is unhealthy.", "У этого исполнителя нет активной операции. Это само по себе не доказывает выключение общего Auto или неисправность канала."], "level": "ok"}, "UNCONFIRMED": {"code": "EVENT-RESULT-NEEDS-VERIFICATION", "label": ["Verify the result", "Нужна проверка результата"], "message": ["The operation result has not been verified", "Фактический результат операции ещё не проверен"], "meaning": ["The saved data does not confirm actual completion. Inspect current state before repeating the action; do not invent successful routing.", "Сохранённые данные не подтверждают фактическое выполнение. Перед повтором сверьте текущее состояние; успешная маршрутизация не предполагается."], "level": "warning"}});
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
function journalStateText(entry){var t=journalDefinition(entry);return bi(t.label[0],t.label[1]);}
function ensureJournalDictionary(){
if(typeof ERROR_ROWS==='undefined'||typeof ERROR_GROUPS==='undefined'||typeof ERROR_GROUP_OF==='undefined')return;
if(!ERROR_GROUPS.some(function(g){return g[0]==='journal';}))ERROR_GROUPS.unshift(['journal',['Events and states','События и состояния']]);
Object.keys(JOURNAL_TYPES).forEach(function(key){var t=JOURNAL_TYPES[key];if(!ERROR_ROWS.some(function(r){return r[0]===t.code;}))ERROR_ROWS.push([t.code,'journal',t.label[0],t.label[1],t.meaning[0],t.meaning[1],t.message[0]+'. Read the separate saved reason code if present; observation and a confirmed route change are different.',t.message[1]+'. При наличии смотрите отдельный сохранённый код причины; наблюдение и подтверждённая смена маршрута различаются.']);ERROR_GROUP_OF[t.code]='journal';});
['OPERATOR-MANUAL','OPERATOR-RETURN'].forEach(function(code){var r=ERROR_ROWS.find(function(r){return r[0]===code;});if(r){r[2]=code==='OPERATOR-MANUAL'?'Manual-channel control command':'Return-control command';r[3]=code==='OPERATOR-MANUAL'?'Команда ручного выбора канала':'Команда возврата маршрута';r[4]='This is the manual-control command family, not proof that a human clicked. The recorded initiator distinguishes operator, automation, test or programmatic access.';r[5]='Это семейство команд ручного управления, а не доказательство нажатия человеком. Сохранённый инициатор различает оператора, автоматику, тест или программный доступ.';}});
if(typeof errorDbSync==='function')errorDbSync(ERROR_ROWS);  // a12-98: the names of the journal rows follow the database too
}
function journalDescriptionLink(entry,status,stateOnly,extra){
var t=journalDefinition(entry),code=t.code;
if(!stateOnly)return E('span',{'class':'hv-journal-description'},journalMessage(entry,status,true)+(extra||''));
return E('a',{'href':'#events','class':'hv-errlink hv-journal-state','data-journal-description':code,'data-original-state':entry.state,'title':bi('Open the event explanation','Открыть расшифровку события'),'click':function(ev){ev.preventDefault();ensureJournalDictionary();showErrorCode(code);}},(stateOnly?journalStateText(entry):journalMessage(entry,status,true))+(extra||''));
}
var EVENT_SEVERITY={critical:[3,'Critical','Критичная','#d93025'],medium:[2,'Medium','Среднекритичная','#e37400'],low:[1,'Non-critical','Некритичная','#1e8e3e']};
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
function eventSeverity(row){
row=row||{};var best=null;
[row.code==='OK'?'':row.code,row.fault].forEach(function(c){if(typeof c==='string'&&c){var l=codeSeverity(c)||'medium';if(!best||EVENT_SEVERITY[l][0]>EVENT_SEVERITY[best][0])best=l;}});
return best||(row.code==='OK'?'low':codeSeverity(row.state)||'medium');
}
function eventSeverityText(level){var t=EVENT_SEVERITY[level]||EVENT_SEVERITY.medium;return bi(t[1],t[2]);}
function renderEventSeverity(row){var level=eventSeverity(row);return E('span',{'data-severity':level},[E('span',{'aria-hidden':'true','style':'color:'+EVENT_SEVERITY[level][3]},'● '),eventSeverityText(level)]);}
var EVENT_VIEW={query:'',sort:'time',desc:true,expanded:false,page:0,stored:null,busy:false,error:null,request:0};
function journalHistoryDays(status){
var values=[((status.accounting||{}).reliability||{}).detail_days,(status.native_history||{}).detail_days].filter(function(n){return Number.isInteger(n)&&n>=1&&n<=7;});
return values.length?Math.min.apply(Math,values):7;
}
function renderChannelBadge(model){
if(!model)return null;
var main=bi('Main channel','Основной канал'),reserve=bi('Reserve channel','Резервный канал');
var label=model.phase==='confirmed'?bi('Confirmed transition: ','Подтверждённый переход: '):model.phase==='pending'?bi('Switching in progress: ','Идёт переключение: '):model.phase==='failed'?bi('Connection failed: ','Ошибка соединения: '):bi('Connection recovered: ','Соединение восстановлено: ');
label+=model.from?(model.from==='source'?main:reserve)+' → '+(model.to==='source'?main:reserve):(model.to==='source'?main:reserve);
var colors={source:'neutral',target:'neutral'};
if(model.phase==='pending'){colors.source='pending';colors.target='pending';}
else if(model.phase==='confirmed'){colors[model.from]='failed';colors[model.to]='working';}
else colors[model.to]=model.phase==='failed'?'failed':'working';
function circle(role,letter,title){return E('span',{'class':'hv-channel-dot hv-channel-'+colors[role],'data-channel-role':role,'aria-hidden':'true','title':title},letter);}
var reverse=model.from==='target',moving=model.phase==='pending';
return E('span',{'class':'hv-channel-badge'+(moving?' hv-channel-moving':'')+(reverse?' hv-channel-reverse':''),'data-channel-phase':model.phase,'role':'img','aria-label':label,'title':label},[
circle('source','M',main),E('span',{'class':'hv-channel-arrow','aria-hidden':'true'},model.from?(reverse?'←':'→'):'·'),circle('target','R',reserve)]);
}
function journalChannelModel(entry){
var transition=savedTransition(entry);
if(transition.present){
if(!transition.to||!transition.changed||transition.unchanged||transition.reapply||transition.outcome==='refused')return null;
if(transition.completed&&['committed','restored'].indexOf(transition.outcome)>=0)return {phase:'confirmed',from:transition.from,to:transition.to};
if(!transition.completed&&['APPLYING','WAIT-CLIENT','ARMED','RESTORING'].indexOf(entry.state)>=0)return {phase:'pending',from:transition.from,to:transition.to};
return null;
}
var pair=entry.source&&entry.target&&entry.source!==entry.target;
if(pair&&['APPLYING','WAIT-CLIENT','ARMED'].indexOf(entry.state)>=0)return {phase:'pending',from:'source',to:'target'};
if(pair&&entry.state==='RESTORING')return {phase:'pending',from:'target',to:'source'};
if(pair&&(entry.return_primary===true||entry.state==='ROLLED-BACK'&&entry.original_restored===true))return {phase:'confirmed',from:'target',to:'source'};
if(pair&&['COMMITTED','STOPPED-ON-RESERVE'].indexOf(entry.state)>=0)return {phase:'confirmed',from:'source',to:'target'};
if(['source','target'].indexOf(entry.role)>=0){
if(entry.state==='RECOVERY'||entry.kind==='RECOVERY')return {phase:'recovered',to:entry.role};
if(entry.state==='FAILURE'||entry.kind==='FAILURE'||entry.level==='error')return {phase:'failed',to:entry.role};
}
return null;
}
function renderJournalChannelBadge(entry){return renderChannelBadge(journalChannelModel(entry));}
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
function journalDescriptionContent(entry,status,extra){
var nodes=[journalDescriptionLink(entry,status,false,extra),' · ',E('a',{'href':'#events','class':'hv-errlink','data-journal-code':journalDefinition(entry).code,'title':bi('Open the event explanation','Открыть расшифровку события'),'click':function(ev){ev.preventDefault();ensureJournalDictionary();showErrorCode(journalDefinition(entry).code);}},journalDefinition(entry).code)];
if(entry.code&&entry.code!=='OK'&&entry.code!==journalDefinition(entry).code){
var known=journalCodeRow(entry.code),target=known?known[0]:journalDefinition(entry).code;
nodes.push(' · ',E('a',{'href':'#events','class':'hv-errlink','data-journal-cause':target,'title':bi('Explain the recorded diagnostic code','Расшифровать сохранённый диагностический код'),'click':function(ev){ev.preventDefault();ensureJournalDictionary();showErrorCode(target);}},entry.code));
}
return E('span',{'class':'hv-journal-description-content'},nodes);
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
function filteredJournalRows(rows,status,query,sort,desc){
var needle=String(query||'').trim().toLocaleLowerCase();
return rows.filter(function(row){return !needle||[row.state,journalStateText(row),eventSeverityText(eventSeverity(row)),row.kind,row.code,row.profile,row.origin,journalMessage(row,status),new Date(row.time*1000).toLocaleString()].join(' ').toLocaleLowerCase().includes(needle);}).sort(function(a,b){var compared=sort==='state'?journalStateText(a).localeCompare(journalStateText(b)):sort==='severity'?EVENT_SEVERITY[eventSeverity(a)][0]-EVENT_SEVERITY[eventSeverity(b)][0]:a.time-b.time;return (desc?-compared:compared)||b.time-a.time||a.key.localeCompare(b.key);});
}
function renderEventHistory(status){
EVENT_VIEW.status=status;
if(EVENT_VIEW.root&&EVENT_VIEW.language===locale){if(!EVENT_VIEW.stored&&!EVENT_VIEW.expanded&&!EVENT_VIEW.query)EVENT_VIEW.draw();return EVENT_VIEW.root;}
EVENT_VIEW.language=locale;
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000,host=E('section',{'class':'hv-chart-card','data-event-history':'1','data-stats-reset':'auto'}),tableHost=E('div'),note=E('p',{'role':'status'});
var query=E('input',{'type':'search','class':'hv-search','maxlength':'256','aria-label':bi('Search all retained events','Поиск по всем сохранённым событиям'),'placeholder':bi('Search words, state or error code','Поиск по словам, состоянию или коду'),'input':function(ev){EVENT_VIEW.query=ev.target.value.slice(0,256);EVENT_VIEW.page=0;if(!EVENT_VIEW.stored)load();draw();}});query.value=EVENT_VIEW.query;
var order=E('select',{'aria-label':bi('Sort event history','Сортировка истории'),'change':function(ev){EVENT_VIEW.sort=['state','severity'].indexOf(ev.target.value)>=0?ev.target.value:'time';EVENT_VIEW.page=0;draw();}},[E('option',{value:'time'},bi('Date and time','Дата и время')),E('option',{value:'severity'},bi('Severity','Критичность')),E('option',{value:'state'},bi('State','Состояние'))]);order.value=EVENT_VIEW.sort;
var direction=E('button',{'type':'button','class':'cbi-button','click':function(){EVENT_VIEW.desc=!EVENT_VIEW.desc;draw();}});
var more=E('button',{'type':'button','class':'cbi-button','aria-expanded':EVENT_VIEW.expanded?'true':'false','click':function(){EVENT_VIEW.expanded=!EVENT_VIEW.expanded;EVENT_VIEW.page=0;if(EVENT_VIEW.expanded&&!EVENT_VIEW.stored)load();draw();}});
async function load(){
if(EVENT_VIEW.busy)return;EVENT_VIEW.busy=true;EVENT_VIEW.error=null;var request=++EVENT_VIEW.request;draw();
try{
var call=rpc.declare({object:'homensai-vpn',method:'statistics',params:['kind','after','until'],expect:{}});
var records=await Promise.all([fetchStoredStatistics('controller',call),fetchStoredStatistics('failures',call)]);
if(request===EVENT_VIEW.request)EVENT_VIEW.stored={controller:records[0],failures:records[1]};
}catch(error){if(request===EVENT_VIEW.request)EVENT_VIEW.error='STATISTICS-READ-FAILED';}
finally{if(request===EVENT_VIEW.request){EVENT_VIEW.busy=false;draw();}}
}
function draw(){
var status=EVENT_VIEW.status,now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
while(tableHost.firstChild)tableHost.removeChild(tableHost.firstChild);
var rows=filteredJournalRows(journalRows(status,EVENT_VIEW.stored,now),status,EVENT_VIEW.query,EVENT_VIEW.sort,EVENT_VIEW.desc),size=EVENT_VIEW.expanded?500:20;
EVENT_VIEW.page=Math.max(0,Math.min(EVENT_VIEW.page,Math.max(0,Math.ceil(rows.length/size)-1)));
var selected=rows.slice(EVENT_VIEW.page*size,(EVENT_VIEW.page+1)*size),table=E('table',{'class':'table hv-event-history','data-hv-no-sort':'1'},[
E('thead',{},E('tr',{},[bi('Date and time','Дата и время'),bi('Severity','Критичность'),bi('State','Состояние'),bi('Event','Событие')].map(function(label){return E('th',{},label);}))),
E('tbody',{},selected.map(function(row){return E('tr',{'data-event-key':row.key},[E('td',{},new Date(row.time*1000).toLocaleString()),E('td',{},renderEventSeverity(row)),E('td',{},[renderJournalChannelBadge(row),journalDescriptionLink(row,status,true)].filter(Boolean)),E('td',{},journalDescriptionContent(row,status))]);}))]);
tableHost.appendChild(E('div',{'class':'hv-dv-tablewrap'},table));
if(EVENT_VIEW.expanded&&rows.length>size){
tableHost.appendChild(E('div',{'class':'hv-native-actions'},[
E('button',{'type':'button','class':'cbi-button','disabled':EVENT_VIEW.page===0?'':null,'click':function(){EVENT_VIEW.page--;draw();}},bi('Previous','Назад')),
E('span',{},String(EVENT_VIEW.page+1)+' / '+Math.ceil(rows.length/size)),
E('button',{'type':'button','class':'cbi-button','disabled':(EVENT_VIEW.page+1)*size>=rows.length?'':null,'click':function(){EVENT_VIEW.page++;draw();}},bi('Next','Далее'))]));
}
direction.textContent=EVENT_VIEW.desc?bi('Descending ↓','По убыванию ↓'):bi('Ascending ↑','По возрастанию ↑');
more.textContent=(EVENT_VIEW.expanded?'▾ ':'▸ ')+(EVENT_VIEW.expanded?bi('Show 20 rows','Свернуть до 20 строк'):bi('More history','Остальная история'))+' · '+rows.length;more.setAttribute('aria-expanded',EVENT_VIEW.expanded?'true':'false');
more.disabled=EVENT_VIEW.busy;
note.textContent=EVENT_VIEW.busy?bi('Reading saved history…','Чтение сохранённой истории…'):EVENT_VIEW.error||(!EVENT_VIEW.stored?bi('Showing recent events. Press "More history" to see all.','Показаны последние события. Чтобы увидеть все, нажмите «Остальная история».'):bi('Search and sorting cover the full downloaded retained snapshot. Storage/count limits and unobserved gaps remain explicit.','Поиск и сортировка охватывают весь загруженный снимок за выбранный срок. Ограничения хранения и пропуски сохраняются.'));
if(EVENT_VIEW.stored){
var records=[EVENT_VIEW.stored.controller,EVENT_VIEW.stored.failures],limited=records.some(function(r){var s=r.summary||{};return r.storage_notice||s.details_dropped>0||s.detail_budget_dropped>0||s.weekly_detail_complete===false;});
if(limited)note.textContent+=' '+bi('Some saved details are unavailable or were dropped by the storage limit. This is not a complete record of every event.','Часть сохранённых подробностей недоступна или удалена по лимиту хранилища. Это не полный список всех произошедших событий.');
}
}
host.appendChild(E('h3',{},bi('Events and errors: saved history','События и ошибки: сохранённая история')));host.appendChild(E('div',{'class':'hv-native-actions'},[query,order,direction]));host.appendChild(note);host.appendChild(tableHost);host.appendChild(more);
host.appendChild(E('small',{},bi('The live terminal shows these real observations as they arrive. Its one-second screen heartbeat is not a persisted router event. Detailed controller/failure records are retained for the configured 1–7 days within bounded stores.','Живой терминал показывает эти реальные наблюдения по мере получения. Секундный heartbeat экрана не является сохранённым событием роутера. Подробности контроллера/сбоев хранятся выбранные 1–7 дней в ограниченных журналах.')));EVENT_VIEW.root=host;EVENT_VIEW.draw=draw;draw();return host;
}

function spanText(s){
if(!Number.isFinite(s)||s<0)return '—';
if(s<10)return Math.round(s*1000)+bi(' ms',' мс');  // owner 01.11: fast switches are 0.5-0.8 s, never "0 s"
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
function renderSwitchStats(status){
LAZY_HELP.switchStatus=status;var host=renderLazyPage('switches'),item=LAZY_HELP.hosts.switches;
if(LAZY_HELP.api&&item.requested){while(host.firstChild)host.removeChild(host.firstChild);host.appendChild(LAZY_HELP.api.renderSwitchPage(switchStatsModel(status)));item.ready=true;}
return host;
}

var LIVE_TERMINAL={root:null,pinned:null,body:null,clock:null,followButton:null,frame:null,inventory:null,entries:[],seen:new Set(),following:true,scrollTop:0,anchor:null,restorePending:false,timer:null,language:null};
function terminalLimit(){var n=((LIVE_TERMINAL.inventory||{}).settings||{}).live_log_limit;return Number.isInteger(n)&&n>=1&&n<=2000?n:2000;}
function terminalTime(stamp){return new Date(stamp*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});}
function terminalLine(entry,status){
var node=E('div',{'class':'hv-terminal-line hv-terminal-'+(entry.level||'info'),'data-log-key':entry.key},[E('time'),E('span')]);
terminalUpdateLine(node,entry,status);return node;
}
function terminalUpdateLine(node,entry,status){
var first=Number.isFinite(entry.firstTime)?entry.firstTime:entry.time,count=entry.count||1;
node.children[0].setAttribute('datetime',new Date(first*1000).toISOString());
node.children[0].textContent=terminalTime(first)+(first===entry.time?'':' — '+terminalTime(entry.time));
var content=node.children[1];content.textContent='';
var badge=renderJournalChannelBadge(entry);if(badge)content.appendChild(badge);
content.appendChild(journalDescriptionContent(entry,status,count>1?' · '+bi('repeated ','повторено ')+count+' '+bi('times','раз'):''));
node.setAttribute('data-repeat-count',String(count));
}
function terminalSignature(entry){
return JSON.stringify([entry.origin||'',entry.profile||'',entry.role||'',entry.state||'',entry.kind||'',entry.code||'',entry.level||'',entry.source||'',entry.target||'',entry.original_restored===true,entry.return_primary===true,entry.action_source||'']);
}
function terminalGroups(entries){
var groups=[];
entries.forEach(function(entry){
if(entry.heartbeat)return;
var signature=terminalSignature(entry),last=groups[groups.length-1];
if(last&&last.signature===signature){last.firstTime=entry.time;last.count++;last.key=entry.key;}
else groups.push(Object.assign({},entry,{firstTime:entry.time,count:1,signature:signature}));
});return groups;
}
function terminalRenderRuns(){
var state=LIVE_TERMINAL,body=state.body,groups=terminalGroups(state.entries),existing=new Map(),keep=new Set();
Array.from(body.children).forEach(function(node){existing.set(node.getAttribute('data-log-key'),node);});
groups.forEach(function(entry,index){
var node=existing.get(entry.key);
if(node)terminalUpdateLine(node,entry,state.frame);else node=terminalLine(entry,state.frame);
keep.add(node);if(body.children[index]!==node)body.insertBefore(node,body.children[index]||null);
});
Array.from(body.children).forEach(function(node){if(!keep.has(node))body.removeChild(node);});
}
function terminalLaidOut(body){return body&&body.isConnected!==false&&body.clientHeight>0;}
function terminalAnchor(body){
var top=body.scrollTop||0,measured=typeof body.getBoundingClientRect==='function',bodyTop=measured?body.getBoundingClientRect().top:0,y=0,result=null;
Array.from(body.children).some(function(node){
var height=node.offsetHeight||0,start=measured?node.getBoundingClientRect().top-bodyTop+top:y;y+=height;
if(start+height>top){result={key:node.getAttribute('data-log-key'),offset:top-start};return true;}return false;
});return result;
}
function terminalRestoreView(){
var state=LIVE_TERMINAL,body=state.body;if(!terminalLaidOut(body))return;
var node=state.anchor&&Array.from(body.children).find(function(n){return n.getAttribute('data-log-key')===state.anchor.key;}),top=state.scrollTop;
if(state.following)top=0;
else if(node){
var start=0;if(typeof body.getBoundingClientRect==='function')start=node.getBoundingClientRect().top-body.getBoundingClientRect().top+body.scrollTop;
else Array.from(body.children).some(function(n){if(n===node)return true;start+=n.offsetHeight||0;return false;});
top=start+state.anchor.offset;
}
body.scrollTop=Math.max(0,top);state.scrollTop=body.scrollTop;state.restorePending=false;
state.anchor=state.following?null:terminalAnchor(body);
}
function terminalAppend(entry,deferRender){
var state=LIVE_TERMINAL,body=state.body;if(!body||entry.heartbeat)return;
if(!deferRender){
if(state.restorePending)terminalRestoreView();
if(!state.following&&terminalLaidOut(body)){state.anchor=terminalAnchor(body);state.scrollTop=body.scrollTop;}
}
var index=0;while(index<state.entries.length&&state.entries[index].time>entry.time)index++;
if(index>=terminalLimit())return;
state.entries.splice(index,0,entry);
while(state.entries.length>terminalLimit())state.entries.pop();
if(deferRender)return true;
terminalRenderRuns();
state.restorePending=true;terminalRestoreView();return true;
}
function terminalPinned(now){
var state=LIVE_TERMINAL,status=state.frame||{},inventory=state.inventory||{},rows=status.profiles||[],fresh=!status.rpc_error&&!status.error&&observationFresh(status,now);
while(state.pinned.firstChild)state.pinned.removeChild(state.pinned.firstChild);
state.clock.textContent=terminalTime(now);
function line(kind,name,text){return E('div',{'class':'hv-terminal-status'},[E('span',{'class':'hv-check-lamp hv-check-'+kind,'aria-hidden':'true'}),E('strong',{},name),E('span',{},text)]);}
var speedPaused=status.speed_pause&&status.speed_pause.active;
state.pinned.appendChild(line(speedPaused?'yellow':fresh?'green':'red','HomenS.AI monitor',speedPaused?bi('Paused for speed test','Пауза для теста скорости'):fresh?'OK · '+bi('last router observation ','последнее наблюдение роутера ')+terminalTime(status.time):bi('No fresh verified data','Нет свежих проверенных данных')));
var light=autoLightModel(status,inventory,now),autoKind=autoLampColor(light,speedPaused),running=autoKind==='green';
state.pinned.appendChild(line(autoKind,'Auto VPN',autoStateText(light)+' · '+light.title+(running?' · '+bi('Activation: ','Активация: ')+journalSourceLabel((status.auto_control||{}).activation_source):'')));
rolePairIds(status,inventory,now).map(function(id,index){
var p=rows.find(function(p){return p.id===id;}),use=p?channelDisplayUse(p,status,inventory):null;
var rank=use&&use.kind==='green'?0:use&&use.kind==='yellow'?1:use&&use.kind==='red'?3:2;
return {p:p,use:use,index:index,rank:rank};
}).sort(function(a,b){return a.rank-b.rank||a.index-b.index;}).forEach(function(row){
var p=row.p,use=row.use,index=row.index;
var measurement=(typeof channelDelayModel==='function'?channelDelayModel:channelPingModel)(p,status,now),delay=measurement.rtt_ms===null?'— · '+measurement.text:measurement.text;
state.pinned.appendChild(line(use?use.kind:'grey',index===0?bi('Primary channel','Основной канал'):bi('Reserve channel','Резервный канал'),p?use.label+(use.code?' · '+use.code:'')+' · '+endpointText(p,now)+' · '+delay:bi('No VPN selected','VPN не выбран')));
});
state.followButton.textContent=state.following?bi('Newest records on top','Новые записи сверху'):bi('Return to live ↑','К текущим событиям ↑');state.followButton.setAttribute('aria-pressed',state.following?'true':'false');
}
function terminalTick(){
var state=LIVE_TERMINAL;
if(!state.root||!document.body.contains(state.root)){if(state.timer){clearInterval(state.timer);state.timer=null;}return;}
var section=typeof state.root.closest==='function'?state.root.closest('[data-hv-page]'):null;if(section&&section.hidden)return;
if(state.restorePending)terminalRestoreView();
var now=typeof statusNow==='function'?statusNow(state.frame):Date.now()/1000;terminalPinned(now);
}
function renderLiveTerminal(status,inventory){
var state=LIVE_TERMINAL,now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
if(state.restorePending)terminalRestoreView();
if(!state.following&&terminalLaidOut(state.body)){state.anchor=terminalAnchor(state.body);state.scrollTop=state.body.scrollTop;}
state.frame=status;state.inventory=inventory||{};
var oldCount=state.entries.length;
state.entries=state.entries.filter(function(e){return e.time>=now-journalHistoryDays(status)*86400;}).slice(0,terminalLimit());
if(!state.root||state.language!==locale){
state.language=locale;state.pinned=E('div',{'class':'hv-terminal-pinned','data-terminal-pinned':'1'});state.clock=E('time');
state.body=E('div',{'class':'hv-terminal-scrollback','role':'log','aria-label':bi('Live observations, repeated states grouped, newest first','Живые наблюдения, повторы объединены, новые сверху'),'tabindex':'0','scroll':function(){if(state.restorePending||!terminalLaidOut(state.body))return;state.following=state.body.scrollTop<28;state.scrollTop=state.body.scrollTop;state.anchor=state.following?null:terminalAnchor(state.body);}});
state.followButton=E('button',{'type':'button','class':'cbi-button','click':function(){state.following=true;state.anchor=null;state.restorePending=true;terminalRestoreView();terminalPinned(typeof statusNow==='function'?statusNow(state.frame):Date.now()/1000);}});
state.root=E('div',{'class':'hv-live','data-live-terminal':'1'},[
E('div',{'class':'hv-live-head'},[state.clock,state.followButton]),
E('div',{'class':'hv-linux-terminal'},[state.pinned,state.body]),
E('small',{},[bi('Clock: 1 second; no timer messages. Consecutive identical events share a time range and repeat count. The buffer size is set in Monitoring and history retention (1–2000 observations). Network checks retain their configured cadence; recorded events are in ','Часы: 1 секунда, без сообщений таймера. Подряд повторяющиеся события объединены: диапазон времени и число повторов. Размер буфера задаётся в «Мониторинг и хранение истории» (1–2000 наблюдений). Интервал сетевых проверок не меняется; сохранённые события — в '),E('a',{'href':'#events'},bi('Events and errors','Событиях и ошибках'))])]);
terminalRenderRuns();
}
var changed=oldCount!==state.entries.length;
journalRows(status,null,now).forEach(function(entry){if(!state.seen.has(entry.key)){state.seen.add(entry.key);if(terminalAppend(entry,true))changed=true;}});
if(changed)terminalRenderRuns();
if(state.seen.size>terminalLimit()*2)state.seen=new Set(state.entries.filter(function(e){return !e.heartbeat;}).map(function(e){return e.key;}));
terminalPinned(now);
if(!state.timer)state.timer=setInterval(terminalTick,1000);
state.restorePending=true;setTimeout(function(){if(document.body.contains(state.root))terminalRestoreView();},0);
return state.root;
}

var LATENCY_VIEW={hours:1,end:null};
var LATENCY_HISTORY_HOURS=168;
var LATENCY_HISTORY_SECONDS=7*86400;
function latencyCurrent(status,inventory,now){
if(status.rpc_error||status.error)return [null,null];
var ids=rolePairIds(status,inventory,now),rows=Array.isArray(status.profiles)?status.profiles:[];
return ids.map(function(id){var p=rows.find(function(p){return p&&p.id===id;});var value=(typeof channelDelayModel==='function'?channelDelayModel:channelPingModel)(p,status,now).rtt_ms;return value===null?null:Object.assign({},p,{rtt_ms:value});});
}
function latencyRouteText(status){
var now=typeof routerWall==='function'?routerWall():Date.now()/1000;
if(!status||status.rpc_error||!Number.isFinite(status.time)){var c=typeof dataCause==='function'?dataCause(status,now):{code:'STATUS-REQUEST-FAILED',text:bi('the page got no answer from the router program','страница не получила ответ от программы на роутере')};return bi('Current route is not shown: ','Текущий маршрут не показан: ')+c.text+' ('+c.code+').';}
var on=((status||{}).auto_control||{}).requested==='on';
return on?bi('Auto is on; the router is confirming which channel carries traffic (a few seconds).','Auto включён; роутер подтверждает, какой канал несёт трафик (несколько секунд).')
:bi('Auto is off: traffic follows the VPN priority list of the router.','Auto выключен: трафик идёт по списку приоритетов VPN роутера.');
}
function latencyRecommendation(status,inventory,now){
var measured=latencyCurrent(status,inventory,now),rows=measured.map(function(p){return p&&profileHealth(p,now).state==='healthy'?p:null;});
if(rows.filter(Boolean).length===1){
var ids=rolePairIds(status,inventory,now),k=rows[0]?0:1,other=(status.profiles||[]).filter(function(p){return p&&p.id===ids[1-k];})[0];
return {index:k,single:true,text:(measured.every(Boolean)?(k===0?bi('Only the primary is eligible for this recommendation','Для этой рекомендации сейчас подходит только основной канал'):bi('Only the reserve is eligible for this recommendation','Для этой рекомендации сейчас подходит только резервный канал')):(k===0?bi('Only the primary has a complete three-site measurement','Полный замер трёх сайтов есть только у основного канала'):bi('Only the reserve has a complete three-site measurement','Полный замер трёх сайтов есть только у резервного канала')))+' ('+websiteMs(rows[k].rtt_ms)+' '+bi('ms','мс')+'). '+(k===0?bi('Reserve: ','Резервный: '):bi('Primary: ','Основной: '))+(other&&profileHealth(other,now).state!=='healthy'?channelCheckText(other,now):(typeof channelDelayModel==='function'?channelDelayModel:channelPingModel)(other,status,now).text)};
}
if(rows.some(function(p){return !p;}))return {index:null,text:bi('No delay has been measured yet for one of the channels; the comparison appears after its first measurement.','У одного из каналов ещё нет ни одного замера задержки; сравнение появится после первого замера.')};
if(Math.abs(rows[0].rtt_ms-rows[1].rtt_ms)<.1)return {index:null,text:bi('The current measured delays are equal.','Сейчас измеренные задержки одинаковы.')};
var index=rows[0].rtt_ms<rows[1].rtt_ms?0:1;
return {index:index,text:bi('Lower measured delay: ','Меньшая измеренная задержка: ')+(index===0?bi('the primary channel','основной канал'):bi('the reserve channel','резервный канал'))+': '+websiteMs(rows[index].rtt_ms)+' '+bi('ms versus ','мс против ')+websiteMs(rows[1-index].rtt_ms)+' '+bi('ms. Its measured delay is lower by ','мс. Его задержка меньше на ')+websiteMs(rows[1-index].rtt_ms-rows[index].rtt_ms)+' '+bi('ms.','мс.')+' · '+serverTitle(rows[index])};
}
function renderLatencyRecommendation(status,inventory,context){
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000,recommend=latencyRecommendation(status,inventory,now),current=latencyCurrent(status,inventory,now),ids=rolePairIds(status,inventory,now);
var selected=typeof vendorDisplaySelected==='function'?vendorDisplaySelected(status,inventory,now):null,path=status.channel_path||{};
if(typeof vendorDisplaySelected!=='function'&&!status.rpc_error&&!status.error&&observationFresh(status,now)&&path.confirmed===true&&Number.isFinite(path.time)&&now-path.time>=-5&&now-path.time<=30)selected=path.active_profile_id;
var role=selected===ids[0]?bi('primary','основной'):selected===ids[1]?bi('reserve','резервный'):null;
var body=[];
function line(label,value){return E('p',{'class':'hv-recommendation-line'},[E('strong',{},label),String(value)]);}
if(recommend.index===null||recommend.single)body.push(E('p',{},recommend.text));
else{
var chosen=current[recommend.index],other=current[1-recommend.index];
var country=typeof countryName==='function'?countryName(chosen):typeof chosen.country==='string'?chosen.country:'';
var name=chosen.router_name||chosen.name||chosen.id;
var endpoint=endpointText(chosen,now);
if(endpoint===bi('Server address: not observed','Адрес сервера: не получен'))endpoint=bi('No fresh address observation','Нет свежих данных об адресе');
else endpoint=endpoint.replace(/^(?:Server: |Сервер: )/,'');
body.push(line(bi('Lower measured response: ','Меньший измеренный ответ: '),recommend.index===0?bi('Primary channel','Основной канал'):bi('Reserve channel','Резервный канал')));
body.push(line(bi('Its delay: ','Его задержка: '),websiteMs(chosen.rtt_ms)+' '+bi('ms','мс')));
body.push(line(bi('Other channel delay: ','Задержка другого канала: '),websiteMs(other.rtt_ms)+' '+bi('ms','мс')));
body.push(line(bi('Lower by: ','Меньше на: '),websiteMs(other.rtt_ms-chosen.rtt_ms)+' '+bi('ms','мс')));
body.push(line(bi('Country: ','Страна: '),country||bi('Not recorded','Не указана')));
body.push(line(bi('Protocol: ','Протокол: '),protocolLabel(chosen)));
body.push(line(bi('Server: ','Сервер: '),name));
body.push(line(bi('Connection address: ','Адрес подключения: '),endpoint));
}
body.push(E('p',{},role?bi('Traffic currently uses the ','Сейчас трафик использует ')+role+bi(' channel.',' канал.'):latencyRouteText(status)));
var key='latency-recommendation-'+(context||'default');
var node=E('details',{'class':'hv-latency-recommendation','data-latency-recommendation':'1','data-latency-disclosure':key},[
E('summary',{},bi('Recommendation by current delay','Рекомендация по текущей задержке')),
E('div',{'class':'hv-recommendation-body'},body)]);
return typeof rememberDisclosure==='function'?rememberDisclosure(node,key):node;

}
function latencyStatistics(rows,start,end){
return [0,1].map(function(index){
var count=0,total=0,min=null,max=null,buckets=0;
rows.forEach(function(row){var value=row[index+1],n=row[index+3];if(row[0]<start||row[0]>end||value===null||!n)return;
count+=n;total+=Math.round(value*n*10);buckets++;min=min===null?value:Math.min(min,value);max=max===null?value:Math.max(max,value);
});
return {count:count,buckets:buckets,mean:count?total/(count*10):null,min:min,max:max};
});
}
function renderLatencyStatistics(rows,start,end,status,inventory,now){
var h=status&&status.website_response_history||{};start=Math.max(start,Number.isFinite(h.stats_since)?h.stats_since:0);
var stats=latencyStatistics(rows,start,end),coverage=h.coverage_rows;
if(typeof h.coverage_rows_json==='string'&&h.coverage_rows_json.length<=850000){try{coverage=JSON.parse(h.coverage_rows_json);}catch(error){coverage=null;}}
var ids=status&&typeof rolePairIds==='function'?rolePairIds(status,inventory||{},now):[];
function loss(i){if(!Array.isArray(coverage)||coverage.length>10081)return '—';var attempts=0;coverage.forEach(function(r){if(Array.isArray(r)&&r.length===7&&Number.isFinite(r[0])&&r[0]>=start&&r[0]<=end&&r.slice(1).every(function(v){return Number.isInteger(v)&&v>=0&&v<=360;}))attempts+=r[i+3]/3;});return Number.isInteger(attempts)&&attempts>=stats[i].count&&attempts?Math.round(100*(attempts-stats[i].count)/attempts)+'% ('+(attempts-stats[i].count)+' '+bi('of','из')+' '+attempts+')':'—';}
function ms(v){return v===null?'—':websiteMs(v)+' '+bi('ms','мс');}
function lastPing(i){var p=(status&&status.profiles||[]).find(function(row){return row&&row.id===ids[i];});return typeof pingCellText==='function'?pingCellText(p,status,now):'—';}
return E('table',{'class':'table hv-latency-statistics','data-hv-no-sort':'1'},[
E('tr',{},[bi('Channel','Канал'),bi('Mean','Средняя'),bi('Minimum minute mean','Мин. за минуту'),bi('Maximum minute mean','Макс. за минуту')].concat(responseHistoryKind(h)==='ping'?[bi('Ping replies','Ответы на пинг'),bi('Lost pings','Потерянные пинги')]:[bi('Complete cycles (3/3)','Полные проверки (3/3)'),bi('Incomplete three-site checks','Неполные проверки трёх сайтов')]).concat([bi('Last ping','Последний пинг')]).map(function(t){return E('th',{'scope':'col'},t);})),
...stats.map(function(s,i){return E('tr',{},[E('th',{'scope':'row'},i===0?bi('Primary','Основной'):bi('Reserve','Резервный')),E('td',{},ms(s.mean)),E('td',{},ms(s.min)),E('td',{},ms(s.max)),E('td',{},String(s.count)),E('td',{},loss(i)),E('td',{'class':'hv-last-ping'},lastPing(i))]);})]);
}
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
function latencyJoinGap(rows,index){
var times=rows.filter(function(r){return r[index+1]!==null;}).map(function(r){return r[0];}),gaps=[];
for(var i=1;i<times.length;i++)if(times[i]>times[i-1])gaps.push(times[i]-times[i-1]);
gaps.sort(function(a,b){return a-b;});
return Math.max(90,2.5*(gaps.length?gaps[Math.floor(gaps.length/2)]:60));
}
function latencySegments(rows,index,start,end,maxY){
var segments=[],points=[],color=null,last=null,join=latencyJoinGap(rows,index);
function finish(){if(points.length)segments.push({color:color,points:points});points=[];}
rows.forEach(function(row){
if(row[0]<start||row[0]>end)return;
var value=row[index+1];
if(value===null)return;
var selected=row[5]==='source'?'source':row[5]==='target'?'target':null;
var nextColor=selected?selected===(index===0?'source':'target')?'#16a765':'#c49500':'#8a929d';
var point=[52+(row[0]-start)/(end-start)*904,220-value/maxY*185,row[0],value];
if(last!==null&&row[0]-last>join){finish();}
else if(color!==null&&color!==nextColor&&points.length){var bridge=points[points.length-1];finish();points.push(bridge);}
color=nextColor;last=row[0];points.push(point);
});finish();return segments;
}
function latencySvg(tag,attributes){var node=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.keys(attributes||{}).forEach(function(k){node.setAttribute(k,String(attributes[k]));});return node;}
function renderLatencyGraph(rows,start,end){
var values=[];rows.forEach(function(r){if(r[0]>=start&&r[0]<=end)[r[1],r[2]].forEach(function(v){if(v!==null)values.push(v);});});
var markerStride=Math.max(1,Math.ceil(rows.filter(function(r){return r[0]>=start&&r[0]<=end;}).length/720));
var maxY=Math.max(1,...values)*1.15,svg=latencySvg('svg',{viewBox:'0 0 1000 270',role:'img','aria-label':bi('Primary and reserve three-site response history in milliseconds','История среднего ответа трёх сайтов через основной и резервный VPN в миллисекундах'),style:'width:100%;height:auto;min-height:180px;display:block'});
for(var i=0;i<=4;i++){
var y=220-i/4*185,line=latencySvg('line',{x1:52,x2:956,y1:y,y2:y,stroke:'#d8d9d8','stroke-width':1});svg.appendChild(line);
var label=latencySvg('text',{x:45,y:y+4,'text-anchor':'end','font-size':12,fill:'currentColor'});label.textContent=String(Math.round(maxY*i/4));svg.appendChild(label);
var stamp=start+(end-start)*i/4,tick=latencySvg('text',{x:52+904*i/4,y:246,'text-anchor':i===0?'start':i===4?'end':'middle','font-size':12,fill:'currentColor'});tick.textContent=new Date(stamp*1000).toLocaleString(locale==='ru'?'ru-RU':'en-GB',end-start>86400?{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}:{hour:'2-digit',minute:'2-digit'});svg.appendChild(tick);
}
[0,1].forEach(function(index){var pointIndex=0,markers=0;latencySegments(rows,index,start,end,maxY).forEach(function(segment){
var path=latencySvg('polyline',{points:segment.points.map(function(p){return p[0].toFixed(2)+','+p[1].toFixed(2);}).join(' '),fill:'none',stroke:segment.color,'stroke-width':index===0?3:2,'stroke-dasharray':index===0?'none':'5 3'});if(segment.points.length>1)svg.appendChild(path);
segment.points.forEach(function(p){if(pointIndex++%markerStride!==0||markers>=720)return;markers++;var dot=latencySvg('circle',{cx:p[0],cy:p[1],r:2,fill:segment.color}),title=latencySvg('title');title.textContent=(index===0?bi('Primary','Основной'):bi('Reserve','Резервный'))+' · '+new Date(p[2]*1000).toLocaleString()+' · '+p[3].toFixed(1)+' ms';dot.appendChild(title);svg.appendChild(dot);});
});});return svg;
}
function renderLatencyPanel(status,inventory){
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000,history=latencyHistoryRows(status,inventory,now),current=latencyCurrent(status,inventory,now),plot=E('div',{'class':'hv-latency-history'}),statistics=E('div',{'class':'hv-latency-statistics-wrap'}),caption=E('p',{'role':'status'});
var hours=E('input',{'type':'range',min:'1',max:String(LATENCY_HISTORY_HOURS),step:'1','aria-label':bi('Delay history window, hours','Период истории задержек, часов'),'input':function(ev){LATENCY_VIEW.hours=Math.max(1,Math.min(LATENCY_HISTORY_HOURS,Math.round(Number(ev.target.value)||1)));draw();}});hours.value=String(LATENCY_VIEW.hours);
var pan=E('input',{'type':'range',min:'0',max:String((LATENCY_HISTORY_HOURS-LATENCY_VIEW.hours)*60),step:'1','aria-label':bi('Browse the last seven days, minutes back','Просмотр последних 7 суток, минут назад'),'input':function(ev){var offset=Math.max(0,Math.min((LATENCY_HISTORY_HOURS-LATENCY_VIEW.hours)*60,Number(ev.target.value)||0));LATENCY_VIEW.end=offset?now-offset*60:null;draw();}});
var live=E('button',{'type':'button','class':'cbi-button','click':function(){LATENCY_VIEW.end=null;draw();}},bi('Live','Сейчас'));
function draw(){
var end=LATENCY_VIEW.end===null?now:Math.min(now,LATENCY_VIEW.end),start=end-LATENCY_VIEW.hours*3600;
if(start<now-LATENCY_HISTORY_SECONDS){start=now-LATENCY_HISTORY_SECONDS;end=start+LATENCY_VIEW.hours*3600;LATENCY_VIEW.end=end>=now?null:end;}
while(plot.firstChild)plot.removeChild(plot.firstChild);
plot.appendChild(renderLatencyGraph(history,start,end));var windowLabel=LATENCY_VIEW.hours>=24&&LATENCY_VIEW.hours%24===0?(LATENCY_VIEW.hours/24)+' '+bi('day(s)','сут'):LATENCY_VIEW.hours+' '+bi('hour(s)','ч');caption.textContent=windowLabel+' · '+new Date(start*1000).toLocaleString()+' — '+new Date(end*1000).toLocaleString();
while(statistics.firstChild)statistics.removeChild(statistics.firstChild);statistics.appendChild(renderLatencyStatistics(history,start,end,status,inventory,now));
pan.max=String((LATENCY_HISTORY_HOURS-LATENCY_VIEW.hours)*60);pan.disabled=Number(pan.max)===0;pan.value=String(Math.max(0,Math.round((now-end)/60)));
}
draw();
var notes=E('details',{'class':'hv-latency-notes','data-auto-disclosure':'latency-statistics'},[E('summary',{},bi('How statistics are calculated','Как считается статистика')),helpLink('website-response',bi('Three sites, coverage and history gaps','Три сайта, полнота проверки и пропуски истории'))]);
if(typeof rememberDisclosure==='function')rememberDisclosure(notes,'latency-statistics');
var selectedId=typeof vendorDisplaySelected==='function'?vendorDisplaySelected(status,inventory,now):null,roleIds=rolePairIds(status,inventory,now);
var selected=selectedId&&selectedId===roleIds[0]?'source':selectedId&&selectedId===roleIds[1]?'target':null;
return E('section',{'class':'hv-chart-card','data-latency-panel':'1','data-stats-reset':'latency'},[
E('h3',{},bi('Delay of the two VPN channels','Задержка двух VPN-каналов')),typeof statsWorkNote==='function'?statsWorkNote(status):'',renderLatencyRecommendation(status,inventory,'channels'),
E('div',{'class':'hv-latency-values'},[0,1].map(function(i){return E('p',{},[E('strong',{},i===0?bi('Primary: ','Основной: '):bi('Reserve: ','Резервный: ')),renderChannelPing((status.profiles||[]).find(function(p){return p&&p.id===roleIds[i];}),status,now)]);})),
E('div',{'class':'hv-latency-series'},[
E('span',{},[E('i',{'class':'hv-latency-sample','aria-hidden':'true'}),bi('Primary · solid line','Основной · сплошная линия')]),
E('span',{},[E('i',{'class':'hv-latency-sample hv-latency-dashed','aria-hidden':'true'}),bi('Reserve · dashed line','Резервный · пунктирная линия')])]),
E('p',{'class':'hv-latency-current-route'},selected==='source'?bi('Currently in use: primary channel','Сейчас задействован основной канал'):selected==='target'?bi('Currently in use: reserve channel','Сейчас задействован резервный канал'):latencyRouteText(status)),
plot,caption,E('div',{'class':'hv-latency-controls'},[
E('label',{'class':'hv-latency-slider'},[hours,E('span',{},bi('Window: 1 hour–7 days','Период: 1 час–7 суток'))]),
E('label',{'class':'hv-latency-slider'},[pan,E('span',{},bi('Browse the last 7 days','Просмотр последних 7 суток'))]),live]),statistics,
notes,
(status.website_response_history||{}).notice?E('p',{'role':'status'},status.website_response_history.notice):null].filter(Boolean));
}

var HV_DISCLOSURES=Object.create(null);
function rememberDisclosure(node,key){
if(HV_DISCLOSURES[key]===true)node.setAttribute('open','open');
node.addEventListener('toggle',function(){HV_DISCLOSURES[key]=node.open===true;});return node;
}
function rolePairIds(status,inventory,now){
var settings=(inventory||{}).settings||{},rows=(status||{}).profiles||[];
function member(role,key){
var p=typeof vendorDisplayMember==='function'?vendorDisplayMember(status,inventory,role,now):null;
return p&&p.id||settings[key]||(status.native_failover||{})[role]||null;
}
return [member('source','plan_source'),member('target','plan_target')];
}
function roleOrderedRows(rows,status,inventory,now){
var ids=rolePairIds(status,inventory,now);
return rows.map(function(p,i){var role=ids.indexOf(p.id);return {p:p,i:i,rank:role<0?2:role};}).sort(function(a,b){return a.rank-b.rank||a.i-b.i;}).map(function(row){return row.p;});
}
function currentCheckRole(p,status,inventory,now){var n=rolePairIds(status,inventory,now).indexOf(p.id);return n<0?2:n;}
function currentCheckRoleCell(p,status,inventory){var n=currentCheckRole(p,status,inventory,routerWall());return E('td',{'data-channel-role':['source','target','other'][n],'data-sort-value':String(n)},roleDescription(p,status,inventory));}
function currentCheckOrderedRows(rows,status,inventory,now){
return roleOrderedRows(rows,status,inventory,now).map(function(p,i){
var use=typeof channelDisplayUse==='function'?channelDisplayUse(p,status,inventory):{state:'unknown',kind:'grey'};
var rank=use.state==='selected'&&use.kind==='green'?0:use.state==='standby'?1:['checking','switching'].indexOf(use.state)>=0?2:use.state==='unknown'?3:4;
return {p:p,index:i,rank:rank,role:currentCheckRole(p,status,inventory,now)};
}).sort(function(a,b){return a.role-b.role||a.rank-b.rank||a.index-b.index;}).map(function(row){return row.p;});
}
function splitRoleRows(rows,status,inventory,now){
var ids=rolePairIds(status,inventory,now),ordered=roleOrderedRows(rows,status,inventory,now),pair=ordered.filter(function(p){return ids.indexOf(p.id)>=0;});
if(!pair.length)pair=ordered.slice(0,2);
return {pair:pair,other:ordered.filter(function(p){return !pair.some(function(q){return p.id===q.id;});})};
}
function channelCardHosts(rows,status,inventory,cards){
var split=splitRoleRows(rows,status,inventory,(typeof routerWall==='function'?routerWall():Date.now()/1000)),ids=split.pair.map(function(p){return p.id;}),other=E('div',{'class':'hv-server-grid'});
var details=rememberDisclosure(E('details',{'class':'hv-channel-more','data-channel-more':'1'},[
E('summary',{},bi('More VPN servers','Ещё VPN-серверы')+' ('+split.other.length+')'),other]),'channels-other');
return {get:function(p){return ids.indexOf(p.id)>=0?cards:other;},finish:function(){if(split.other.length)cards.appendChild(details);}};
}
function roleDescription(p,status,inventory){
var ids=rolePairIds(status,inventory,(typeof routerWall==='function'?routerWall():Date.now()/1000)),role=p&&p.id===ids[0]?bi('Primary channel','Основной канал'):p&&p.id===ids[1]?bi('Reserve channel','Резервный канал'):bi('Other VPN','Другой VPN');
return role;
}
function endpointText(p,now){
var e=p&&p.server_endpoint;
if(!e||typeof e!=='object'||e.source!=='live-kernel-peer'||p.vendor_state!=='SETTLED'||!observationFresh(p,now)||typeof p.interface!=='string'||!/^(wgclient|ovpnclient)[0-9]{1,4}$/.test(p.interface)||e.profile!==p.id||e.interface!==p.interface||!Number.isFinite(e.time)||now-e.time< -5||now-e.time>observationValidFor(p)||typeof e.host!=='string'||!/^[A-Fa-f0-9.:-]{1,100}$/.test(e.host)||!Number.isInteger(e.port)||e.port<1||e.port>65535||['tcp','udp'].indexOf(e.transport)<0)return bi('Server address: not observed','Адрес сервера: не получен');
var host=e.host.indexOf(':')>=0?'['+e.host+']':e.host;
return bi('Server: ','Сервер: ')+host+':'+e.port+' · '+e.transport.toUpperCase();
}
function limitTableRows(table,limit,key){
var expanded=HV_DISCLOSURES[key]===true,button=E('button',{'type':'button','class':'cbi-button hv-more-rows','aria-expanded':expanded?'true':'false','click':function(){expanded=!expanded;HV_DISCLOSURES[key]=expanded;apply();}});
function apply(){
if(typeof table.querySelectorAll!=='function')return;
var rows=Array.from(table.querySelectorAll('tr')).filter(function(row){return row.querySelector('td')&&!row.hidden;});
rows.forEach(function(row,i){if(!expanded&&i>=limit)row.setAttribute('data-over-limit','true');else row.removeAttribute('data-over-limit');});
table.setAttribute('data-limited-table','1');button.setAttribute('aria-expanded',expanded?'true':'false');
button.textContent=(expanded?'▾ ':'▸ ')+(expanded?bi('Show fewer','Свернуть'):bi('More entries','Ещё записи'))+' ('+Math.max(0,rows.length-limit)+')';button.hidden=rows.length<=limit;
}
apply();
if(typeof MutationObserver!=='undefined')new MutationObserver(apply).observe(table,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
return E('div',{'class':'hv-limited-table'},[table,button]);
}
function currentCheckServerCell(p,now){
return E('td',{},[E('strong',{},serverTitle(p)),E('br'),E('small',{'class':'hv-server-address'},endpointText(p,now))]);
}
function renderCompactCascade(status,inventory){
var now=(typeof routerWall==='function'?routerWall():Date.now()/1000),split=splitRoleRows(status.profiles||[],status,inventory||{},now),recommendation=reliabilityRecommendation(status,inventory||{},now);
function row(p){var use=channelDisplayUse(p,status,inventory||{});return E('div',{'class':'hv-cascade-item','data-profile':p.id},[
E('span',{'class':'hv-check-lamp hv-check-'+use.kind,'aria-hidden':'true'}),
E('div',{},[E('strong',{},roleDescription(p,status,inventory||{})),E('p',{},serverTitle(p)),E('small',{},endpointText(p,now)),E('p',{},use.label)])]);}
var other=rememberDisclosure(E('details',{'class':'hv-channel-more','data-cascade-more':'1'},[E('summary',{},bi('Other VPN profiles','Другие VPN-профили')+' ('+split.other.length+')'),E('div',{'class':'hv-cascade-grid'},split.other.map(row))]),'cascade-other');
return E('section',{'class':'hv-chart-card hv-cascade'},[
E('h2',{},bi('Which VPN carries your traffic and which one is next','Какой VPN пропускает ваш трафик и какой следующий')),
E('p',{},bi('The saved primary/reserve pair is shown in fixed role order. The selected route and health are separate; the recommendation does not change your settings.','Сохранённая пара показана в постоянном порядке: основной, затем резервный. Выбранный маршрут и состояние связи — разные сведения; рекомендация не меняет ваши настройки.')),
E('div',{'class':'hv-cascade-grid'},split.pair.map(row)),
recommendation?E('p',{'class':'hv-reliability-note','data-reliability':'1'},[E('strong',{},bi('Recommendation: ','Рекомендация: ')),recommendation.text+' ',typeof errorCodeLink==='function'?errorCodeLink(recommendation.code):recommendation.code]):null,
split.other.length?other:null].filter(Boolean));
}

var RELIABILITY_WINDOW=300,RELIABILITY_MIN=6,RELIABILITY_LIMIT=20,ALTERNATIVE_MIN_CHECKS=20,ALTERNATIVE_MIN_SUCCESS=95;
function channelReliability(profile,status,now){
if(!profile||!status||!Array.isArray(status.samples)||!Number.isFinite(now))return null;
var rows=status.samples.filter(function(s){return s&&s.id===profile.id&&Number.isFinite(s.time)&&now-s.time>=-5&&now-s.time<=RELIABILITY_WINDOW&&['CHECK-001','CHECK-LIMIT','PROFILE-INACTIVE'].indexOf(s.code)<0;});
if(rows.length<RELIABILITY_MIN)return null;
var bad=rows.filter(function(s){return !(s.code==null&&s.dns_ok===true&&s.https_success>=2);}).length,loss=100*bad/rows.length;
return {n:rows.length,bad:bad,loss:loss,minutes:Math.round(RELIABILITY_WINDOW/60),unreliable:loss>=RELIABILITY_LIMIT};
}
function reliabilityText(r){
return bi('check loss ','потери проверок ')+Math.round(r.loss)+'% ('+r.bad+' '+bi('of ','из ')+r.n+' '+bi('in ','за ')+r.minutes+' '+bi('min','мин')+')';
}
function bestMeasuredAlternative(status,excludedIds){
var rank=typeof dvRank==='function'?dvRank(status):{},best=null;
((status||{}).profiles||[]).forEach(function(p){
var r=rank[p.id];if(!r||excludedIds.indexOf(p.id)>=0||r.n<ALTERNATIVE_MIN_CHECKS)return;
var percent=100*r.good/r.n,rtt=r.good?r.sum/r.good:Infinity;
if(percent<ALTERNATIVE_MIN_SUCCESS)return;
if(!best||percent>best.percent||percent===best.percent&&rtt<best.rtt)best={p:p,percent:percent,n:r.n,rtt:rtt};
});
return best;
}
function reliabilityRecommendation(status,inventory,now){
var ids=rolePairIds(status,inventory,now),rows=(status||{}).profiles||[];
var pair=ids.map(function(id){return rows.filter(function(p){return p.id===id;})[0]||null;});
var rel=pair.map(function(p){return p?channelReliability(p,status,now):null;}),bad=rel.map(function(r){return !!(r&&r.unreliable);});
if(!bad[0]&&!bad[1])return null;
var best=bestMeasuredAlternative(status,ids),other=bad[0]?rel[1]:rel[0];
var tail=best?bi(' Best spare by statistics: ',' Лучший запасной по статистике: ')+serverTitle(best.p)+' ('+bi('success ','успех ')+Math.round(best.percent)+'% '+bi('over ','по ')+best.n+' '+bi('checks','проверкам')+').'
:bi(' No other server has enough measurements yet: run a speed test in Tests.',' У других серверов пока мало измерений: запустите тест скорости в разделе «Тесты».');
var text;
if(bad[0]&&bad[1])text=bi('Both channels lose many checks (primary '+Math.round(rel[0].loss)+'%, reserve '+Math.round(rel[1].loss)+'%). Check the internet uplink first; then replace the worse server.','Оба канала теряют много проверок (основной '+Math.round(rel[0].loss)+'%, резерв '+Math.round(rel[1].loss)+'%). Сначала проверьте интернет-подключение роутера, затем замените худший сервер.');
else if(bad[0])text=bi('The primary has a reliability problem ('+reliabilityText(rel[0])+'). '+(other?'Keep traffic on the reserve (loss '+Math.round(other.loss)+'%) and replace the primary server.':'Replace the primary server; the reserve has too few measurements to compare.'),'У основного канала проблема с надёжностью ('+reliabilityText(rel[0])+'). '+(other?'Держите трафик на резерве (потери '+Math.round(other.loss)+'%) и замените сервер основного.':'Замените сервер основного; у резерва мало измерений для сравнения.'));
else text=bi('The reserve has a reliability problem ('+reliabilityText(rel[1])+'). '+(other?'Keep traffic on the primary (loss '+Math.round(other.loss)+'%) and replace the reserve server.':'Replace the reserve server; the primary has too few measurements to compare.'),'У резервного канала проблема с надёжностью ('+reliabilityText(rel[1])+'). '+(other?'Держите трафик на основном (потери '+Math.round(other.loss)+'%) и замените сервер резерва.':'Замените сервер резерва; у основного мало измерений для сравнения.'));
return {code:'CHANNEL-UNRELIABLE',text:text+tail};
}

function languageViewContext(href){
try{var values=new URL(href).searchParams.getAll('hv_view');return values.length===1&&['full','home'].indexOf(values[0])>=0?values[0]:null;}catch(error){return null;}
}
function clearLanguageViewUrl(href){var url=new URL(href);url.searchParams.delete('hv_view');return url.toString();}
function languageNavigationUrl(href,language,page){
var url=new URL(href),key=typeof page==='string'?page:'home';
if(typeof minimumRoute==='function'){
var requested=minimumRoute(key),current=minimumRoute(url.hash);
if(key===requested.page&&current.recognized&&current.page===requested.page)requested=current;
key=requested.hash;
}else if(!/^[a-z][a-z-]{0,39}$/.test(key))key='home';
url.searchParams.set('lang',language==='ru'?'ru':'en');
url.searchParams.set('hv_view',key==='home'?'home':'full');
url.hash=key;
if(key!=='settings'&&key!=='settings/setup')url.searchParams.delete('setup');
return url.toString();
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
function renderSimpleHomeShortcut(getModel,goHome){
var button=E('button',{'type':'button','class':'cbi-button hv-simple-shortcut-button','data-simple-shortcut':'1','aria-label':bi('Return to minimum','Вернуться к минимуму'),'click':function(){goHome();}},bi('← To minimum','← К минимуму'));
var host=E('div',{'class':'hv-simple-shortcut-group','data-simple-home-available':'true'},button);
host.update=function(){button.disabled=false;button.setAttribute('aria-disabled','false');};host.update();return host;
}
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
decision.setupRequired=!unavailable&&control.off&&!decision.moving&&!operation&&(!source||!target||!source.id||!target.id||source.id===target.id)&&(!S.plan_source||!S.plan_target||S.plan_source===S.plan_target);  // item 159 F-20: a saved pair whose tunnels give no stable identity yet is not unfinished setup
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
function renderSimpleHome(status,inventory,model,controlCard,openMenu){
var now=typeof statusNow==='function'?statusNow(status):Date.now()/1000;
var original=controlCard&&controlCard.querySelector('.hv-auto-power');
var power=original||E('span',{'class':'hv-simple-control-unavailable'},bi('Auto control unavailable','Управление Auto недоступно'));
if(original)original.setAttribute('data-simple-home-auto','1');
var actionLabel=controlCard&&controlCard.querySelector('.hv-auto-action')||E('span',{'class':'hv-simple-action'},bi('Open diagnostics','Откройте диагностику'));
if(actionLabel.classList&&actionLabel.classList.add)actionLabel.classList.add('hv-simple-action');
function member(profile,role){
var health=role==='source'?model.sourceHealth:model.targetHealth,selected=model.selectedRole===role;
var tone=manualChannelTone(profile,role,model.path||manualConfirmedPath(status,model.source,model.target,now),now,autoWorking(model.light||autoLightModel(status,inventory,now)),status);
var latency=renderChannelPing(profile,status,now);
var title=profile&&(profile.name||profile.router_name)||bi('No VPN selected','VPN не выбран');
return E('div',{'class':'hv-simple-channel hv-simple-channel-'+health.state,'data-simple-role':role,'data-node-tone':tone.color},[
E('div',{'class':'hv-simple-channel-top'},[E('strong',{},role==='source'?bi('Primary','Основной'):bi('Reserve','Резервный')),E('span',{},health.label)]),
E('div',{'class':'hv-simple-profile'},title),E('div',{'class':'hv-simple-selection'},tone.text),
E('div',{'class':'hv-simple-server'},endpointText(profile,now)),E('div',{},profile&&['wireguard','openvpn'].indexOf(profile.protocol)>=0?protocolLabel(profile):bi('Not reported by the router','Роутер не сообщил')),
profile&&countryName(profile)?E('div',{},countryName(profile)):null,E('div',{'class':'hv-simple-latency'},latency)
].filter(Boolean));
}
var monitor=model.connectionLost?bi('No connection to the router','Нет связи с роутером'):model.dataUnavailable?bi('Data out of date','Данные устарели'):model.light&&model.light.hold?model.light.title:model.state==='error'?bi('Needs attention','Нужно внимание'):model.enabled?bi('Auto is on','Auto включён'):model.control&&model.control.off?bi('Auto is off','Auto выключен'):bi('Being confirmed','Уточняется');
return E('section',{'class':'hv-simple-home','data-simple-home':model.state},[
E('div',{'class':'hv-simple-card'},[
E('div',{'class':'hv-simple-top'},[E('strong',{},'Auto VPN'),E('span',{'class':'hv-simple-monitor hv-simple-monitor-'+model.state},monitor)]),
E('h2',{'class':'hv-simple-state','role':'status'},model.title),
E('div',{'class':'hv-simple-power-unit'},[E('div',{'class':'hv-simple-power'},power),actionLabel]),
E('p',{'class':'hv-simple-route'},model.summary),
typeof renderAutoRemedy==='function'?E('div',{},(model.blockers||[]).map(renderAutoRemedy).filter(Boolean)):null,
model.setupRequired?E('p',{'class':'hv-simple-setup-action'},E('a',{'class':'cbi-button hv-minimum-action','href':'#settings','data-simple-setup':'1'},bi('Configure pair','Настроить пару'))):null,
E('div',{'class':'hv-simple-reserve'},[E('span',{},bi('Reserve channel','Резервный канал')),E('strong',{},model.targetHealth.label)]),
E('div',{'class':'hv-simple-pair hv-simple-response','data-home-response':'both'},['source','target'].map(function(role){return E('div',{'class':'hv-simple-latency'},[E('strong',{},role==='source'?bi('Primary response','Отклик основного'):bi('Reserve response','Отклик резерва')),renderChannelPing(role==='source'?model.source:model.target,status,now)]);})),
E('details',{'class':'hv-simple-details','data-home-details':'channels'},[E('summary',{},bi('Connection details','Подробности соединения')),E('div',{'class':'hv-simple-pair'},[member(model.source,'source'),member(model.target,'target')]),E('p',{},bi('Checks originate from the router over IPv4.','Проверки выполняются с роутера по IPv4.'))]),
E('button',{'type':'button','class':'cbi-button hv-simple-open-menu','data-simple-open-menu':'1','click':openMenu},bi('Advanced menu →','Расширенное меню →')),
E('p',{'class':'hv-simple-menu-hint'},bi('Overview · channels · checks · settings','Обзор · каналы · проверки · настройки'))
].filter(Boolean))
]);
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
Object.assign(PREPARATION_REASONS,{
'PREPARATION-BACKUP-UNVERIFIED':['The original setting could not be safely preserved. Nothing new is applied.','Не удалось безопасно сохранить исходное значение. Новое изменение не применяется.'],
'PREPARATION-BINDING-UNVERIFIED':['The named VPN interface is missing or has another protocol. Review its actual binding first.','Указанный VPN-интерфейс отсутствует или использует другой протокол. Сначала проверьте его привязку.'],
'PREPARATION-BOOT-UNVERIFIED':['The startup link differs from the known service. It has not been removed.','Ссылка автозапуска не соответствует известной службе. Она не удалена.'],
'PREPARATION-AUTOLOAD-UNVERIFIED':['The SFE file differs from the verified original, is missing, or a preserved copy already exists. Nothing is overwritten.','Файл SFE отличается от проверенного исходника, отсутствует либо сохранённая копия уже существует. Перезаписи нет.'],
'PREPARATION-HISTORY-LIMIT':['The private preparation history is full. Preserve and review it before another change.','Приватная история подготовки заполнена. Сохраните и проверьте её до следующего изменения.'],
'PREPARATION-EXTERNAL-CHANGE':['Another router configuration changed during this action. The result needs recovery review.','Во время действия изменилась другая конфигурация роутера. Результат требует проверки восстановления.']
});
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

/* Servers of the channels (2.1.0): an optional module (server_pick_panel.inc.js), fetched only when the owner opens it. */
var LAZY_PICK_NAME='homensai-vpn.pick346';
function serverPickBox(status,inventory){var box=rememberDisclosure(E('details',{'class':'hv-chart-card'},[E('summary',{},bi('Servers of the channels','Серверы каналов'))]),'server-pick'),done=0;box.addEventListener('toggle',function(){if(box.open&&!done){done=1;L.require(LAZY_PICK_NAME).then(function(m){box.appendChild(m.render({E:E,bi:bi,rpc:rpc,ui:ui,status:status,inventory:inventory,errorCodeLink:errorCodeLink}));},function(){done=0;});}});return box;}
return view.extend({
handleSave:null,handleSaveApply:null,handleReset:null,
load:function(){return Promise.all([loadInventory(0),statusCall().catch(function(){return {rpc_error:'RPC-UNAVAILABLE'};}),loadBrand()]);},
render:function(data){
var configured=!!((data[0].settings||{}).telegram_configured);
var setup=new URLSearchParams(window.location.search).get('setup')==='telegram';
var inventory=data[0];
onboardingDisplayDefaults(inventory);
if(!inventory.error&&!termsAccepted(inventory))return renderTermsGate(inventory,data[1]);
var panel=E('div',{'class':'hv-panel'}),self=this,period='day',speedPeriod='week';
var lastGoodStatus=data[1];
var pointerHeld=false,deferredStatus=null;
var subtitle=null,advancedBox=null,advancedToggle=null,appRoot=null,settingsHost=null,heading=null,sideState=null,versionBadge=null,pages={},sortStates={},searchTerms={};
var tabs=[['start','▶',bi('Getting started','Начало работы')],['overview','◉',bi('Overview','Обзор')],['channels','⇄',bi('Channels and servers','Каналы и серверы')],['tests','⏻',bi('Tests','Тесты')],['statistics','▥',bi('Statistics','Статистика')],['traffic','◷',bi('Monthly traffic','Трафик за месяц')],['services','▣',bi('Live log','Живой журнал')],['events','≡',bi('Events and errors','События и ошибки')],['switches','⏱',bi('Switch statistics','Статистика переключений')],['collection','◎',bi('Statistics collection','Сбор статистики')],['readiness','✓',bi('System readiness','Готовность системы')],['settings','⚙',bi('Settings','Настройки')],['learn','🎓',bi('Training','Обучение')],['help','?',bi('Help','Помощь')]];
function routerVpnUrl(){return resolveRouterVpnUrl(window.location.href,window.HOMENSAI_PREVIEW_ROUTER_ORIGIN);}
function vpnSetupCard(){return E('section',{'class':'hv-chart-card hv-vpn-setup'},[E('div',{'class':'hv-auto-power-unit'},[E('a',{'class':'hv-auto-power hv-vpn-configure','href':routerVpnUrl()||null,'aria-disabled':routerVpnUrl()?null:'true','title':routerVpnUrl()?null:bi('Router address unavailable in this preview','Адрес роутера недоступен в этом просмотре'),'target':'_blank','rel':'noopener noreferrer','aria-label':bi('Open router VPN settings (opens a new tab)','Открыть настройки VPN роутера (новая вкладка)')},E('span',{'aria-hidden':'true','class':'hv-configure-symbol'},'⚙')),E('strong',{'class':'hv-auto-action'},bi('Open router VPN settings ↗','Открыть настройки VPN роутера ↗'))]),E('p',{},[bi('Add servers and connection keys on the router page ','Добавляйте серверы и ключи на странице роутера '),routerVpnUrl()?E('a',{'class':'hv-vpn-profile-link','href':routerVpnUrl(),'target':'_blank','rel':'noopener noreferrer','aria-label':bi('VPN Client Profile (opens the router VPN settings in a new tab)','VPN Client Profile (открывает настройки VPN роутера в новой вкладке)')},'VPN Client Profile ↗'):E('span',{},'VPN Client Profile'),'.',E('br'),bi('Monitoring and failover priorities are set in this program (not on the router page): ','Мониторинг и приоритеты переключения настраиваются в этой программе (не на странице роутера): '),E('a',{'href':'#settings'},bi('Settings → All application settings → 3 · Existing VPNs','Настройки → Все настройки приложения → 3 · Существующие VPN')),'.'])]);}
function validTab(key){return tabs.some(function(t){return t[0]===key;});}
var homeLatest=data[1],homeMenuRequested=false;
var homeShortcut=null,hybridControls=null,hybridRenderedState='',hybridUiState='';
function hybridPage(key){
var aliases={'diagnostics':'tests','diagnostics/checks':'tests','diagnostics/speed':'tests','diagnostics/recovery':'overview','diagnostics/technical':'services','diagnostics/readiness':'readiness','events/journal':'events','events/statistics':'statistics','events/traffic':'traffic','settings/main':'settings','settings/setup':'settings','help/topics':'help','help/training':'learn','help/about':'help'};
if(typeof key==='string'&&key.indexOf('help/topic/')===0)return 'help';
return Object.prototype.hasOwnProperty.call(aliases,key)?aliases[key]:key;
}
function placeHybridControls(page){
if(appRoot)appRoot.setAttribute('data-hv-design',page==='home'?'b':currentDesign());
if(!hybridControls)return;
['power','action'].forEach(function(key){
var item=hybridControls[key];if(!item||!item.node)return;
var target=page==='home'?item.home:item.parent;
if(target&&item.node.parentNode!==target){
if(page!=='home'&&item.next&&item.next.parentNode===target)target.insertBefore(item.node,item.next);
else target.appendChild(item.node);
}
});
}

var restoredInterface=languageViewContext(window.location.href);
if(restoredInterface){homeMenuRequested=restoredInterface==='full';try{window.history.replaceState(null,'',clearLanguageViewUrl(window.location.href));}catch(error){}}
tabs.push(['home','',bi('Home','Главная')]);
lazyHelpRoute(window.location.hash.slice(1));var requestedTab=hybridPage(window.location.hash.slice(1));
if(setup||validTab(requestedTab)&&requestedTab!=='home')homeMenuRequested=true;
var activeTab=setup?'settings':requestedTab;
if(!setup&&!homeMenuRequested&&(!validTab(activeTab)||activeTab==='overview'||activeTab==='home'))activeTab=simpleHomeModel(data[1],inventory,statusNow(data[1])).showCard?'home':startLanding(data[1],inventory);
if(!validTab(activeTab))activeTab='overview';
function openHomeMenu(){homeMenuRequested=true;window.location.hash='overview';showPage('overview');}
function goSimpleHome(){
var model=simpleHomeModel(homeLatest,inventory,statusNow(homeLatest));
if(homeShortcut)homeShortcut.update(model);
if(!model.showCard)return false;
homeMenuRequested=false;window.location.hash='home';showPage('home');resetPageViewport(appRoot||panel,'home');return true;
}

var visibleRenderers=null,pageGeneration=0,pageFresh=Object.create(null),visibleAutoCard=null;
function ensureVisiblePage(key){
if(!visibleRenderers||!visibleRenderers[key]||pageFresh[key]===pageGeneration)return false;
var page=pages[key];
if(!page){page=pages[key]=E('section',{'class':'hv-page','data-hv-page':key});panel.appendChild(page);}
while(page.firstChild)page.removeChild(page.firstChild);
visibleRenderers[key]();
sortableTables(page);attachStatsResets(page);
pageFresh[key]=pageGeneration;
return true;
}
function showPage(key){
lazyHelpRoute(key);key=hybridPage(key);if(activeTab==='events'&&key!=='events')hideErrorBack();
if(activeTab&&key!==activeTab)pageBackRemember(activeTab,window.pageYOffset||0);
if(key==='home'&&!simpleHomeModel(homeLatest,inventory,statusNow(homeLatest)).showCard)key=startLanding(homeLatest,inventory);

var oldTab=activeTab;if(oldTab!==key)rememberPageViewport(appRoot||panel,oldTab);if(!validTab(key))key='overview';activeTab=key;ensureVisiblePage(key);placeHybridControls(key);if(appRoot)appRoot.setAttribute('data-hv-active',key);ensureLazyPage(key,inventory).then(function(){lazyHelpDeepLink(key);});
var scope=appRoot||panel;scope.querySelectorAll('[data-hv-page]').forEach(function(node){node.hidden=node.getAttribute('data-hv-page')!==key;});
if(appRoot)appRoot.querySelectorAll('[data-hv-tab]').forEach(function(node){node.setAttribute('aria-current',node.getAttribute('data-hv-tab')===key?'page':'false');});
if(appRoot){appRoot.querySelectorAll('.hv-connectivity-control').forEach(function(node){node.hidden=key!=='overview';});}
if(appRoot)updateSidebarLayout(appRoot,oldTab!==key);
pageBackPlace(appRoot||panel,key);attachStatsResets(appRoot||panel);
if(key==='overview'&&oldTab!=='overview'&&!PAGE_BACK_GOING)setTimeout(overviewToAuto,80);
if(oldTab!==key)revisitPageViewport(appRoot||panel,key);
if(heading)heading.textContent=key==='overview'?bi('Your internet under control','Ваш интернет под контролем'):tabs.filter(function(t){return t[0]===key;})[0][2];
if(oldTab!==key&&heading&&document.body.contains(heading)){try{heading.focus({preventScroll:true});}catch(focusError){}}
if(subtitle&&PAGE_SUBTITLES[key])subtitle.textContent=bi(PAGE_SUBTITLES[key][0],PAGE_SUBTITLES[key][1]);
if(oldTab!==key&&advancedBox&&ADVANCED_KEYS.indexOf(key)>=0&&advancedBox.hidden){advancedBox.hidden=false;if(advancedToggle)advancedToggle.setAttribute('aria-expanded','true');}
}
function put(key,node){
if(!pages[key]){pages[key]=E('section',{'class':'hv-page','data-hv-page':key});panel.appendChild(pages[key]);}
pages[key].appendChild(node);return node;
}
function sortableTables(scope){
(scope||panel).querySelectorAll('table').forEach(function(table,index){if(table.closest('.hv-errtable')||table.hasAttribute('data-hv-no-sort'))return;
var headers=table.querySelectorAll('tr:first-child th'),tableKey=(table.closest('[data-hv-page]')||{dataset:{hvPage:'overview'}}).dataset.hvPage+':'+Array.from(headers).map(function(th){return th.textContent;}).join('|');
function applySort(column,direction){
var entries=Array.prototype.slice.call(table.querySelectorAll('tr')).slice(1).map(function(row,i){return {row:row,i:i,role:Number(row.getAttribute('data-channel-rank')||0),value:row.children[column]?(row.children[column].getAttribute('data-sort-value')||row.children[column].textContent||''):''};});
function unknown(v){return !v||/^(—|No data|Нет данных)$/.test(v.trim());}
entries.sort(function(a,b){if(a.role!==b.role)return a.role-b.role;if(unknown(a.value)!==unknown(b.value))return unknown(a.value)?1:-1;var x=a.value.trim(),y=b.value.trim(),nx=Number(x.replace(/%$/,'')),ny=Number(y.replace(/%$/,''));return compareTableValues(a.value,b.value,direction)||a.i-b.i;});
entries.forEach(function(entry){table.appendChild(entry.row);});
headers.forEach(function(th,i){th.setAttribute('aria-sort',i===column?(direction==='asc'?'ascending':'descending'):'none');});
sortStates[tableKey]={column:column,direction:direction};
}
headers.forEach(function(th,column){var label=th.textContent;th.setAttribute('scope','col');th.textContent='';th.appendChild(E('button',{'type':'button','class':'hv-sort','aria-label':bi('Sort by ','Сортировать по ')+label,'click':function(){var old=sortStates[tableKey];applySort(column,old&&old.column===column&&old.direction==='asc'?'desc':'asc');}},[label,E('span',{'aria-hidden':'true'},' ↕')]));});
if(sortStates[tableKey])applySort(sortStates[tableKey].column,sortStates[tableKey].direction);
});
}
function addSearch(key,table){
var input=E('input',{'type':'search','class':'hv-search','placeholder':bi('Search servers, channels or protocol','Поиск сервера, канала или протокола'),'aria-label':bi('Search table','Поиск в таблице'),'input':function(){searchTerms[key]=input.value;filter();}});input.value=searchTerms[key]||'';
function filter(){var q=input.value.toLocaleLowerCase(locale);Array.prototype.slice.call(table.querySelectorAll('tr')).slice(1).forEach(function(row){row.hidden=q&&row.textContent.toLocaleLowerCase(locale).indexOf(q)<0;});}
put(key,input);filter();
}

function draw(status){
var refreshViewport=rememberPageViewport(appRoot||panel,activeTab);
try {
if(typeof uiNewestStatus==='function')status=uiNewestStatus(deferredStatus||homeLatest,status);
if(pointerHeld){deferredStatus=status;updateConnectivityCheck(status);return;}
homeLatest=status;
var controlFocus=panel.contains(document.activeElement)&&document.activeElement.matches(PAGE_FOCUS_SELECTOR)?{node:document.activeElement,page:(document.activeElement.closest('[data-hv-page]')||{dataset:{hvPage:activeTab}}).dataset.hvPage,label:document.activeElement.getAttribute('aria-label'),text:document.activeElement.textContent,tag:document.activeElement.tagName}:null;
var focused=panel.contains(document.activeElement)&&document.activeElement.classList.contains('hv-search')?{key:document.activeElement.closest('[data-hv-page]').dataset.hvPage,start:document.activeElement.selectionStart,end:document.activeElement.selectionEnd}:null;
updateConnectivityCheck(status);
if(!status.rpc_error)lastGoodStatus=status;
var rows=status.profiles||[];
var active=rows.filter(function(p){return p.interface;}),healthy=active.filter(function(p){return profileHealth(p,Date.now()/1000).state==='healthy';});
var currentMonth=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit'}).format(new Date()),month=((status.accounting||{}).months||{})[currentMonth]||null;
var ns=status.native_failover||{state:'UNKNOWN'};
var stateNames={'OBSERVING':bi('Automatic monitoring','Автоматический контроль'),'ARMED':bi('Ready','Готов'),'COMMITTED':bi('Reserve confirmed','Резерв подтверждён'),'STOPPED':bi('Stopped','Остановлен'),'DISABLED':bi('Disabled','Выключен'),'EXPIRED':bi('Window ended','Окно завершено'),'WAIT-CLIENT':bi('Waiting for client','Ожидание клиента'),'APPLYING':bi('Switching','Переключение'),'BLOCKED':bi('Blocked','Заблокирован')};

if(versionBadge)versionBadge.textContent='v'+(status.version||'unknown');
if(sideState)fillSideStatus(sideState,status,inventory);refreshAttribution(status);if(appRoot)applySidebarOrder(appRoot,sidebarOrder(status,inventory));if(monitorBlockHost)fillMonitorBlock(monitorBlockHost,status,inventory);


var homeModel=simpleHomeModel(status,inventory,statusNow(status));
if(homeShortcut)homeShortcut.update(homeModel);
if(homeModel.showCard){if(!setup&&!homeMenuRequested&&['start','overview','home'].indexOf(activeTab)>=0)activeTab='home';}
else if(activeTab==='home')activeTab=startLanding(status,inventory);
placeHybridControls('overview');hybridControls=null;
var controlCard=renderAutoControl(status,inventory,function(){return statusCall().then(draw);});
var oldAuto=visibleAutoCard;visibleAutoCard=controlCard;
if(oldAuto&&oldAuto.parentNode)oldAuto.parentNode.replaceChild(controlCard,oldAuto);
else put('overview',controlCard);
var homeControl=controlCard;
pageGeneration++;
visibleRenderers={
'overview':function(){
if(status.rpc_error)put('overview',E('p',{'class':'alert-message warning'},'RPC-UNAVAILABLE: displaying last known measurements. Connectivity and service state are unconfirmed.'));
if(status.error)put('overview',E('p',{},badge(status.error)));
var tg=status.telegram||{};if(tg.enabled&&tg.code)put('overview',E('p',{'class':'alert-message warning'},'Telegram: '+tg.code));
put('overview',E('div',{'class':'hv-metrics'},[
metricInfo(bi('Connected VPNs','Подключённые VPN'),active.length+bi(' of ',' из ')+rows.length,bi('Tap for details','Нажмите, чтобы узнать больше'),bi('Your router has '+rows.length+' VPN profile(s) in this list and '+active.length+' of them are connected right now. Only connected VPNs are checked. The other ones are listed but this program never connects them.','В этом списке на роутере '+rows.length+' VPN-профилей, из них сейчас подключено '+active.length+'. Проверяются только подключённые. Остальные показаны в списке, но эта программа их никогда не подключает.')),
metricInfo(bi('VPNs that work','VPN, которые работают'),healthy.length+bi(' of ',' из ')+active.length,bi('Tap for details','Нажмите, чтобы узнать больше'),bi('Of the connected VPNs, this many passed the latest check: the router could open a website and resolve a name through them. This is the same number as in the coloured card at the top.','Из подключённых VPN столько прошли последнюю проверку: роутер смог открыть сайт и найти адрес через них. Это то же число, что в цветной карточке вверху.')),
metricInfo(bi('Traffic this month','Трафик за месяц'),month?bytes(month.rx+month.tx):bi('No data','Нет данных'),bi('Tap for details','Нажмите, чтобы узнать больше'),bi('Data that went through your VPNs since the monitor was started. It is counted from the first measurement, so the month may be incomplete.','Данные, прошедшие через ваши VPN с запуска мониторинга. Считаются с первого измерения, поэтому месяц может быть неполным.')),
metric('Telegram',tg.enabled?(tg.code?tr("Ошибка"):tr("Каждые ")+tg.interval_minutes+tr(" мин")):tr("Отключён"),tg.last_sent?tr("Отправлен ")+new Date(tg.last_sent*1000).toLocaleTimeString():tr("Нет подтверждённой отправки"))
]));

put('overview',controlCard);
pages.overview.insertBefore(controlCard,pages.overview.firstChild);pages.overview.insertBefore(renderSummary(status,inventory),controlCard.nextSibling);var identityNotice=renderIdentityNotice(status);try{pages.overview.insertBefore(renderDesignOverview(currentDesign(),{status:status,inventory:inventory,rows:rows,month:month,controlCard:controlCard}),pages.overview.firstChild);pages.overview.setAttribute('data-hv-dv','1');}catch(designError){pages.overview.insertBefore(controlCard,pages.overview.firstChild);pages.overview.insertBefore(E('p',{'class':'alert-message warning'},'DESIGN-VIEW-ERROR: '+String(designError&&designError.message||designError).slice(0,120)),pages.overview.firstChild);}
if(inventory.error)put('overview',E('p',{'class':'alert-message warning','role':'alert'},'RPC-INVENTORY-UNAVAILABLE: configuration is unknown. Reload after RPC recovery; empty defaults are not saved.'));

if(homeModel.showCard){        if(pages.overview)pages.overview.insertBefore(E('button',{'type':'button','class':'cbi-button hv-simple-return','click':goSimpleHome},bi('Return to home','На главный экран')),pages.overview.firstChild);}

},
'channels':function(){
put('channels',vpnSetupCard());put('channels',renderServerSummary(status,inventory,rows));put('channels',renderVendorChannels(status,inventory));
var cards=E('div',{'class':'hv-server-grid'}),cardHosts=channelCardHosts(rows,status,inventory,cards);
roleOrderedRows(rows,status,inventory,Date.now()/1000).forEach(function(p){var channelUse=channelDisplayUse(p,status,inventory);cardHosts.get(p).appendChild(E('article',{'class':'hv-server hv-health-'+profileHealth(p,Date.now()/1000).state,'data-profile':p.id,'data-health':profileHealth(p,Date.now()/1000).state,'data-route-state':channelUse.state},[
renderChannelHeader(p,status,inventory),
E('h4',{'class':'hv-server-country'},countryLabel(p)),E('p',{'class':'hv-server-address'},endpointText(p,Date.now()/1000)),E('p',{},roleDescription(p,status,inventory)),
E('div',{'class':'hv-latency'},[E('strong',{},renderChannelPing(p,status,statusNow(status)))]),
E('small',{},tr("Измерено ")+(p.time?new Date(p.time*1000).toLocaleTimeString():tr("нет данных")))
]));});
if(!rows.length)cards.appendChild(E('div',{'class':'hv-empty'},tr("Подключённые серверы не обнаружены.")));
cardHosts.finish();put('channels',cards);put('channels',renderLatencyPanel(status,inventory));put('channels',serverPickBox(status,inventory));
var table=E('table',{'class':'table hv-check-table'},[E('tr',{'class':'tr table-titles'},[tr("Канал"),bi('Status','Статус'),tr("Сервер"),tr("Протокол"),tr("Интерфейс"),tr("Результат"),bi("Response, ms","Ответ, мс"),tr("Время проверки")].map(function(t){return E('th',{},t);} ))]);
currentCheckOrderedRows(rows,status,inventory,Date.now()/1000).forEach(function(p){table.appendChild(E('tr',{'class':'tr','data-channel-rank':String(currentCheckRole(p,status,inventory,routerWall()))},[currentCheckRoleCell(p,status,inventory),checkLampCell(p,status,inventory),currentCheckServerCell(p,Date.now()/1000),cell(protocolLabel(p)),cell(p.interface),E('td',{},healthBadge(p)),E('td',{},[renderChannelPing(p,status,statusNow(status))]),cell(p.time?new Date(p.time*1000).toLocaleTimeString():'—')]));});
put('channels',E('h3',{},tr("Текущие проверки серверов")));addSearch('channels',table);put('channels',limitTableRows(table,5,'current-checks-other'));
put('channels',E('p',{},tr("Неактивные профили перечислены без запуска: тестирование такого сервера требует отдельного согласованного окна подключения.")));

},
'statistics':function(){
put('statistics',E('section',{'class':'hv-chart-card'},[E('h3',{},tr("Задержка серверов во времени")),chart(websiteSamples(status,inventory),active)]));
put('statistics',serverPairHistogram(status.accounting||{},function(value){period=value;draw(status);},period,(inventory&&inventory.settings)||{},status,function(){draw(status);}));

put('statistics',renderMonitorInfo(status,inventory));

},
'tests':function(){
put('tests',renderCascadePath(status,inventory));
put('tests',faultPanel(status,inventory,function(){return statusCall().then(draw);}));
put('tests',E('h2',{'class':'hv-speed-heading'},bi('Speed tests and server ranking','Тесты скорости и рейтинг серверов')));put('tests',E('p',{},bi('Which servers are fastest and most reliable, and the button to measure speed. If a server needs settings (budget, duration, streams), they are right below the table: change them and press the test button here.','Какие серверы быстрее и надёжнее, и кнопка замера скорости. Если нужны настройки (бюджет, длительность, потоки), они сразу под таблицей: измените их и нажмите кнопку теста здесь.')));      var samples=websiteSamples(status,inventory),rank=websiteQuality(status);

var ranked=rows.map(function(p){return {p:p,r:rank[p.id]||{n:0,good:0,sum:0}};}).sort(function(a,b){return (rankEnough(b.r.n)-rankEnough(a.r.n))||(b.r.n?b.r.good/b.r.n:-1)-(a.r.n?a.r.good/a.r.n:-1)||(a.r.good?a.r.sum/a.r.good:Infinity)-(b.r.good?b.r.sum/b.r.good:Infinity);});
var ranking=E('table',{'class':'table'},[E('tr',{},[tr("Рейтинг измеренных профилей"),tr("Успех проверок"),bi("Mean response (chosen metric)","Средний отклик (выбранный способ)"),bi("Checks","Проверок"),bi("Last ping","Последний пинг")].concat((typeof compareColumns==="function"?compareColumns(status):[]).map(function(m){return compareHeader(m);})).map(function(t){return E('th',{},t);}))]);
ranked.forEach(function(item){ranking.appendChild(E('tr',{},[cell(serverTitle(item.p)),cell(item.r.n?(100*item.r.good/item.r.n).toFixed(1)+'%':tr("Нет данных")),cell(item.r.good?websiteMs(item.r.sum/item.r.good)+tr(" мс"):'—'),cell(rankConfidence(item.r.n)),cell(typeof pingCellText==='function'?pingCellText(item.p,status,statusNow(status)):'—')].concat((typeof compareColumns==='function'?compareColumns(status):[]).map(function(m){return cell(compareCell(status,m,item.p.id));}))));});
addSearch('tests',ranking);put('tests',limitTableRows(ranking,5,'server-ranking-other'));put('tests',E('p',{},bi('Servers with fewer than 20 checks are listed last: one lucky check does not make a leader.','Серверы с менее чем 20 проверками стоят в конце: одна удачная проверка не делает лидера.')));put('tests',E('p',{},tr("Это рейтинг по часовым агрегатам до семи дней наблюдения, не тест пропускной способности. Приоритеты не применяются автоматически.")));

put('tests',speedPanel(status,inventory,speedPeriod,function(value){speedPeriod=value;draw(status);}));
if(speedCardNode){put('tests',E('h3',{},bi('Speed test settings','Настройки тестов скорости')));put('tests',setupGuide('speed'));put('tests',speedCardNode);}

},
'traffic':function(){
var accounting=status.accounting||{},months=accounting.months||{};
put('traffic',E('h3',{},tr("VPN-трафик по календарным месяцам · Europe/Berlin")));
var traffic=E('table',{'class':'table'},[E('tr',{},[tr("Месяц"),tr("Входящий"),tr("Исходящий"),tr("Всего"),tr("Наблюдение")].map(function(t){return E('th',{},t);}))]);
Object.keys(months).sort().reverse().forEach(function(key){var v=months[key];traffic.appendChild(E('tr',{},[cell(key),cell(bytes(v.rx)),cell(bytes(v.tx)),cell(bytes(v.rx+v.tx)),cell((v.seconds/3600).toFixed(1)+tr(" интерфейс-часов")+(v.boundary_estimated?tr(" · граница оценена"):''))]));});
put('traffic',traffic);put('traffic',E('p',{},tr("Уникальные VPN-интерфейсы считаются один раз. Это объёмы интерфейсов, включая служебный трафик. Пропуски наблюдения: ")+text(accounting.gaps||0)+tr(". После потери питания возможна потеря последнего интервала checkpoint.")));
put('traffic',trafficHistoryPanel(status.accounting||{}));

},
'services':function(){
if(typeof renderMonitorPage==='function')put('services',renderMonitorPage(status,inventory));put('services',E('h3',{},tr("Монитор служб")));

put('services',renderLiveLog(status,rows,ns,inventory,stateNames));
var terminalExplanation=E('details',{'class':'hv-chart-card','data-live-explanation':'scope'},[
E('summary',{},bi('About router observations and the LAN test','О наблюдениях роутера и LAN-тесте')),
E('p',{},bi('The terminal shows real router observations. A separate optional LAN-helper test checks what a client sees; it is not required for prepared router-probed Auto mode.','Терминал показывает реальные наблюдения роутера. Отдельный необязательный LAN-тест проверяет связь клиента; для подготовленного router-probed авторежима он не обязателен.'))]);
if(typeof rememberDisclosure==='function')rememberDisclosure(terminalExplanation,'live-terminal-explanation');
put('services',terminalExplanation);

},
'events':function(){
put('events',renderEventHistory(status));
put('events',renderTransitionAnalytics(status,inventory));
put('events',renderVendorEvents(status,inventory));      put('events',E('button',{'class':'btn','click':function(){var blob=new Blob([JSON.stringify({mode:'router-monitor',events:status.events||[]},null,2)],{type:'application/json'});var url=URL.createObjectURL(blob),link=E('a',{href:url,download:'homensai-vpn-events.json'});link.click();setTimeout(function(){URL.revokeObjectURL(url);},1000);}},tr("Скачать журнал")));
put('events',errorTable||(errorTable=renderErrorTable()));

},
'switches':function(){
put('switches',renderSwitchStats(status));

},
'collection':function(){
put('collection',renderCollectionStats(status));

},
'settings':function(){
var nativePanel=E('section',{'class':'hv-chart-card'},[E('h3',{},bi('Automatic switching · LAN trial','Автопереключение · LAN-тест')),E('strong',{},stateNames[ns.state]||ns.state||'UNKNOWN'),E('p',{},bi('Auto can be started only after a passed LAN trial. The Overview page shows exactly which step is missing. The helper runs on a Windows computer with PowerShell 7 connected to the LAN; it checks the gateway, router DNS, HTTPS and the VPN exit, and asks before it starts. Browser checks alone do not certify the LAN path.','Авторежим можно запустить только после успешного LAN-теста. Страница «Обзор» показывает, какого именно шага не хватает. Помощник запускается на компьютере Windows с PowerShell 7 в локальной сети: он проверяет шлюз, DNS роутера, HTTPS и VPN-выход и спрашивает подтверждение перед началом. Проверка только браузером не подтверждает путь LAN.'))]);
var reasons=E('ul',{});(ns.blockers||[]).forEach(function(code){reasons.appendChild(E('li',{},code+' · '+autoBlockerText(code)));});nativePanel.appendChild(reasons);
nativePanel.appendChild(lanHelperExplain());nativePanel.appendChild(E('a',{'class':'cbi-button','href':L.resource('view/homensai-vpn/client-test.ps1'),'download':'homensai-vpn-client-test.ps1'},bi('Download LAN helper','Скачать LAN-помощник')));nativePanel.appendChild(E('a',{'class':'cbi-button','href':L.resource('view/homensai-vpn/start-lan-helper.ps1'),'download':'start-lan-helper.ps1'},bi('Download launcher','Скачать запуск')));
nativePanel.appendChild(E('p',{},[bi('Stop Auto or return to the primary on the Overview, in the Automatic VPN failover card. ','Остановить Auto или вернуться на основной можно на «Обзоре», в блоке «Автоматическое переключение VPN». '),E('a',{'href':'#overview'},bi('Open the Overview','Открыть «Обзор»'))]));
put('settings',nativePanel);

},
'home':function(){
if(homeModel.showCard){
var power=homeControl&&homeControl.querySelector('.hv-auto-power'),action=homeControl&&homeControl.querySelector('.hv-auto-action');
var powerParent=power&&power.parentNode,powerNext=power&&document.createComment('Auto power position'),actionParent=action&&action.parentNode,actionNext=action&&document.createComment('Auto action position');
if(powerParent)powerParent.insertBefore(powerNext,power);if(actionParent)actionParent.insertBefore(actionNext,action);
var homeView=renderSimpleHome(status,inventory,homeModel,homeControl,openHomeMenu);
put('home',homeView);
hybridControls={power:{node:power,parent:powerParent,next:powerNext,home:homeView.querySelector('.hv-simple-power')},action:{node:action,parent:actionParent,next:actionNext,home:homeView.querySelector('.hv-simple-power-unit')}};
hybridRenderedState=JSON.stringify([homeModel.state,homeModel.title,homeModel.summary,homeModel.selectedRole,homeModel.targetHealth.state]);


}
},
'readiness':function(){
put('readiness',readinessIntro());
put('readiness',renderReadiness(status,inventory));
},
'help':function(){
put('help',helpNode||(helpNode=renderHelp(inventory)));
},
'learn':function(){
put('learn',learnNode||(learnNode=renderLearn()));
},
'start':function(){
put('start',renderStartPage(status,inventory));
}
};
showPage(activeTab);
if(typeof uiStateSignature==='function')hybridUiState=uiStateSignature(status,inventory,statusNow(status));
restorePageControlFocus(pages,controlFocus);
if(focused){var input=pages[focused.key]&&pages[focused.key].querySelector('.hv-search');if(input){input.focus();input.setSelectionRange(focused.start,focused.end);}}
} finally {if(refreshViewport&&refreshViewport.page===activeTab)restorePageViewport(appRoot||panel,refreshViewport);}
}
draw(data[1]);
var hvStatusInFlight=null,hvStatusEpoch=0;
var hvStatusTick=function(){if(typeof document!=='undefined'&&document.hidden)return Promise.resolve();
if(hvStatusInFlight)return hvStatusInFlight;
var epoch=++hvStatusEpoch,resolveDone,timer,request,requestOrder,done=new Promise(function(resolve){resolveDone=resolve;});hvStatusInFlight=done;
function finish(fresh,failed){
if(epoch!==hvStatusEpoch)return;
hvStatusEpoch++;if(timer)clearTimeout(timer);hvStatusInFlight=null;
try{draw(failed?uiStatusFailure(lastGoodStatus,requestOrder):fresh);}catch(error){uiRenderFailed(error);}
resolveDone();
}
timer=setTimeout(function(){finish(null,true);},30000);
try{request=statusCall();requestOrder=uiStatusOrder(request);Promise.resolve(request).then(function(fresh){finish(fresh,false);},function(){finish(null,true);});}catch(error){finish(null,true);}
return done;
};UI_STATUS_REFRESH=hvStatusTick;poll.add(hvStatusTick,10);if(typeof document!=='undefined'&&typeof document.addEventListener==='function')document.addEventListener('visibilitychange',function(){if(!document.hidden)hvStatusTick();});
return Promise.resolve(E('p',{},bi('Use the setup wizards below. Settings are validated before saving; stored tokens are never loaded into this page.','Используйте мастера ниже. Настройки проверяются до сохранения; сохранённые токены не загружаются на эту страницу.'))).then(function(formNode){
var robotHost=E('div',{'class':'robo','aria-label':bi('HomenS.AI author robot','Робот автора HomenS.AI')});
var footer=E('footer',{'class':'hv-brand-footer'});window.HomenS.brandUi.renderFooter(footer,locale,'platform');
setTimeout(function(){var robot=window.HomenS.robot.tvRobot(robotHost);robot.play();},0);
var language=E('select',{'aria-label':bi('Language','Язык')},[E('option',{value:'en',selected:locale==='en'?'':null},'English'),E('option',{value:'ru',selected:locale==='ru'?'':null},'Русский')]);language.value=locale;
language.addEventListener('change',function(){var chosen=language.value==='ru'?'ru':'en';try{localStorage.setItem('homensai-vpn-language',chosen);}catch(e){}window.location.assign(languageNavigationUrl(window.location.href,chosen,activeTab));});
versionBadge=E('span',{'class':'hv-version','aria-label':bi('Program version','Версия программы')},'v'+(data[1].version||'unknown'));
heading=E('h1',{'tabindex':'-1'},bi('Your internet under control','Ваш интернет под контролем'));
sideState=E('div',{'class':'hv-side-status'});fillSideStatus(sideState,data[1],inventory);
settingsHost=E('section',{'class':'hv-settings','data-hv-page':'settings'},[E('h3',{},bi('Monitoring, Telegram and profile names','Мониторинг, Telegram и названия профилей')),E('a',{'href':L.url('admin/services/homensai-vpn')+'?setup=telegram&lang='+locale+'#settings'},bi('Telegram setup wizard','Мастер настройки Telegram')),setup?E('p',{},bi('Create a bot with BotFather, send /start, then enter its token and your Chat ID. The token stays on the router and is never returned in status.','Создайте бота через BotFather, отправьте /start, затем введите токен и свой Chat ID. Токен хранится на роутере и не возвращается в статусе.')):null,formNode].filter(function(node){return node!=null;}));
function tabLink(key){var tab=tabs.filter(function(t){return t[0]===key;})[0];return E('a',{'href':'#'+tab[0],'data-hv-tab':tab[0],'title':tab[2],'click':function(){showPage(tab[0]);}},[E('span',{'aria-hidden':'true'},tab[1]),E('span',{},tab[2])]);}
var advancedOpen=false;try{advancedOpen=localStorage.getItem('homensai-vpn-advanced')==='1';}catch(e){}
if(ADVANCED_KEYS.indexOf(activeTab)>=0)advancedOpen=true;
advancedBox=E('div',{'class':'hv-advanced-links','id':'hv-advanced-links'},ADVANCED_KEYS.map(tabLink));advancedBox.hidden=!advancedOpen;
advancedToggle=E('button',{'type':'button','class':'hv-advanced-toggle','aria-controls':'hv-advanced-links','aria-expanded':advancedOpen?'true':'false','aria-label':bi('Advanced settings','Расширенные настройки'),'title':bi('Advanced settings','Расширенные настройки'),'click':function(){var open=advancedBox.hidden;advancedBox.hidden=!open;advancedToggle.setAttribute('aria-expanded',open?'true':'false');try{localStorage.setItem('homensai-vpn-advanced',open?'1':'0');}catch(e){}}},[E('span',{'class':'hv-advanced-icon','aria-hidden':'true'},'☰'),E('span',{'class':'hv-advanced-label'},bi('Advanced settings','Расширенные настройки'))]);
var links=sidebarOrder(data[1],inventory).map(tabLink).concat([advancedToggle,advancedBox]);
appRoot=E('div',{'class':'hv-app hv-workspace hv-hybrid-release','data-hv-design':currentDesign()},[E('a',{'class':'hv-skip','href':'#','click':function(ev){ev.preventDefault();var m=appRoot.querySelector('main');if(m){m.setAttribute('tabindex','-1');m.focus();}}},bi('Skip to content','К содержимому')),
E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/tokens.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/fonts.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/author.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/style/css/charts.css')}),E('link',{rel:'stylesheet',href:L.resource('view/homensai-vpn/ui312.css')+'?build=080-alpha8'}),
E('aside',{'class':'hv-sidebar'},[E('a',{'class':'hv-side-brand','href':'https://homensai.com','target':'_blank','rel':'noopener noreferrer','aria-label':bi('HomenS.AI website','Сайт HomenS.AI')},[robotHost,E('span',{},[E('strong',{},['HomenS',E('span',{'class':'ai'},'.AI')]),E('small',{},'Auto VPN')])]),E('p',{'class':'hv-model'},routerModelLabel()),E('nav',{'id':'hv-expanded-nav','aria-label':bi('VPN sections','Разделы VPN')},links),E('div',{'class':'hv-side-footer'},[sideState,E('a',{'href':'https://homensai.com','target':'_blank','rel':'noopener noreferrer'},bi('Developer · Serhii Khomenko','Разработчик · Serhii Khomenko')),E('small',{'class':'hv-identity'},identityLine(data[1]))])]),
E('main',{'class':'hv-main'},[E('header',{'class':'hv-page-header'},[E('div',{'class':'hv-header-main','style':'min-width:0;max-width:100%'},[E('div',{'class':'hv-eyebrow'},bi('AVAILABILITY CONTROL','УПРАВЛЕНИЕ ДОСТУПНОСТЬЮ')),E('div',{'class':'hv-heading-row'},[heading,(homeShortcut=renderSimpleHomeShortcut(function(){return simpleHomeModel(homeLatest,inventory,statusNow(homeLatest));},goSimpleHome))]),(subtitle=E('p',{},bi('Your VPNs, how healthy they are, and what the router did about it.','Ваши VPN, насколько они исправны и что сделал роутер.')))].filter(function(node){return node!=null;})),E('div',{'class':'hv-page-actions'},[versionBadge,language,renderThemeSelect()])]),panel,settingsHost,renderAttribution(data[1]),footer])
]);
settingsHost.appendChild(E('section',{'class':'hv-chart-card hv-card-monitor'},[E('h3',{},bi('Monitor service','Служба мониторинга')),E('p',{},bi('Monitoring always runs and cannot be turned off; the router starts it whatever the settings say, and stopping Auto never stops it. If it is not running, that is an error.','Мониторинг работает всегда и не выключается; роутер запускает его при любых настройках, остановка Auto его не останавливает. Если он не работает, это ошибка.')),(inventory.settings||{}).enabled!==false?E('span',{}):E('button',{'type':'button','class':'cbi-button','click':function(ev){ev.target.disabled=true;return rpc.declare({object:'homensai-vpn',reject:true,method:'monitor_control',params:['enabled'],expect:{}})(true).then(function(result){ui.addNotification(null,E('p',{},result.code||'MONITOR-UNKNOWN'));if(result.accepted)window.location.reload();}).catch(function(){ui.addNotification(null,E('p',{},'MONITOR-RPC-UNCONFIRMED'));}).finally(function(){ev.target.disabled=false;});}},bi('Switch the Auto service on (SERVICE-AUTO-OFF)','Включить службу Auto (SERVICE-AUTO-OFF)'))]));
settingsHost.appendChild(E('button',{'type':'button','class':'cbi-button','click':function(){recoveryWizard(inventory);}},bi('Recovery setup wizard','Мастер восстановления')));
settingsHost.appendChild(E('button',{'type':'button','class':'cbi-button','click':function(){monitorPreferences(inventory);}},bi('Monitoring and history retention','Мониторинг и хранение истории')));
settingsHost.appendChild(speedSettings(inventory));settingsHost.appendChild(responseSettings(inventory));
settingsHost.insertBefore(E('div',{'class':'hv-wizard-launch'},[E('button',{'type':'button','class':'cbi-button cbi-button-action','click':function(){setupWizard(inventory,'system');}},bi('System setup wizard','Мастер настройки системы')),E('button',{'type':'button','class':'cbi-button','click':function(){setupWizard(inventory,'telegram');}},bi('Telegram channel wizard','Мастер Telegram-канала')),E('button',{'type':'button','class':'cbi-button','click':function(){return rpc.declare({object:'homensai-vpn',reject:true,method:'telegram_test',expect:{}})().then(function(result){ui.addNotification(null,E('p',{},result.code||'TELEGRAM-TEST-UNKNOWN'));});}},bi('Test Telegram delivery','Проверить доставку Telegram'))]),settingsHost.firstChild);
(function(){
var monitorCard=settingsHost.querySelector('.hv-card-monitor'),speedCard=settingsHost.querySelector('.hv-speed-settings');
while(settingsHost.firstChild)settingsHost.removeChild(settingsHost.firstChild);
function launcher(label,hint,action,primary,guide,lockKey){return E('div',{'class':'hv-setup-item'},[guardResume(E('button',{'type':'button','class':'cbi-button'+(primary?' cbi-button-action':''),'click':action},label),lockKey),E('p',{},hint),guide?setupGuide(guide):null].filter(Boolean));}
var testDelivery=function(ev){return telegramTestDelivery(ev.currentTarget||ev.target);};
settingsHost.appendChild(E('section',{'class':'hv-chart-card hv-setup-card'},[
E('h3',{},bi('Setup','Настройка')),
E('button',{'type':'button','class':'cbi-button cbi-button-action','data-onboarding-action':'open','click':function(){openOnboardingSettings(inventory,lastGoodStatus||data[1]);}},bi('All application settings','Все настройки приложения')),
E('button',{'type':'button','class':'cbi-button','data-onboarding-action':'open-pair','click':function(){openOnboardingSettings(inventory,lastGoodStatus||data[1],'system');}},bi('Choose primary and reserve VPN','Выбрать основной и резервный VPN')),
!onboardingComplete(inventory)?E('p',{'class':'alert-message warning','data-onboarding-incomplete':'1'},bi('Initial setup is incomplete. Open All application settings to review and save it. Stop and recovery controls remain available.','Первоначальная настройка не завершена. Откройте «Все настройки приложения», проверьте и сохраните её. Остановка и средства восстановления остаются доступны.')):null,
E('p',{},bi('Simple settings for every user. Every wizard validates your input and shows a review before saving. Stored tokens are never shown again. Open “What is this and how to fill it in” under a step for examples.','Простые настройки для любого пользователя. Каждый мастер проверяет ввод и показывает обзор перед сохранением. Сохранённые токены больше не показываются. Под каждым шагом есть «Что это и как заполнить» с примерами.')),
E('p',{'class':'hv-setup-path','aria-label':bi('Order of the steps','Порядок шагов')},[E('b',{},bi('1 · System setup','1 · Настройка системы')),E('span',{'aria-hidden':'true'},' → '),E('b',{},bi('2 · Telegram','2 · Telegram')),E('span',{'aria-hidden':'true'},' → '),E('b',{},bi('3 · Test delivery','3 · Проверка доставки')),E('small',{},bi('Press a button below to open its wizard.','Нажмите кнопку ниже, чтобы открыть мастер.'))]),
E('div',{'class':'hv-setup-grid hv-setup-steps'},[
launcher(bi('Auto switching rules','Правила переключения Auto'),bi('Check interval, failures, reserve readiness, attempt limit and return conditions. Stop Auto before saving.','Интервал проверок, ошибки, готовность резерва, лимит попыток и условия возврата. Перед сохранением выключите Auto.'),function(){recoveryWizard(inventory);},false,'recovery'),
launcher(bi('1 · System setup','1 · Настройка системы'),bi('Press to open the wizard: primary and reserve VPN, names, groups, priorities and whether a short reconnection is acceptable.','Нажмите, чтобы открыть мастер: основной и резервный VPN, названия, группы, приоритеты и допустимость короткого переподключения.'),function(){setupWizard(inventory,'system');},true,'system'),
launcher(bi('2 · Telegram channel','2 · Канал Telegram'),bi('Press to open the wizard: bot token and chat for reports. The wizard explains how to get both.','Нажмите, чтобы открыть мастер: токен бота и чат для отчётов. Мастер объясняет, как получить и то и другое.'),function(){setupWizard(inventory,'telegram');},false,'telegram'),
launcher(bi('3 · Test Telegram delivery','3 · Проверить доставку Telegram'),bi('Press to send one test message with the saved settings. It should arrive within a few seconds.','Нажмите, чтобы отправить одно тестовое сообщение с сохранёнными настройками. Оно должно прийти за несколько секунд.'),testDelivery,false,null,'telegram-test')
])].filter(function(node){return node!=null;})));
settingsHost.appendChild(renderDesignPicker(function(){return appRoot;},function(){updateSidebarLayout(appRoot,true);draw(lastGoodStatus||data[1]);}));
settingsHost.appendChild(E('details',{'class':'hv-chart-card hv-admin-settings'},[
E('summary',{},bi('Advanced settings','Расширенные настройки')),
E('p',{},bi('Fine-tuning of the switching rules and of the checks. The defaults are safe; change them only if you know why. Open the guide under each step for examples.','Тонкая настройка правил переключения и проверок. Значения по умолчанию безопасны; меняйте их, только если понимаете зачем. Под каждым шагом есть руководство с примерами.')),
E('div',{'class':'hv-setup-grid'},[
launcher(bi('Recovery rules','Правила восстановления'),bi('Failures before switching, reserve checks, cooldown and return policy.','Сколько сбоев до переключения, проверки резерва, пауза и политика возврата.'),function(){recoveryWizard(inventory);},false,'recovery'),
launcher(bi('Monitoring parameters','Параметры мониторинга'),bi('Check interval, profile limit and statistics saving.','Интервал проверок, лимит профилей и сохранение статистики.'),function(){monitorPreferences(inventory);},false,'monitoring')
])]));
if(speedCard){speedCardNode=speedCard;speedCard.setAttribute('id','hv-speed-settings');put('tests',E('h3',{},bi('Speed test settings','Настройки тестов скорости')));put('tests',setupGuide('speed'));put('tests',speedCard);}
})();
panel.addEventListener('pointerdown',function(){pointerHeld=true;});
['pointerup','pointercancel'].forEach(function(event){window.addEventListener(event,function(){if(!pointerHeld)return;setTimeout(function(){pointerHeld=false;if(deferredStatus){var next=deferredStatus;deferredStatus=null;draw(next);}},0);});});
UI_OPERATION_REFRESH=function(){if(homeLatest&&appRoot&&appRoot.isConnected)draw(homeLatest);};
var homeFreshTimer=window.setInterval(function(){
if(!appRoot||!appRoot.isConnected){window.clearInterval(homeFreshTimer);return;}
if(homeShortcut)homeShortcut.update();
var key=uiStateSignature(homeLatest,inventory,statusNow(homeLatest));if(key!==hybridUiState)draw(homeLatest);uiTimerTick();
},1000);
if(homeShortcut)homeShortcut.update();
showPage(activeTab);window.addEventListener('hashchange',function(){showPage(window.location.hash.slice(1));});
initSidebarLayout(appRoot);installViewportPersistence(appRoot,function(){return activeTab;});installSpeedLive(appRoot,function(){return activeTab;});installErrorLinks(appRoot);installModalStyle();installTopButton(appRoot);installDesignKeys(appRoot,tabs.map(function(t){return t[0];}),function(k){window.location.hash=k;showPage(k);});
return appRoot;
});
}
});