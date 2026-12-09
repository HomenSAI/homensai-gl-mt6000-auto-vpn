/* a12-70 (owner orders 22.11.2026): «Внешние причины: проверка провайдера». «Servers» card: ONE slider for how often the router
   runs the active provider check (setting provider_check: manual|week|day|6h|1h|inf, DEFAULT manual, saved at once through
   setup_response), the button «Проверить провайдера сейчас» (rpc ext_check_start -> the request file in router RAM), the problems
   the router found on the VPN provider side (status.external_causes.active), the last check report and the history.
   The router only REPORTS; nothing here switches a channel. Every value comes from the router and is escaped. */
var EXT_MODES=['manual','week','day','6h','1h','inf'];
function extModeOf(v){return EXT_MODES.indexOf(v)>=0?v:'manual';}
function extStepName(m){return {manual:t('Вручную','Manual'),week:t('раз в неделю','weekly'),day:t('раз в день','daily'),'6h':t('раз в 6 ч','every 6 h'),'1h':t('раз в час','hourly'),inf:'∞'}[extModeOf(m)];}
// owner 22.11 14:17/14:20/14:30 (private/fix-a1270/PROVIDER-SLIDER-HELP.ru.md): the steps as a data table, easy to change;
// backend twin: ext_detect.STEPS (interval, mode). The daily check runs at night (the hour of least use, else 04:00); «Каждый час»
// returns to «Раз в день» after 48 h (status.external_causes.revert_at: the countdown).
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
/* a code link + RU/EN title (the code table) + the database code and the numeric code the router sent */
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
  // a12-71: the router accepts at most one request per 10 min (VPN-EXT-009 EXT-CHECK-TOO-SOON: code + number + decoding from the router)
  rpcCall('ext_check_start')().then(function(r){
    var m=r&&r.message&&typeof r.message==='object'?t(String(r.message.ru||''),String(r.message.en||'')):'';
    toast(r&&r.ok===true?(r.pending===true?t('Проверка уже запрошена и ждёт роутер.','A check is already requested and waits for the router.'):t('Проверка запрошена: роутер начнёт её в ближайшие секунды.','Check requested: the router starts it within seconds.'))
      :(m||(r&&r.code?String(r.code)+': ':'')+t('Запрос не принят роутером.','The router did not accept the request.')));})
    .catch(function(){toast(t('Запрос не подтверждён.','The request was not confirmed.'));})
    .then(function(){HV.busy.extcheck=false;refreshSoon();});
}
