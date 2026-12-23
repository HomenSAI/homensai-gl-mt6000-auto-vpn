/* a12-111 shadow (owner 30.11.2026 ~15:35, rule «научный наблюдатель всегда включён»): the card «Сравнение методов» on «Настройки › Свой VPN ›
   Журнал». The router module runs a SCIENCE SHADOW of its failure detector (ov_shadow / ov_shadowd): the alternative methods on the SAME
   probes and the SAME production verdicts, read only - it never changes a decision. RPC ownvpn_view {action:'shadow_get'} -> {shadow: {on, days,
   methods, match, d1 (24 h), dn (the retention), run, last, e (events [wall, tunnel, method, kind, lead ds]), cost, paused}}; the status of the
   module carries shadow {on, days, k (moves with every event), run, paused, cost}: the page reads shadow_get when k moved (at most once a
   minute otherwise). «Запустить сравнение на 1 час» = ownvpn {action:'shadow_run', version:3600}, «Остановить» = shadow_stop (the daemon takes
   the request within a tick: VPN-OWN-640 / 641). «Экспорт CSV» = the summaries and the events as a file (made in this browser).
   The owner's question «как их пользователь может запустить для теста и сравнения?» is answered on the card itself (the «Как запустить» fold). */
var SHD={v:null,k:null,busy:false,fail:false,t:0,win:'d1',ask:false};
var SHD_M={
  prod:['Рабочее правило (эталон)','Production rule (baseline)','N потерь пробы подряд — то, что решает сейчас. Должно совпадать с рабочим детектором на 100 %: расхождение — повод разобраться.',
    'N lost probes in a row - what decides now. It must agree with the production detector 100 %: a difference is a reason to look closer.'],
  kofn:['3 из 5','3 of 5','Тревога, когда из 5 последних проб потеряны 3. Ловит частые потери вперемешку с ответами.','An alarm when 3 of the last 5 probes are lost. Catches frequent losses mixed with answers.'],
  ewma:['Сглаженная доля потерь (EWMA)','Smoothed loss share (EWMA)','Скользящая доля потерь, свежие пробы весят больше. Быстрее, но чаще ошибается на случайных потерях.',
    'A moving loss share, fresh probes weigh more. Faster, but errs more often on random losses.'],
  cusum_loss:['CUSUM по потерям','CUSUM on loss','Накопитель «подозрений»: каждая потеря добавляет, каждый ответ убавляет. Тот же метод, что в режиме GL с Auto.',
    'A «suspicion» accumulator: every loss adds, every answer subtracts. The same method as in the GL mode with Auto.'],
  cusum_rtt:['CUSUM по задержке','CUSUM on latency','Замечает, что ответы стали медленнее обычного (предвестник). Не обязан ловить обрывы — их ловят методы по потерям.',
    'Notices that the answers became slower than usual (a forerunner). It need not catch breaks - the loss methods do.']};
var SHD_STOP={done:['время вышло','the time is over'],owner:['остановлено кнопкой','stopped by the button'],restart:['запущено новое','a new one started'],off:['тень выключена','the shadow was switched off']};
function shadowSt(){var s=(typeof ovSt==='function'&&ovSt())||{};return s.shadow&&typeof s.shadow==='object'?s.shadow:null;}
function shadowPoll(){var b=shadowSt();if(!b||SHD.busy)return;if(SHD.fail&&Date.now()-SHD.t<60000)return;
  if(SHD.v===null||SHD.k!==b.k||Date.now()-SHD.t>60000)shadowGet();}
function shadowGet(){SHD.busy=true;
  var done=function(r){SHD.busy=false;var v=r&&r.shadow,ok=!!v&&typeof v==='object'&&!Array.isArray(v);if(ok){SHD.v=v;SHD.k=v.k;}SHD.fail=!ok;SHD.t=Date.now()||1;
    if(typeof paintLive==='function')paintLive();};
  try{rpcCall('ownvpn_state',['part'])('shadow').then(done,function(){done(null);});}catch(e){done(null);}}
