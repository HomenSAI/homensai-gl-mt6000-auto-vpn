/* Full-text Help search (alpha11, owner decision 07.11.2026). Offline, in the browser; the index is built once, at the first
   search, from what the help module already holds: every Help topic in full (every step, command and explanation, RU and
   EN), every error code (code, title, meaning, what to do), the names of settings and buttons (a result jumps to the control
   on the page) and the shipped version-history index (HELP_VERSIONS). It understands word forms (light RU/EN stemming),
   typos (edit distance), a wrong keyboard layout ("htpthd" = "резерв"), a small synonym dictionary ("нет инета" → the
   no-internet topic) and both languages at once (an English word finds the Russian topic and the other way round).
   Results appear only on Enter, as a full page with highlighted snippets and links straight to the matching step. */
var HS={docs:null,index:null,vocab:null};
var HS_STOP={'и':1,'в':1,'во':1,'на':1,'я':1,'с':1,'со':1,'что':1,'как':1,'а':1,'то':1,'у':1,'к':1,'по':1,'из':1,'за':1,'от':1,'о':1,'об':1,'для':1,'это':1,'мой':1,'моя':1,'мне':1,'меня':1,'ли':1,'же':1,'или':1,'при':1,'не':1,'нет':1,'почему':1,'где':1,
  the:1,a:1,an:1,to:1,of:1,'in':1,on:1,is:1,it:1,my:1,i:1,and:1,or:1,'for':1,how:1,what:1,why:1,does:1,'do':1,not:1,no:1,at:1,be:1,with:1,me:1};