function shadowRun(stop){if(SHD.ask)return;SHD.ask=true;
  var done=function(r){SHD.ask=false;
    if(r&&r.done===true){toast(stop?t('Сравнение останавливается — итог появится здесь и в журнале','The comparison is stopping - the result appears here and in the journal')+' · '+codeText('VPN-OWN-641'):
      t('Сравнение запущено на 1 час — модуль начнёт в течение секунды','The comparison started for 1 hour - the module begins within a second')+' · '+codeText('VPN-OWN-640'));  // a12-111 UI walk: the code with its number and decoding
      setTimeout(shadowGet,2500);}
    else if(r&&r.why==='mode')toast(t('«Свой VPN» сейчас не работает: сравнивать нечего','«Own VPN» is not running now: nothing to compare'));
    else if(r&&r.why==='off')toast(t('Научная тень выключена: включите её в «Настройки › Система»','The science shadow is off: switch it on in «Settings › System»'));
    else toast(t('Запрос не прошёл — повторите','The request failed - try again'));
    if(typeof paintLive==='function')paintLive();};
  try{rpcCall('ownvpn',['action','version'])(stop?'shadow_stop':'shadow_run',3600).then(done,function(){done(null);});}catch(e){done(null);}}
function shadowNum(x){return typeof x==='number'?x:0;}
function shadowLead(x){if(!x||typeof x.lead!=='number')return '—';var s=(x.lead>0?'+':'')+(Math.round(x.lead*10)/10).toFixed(1);return t(s.replace('.',','),s);}
function shadowRows(sum,id){var m=sum&&sum.m&&typeof sum.m==='object'?sum.m:{},v=sum?shadowNum(sum.v):0;
  return '<table class="shtab shcards" data-shadow-tab="'+id+'"><thead><tr><th>'+t('Метод','Method')+'</th><th>'+t('Обнаружено','Detected')+'</th><th>'+t('Опережение, с','Lead, s')+
    '</th><th>'+t('Ложные тревоги','False alarms')+'</th><th>'+t('Пропуски','Misses')+'</th></tr></thead><tbody>'+
    Object.keys(SHD_M).map(function(k){var x=m[k]||{},d=SHD_M[k],bad=k==='prod'&&(shadowNum(x.det)!==v||shadowNum(x.fa)>0||shadowNum(x.miss)>0);
      return '<tr data-method="'+k+'"'+(bad?' class="warn"':'')+'><td data-l="'+t('Метод','Method')+'"><b>'+esc(t(d[0],d[1]))+'</b><div class="tiny mute">'+esc(t(d[2],d[3]))+'</div></td>'+
        '<td data-l="'+t('Обнаружено','Detected')+'">'+shadowNum(x.det)+' / '+v+'</td><td data-l="'+t('Опережение, с','Lead, s')+'">'+shadowLead(x)+'</td>'+
        '<td data-l="'+t('Ложные тревоги','False alarms')+'">'+shadowNum(x.fa)+'</td><td data-l="'+t('Пропуски','Misses')+'">'+shadowNum(x.miss)+'</td></tr>';}).join('')+'</tbody></table>';}
function shadowWhen(w){var d=new Date(w*1000);if(isNaN(d.getTime()))return '—';var p=function(n){return (n<10?'0':'')+n;};return p(d.getDate())+'.'+p(d.getMonth()+1)+' '+p(d.getHours())+':'+p(d.getMinutes());}
function shadowRunHTML(v){var r=v.run,l=v.last,out='';
  if(r&&typeof r==='object')out+='<p class="small" data-shadow-run="on"><span class="chip ok">'+t('Идёт сравнение','Comparison running')+'</span> '+
    t('с ','since ')+esc(shadowWhen(r.t0))+' · '+t('осталось ','left ')+Math.ceil(shadowNum(r.left)/60)+t(' мин',' min')+' · '+t('отказов по рабочему детектору: ','production failures: ')+shadowNum(r.v)+
    ' <button type="button" class="btn sm" data-act="shadow" data-n="stop"'+(SHD.ask?' disabled':'')+'>'+t('Остановить','Stop')+'</button></p>'+shadowRows(r,'run');
  else out+='<p><button type="button" class="btn sm" data-act="shadow" data-n="run"'+(SHD.ask||v.on!==true?' disabled':'')+'>▶ '+t('Запустить сравнение на 1 час','Start the comparison for 1 hour')+'</button></p>';
  if(l&&typeof l==='object')out+='<details class="small" data-shadow-last><summary>'+t('Последнее сравнение: ','The last comparison: ')+esc(shadowWhen(l.t0))+' · '+
    Math.round((shadowNum(l.at)-shadowNum(l.t0))/60)+t(' мин',' min')+' · '+esc(t((SHD_STOP[l.stop]||['',''])[0],(SHD_STOP[l.stop]||['',''])[1]))+'</summary>'+shadowRows(l,'last')+'</details>';
  return out;}
function shadowHowHTML(){return setCodes('<details class="small" data-shadow-how><summary><b>'+t('Как запустить тест и сравнение','How to run a test and a comparison')+'</b></summary><ol>'+
  '<li>'+t('Тень включена по умолчанию и считает всё время: таблица выше — за 24 часа или за весь срок хранения. Ничего запускать не обязательно.','The shadow is on by default and counts all the time: the table above covers 24 hours or the whole retention. Nothing has to be started.')+'</li>'+
  '<li>'+t('Чтобы сравнить методы за определённый час (например, пока вы смотрите видео или работаете из дома), нажмите «Запустить сравнение на 1 час». Через час итог появится здесь («Последнее сравнение») и в журнале кодом VPN-OWN-641.',
    'To compare the methods over a given hour (for example while you watch a video or work from home), press «Start the comparison for 1 hour». After the hour the result appears here («The last comparison») and in the journal as VPN-OWN-641.')+'</li>'+
  '<li>'+t('Отказы специально устраивать не нужно: методы сравниваются на настоящих отказах серверов, которые замечает рабочий детектор. Если за час отказов не было, в столбце «Обнаружено» будет 0 / 0 — это нормально; ложные тревоги всё равно видны.',
    'You need not cause failures: the methods are compared on the real server failures the production detector sees. If there were none during the hour, «Detected» shows 0 / 0 - that is normal; the false alarms are visible anyway.')+'</li>'+
  '<li>'+t('«Экспорт CSV» сохраняет таблицы и события в файл — его можно открыть в Excel или отправить разработчику.','«Export CSV» saves the tables and the events to a file - open it in Excel or send it to the developer.')+'</li>'+
  '<li>'+t('Решения модуля тень не меняет никогда. Выключить её или изменить срок хранения можно в «Настройки › Система» («Научная тень детектора»).','The shadow never changes a decision of the module. It can be switched off or its retention changed in «Settings › System» («Detector science shadow»).')+'</li></ol></details>');}  // setCodes: VPN-OWN-641 with its number and decoding (a12-111 UI walk)