/* Synonyms: a phrase or word (normalised) → words added to the query, and topics lifted to the top. */
var HS_SYN=[
  [['нет инета','нет интернета','пропал интернет','пропал инет','не работает интернет','не работает инет','интернет не работает','не грузится','ничего не грузится','не открываются сайты','сайты не открываются','не грузит','no internet','internet down','internet is down','internet not working','sites do not open','nothing loads','not loading'],['интернет','internet'],['no-internet']],
  [['инет'],['интернет','internet'],[]],
  [['впн','вэпээн','vpn'],['vpn'],[]],
  [['вайфай','вай фай','wifi','wi-fi'],['wi-fi','wifi'],[]],
  [['роутер','маршрутизатор','router'],['роутер','router'],[]],
  [['запасной','запасной канал','backup channel','fallback'],['резерв','reserve'],['reserve']],
  [['телега','тг','telegram','телеграм'],['telegram'],['telegram']],
  [['пинг','ping','задержка','latency','отклик'],['отклик','response','ping'],['response-measurement']],
  [['удалить','деинсталлировать','uninstall','remove'],['удалить','remove'],['remove']],
  [['установить','установка','поставить','install','setup'],['установка','install'],['install-guide']],
  [['ии','нейросеть','chatgpt','claude','codex','ai','ai agent'],['ии','ai','промпт','prompt'],['ai-prompt']],
  [['ссш','ssh'],['ssh'],['ssh']],
  [['часы','время','дата','clock','time','date'],['дата','date','clock'],['clock']],
  [['флешка','флэшка','usb','юсб','накопитель','stick','usb stick','flash drive','pendrive'],['флешка','usb','stick'],['own-usb-logs','own-usb-guide','own-usb-setup','own-usb-codes','own-usb-faq','own-usb-lessons']]  // a12-107 usb
];
/* Keyboard layouts (ЙЦУКЕН ↔ QWERTY, the same keys). */
var HS_EN='`qwertyuiop[]asdfghjkl;\'zxcvbnm,.',HS_RU='ёйцукенгшщзхъфывапролджэячсмитьбю';
function hsLayout(text,toRu){var a=toRu?HS_EN:HS_RU,b=toRu?HS_RU:HS_EN;return String(text).toLowerCase().split('').map(function(ch){var i=a.indexOf(ch);return i>=0?b.charAt(i):ch;}).join('');}
function hsNorm(text){return String(text==null?'':text).toLowerCase().replace(/ё/g,'е');}
function hsWords(text){return hsNorm(text).match(/[a-z0-9а-я]+/g)||[];}
var HS_RU_SUF=['иями','ями','ами','ого','его','ому','ему','ыми','ими','ией','ться','ется','ются','ешь','ишь','ями','иях','ах','ях','ов','ев','ия','ие','ий','ой','ей','ый','ая','яя','ое','ее','ые','ую','юю','ом','ем','ам','ям','ть','ит','ят','ут','ют','ет','ла','ло','ли','ал','ил','а','я','о','е','ы','и','у','ю','ь','й'];
var HS_EN_SUF=['ations','ation','ings','ing','ies','ied','ers','er','ed','es','s','ly'];
function hsStem(w){
  if(w.length<4||/^\d/.test(w))return w;
  var list=/[а-я]/.test(w)?HS_RU_SUF:HS_EN_SUF,min=/[а-я]/.test(w)?3:3;
  for(var i=0;i<list.length;i++){var s=list[i];if(w.length-s.length>=min&&w.slice(-s.length)===s){w=w.slice(0,-s.length);if(s==='ies'||s==='ied')w+='y';break;}}
  return w;
}
/* Damerau–Levenshtein with a bound: the distance, or max+1 when it is larger. */
function hsDist(a,b,max){
  if(Math.abs(a.length-b.length)>max)return max+1;
  var prev2=null,prev=[],cur,i,j;for(j=0;j<=b.length;j++)prev[j]=j;
  for(i=1;i<=a.length;i++){cur=[i];var low=i;
    for(j=1;j<=b.length;j++){var cost=a.charAt(i-1)===b.charAt(j-1)?0:1,v=Math.min(prev[j]+1,cur[j-1]+1,prev[j-1]+cost);
      if(prev2&&i>1&&j>1&&a.charAt(i-1)===b.charAt(j-2)&&a.charAt(i-2)===b.charAt(j-1))v=Math.min(v,prev2[j-2]+1);cur[j]=v;if(v<low)low=v;}
    if(low>max)return max+1;prev2=prev;prev=cur;}
  return prev[b.length];
}
/* ---------------- Documents ---------------- */
function hsPair(v){return Array.isArray(v)?[String(v[0]||''),String(v[1]||'')]:[String(v||''),String(v||'')];}
function hsFieldsOfStep(s){
  var parts=[];if(s.h)parts.push(hsPair(s.h));if(s.t)parts.push(hsPair(s.t));if(s.c)parts.push([s.c,s.c]);
  (s.items||[]).concat(s.rows||[]).forEach(function(it){if(Array.isArray(it))parts.push([it[0]+' — '+it[1],it[0]+' — '+it[2]]);else{if(it.t)parts.push(hsPair(it.t));if(it.c)parts.push([it.c,it.c]);}});
  return [parts.map(function(p){return p[0];}).join(' '),parts.map(function(p){return p[1];}).join(' ')];
}
var HS_CONTROLS=[
  // [id, [en, ru names and words], simple view: [page, open section, selector], console: [tab, open, selector]]
  // a12-98 (W-10): the controls of «Свой VPN» first; the Auto controls are marked (Auto is off in this version, VPN-INST-187)
  ['ovmode',['Mode switch: Own VPN or GL (enable, give control back to GL)','Переключатель режима: Свой VPN или GL (включить, вернуть управление GL)'],['home','','[data-ov-mode]'],['home','','[data-ov-mode]']],
  ['ovbridge',['Own VPN: mode and bridge (the bridge through the other protocol)','Свой VPN: режим и мост (мост через другой протокол)'],['settings','own-mode','[data-act="sset"][data-v="mode"]'],['settings','own-mode','[data-act="sset"][data-v="mode"]']],
  ['ovservers',['Own VPN: servers and lines, .conf / .ovpn files, Update from GL','Свой VPN: серверы и линии, файлы .conf / .ovpn, «Обновить из GL»'],['settings','own-servers','[data-act="sset"][data-v="servers"]'],['settings','own-servers','[data-act="sset"][data-v="servers"]']],
  ['ovrules',['Own VPN: lines and rules, Hold the country, lane addresses','Свой VPN: линии и правила, «Держать страну», адреса полос'],['settings','own-rules','[data-act="sset"][data-v="rules"]'],['settings','own-rules','[data-act="sset"][data-v="rules"]']],
  ['ovstops',['Own VPN: stops (limits of one attempt, account guards)','Свой VPN: остановки (пределы одной попытки, защита аккаунта)'],['settings','own-stops','[data-act="sset"][data-v="stops"]'],['settings','own-stops','[data-act="sset"][data-v="stops"]']],
  ['ovjournal',['Own VPN: journal of the module','Свой VPN: журнал модуля'],['settings','own-journal','[data-act="sset"][data-v="journal"]'],['settings','own-journal','[data-act="sset"][data-v="journal"]']],
  ['ovusb',['Own VPN: logs on a USB stick (flash wear, power cuts, the stick, free room)','Свой VPN: журналы на USB-флешку (износ памяти, обрыв питания, флешка, место)'],['settings','own-mode','[data-row="usb_logs"]'],['settings','own-mode','[data-row="usb_logs"]']],  // a12-107 usb
  ['pair',['Channel pair of Auto: primary and reserve VPN (not used in this version)','Пара каналов Auto: основной и резерв (в этой версии не используется)'],['settings','sec-pair','#sec-pair summary'],['ch','dPair','details[data-open="dPair"] summary']],
  ['rules',['Switching rules of Auto (not used in this version)','Правила переключения Auto (в этой версии не используются)'],['settings','sec-rules','#sec-rules summary'],['auto','sec-rules','#sec-rules summary']],
  ['load',['Router load: probe level and boost','Нагрузка на роутер: уровень опроса и ускорение'],['settings','sec-load','#sec-load summary'],['auto','sec-load','#sec-load summary']],
  ['tg',['Telegram reports: bot token and chat','Отчёты в Telegram: токен бота и чат'],['settings','sec-tg','#sec-tg summary'],['sys','sec-tg','#sec-tg summary']],
  ['ui',['Appearance: language and theme','Оформление: язык и тема'],['settings','sec-ui','#sec-ui summary'],['sys','sec-ui','#sec-ui summary']],
  ['adv',['Auto-adaptation and the main slider','Автоподстройка и главный ползунок'],['settings','sec-adv','#sec-adv summary'],['auto','sec-adv','#sec-adv summary']],
  ['xdet',['Failure detector (HMM) for experts','Детектор сбоя (HMM) для эксперта'],['settings','sec-xdet','#sec-xdet summary'],['auto','sec-xdet','#sec-xdet summary']],
  ['speed',['Speed test parameters','Параметры теста скорости'],['settings','sec-speed','#sec-speed summary'],['srv','dSp','details[data-open="dSp"] summary']],
  ['history',['History and statistics: how long to keep','История и статистика: срок хранения'],['settings','sec-history','#sec-history summary'],['sys','sec-history','#sec-history summary']],
  ['system',['System: readiness, monitoring, LAN helper','Система: готовность, мониторинг, LAN-помощник'],['settings','sec-system','#sec-system summary'],['sys','','#ready']],
  ['about',['About the program, terms, update and removal','О программе, условия, обновление и удаление'],['settings','sec-about','#sec-about summary'],['sys','sec-about','#sec-about summary']],
  ['auto',['Auto switch (Auto is off in this version)','Переключатель Auto (в этой версии Auto отключён)'],['home','','[data-auto-switch]'],['auto','','[data-auto-switch]']],
  ['check',['Check now button','Кнопка «Проверить сейчас»'],['home','','[data-act="check"]'],['ch','','[data-act="check"]']],
  ['switch',['Switch here (manual switch to a channel)','«Переключить сюда» (ручное переключение канала)'],['home','','[data-act="switch"]'],['ch','','[data-act="switch"]']],
  ['speedtest',['Speed test: measure the channel speed','Тест скорости: измерить скорость канала'],['home','','[data-act="speed"]'],['srv','','[data-act="speed"]']],
  ['fault',['Failure test of Auto (not used in this version)','Тест сбоя Auto (в этой версии не используется)'],['home','','[data-act="fault"]'],['auto','','[data-act="fault"]']],
  ['events',['Events and reasons (journal)','События и причины (журнал)'],['home','','#evbox'],['log','','#evbox']],
  ['report',['Printable report of switches','Отчёт для печати о переключениях'],['',null,null],['log','','[data-act="incident"]']],
  ['codes',['Code reference (all error codes)','Справочник кодов (все коды ошибок)'],['settings','sec-help','#sec-help summary'],['sys','sec-help','#sec-help summary']],
  ['learn',['Training: 5-minute course','Обучение: курс на 5 минут'],['settings','sec-help','[data-act="learn"]'],['sys','sec-help','[data-act="learn"]']],
  ['lang',['Language switch RU / EN','Переключение языка RU / EN'],['home','','[data-act="lang"]'],['ch','','[data-act="lang"]']],
  ['theme',['Theme: light, dark or system','Тема: светлая, тёмная или как в системе'],['home','','[data-act="theme"]'],['ch','','[data-act="theme"]']],
  ['view',['View: Simple or Console','Вид: Простой или Пульт'],['home','','[data-act="view"]'],['ch','','[data-act="view"]']],
  ['ready',['Router readiness checks','Готовность роутера: проверки'],['settings','sec-system','#sec-system summary'],['sys','','#ready']]
];
function hsDocs(){
  if(HS.docs)return HS.docs;var docs=[];
  HELP_TOPICS.forEach(function(t){if(!t||!t.title)return;
    var fields=[{w:6,p:hsPair(t.title)},{w:2,p:hsPair(t.when)}];
    hpSteps(t).forEach(function(s,i){fields.push({w:1,p:hsFieldsOfStep(s),step:i+1});});
    if(t.id==='ai-prompt'&&typeof AI_PROMPT_EN!=='undefined')fields.push({w:1,p:[AI_PROMPT_EN,AI_PROMPT_RU]});
    if(t.id==='ai-lan-prompt'&&typeof AI_LAN_PROMPT_EN!=='undefined')fields.push({w:1,p:[AI_LAN_PROMPT_EN,AI_LAN_PROMPT_RU]});
    docs.push({type:'topic',id:t.id,title:hsPair(t.title),fields:fields,custom:hpCustom(t)});});
  ERROR_ROWS.forEach(function(r){if(!r||typeof r[0]!=='string')return;
    docs.push({type:'code',id:r[0],title:[r[0]+' · '+r[2],r[0]+' · '+r[3]],code:hsNorm(r[0].replace(/\*$/,'')),fields:[{w:4,p:[r[2],r[3]]},{w:1,p:[r[4]||'',r[5]||'']},{w:1,p:[r[6]||'',r[7]||'']}]});});
  HS_CONTROLS.forEach(function(c){docs.push({type:'control',id:c[0],title:c[1],fields:[{w:5,p:c[1]}],c:c});});
  (typeof HELP_VERSIONS!=='undefined'?HELP_VERSIONS:[]).forEach(function(v){
    docs.push({type:'news',id:v[0],title:['Version '+v[0],'Версия '+v[0]],fields:[{w:3,p:[v[0],v[0]]},{w:2,p:[v[1],v[1]]},{w:1,p:[(v[2]||[]).join(' · ')||v[1],(v[3]||[]).join(' · ')||(v[2]||[]).join(' · ')]}]});});
  return HS.docs=docs;
}
/* index: stem → [[doc, field, weight]] (both languages of every field) */
function hsIndex(){
  if(HS.index)return HS.index;var idx=Object.create(null);
  hsDocs().forEach(function(d,di){d.fields.forEach(function(f,fi){var seen=Object.create(null);
    (hsWords(f.p[0]+' '+f.p[1])).forEach(function(w){var s=hsStem(w);if(seen[s])return;seen[s]=1;(idx[s]=idx[s]||[]).push([di,fi,f.w]);});});});
  HS.vocab=Object.keys(idx);return HS.index=idx;
}
/* The stems a query word can mean: itself, longer forms (prefix), close typos. Quality 1, 0.75, 0.6. */
function hsExpand(word){
  var idx=hsIndex(),s=hsStem(word),out=[];if(idx[s])out.push([s,1]);
  if(s.length>=4)HS.vocab.forEach(function(v){if(v!==s&&v.length>s.length&&v.indexOf(s)===0)out.push([v,0.75]);});
  // typos: against the stem and the whole word (a typo can break the ending: "резрев" → stem "резр", word ≈ "резерв")
  var w=hsNorm(word);if(!out.length&&w.length>=4){var max=w.length>=8?2:1;HS.vocab.forEach(function(v){if(v.length>=3&&(Math.abs(v.length-s.length)<=max&&hsDist(s,v,max)<=max&&s.length>=4||Math.abs(v.length-w.length)<=max&&hsDist(w,v,max)<=max))out.push([v,0.6]);});
    out.slice().forEach(function(e){HS.vocab.forEach(function(v){if(v.length>e[0].length&&e[0].length>=4&&v.indexOf(e[0])===0)out.push([v,0.5]);});});}
  return out;
}
function hsRun(q){
  var norm=hsNorm(q).trim(),words=hsWords(norm).filter(function(w){return !HS_STOP[w];}),boost=Object.create(null),extra=[];
  HS_SYN.forEach(function(g){if(g[0].some(function(p){return (' '+hsWords(norm).join(' ')+' ').indexOf(' '+hsWords(p).join(' ')+' ')>=0;})){extra=extra.concat(g[1]);g[2].forEach(function(id){boost[id]=1;});}});
  var docs=hsDocs(),idx=hsIndex(),score=Object.create(null),hits=Object.create(null),matched=Object.create(null),groups=[];
  // a single-word synonym matches by stem ("инета" = "инет")
  words.forEach(function(w){var st=hsStem(w);groups.push([w].concat(HS_SYN.filter(function(g){return g[0].some(function(p){var pw=hsWords(p);return pw.length===1&&(hsStem(pw[0])===st||pw[0].length>=5&&hsDist(pw[0],w,1)<=1);});}).reduce(function(a,g){return a.concat(g[1]);},[])));});
  if(!words.length&&extra.length)groups.push(extra);
  var field=Object.create(null);  // per document: the best field and the best step field (for a link to the step)
  groups.forEach(function(group){var best=Object.create(null);
    group.forEach(function(w,wi){hsWords(w).forEach(function(part){hsExpand(part).forEach(function(e){matched[e[0]]=1;(idx[e[0]]||[]).forEach(function(p){
      var v=p[2]*e[1]*(wi?0.8:1),k=p[0];if(!best[k]||v>best[k].v)best[k]={v:v,f:p[1]};
      var st=docs[k].fields[p[1]].step,fk=field[k]=field[k]||{v:0,f:0,sv:0,sf:-1,steps:{}};
      if(v>fk.v){fk.v=v;fk.f=p[1];}if(st){fk.steps[p[1]]=(fk.steps[p[1]]||0)+e[1];}});});});});
    Object.keys(best).forEach(function(k){score[k]=(score[k]||0)+best[k].v;hits[k]=(hits[k]||0)+1;});
  });
  Object.keys(field).forEach(function(k){var fk=field[k];Object.keys(fk.steps).forEach(function(f){if(fk.steps[f]>fk.sv){fk.sv=fk.steps[f];fk.sf=Number(f);}});});
  var codeQ=/^[a-z]{2,12}-?\d{3}$/.test(norm.replace(/\s+/g,''))?norm.replace(/\s+/g,'').replace(/^([a-z]+)-?(\d{3})$/,'$1-$2'):null;
  var out=[];docs.forEach(function(d,k){
    var s=score[k]||0,h=hits[k]||0;
    if(codeQ&&d.type==='code'&&d.code===codeQ){s+=100;h=groups.length;}
    if(d.type==='code'&&d.code===norm.replace(/\s+/g,'')){s+=100;h=groups.length;}
    if(d.type==='topic'&&boost[d.id]){s+=30;h=Math.max(h,groups.length);}
    if(!s)return;
    if(groups.length>1&&h<Math.ceil(groups.length/2))return;
    var fk=field[k]||{f:0,sf:-1};out.push({d:d,k:k,s:s*(1+h)/(1+groups.length),h:h,f:fk.sf>=0?fk.sf:fk.f});});
  out.sort(function(a,b){return b.h-a.h||b.s-a.s;});
  out.matched=matched;out.groups=groups.length;return out;
}
/* ---------------- Snippets with highlighted words ---------------- */
function hsMark(text,matched,limit){
  var re=/[A-Za-zА-Яа-яЁё0-9]+/g,m,first=-1,last=0,parts=[];text=String(text||'');
  while((m=re.exec(text))){var s=hsStem(hsNorm(m[0])),hit=matched[s]||false;
    if(!hit&&s.length>=4){for(var k in matched){if(k.length>=4&&(s.indexOf(k)===0||k.indexOf(s)===0)){hit=true;break;}}}
    parts.push(hpE(text.slice(last,m.index)));parts.push(hit?'<mark>'+hpE(m[0])+'</mark>':hpE(m[0]));if(hit&&first<0)first=parts.length-1;last=m.index+m[0].length;}
  parts.push(hpE(text.slice(last)));
  if(first<0)return null;
  // window around the first mark (by characters of the plain text)
  var before=0,start=first;while(start>0&&before<70){before+=parts[start-1].length;start--;}
  var after=0,end=first;while(end<parts.length-1&&after<(limit||200)){end++;after+=parts[end].length;}
  return (start>0?'…':'')+parts.slice(start,end+1).join('')+(end<parts.length-1?'…':'');
}
function hsSnippet(d,f,matched){
  var lang=hpLang()==='en'?0:1,field=d.fields[f]||d.fields[0],own=hsMark(field.p[lang],matched),other=own?null:hsMark(field.p[1-lang],matched);
  if(own)return own;if(other)return other+' <span class="tiny mute">('+(lang?'EN':'RU')+')</span>';
  for(var i=0;i<d.fields.length;i++){var x=hsMark(d.fields[i].p[lang],matched)||hsMark(d.fields[i].p[1-lang],matched);if(x)return x;}
  return hpE(hpCut(d.fields[Math.min(1,d.fields.length-1)].p[lang],180));
}
function hsSearch(q){
  var run=hsRun(q),rows=[],lang=hpLang()==='en'?0:1,note=null;
  // A wrong keyboard layout: try the same keys in the other layout; keep it when it finds clearly more.
  var alt=/[a-z]/.test(hsNorm(q))&&!/[а-я]/.test(hsNorm(q))?hsLayout(q,true):/[а-я]/.test(hsNorm(q))&&!/[a-z]/.test(hsNorm(q))?hsLayout(q,false):null;
  if(alt){var run2=hsRun(alt),top=function(r){return r.length?r[0].h*1000+r[0].s:0;};
    if(run2.length&&(!run.length||run2[0].h>run[0].h||run2[0].h===run[0].h&&top(run2)>top(run)*2)){run=run2;note=hpT('раскладка исправлена: «','keyboard layout corrected: “')+alt+hpT('»','”');}}
  run.slice(0,40).forEach(function(r){
    var d=r.d,f=r.f,field=d.fields[f]||{},snip=hsSnippet(d,f,run.matched),title=hsMark(d.title[lang],run.matched)||hpE(d.title[lang]);
    title=title.replace(/^…|…$/g,'');
    if(d.type==='topic')rows.push({type:'topic',r:'t/'+d.id+(field.step&&!d.custom?'/'+field.step:''),titleHTML:title,where:field.step&&!d.custom?hpT('шаг ','step ')+field.step:'',snip:snip});
    else if(d.type==='code')rows.push({type:'code',r:'code/'+d.id,titleHTML:title,snip:snip});
    else if(d.type==='control')rows.push({type:'control',j:d.id,titleHTML:title,where:hpT('на странице','on the page'),snip:snip});
    else rows.push({type:'news',r:'news/'+d.id,titleHTML:title,snip:snip});});
  rows.note=note;return rows;
}
/* A setting or button found by the search: leave Help, open its page/section, scroll to it and focus it. */
function hsJump(id){
  var x=hpX(),c=HS_CONTROLS.filter(function(r){return r[0]===id;})[0];if(!c)return;
  var cons=x.HV.view==='console',spec=cons?c[3]:c[2];
  if(!spec[0]){spec=c[3];x.HV.view='console';cons=true;}
  x.go(function(){if(cons)x.HV.tab=spec[0];else x.HV.page=spec[0];if(spec[1]){x.HV.open[spec[1]]=true;if(x.ssetOpen&&spec[0]==='settings')x.ssetOpen(spec[1]);}});x.setHash();
  var el=spec[2]&&x.HV.root.querySelector(spec[2]);
  if(el){try{if(el.scrollIntoView)el.scrollIntoView({block:'center'});if(el.focus)el.focus({preventScroll:true});}catch(e){}}
  else x.toast(hpT('Этот элемент сейчас не показан на странице.','This control is not shown on the page right now.'));
}