function shadowCsvText(v){var q=function(x){var s=String(x===undefined||x===null?'':x);return /[",;\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;},rows=[['window','method','detected','production_verdicts','mean_lead_s','false_alarms','misses','alarms']];
  var add=function(name,sum){if(!sum||!sum.m)return;Object.keys(SHD_M).forEach(function(k){var x=sum.m[k]||{};rows.push([name,k,shadowNum(x.det),shadowNum(sum.v),typeof x.lead==='number'?x.lead:'',shadowNum(x.fa),shadowNum(x.miss),shadowNum(x.alarms)]);});};
  add('24h',v.d1);add(shadowNum(v.days)+'d',v.dn);if(v.run)add('run',v.run);if(v.last)add('last_run',v.last);
  rows.push([]);rows.push(['time_utc','tunnel','method','kind','lead_s']);
  (Array.isArray(v.e)?v.e:[]).forEach(function(e){if(Array.isArray(e)&&e.length===5)rows.push([new Date(e[0]*1000).toISOString(),e[1],e[2],e[3],e[3]==='hit'?e[4]/10:'']);});
  return rows.map(function(r){return r.map(q).join(',');}).join('\n')+'\n';}
function shadowCsv(){var v=SHD.v;if(!v){toast(t('Данных ещё нет','No data yet'));return;}
  try{var url=URL.createObjectURL(new Blob([shadowCsvText(v)],{type:'text/csv;charset=utf-8'})),l=document.createElement('a'),d=new Date();
    l.href=url;l.download='homensai-detector-comparison-'+d.toISOString().slice(0,10)+'.csv';document.body.appendChild(l);l.click();
    setTimeout(function(){URL.revokeObjectURL(url);if(l.parentNode)l.parentNode.removeChild(l);},1000);}catch(e){toast(t('Файл не сохранён','The file was not saved'));}}
function shadowCardHTML(){shadowPoll();
  var b=shadowSt(),v=SHD.v;
  var head='<h2 data-shadow-card>'+t('Сравнение методов обнаружения отказа','Comparison of the failure detection methods')+' <span class="tiny mute">'+t('научная тень · только наблюдает','science shadow · only watches')+'</span> '+hq('own-detector-shadow','?')+'</h2>';
  var intro='<p class="small">'+t('Модуль проверяет туннели пробами и решает «сервер мёртв» по рабочему правилу. Рядом, на тех же самых пробах, работают другие методы — они ничего не решают, а только записывают, когда сказали бы «мёртв». Так видно, какой метод заметил бы отказ раньше (опережение со знаком «+»), какой позже («−»), какой поднимает ложные тревоги (сказал «мёртв», а трафик шёл) и какой пропускает отказы.',
    'The module checks the tunnels with probes and decides «the server is dead» by the production rule. Beside it, on the very same probes, other methods run - they decide nothing and only record when they would have said «dead». So it shows which method would notice a failure earlier (a lead with «+»), which later («−»), which raises false alarms (said «dead» while the traffic worked) and which misses failures.')+'</p>';
  if(!b)return head+intro+'<p class="small mute" data-shadow-none>'+t('Модуль «Свой VPN» ещё не ответил.','The «Own VPN» module has not answered yet.')+'</p>';
  var off=b.on!==true?'<p class="note small" data-shadow-off>'+t('Научная тень выключена — новые данные не собираются. Включить: «Настройки › Система › Научная тень детектора».','The science shadow is off - no new data are collected. Switch it on: «Settings › System › Detector science shadow».')+'</p>':'';
  var paused=b.paused!==null&&b.paused!==undefined?'<p class="note warn small" data-shadow-paused>'+codeFull('VPN-OWN-642')+'</p>':'';
  if(!v)return head+intro+off+paused+'<p class="small mute">'+(SHD.fail?t('Данные не прочитаны — повтор через минуту.','The data were not read - retry in a minute.'):t('Загрузка…','Loading…'))+'</p>';
  var sum=SHD.win==='dn'?v.dn:v.d1,nd=shadowNum(v.days);
  var sw='<p class="small" role="group" aria-label="'+t('Период','Period')+'"><button type="button" class="btn sm'+(SHD.win==='d1'?' on':'')+'" data-act="shadow" data-n="w1" aria-pressed="'+(SHD.win==='d1')+'">'+t('24 часа','24 hours')+'</button> '+
    '<button type="button" class="btn sm'+(SHD.win==='dn'?' on':'')+'" data-act="shadow" data-n="wn" aria-pressed="'+(SHD.win==='dn')+'">'+nd+t(' дн.',' days')+'</button> <span class="tiny mute">'+
    t('часов, в которых шло наблюдение: ','hours with observations: ')+shadowNum(sum&&sum.obs)+t(' из ',' of ')+shadowNum(sum&&sum.hours)+' · '+t('отказов по рабочему детектору: ','production failures: ')+shadowNum(sum&&sum.v)+
    ' · '+t('окно сопоставления ','match window ')+shadowNum(v.match)+t(' с',' s')+'</span></p>';
  var c=v.cost&&typeof v.cost==='object'?'<p class="tiny mute" data-shadow-cost>'+t('Нагрузка тени: в среднем ','Shadow load: on average ')+shadowNum(v.cost.avg)+t(' мкс на такт (наибольшая ',' µs per tick (the largest ')+shadowNum(v.cost.max)+t(' мкс; предел 30 000 мкс — выше тень сама замолкает на час)',' µs; limit 30 000 µs - above it the shadow pauses itself for an hour)')+'</p>':'';
  return head+intro+off+paused+sw+shadowRows(sum,SHD.win)+shadowRunHTML(v)+
    '<p class="small"><button type="button" class="btn sm" data-act="shadow" data-n="csv">'+t('Экспорт CSV','Export CSV')+'</button> <button type="button" class="btn sm" data-act="shadow" data-n="get">↻ '+t('Обновить','Refresh')+'</button></p>'+
    c+shadowHowHTML();}
function shadowAct(a,e){var n=a.getAttribute('data-n');if(e&&e.preventDefault)e.preventDefault();
  if(n==='w1'||n==='wn')SHD.win=n==='wn'?'dn':'d1';
  else if(n==='run'||n==='stop'){shadowRun(n==='stop');return;}
  else if(n==='csv'){shadowCsv();return;}
  else if(n==='get'){shadowGet();return;}
  if(typeof paintLive==='function')paintLive();}
B['sh.shadow']=shadowCardHTML;
