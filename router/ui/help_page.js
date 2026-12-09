/* Full Help page (alpha11, owner decision 07.11.2026): layout A "documentation" (topic tree, article, "on this page",
   breadcrumbs, links to one step, previous/next) and layout C "Help inside the app" (a "?" next to a control or a code chip
   opens a side panel, a bottom sheet on a phone, without leaving the page; the Help tab shows the topics of the page you
   came from and a step-by-step mode for the install and setup guides). The switch between A and C is stored like the view
   switch of the page (localStorage, this browser). Rendered as escaped HTML into the host of the main page: no style
   attribute, no eval; the header with both lamps, the footer with the owner attribution and the Top button belong to the
   page shell. Reading Help never changes a setting, never starts Auto and never accepts the terms. */
var HP={drawer:false,panel:null,trigger:null,step:{},list:{},keys:false,moved:false,codes:null};
function hpX(){return ctx.page?ctx.page():null;}
function hpT(ru,en){return bi(en,ru);}
function hpL(pair){return pair?bi(pair[0],pair[1]):'';}
function hpE(value){return catalogueEscape(value);}
function hpLang(){return bi('en','ru');}
/* a12-111 errdb-final: a database code in a Help text (the Telegram message examples «VPN-OWN-095 (005-015-095) OWN-… — …», the code
   lists of the topics) is a link to its entry of «База ошибок» (#err-<CODE>, offline). The escaped text has no tag yet besides <code>. */
function hpRich(text){return hpE(text).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\bVPN-[A-Z]{2,6}-\d{3}\b/g,function(c){return '<a class="code mono" href="#err-'+c+'" data-errdb-offline>'+c+'</a>';});}
function hpCut(text,n){text=String(text||'').replace(/`/g,'');return text.length>n?text.slice(0,n-1).replace(/\s+\S*$/,'')+'…':text;}
function hpDecode(text){try{return decodeURIComponent(text);}catch(e){return text;}}
var HP_CATS=[
  ['own','◉',['Own VPN','Свой VPN'],['The module runs VPN itself: first enable, servers and lines, lanes, the networks of the router, the golden rule, the bridge, «Hold the country», the walk memory, power cuts, the read-only flash, Telegram, the return to GL.','Модуль ведёт VPN сам: первое включение, серверы и линии, полосы, сети роутера, золотое правило, мост, «Держать страну», память перебора, обрыв питания, флеш только для чтения, Telegram, возврат к GL.']],
  ['start','⚙',['Install and first setup','Установка и первая настройка'],['Install or update the package, the first-run wizard, router readiness.','Установить или обновить пакет, мастер первой настройки, готовность роутера.']],
  ['nonet','⚠',['No internet and emergencies','Пропал интернет и аварии'],['Sites do not open, the page is old or another router answers.','Сайты не открываются, страница старая или отвечает другой роутер.']],
  ['auto','⇄',['Auto and switching (not used in this version)','Auto и переключение (в этой версии не используется)'],['Auto is off in this version (VPN-INST-187); these topics are kept for older versions.','Auto в этой версии отключён (VPN-INST-187); темы оставлены для старых версий.']],
  ['measure','◔',['Response, checks and the LAN helper','Отклик, проверки и LAN-помощник'],['Probe level, boost, the three-site response, the LAN helper.','Уровень опроса, ускорение, отклик трёх сайтов, LAN-помощник.']],
  ['data','☰',['Log, history and Telegram','Журнал, история и Telegram'],['Reports, journal size, wrong dates.','Отчёты, размер журнала, неверные даты.']],
  ['maint','⟲',['Maintenance and the project','Обслуживание и проект'],['Backup, removal, what to send for support, about the program.','Резервная копия, удаление, что отправить в поддержку, о программе.']]
];
var HP_CAT_OF={'own-reserve-provider':'own','own-first-enable':'own','own-firmware-upgrade':'own','own-quality-speed':'own','own-vpn':'own','own-servers-lines':'own','own-lanes':'own','own-bridge':'own','own-hold-country':'own','own-walk-memory':'own','own-telegram-mode':'own','telegram-layout':'data','telegram-loss':'data','news-updates':'data','own-power-cut':'own','own-flash-ro':'own','own-return-hold':'own','own-networks':'own','own-golden-rule':'own','own-auth-after-gl':'own','own-usb-logs':'own','own-usb-trust':'own','own-usb-guide':'own','own-usb-setup':'own','own-usb-codes':'own','own-usb-faq':'own','own-usb-lessons':'own','own-usb-test':'own','own-usb-test-answers':'own','install-guide':'start','setup-guide':'start','ai-prompt':'start',ssh:'start','router-preparation':'start','preparation-buttons':'start','network-acceleration':'start',terms:'start','release-signing':'start',
  'no-internet':'nonet',stale:'nonet','address-conflict':'nonet','wan-and-server-keys':'nonet','diagnose-all':'nonet',
  'auto-logic':'auto','auto-two-channels':'auto','planner-wait':'auto',reserve:'auto','return-policy':'auto','auto-refuses':'auto','outside-change':'auto','controlled-fault':'auto','auto-adaptation':'auto','fine-tuning':'auto','auto-measurements':'auto',
  'probe-boost':'measure','response-measurement':'measure','website-response':'measure','helper-what':'measure',helper:'measure','ai-lan-prompt':'measure',
  telegram:'data',clock:'data','history-retention':'data','stats-retention':'data'};
/* a12-111 (owner 01.12): the whole guide «Как работает «Свой VPN»» heads the «Свой VPN» category and the pages of the mode */
HP_CAT_OF['own-guide']='own';
HP_CAT_OF['own-indicators']='own';  // a12-111 rc2: the indicators «Режимы и настройки» of «Главная»
/* The pages of the app and the topics that belong to them ("for this page" in layout C). */
var HP_PAGES={servers:['Servers and lines','Серверы и линии'],help:['Help','Помощь'],home:['Home','Главная'],settings:['Settings','Настройки'],ch:['Channels','Каналы'],auto:['Auto','Auto'],srv:['Servers','Серверы'],log:['Log','Журнал'],sys:['System','Система']};
/* a12-98 (W-04): «Свой VPN» first on the pages of the mode; the Auto topics stay reachable in their category (Auto is off in this version) */
var HP_CTX={home:[['own-first-enable','own-vpn','own-indicators','no-internet','own-golden-rule','own-bridge','own-lanes','own-return-hold','own-power-cut','own-flash-ro','own-walk-memory','response-measurement'],['VPN-OWN-051','VPN-OWN-055','VPN-OWN-159','VPN-OWN-460','VPN-OWN-388','WAN-001']],
  settings:[['own-vpn','own-bridge','own-networks','own-golden-rule','own-hold-country','own-servers-lines','own-lanes','own-usb-logs','own-usb-trust','own-telegram-mode','telegram-layout','telegram-loss','news-updates','own-auth-after-gl','setup-guide','history-retention','telegram','backup'],['VPN-OWN-150','CONFIG-001','CLOCK-001']],
  servers:[['own-servers-lines','own-reserve-provider','own-lanes','own-hold-country','own-bridge','dead-servers','account-sessions'],['VPN-OWN-170','VPN-OWN-180','VPN-OWN-183']],
  ch:[['reserve','no-internet','response-measurement','website-response','outside-change'],['VPN-003','SWITCH-001']],
  auto:[['auto-logic','planner-wait','auto-refuses','probe-boost','auto-adaptation','controlled-fault'],['SWITCH-001','CONFIG-001']],
  srv:[['website-response','response-measurement','wan-and-server-keys'],['VPN-004']],
  log:[['report','clock','stats-retention','history-retention','diagnose-all'],['CLOCK-001']],
  sys:[['router-preparation','network-acceleration','telegram','install-guide','remove','about-project'],['SYSTEM-001','TLS-001']]};
HP_CTX.home[0].unshift('own-guide');HP_CTX.settings[0].unshift('own-guide');HP_CTX.servers[0].push('own-guide');
var HP_NEXT={'install-guide':'setup-guide','ai-prompt':'install-guide'};
var HP_GUIDED={'install-guide':1,'setup-guide':1};
function hpCat(id){return HP_CAT_OF[id]||(/^dependency-/.test(id)?'start':'maint');}
function hpTopic(id){return HELP_TOPICS.filter(function(t){return t&&t.id===id;})[0]||null;}
function hpOfCat(cat){return HELP_TOPICS.filter(function(t){return t&&t.title&&hpCat(t.id)===cat;});}
function hpCodeMap(){if(!HP.codes){HP.codes=Object.create(null);ERROR_ROWS.forEach(function(r){if(r&&typeof r[0]==='string')HP.codes[r[0]]=r;});}return HP.codes;}
/* a12-97 (U-01): an own VPN code (VPN-OWN-NNN) comes from OV_CODES [numeric, class, title RU, title EN, cause RU, cause EN, action RU, action EN]
   as a catalogue row [code, group, title EN, title RU, cause EN, cause RU, action EN, action RU] */
function hpOwnRow(code){var o=typeof OV_CODES!=='undefined'&&Object.prototype.hasOwnProperty.call(OV_CODES,code)?OV_CODES[code]:null;
  return o?[code,'own-vpn',o[3],o[2],o[5],o[4],o[7],o[6]]:null;}
function hpCodeRow(code){var m=hpCodeMap();if(m[code])return m[code];var ov=hpOwnRow(code);if(ov)return ov;var f=ERROR_ROWS.filter(function(r){return r&&/\*$/.test(r[0])&&code.indexOf(r[0].slice(0,-1))===0;})[0];return f?[code].concat(f.slice(1)):null;}
function hpGroup(key){var g=ERROR_GROUPS.filter(function(x){return x[0]===key;})[0];return g?hpL(g[1]):key==='own-vpn'?hpT('Свой VPN','Own VPN'):key;}
/* One step model for every topic: plain steps, the install guide sections and the four wizard steps. */
function hpSteps(topic){
  if(topic.id==='install-guide'&&typeof INSTALL_GUIDE!=='undefined')return INSTALL_GUIDE.map(function(s){return {h:s.h,items:s.items,ol:s.ol,rows:s.rows};});
  if(topic.id==='setup-guide'&&typeof ONBOARDING_GUIDE_STEPS!=='undefined')return ONBOARDING_GUIDE_STEPS.map(function(r){return {h:[r[0],r[1]],t:[r[2],r[3]]};});
  return (topic.steps||[]).map(function(s){return {t:s.t,c:s.c};});
}
function hpCustom(topic){return typeof topic.custom==='function'&&!HP_GUIDED[topic.id];}
function hpStepName(s,i){return s.h?hpL(s.h):hpT('Шаг ','Step ')+(i+1)+': '+hpCut(hpL(s.t),40);}
function hpCmd(command){return '<div class="hp-cmd"><pre>'+hpE(command)+'</pre><button type="button" class="btn sm ghost" data-act="hpcopy" data-copy="'+hpE(command)+'">'+hpT('Копировать','Copy')+'</button></div>';}
function hpItem(item){
  if(Array.isArray(item))return '<li><code>'+hpE(item[0])+'</code> — '+hpRich(bi(item[1],item[2]))+'</li>';
  return '<li><p>'+hpRich(hpL(item.t))+'</p>'+(item.c?hpCmd(item.c):'')+'</li>';
}
function hpStepBody(s){
  var out=(s.t?'<p>'+hpRich(hpL(s.t))+'</p>':'')+(s.c?hpCmd(s.c):''),tag=s.ol?'ol':'ul';
  if(s.items)out+='<'+tag+' class="hp-sub">'+s.items.map(hpItem).join('')+'</'+tag+'>';
  if(s.rows)out+='<ul class="hp-sub">'+s.rows.map(hpItem).join('')+'</ul>';
  return out;
}
function hpLink(r,html,cls,extra){return '<a href="#help/'+hpE(r)+'" data-act="hpgo" data-r="'+hpE(r)+'"'+(cls?' class="'+cls+'"':'')+(extra||'')+'>'+html+'</a>';}
function hpCodeChip(code){return '<a class="code" href="#help/code/'+hpE(code)+'" data-act="code" data-code="'+hpE(code)+'">'+hpE(code)+'</a>';}
function hpTopicText(topic){return [hpL(topic.title),hpL(topic.when)].concat(hpSteps(topic).map(function(s){return JSON.stringify([s.h,s.t,s.c,s.items,s.rows]);})).join(' ');}
/* Codes named in a topic (only real catalogue codes), and topics that name a code. */
function hpCodesOf(topic){var m=hpCodeMap(),seen=[];(JSON.stringify([topic.when,topic.steps,hpSteps(topic)]).match(/\b[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)+\b/g)||[]).forEach(function(c){if(m[c]&&seen.indexOf(c)<0)seen.push(c);});return seen.slice(0,12);}
function hpTopicsOf(code){return HELP_TOPICS.filter(function(t){return t&&t.title&&JSON.stringify([t.when,t.steps,hpSteps(t)]).indexOf(code)>=0;}).slice(0,6);}
function hpOrigin(){var x=hpX(),k=x&&x.HV.hfrom;return HP_PAGES[k]?k:'home';}
function hpCrumbs(parts){
  return '<ol class="hp-crumbs" aria-label="'+hpT('Путь','Breadcrumbs')+'"><li><a href="#" data-act="hpback">'+hpE(hpL(HP_PAGES[hpOrigin()]))+'</a></li><li>'+hpLink('',hpT('Помощь','Help'))+'</li>'+
    parts.map(function(p,i){return '<li>'+(p[1]!=null&&i<parts.length-1?hpLink(p[1],hpE(p[0])):'<span aria-current="page">'+hpE(p[0])+'</span>')+'</li>';}).join('')+'</ol>';
}

/* ---------------- Routes: '' | t/<id>[/<step>] | code/<CODE> | codes | search/<query> | news | errdb[/<query or code>] ---------------- */
function hpParse(r){
  var p=String(r||'').replace(/^\/+/,'').split('/'),k=p[0];
  if((k==='t'||k==='topic')&&hpTopic(p[1]))return {k:'topic',id:p[1],step:Math.max(0,parseInt(p[2],10)||0)};
  if(k==='code'&&p[1]){var c=hpDecode(p[1]).toUpperCase();return /^[A-Z][A-Z0-9_-]{0,95}\*?$/.test(c)?{k:'code',id:c}:{k:'home'};}
  if(k==='codes')return {k:'codes'};
  if(k==='errdb')return {k:'errdb',q:hpDecode(p.slice(1).join('/')).slice(0,200)};  // a12-111: the whole error database, offline (ui/errdb_search.js)
  if(k==='search')return {k:'search',q:hpDecode(p.slice(1).join('/')).slice(0,200)};
  if(k==='news')return {k:'news',v:hpDecode(p[1]||'').replace(/[^0-9A-Za-z.-]/g,'')};
  return {k:'home'};
}

/* ---------------- Page ---------------- */
function hpLayoutSwitch(lay){
  return '<span class="viewsw hp-lay" role="group" aria-label="'+hpT('Вид помощи','Help layout')+'"><span class="vlabel">'+hpT('Вид помощи','Help layout')+'</span>'+
    [['a','A',hpT('Вид помощи A: документация с деревом тем','Help layout A: documentation with a topic tree')],['c','C',hpT('Вид помощи C: помощь внутри приложения','Help layout C: Help inside the app')]].map(function(v){
      return '<button type="button" class="iconbtn" id="hp-lay-'+v[0]+'" data-act="hplay" data-v="'+v[0]+'" aria-pressed="'+(lay===v[0])+'" title="'+hpE(v[2])+'" aria-label="'+hpE(v[2])+'">'+v[1]+'</button>';}).join('')+'</span>';
}
function hpSearchForm(q){
  return '<form class="hp-search" role="search" data-hp-search><label class="vh" for="hp-q">'+hpT('Поиск по помощи, кодам, настройкам и истории версий','Search Help, codes, settings and version history')+'</label>'+
    '<input id="hp-q" type="search" maxlength="200" enterkeyhint="search" autocomplete="off" placeholder="'+hpE(hpT('Поиск: слово, вопрос или код (VPN-003)','Search: a word, a question or a code (VPN-003)'))+'" value="'+hpE(q||'')+'">'+
    '<kbd aria-hidden="true">/</kbd><button type="submit" class="btn sm">'+hpT('Найти','Search')+'</button></form>';
}
function hpPageHTML(r){
  var x=hpX(),lay=x.layout(),R=hpParse(r),body=R.k==='topic'?hpTopicHTML(R,lay):R.k==='code'?hpCodeHTML(R.id):R.k==='codes'?hpCodesHTML():R.k==='search'?hpResultsHTML(R.q):R.k==='news'?hpNewsHTML():R.k==='errdb'&&typeof edbPageHTML==='function'?edbPageHTML(R.q):hpHomeHTML(lay);
  var bar='<div class="hp-bar"><a class="hp-back" href="#" data-act="hpback">← '+hpT('Назад: ','Back: ')+hpE(hpL(HP_PAGES[hpOrigin()]))+'</a>'+
    (lay==='a'?'<button type="button" class="iconbtn hp-treebtn" data-act="hpdrawer" data-v="1" aria-controls="hp-tree" aria-expanded="'+HP.drawer+'">☰ '+hpT('Темы','Topics')+'</button>':'')+
    '<strong class="hp-title">'+hpT('Помощь','Help')+'</strong>'+hpSearchForm(R.k==='search'?R.q:'')+hpLayoutSwitch(lay)+'</div>';
  if(lay==='a')return bar+'<div class="hp-a'+(HP.drawer?' drawer':'')+'" data-hp-layout="a"><div class="hp-backdrop" data-act="hpdrawer" data-v="0"></div>'+hpTreeHTML(R)+
    '<article class="card hp-art" id="hp-main" tabindex="-1">'+body+'</article><aside class="hp-toc" aria-label="'+hpT('На этой странице','On this page')+'">'+hpTocHTML(R)+'</aside></div>';
  return bar+'<div class="hp-c" data-hp-layout="c">'+hpSideHTML(R)+'<article class="card hp-art" id="hp-main" tabindex="-1"><p class="hp-ctx">'+
    hpT('Вы открыли помощь со страницы «','You opened Help from the page “')+hpE(hpL(HP_PAGES[hpOrigin()]))+hpT('». ','”. ')+'<a href="#" data-act="hpback">← '+hpT('Назад: ','Back: ')+hpE(hpL(HP_PAGES[hpOrigin()]))+'</a></p>'+body+'</article></div>';
}
function hpCurrent(R){return R.k==='topic'?R.id:R.k==='code'||R.k==='codes'?'codes':R.k;}
function hpTreeHTML(R){
  var cur=hpCurrent(R),a=function(r,id,html){return '<li>'+hpLink(r,html,'',cur===id?' aria-current="page"':'')+'</li>';};
  return '<nav class="hp-tree" id="hp-tree" aria-label="'+hpT('Темы помощи','Help topics')+'"><div class="hp-treehead"><b>'+hpT('Темы','Topics')+'</b><button type="button" class="iconbtn" data-act="hpdrawer" data-v="0" aria-label="'+hpT('Закрыть темы','Close topics')+'">✕</button></div>'+
    '<ul class="hp-top">'+a('','home',hpT('Обзор помощи','Help overview'))+'</ul>'+
    HP_CATS.map(function(c){var list=hpOfCat(c[0]);if(!list.length)return '';var open=list.some(function(t){return t.id===cur;})||R.k==='home';
      return '<details'+(open?' open':'')+'><summary>'+hpE(hpL(c[2]))+'</summary><ul>'+list.map(function(t){return a('t/'+t.id,t.id,hpE(hpL(t.title)));}).join('')+'</ul></details>';}).join('')+
    '<ul class="hp-ref">'+a('codes','codes','<b>'+hpT('Коды ошибок','Error codes')+'</b> <span class="chip">'+ERROR_ROWS.length+'</span>')+a('errdb','errdb','<b>'+hpT('База ошибок','Error database')+'</b> <span class="small mute">'+hpT('без интернета','offline')+'</span>')+a('news','news',hpT('История версий','Version history'))+a('t/report','report',hpT('Что отправить в поддержку','What to send for support'))+'</ul></nav>';
}
function hpTools(id){return '<div class="hp-tools"><button type="button" class="btn sm ghost" data-act="hplink" data-r="t/'+hpE(id)+'">'+hpT('Скопировать ссылку','Copy link')+'</button>'+
  (hpCustom(hpTopic(id))?'':'<button type="button" class="btn sm ghost" data-act="hpprompt" data-h="'+hpE(id)+'">'+hpT('Промпт для ИИ-агента','AI agent prompt')+'</button>')+'</div>';}
function hpTocHTML(R){
  if(R.k==='topic'){var t=hpTopic(R.id),steps=hpCustom(t)?[]:hpSteps(t);
    return (steps.length?'<h2>'+hpT('На этой странице','On this page')+'</h2><ol>'+steps.map(function(s,i){return '<li>'+hpLink('t/'+R.id+'/'+(i+1),hpE(hpStepName(s,i)),R.step===i+1?'on':'')+'</li>';}).join('')+'</ol>':'')+hpTools(R.id);}
  if(R.k==='code')return '<h2>'+hpT('Код','Code')+'</h2><div class="hp-tools">'+hpLink('codes',hpT('Все коды','All codes'),'btn sm ghost')+'<button type="button" class="btn sm ghost" data-act="hpcopy" data-copy="'+hpE(R.id)+'">'+hpT('Скопировать код','Copy code')+'</button></div>';
  if(R.k==='home')return '<h2>'+hpT('Разделы','Sections')+'</h2><ol>'+HP_CATS.map(function(c){return '<li><a href="#hp-cat-'+c[0]+'">'+hpE(hpL(c[2]))+'</a></li>';}).join('')+'</ol>';
  return '';
}
function hpSideHTML(R){
  var cur=hpCurrent(R),o=hpOrigin(),c=HP_CTX[o]||HP_CTX.home,m=hpCodeMap(),li=function(r,id,html){return '<li>'+hpLink(r,html,'',cur===id||R.id===id?' aria-current="page"':'')+'</li>';};
  return '<aside class="hp-side" aria-label="'+hpT('Разделы помощи','Help sections')+'"><section class="card"><h2>'+hpT('Для страницы «','For the page “')+hpE(hpL(HP_PAGES[o]))+hpT('»','”')+'</h2><ul>'+
    c[0].filter(hpTopic).map(function(id){return li('t/'+id,id,hpE(hpL(hpTopic(id).title)));}).join('')+c[1].filter(function(k){return hpCodeRow(k);}).map(function(k){var r=hpCodeRow(k);return li('code/'+k,k,'<code>'+hpE(k)+'</code> '+hpE(bi(r[2],r[3])));}).join('')+'</ul></section>'+
    '<section class="card"><h2>'+hpT('Начать','Start')+'</h2><ul>'+li('t/install-guide','install-guide','⚙ '+hpT('Установка программы','Install the program'))+li('t/setup-guide','setup-guide',hpT('Первая настройка: мастер','First setup: the wizard'))+li('t/own-first-enable','own-first-enable','◉ '+hpT('Первое включение «Своего VPN»','First enable of «Own VPN»'))+li('t/own-guide','own-guide','◉ '+hpT('Как работает «Свой VPN»: со схемами','How «Own VPN» works: with diagrams'))+li('t/ai-prompt','ai-prompt',hpT('Промпт для ИИ-агента','AI agent prompt'))+li('codes','codes',hpT('Коды ошибок','Error codes'))+li('errdb','errdb',hpT('База ошибок (без интернета)','Error database (offline)'))+li('news','news',hpT('История версий','Version history'))+'</ul></section>'+
    '<section class="card hp-cats"><h2>'+hpT('Все разделы','All sections')+'</h2>'+HP_CATS.map(function(k){var list=hpOfCat(k[0]);return list.length?'<details'+(list.some(function(t){return t.id===cur;})?' open':'')+'><summary>'+hpE(hpL(k[2]))+'</summary><ul>'+list.map(function(t){return li('t/'+t.id,t.id,hpE(hpL(t.title)));}).join('')+'</ul></details>':'';}).join('')+'</section></aside>';
}
function hpHomeHTML(lay){
  var count=HELP_TOPICS.filter(function(t){return t&&t.title;}).length;
  var quick='<div class="hp-quick">'+hpLink('t/own-guide','◉ '+hpT('Как работает «Свой VPN»','How «Own VPN» works'),'btn')+hpLink('t/install-guide','⚙ '+hpT('Установка','Install'),'btn')+hpLink('t/setup-guide',hpT('Первая настройка','First setup'),'btn ghost')+hpLink('t/no-internet','⚠ '+hpT('Пропал интернет','No internet'),'btn ghost')+hpLink('t/ai-prompt',hpT('Промпт для ИИ-агента','AI agent prompt'),'btn ghost')+hpLink('codes',hpT('Коды ошибок','Error codes'),'btn ghost')+hpLink('errdb',hpT('База ошибок','Error database'),'btn ghost')+'</div>';
  var intro=lay==='c'?hpT('Нажимайте «?» рядом с настройками и коды на карточках: объяснение откроется сбоку, не уводя со страницы. Здесь — вся помощь целиком.','Press “?” next to a setting or a code on a card: the explanation opens at the side without leaving the page. Here is the whole Help.'):
    hpT('Темы слева, статья в центре, шаги справа. Каждая тема и каждый шаг имеют свою ссылку.','Topics on the left, the article in the middle, its steps on the right. Every topic and every step has its own link.');
  return (lay==='a'?hpCrumbs([]):'')+'<h1 tabindex="-1">'+hpT('Помощь HomenS.AI Auto VPN','HomenS.AI Auto VPN Help')+'</h1><p class="mute">'+hpT('Тем: ','Topics: ')+count+hpT(' · кодов: ',' · codes: ')+ERROR_ROWS.length+hpT('. Помощь загружается с роутера и работает без интернета. ','. Help is loaded from the router and works without the internet. ')+hpE(intro)+'</p>'+quick+
    '<div class="hp-idx">'+HP_CATS.map(function(c){var list=hpOfCat(c[0]);return list.length?'<section id="hp-cat-'+c[0]+'"><h2><span aria-hidden="true">'+c[1]+'</span> '+hpE(hpL(c[2]))+'</h2><p class="small mute">'+hpE(hpL(c[3]))+'</p><ul>'+list.map(function(t){return '<li>'+hpLink('t/'+t.id,hpE(hpL(t.title)))+'</li>';}).join('')+'</ul></section>':'';}).join('')+'</div>';
}
function hpTopicHTML(R,lay){
  var t=hpTopic(R.id),cat=hpCat(t.id),steps=hpSteps(t),custom=hpCustom(t),codes=hpCodesOf(t);
  var guided=lay==='c'&&HP_GUIDED[t.id]&&!HP.list[t.id]&&steps.length>1;
  var out=hpCrumbs([[hpL((HP_CATS.filter(function(c){return c[0]===cat;})[0]||HP_CATS[5])[2]),''],[hpL(t.title)]])+
    '<p class="hp-meta small mute">'+(custom?'':steps.length+hpT(' шаг. ',' steps')+(guided?hpT(' · пошаговый режим',' · step-by-step mode'):''))+'</p><h1 tabindex="-1">'+hpE(hpL(t.title))+'</h1>'+
    (lay==='a'&&!custom&&steps.length>1?'<details class="hp-tocm"><summary>'+hpT('На этой странице (','On this page (')+steps.length+')</summary><ol>'+steps.map(function(s,i){return '<li>'+hpLink('t/'+t.id+'/'+(i+1),hpE(hpStepName(s,i)))+'</li>';}).join('')+'</ol></details>':'')+
    '<div class="hp-when"><b>'+hpT('Когда это нужно. ','When you need it. ')+'</b>'+hpRich(hpL(t.when))+'</div>'+
    (codes.length?'<p class="small mute">'+hpT('Коды по теме: ','Codes in this topic: ')+codes.map(hpCodeChip).join(' ')+'</p>':'');
  if(custom)out+='<div class="hp-custom" data-hp-custom="'+hpE(t.id)+'"></div>';
  else if(guided)out+=hpStepper(t,steps,R.step||HP.step[t.id]||1);
  else out+='<ol class="hp-steps">'+steps.map(function(s,i){return '<li id="hp-step-'+(i+1)+'" tabindex="-1"'+(R.step===i+1?' class="on"':'')+'>'+(s.h?'<h3>'+hpE(hpL(s.h))+'</h3>':'')+hpStepBody(s)+
      hpLink('t/'+t.id+'/'+(i+1),'#','hp-anchor',' aria-label="'+hpE(hpT('Ссылка на шаг ','Link to step ')+(i+1))+'"')+'</li>';}).join('')+'</ol>'+(lay==='c'&&HP_GUIDED[t.id]?'<p><button type="button" class="btn sm ghost" data-act="hpall" data-h="'+hpE(t.id)+'" data-v="0">'+hpT('Вернуть пошаговый режим','Back to step-by-step mode')+'</button></p>':'');
  if(lay==='c')out+=hpTools(t.id);
  out+='<p class="note small">'+hpT('Не помогло? Откройте ','Did not help? Open ')+hpLink('t/report',hpT('«Что отправить, когда просите о помощи»','“What to send when you ask for help”'))+hpT(' или полную диагностику с ИИ: ',' or the complete AI diagnosis: ')+hpLink('t/diagnose-all',hpE(hpL((hpTopic('diagnose-all')||{title:['','']}).title)))+'</p>';
  if(lay==='a'){var list=hpOfCat(cat),i=list.indexOf(t),pv=list[i-1],nx=list[i+1]||hpTopic(HP_NEXT[t.id]);
    out+='<nav class="hp-pn" aria-label="'+hpT('Соседние темы','Neighbouring topics')+'">'+(pv?hpLink('t/'+pv.id,'<small>← '+hpT('Предыдущая','Previous')+'</small>'+hpE(hpL(pv.title))):'<span></span>')+(nx?hpLink('t/'+nx.id,'<small>'+hpT('Следующая','Next')+' →</small>'+hpE(hpL(nx.title)),'nx'):'')+'</nav>';}
  return out;
}
/* Step-by-step mode (layout C, install and setup guides): one step at a time, progress, back/next, a link per step. */
function hpStepper(t,steps,n){
  var k=steps.length;n=Math.max(1,Math.min(k,n||1));var s=steps[n-1],nx=hpTopic(HP_NEXT[t.id]);
  return '<progress class="hp-prog" max="'+k+'" value="'+n+'" aria-label="'+hpE(hpT('Шаг '+n+' из '+k,'Step '+n+' of '+k))+'"></progress>'+
    '<ol class="hp-stp" aria-label="'+hpT('Шаги','Steps')+'">'+steps.map(function(x,i){return '<li><button type="button" data-act="hpstep" data-h="'+hpE(t.id)+'" data-n="'+(i+1)+'"'+(i+1===n?' aria-current="step"':'')+(i+1<n?' class="done"':'')+'><b>'+(i+1<n?'✓':i+1)+'</b>'+hpE(hpCut(x.h?hpL(x.h):hpStepName(x,i),34))+'</button></li>';}).join('')+'</ol>'+
    '<div class="hp-stepbox" id="hp-stepbox" tabindex="-1" aria-live="polite"><div class="small mute">'+hpT('Шаг '+n+' из '+k,'Step '+n+' of '+k)+'</div>'+(s.h?'<h2>'+hpE(hpL(s.h))+'</h2>':'')+hpStepBody(s)+'</div>'+
    '<div class="hp-stepnav"><button type="button" class="btn ghost" data-act="hpstep" data-h="'+hpE(t.id)+'" data-n="'+(n-1)+'"'+(n===1?' disabled':'')+'>← '+hpT('Назад','Back')+'</button>'+
    (n<k?'<button type="button" class="btn" data-act="hpstep" data-h="'+hpE(t.id)+'" data-n="'+(n+1)+'">'+hpT('Далее','Next')+' →</button>':nx?hpLink('t/'+nx.id,hpT('Готово, дальше: ','Done, next: ')+hpE(hpL(nx.title))+' →','btn'):'<a class="btn" href="#" data-act="hpback">'+hpT('Готово — вернуться','Done — go back')+'</a>')+'</div>'+
    '<p><button type="button" class="btn sm ghost" data-act="hpall" data-h="'+hpE(t.id)+'" data-v="1">'+hpT('Показать все шаги списком','Show all steps as a list')+'</button></p>';
}
function hpCodeHTML(code){
  var row=hpCodeRow(code),lang=hpLang();
  if(!row)return hpCrumbs([[hpT('Коды ошибок','Error codes'),'codes'],[code]])+'<h1 tabindex="-1">'+hpT('Код ','Code ')+hpE(code)+hpT(' не найден',' not found')+'</h1><p>'+hpT('Проверьте написание. Возможно, это код другой версии: сравните версию программы в подвале.','Check the spelling. It may be a code of another version: compare the program version in the footer.')+'</p><p>'+hpLink('codes',hpT('Открыть каталог кодов','Open the code catalogue'))+' · '+hpLink('errdb/'+encodeURIComponent(code),hpT('Искать в базе ошибок','Search the error database'))+'</p>';
  var topics=hpTopicsOf(code.replace(/\*$/,''));
  return hpCrumbs([[hpT('Коды ошибок','Error codes'),'codes'],[code]])+'<div class="hp-codehead"><span class="hp-codebig">'+hpE(code)+'</span><span class="chip">'+hpE(hpGroup(row[1]))+'</span></div><h1 tabindex="-1">'+hpE(bi(row[2],row[3]))+'</h1>'+
    codeCatalogueBodyHTML(row,code,lang)+(topics.length?'<h3>'+hpT('Подробные темы','Detailed topics')+'</h3><ul>'+topics.map(function(t){return '<li>'+hpLink('t/'+t.id,hpE(hpL(t.title)))+'</li>';}).join('')+'</ul>':'')+
    '<p class="note small">'+hpT('Код — это наблюдение, а не приговор: программа никогда не отключает проверки сама и не включает Auto без вас.','A code is an observation, not a verdict: the program never disables checks by itself and never starts Auto without you.')+'</p>'+
    '<nav class="hp-pn">'+hpLink('codes','<small>← '+hpT('Каталог','Catalogue')+'</small>'+hpT('Все коды ошибок','All error codes'))+'</nav>';
}
function hpCodesHTML(){var x=hpX();return hpCrumbs([[hpT('Коды ошибок','Error codes')]])+'<h1 tabindex="-1">'+hpT('Коды ошибок','Error codes')+'</h1><p class="mute">'+hpT('Код показывается на карточке канала, в журнале и в Telegram. Нажатие на код в приложении открывает его объяснение.','A code is shown on a channel card, in the log and in Telegram. Pressing a code in the app opens its explanation.')+'</p>'+
  '<p class="small">'+hpT('Вся база ошибок HomenS.AI (все коды, цифровые коды, старые и заменённые коды, поиск по словам без интернета): ','The whole HomenS.AI error database (every code, numeric codes, retired and replaced codes, word search without the internet): ')+hpLink('errdb',hpT('База ошибок','Error database'))+'</p>'+
  '<div data-code-panel>'+codeCataloguePanelHTML(ERROR_ROWS,x.HV.codeQ||'',x.HV.codePage||0,hpLang())+'</div>';}
function hpNewsLeads(v){return (hpLang()==='ru'&&v[3]&&v[3].length?v[3]:v[2])||[];}
function hpNewsHTML(){
  var list=typeof HELP_VERSIONS!=='undefined'?HELP_VERSIONS:[];
  return hpCrumbs([[hpT('История версий','Version history')]])+'<h1 tabindex="-1">'+hpT('История версий: что нового','Version history: what is new')+'</h1><p class="mute small">'+hpT('Краткий указатель из описаний выпусков (на английском); полные описания — в папке releases проекта.','A short index from the release notes (in English); the full notes are in the releases folder of the project.')+'</p>'+
    (list.length?'<ol class="hp-news">'+list.map(function(v){return '<li id="hp-v-'+hpE(v[0].replace(/[^0-9A-Za-z]+/g,'-'))+'" tabindex="-1"><h2>'+hpE(v[0])+'</h2><p>'+hpE(v[1])+'</p>'+(hpNewsLeads(v).length?'<ul>'+hpNewsLeads(v).map(function(b){return '<li>'+hpE(b)+'</li>';}).join('')+'</ul>':'')+'</li>';}).join('')+'</ol>':'<p>'+hpT('Указатель версий не поставляется в этой сборке.','The version index is not shipped in this build.')+'</p>');
}
/* Results of a search (the full engine replaces hpFind when it is present). */
function hpFind(q){
  var w=catalogueFold(q).split(/\s+/).filter(Boolean),out=[];if(!w.length)return out;
  HELP_TOPICS.forEach(function(t){if(!t||!t.title)return;var s=catalogueFold(hpTopicText(t));if(w.every(function(x){return s.indexOf(x)>=0;}))out.push({type:'topic',r:'t/'+t.id,title:hpL(t.title),snip:hpE(hpCut(hpL(t.when),160))});});
  ERROR_ROWS.forEach(function(r){var s=catalogueFold(r.slice(0,8).join(' '));if(w.every(function(x){return s.indexOf(x)>=0;}))out.push({type:'code',r:'code/'+r[0],title:r[0]+' · '+bi(r[2],r[3]),snip:hpE(hpCut(bi(r[4],r[5]),160))});});
  return out.slice(0,60);
}
function hpResultsHTML(q){
  var res=q?(typeof hsSearch==='function'?hsSearch(q):hpFind(q)):[],kinds={topic:hpT('Тема','Topic'),code:hpT('Код','Code'),control:hpT('Настройка или кнопка','Setting or button'),news:hpT('Версия','Version')};
  // a12-111 errdb-final: the records of the error database are results of the general search too (ui/errdb_search.js); a database code
  // or a numeric code puts them first
  var db=q&&typeof edbSearchSectionHTML==='function'?edbSearchSectionHTML(q):'',dbFirst=/^\s*(VPN-[A-Za-z]+-\d{1,3}|\d{3}-\d{3}-\d{3}|\d{1,3}-\d{1,3})\s*$/i.test(q||'');
  return hpCrumbs([[hpT('Поиск','Search')]])+'<h1 tabindex="-1">'+hpT('Результаты: «','Results: “')+hpE(q)+hpT('»','”')+'</h1><p class="mute small" role="status">'+hpT('Найдено: ','Found: ')+res.length+(res.note?' · '+hpE(res.note):'')+'</p>'+
    '<p class="small">'+hpLink('errdb/'+encodeURIComponent(q),hpT('Искать «','Search “')+hpE(q)+hpT('» в базе ошибок (коды, цифровые коды, все записи)','” in the error database (codes, numeric codes, every record)'))+'</p>'+
    (dbFirst?db:'')+(res.length?'<ol class="hp-results">'+res.map(function(it){return '<li><span class="chip'+(it.type==='code'?' bad':it.type==='control'?' acc':'')+'">'+hpE(kinds[it.type]||'')+'</span> '+
      (it.type==='control'?'<a href="#" data-act="hpjump" data-j="'+hpE(it.j)+'"><b>'+it.titleHTML+'</b></a>':hpLink(it.r,'<b>'+(it.titleHTML||hpE(it.title))+'</b>'))+(it.where?' <span class="small mute">'+hpE(it.where)+'</span>':'')+'<div class="small">'+it.snip+'</div></li>';}).join('')+'</ol>':
      '<p>'+(db?hpT('В темах, кодах и настройках Помощи ничего не найдено (записи базы ошибок — в разделе «В базе ошибок»). Попробуйте другое слово или откройте ','Nothing found in the Help topics, codes and settings (the error database records are in «In the error database»). Try another word or open '):
        hpT('Ничего не найдено. Попробуйте другое слово или откройте ','Nothing found. Try another word or open '))+hpLink('t/report',hpT('«Что отправить, когда просите о помощи»','“What to send when you ask for help”'))+'.</p>')+
    (dbFirst?'':db);
}

/* ---------------- Side panel / bottom sheet (layout C, outside the Help page) ---------------- */
function hpPanelHTML(p){
  var head=function(label,title){return '<div class="hp-grip" aria-hidden="true"></div><div class="hp-ph"><div><div class="hp-plabel">'+label+'</div><h2 id="hp-panel-title" tabindex="-1">'+title+'</h2></div><button type="button" class="iconbtn" data-act="hpclose" aria-label="'+hpT('Закрыть помощь','Close help')+'">✕</button></div>';};
  var out;
  if(p.k==='code'){var row=hpCodeRow(p.id),topics=hpTopicsOf(p.id.replace(/\*$/,''));
    out=head(hpT('Код на странице','Code on the page'),hpE(p.id)+(row?' · '+hpE(bi(row[2],row[3])):''))+(row?'<p>'+hpE(bi(row[4],row[5]))+'</p><p><b>'+hpT('Что делать. ','What to do. ')+'</b>'+hpE(hpCut(bi(row[6],row[7]),420))+'</p>':'<p>'+hpT('Код не найден в каталоге этой версии.','The code is not in the catalogue of this version.')+'</p>')+
      '<p class="hp-pacts">'+hpLink('code/'+p.id,hpT('Открыть страницу кода','Open the code page'),'btn sm')+(topics[0]?' '+hpLink('t/'+topics[0].id,hpT('Тема: ','Topic: ')+hpE(hpL(topics[0].title)),'btn sm ghost'):'')+'</p>';}
  else{var t=hpTopic(p.id),steps=hpSteps(t);
    out=head(hpT('Помощь к настройке','Help for this control'),hpE(hpL(t.title)))+'<div class="hp-when small"><b>'+hpT('Когда это нужно. ','When you need it. ')+'</b>'+hpRich(hpL(t.when))+'</div>'+
      (hpCustom(t)?'':'<ol class="hp-steps small">'+steps.slice(0,3).map(function(s){return '<li>'+(s.h?'<h3>'+hpE(hpL(s.h))+'</h3>':'')+(s.t?'<p>'+hpRich(hpL(s.t))+'</p>':'')+(s.c?hpCmd(s.c):'')+'</li>';}).join('')+'</ol>'+(steps.length>3?'<p class="small mute">'+hpT('Ещё шагов: ','More steps: ')+(steps.length-3)+'</p>':''))+
      '<p class="hp-pacts">'+hpLink('t/'+t.id,hpT('Открыть полностью в Помощи →','Open in full in Help →'),'btn sm')+'</p>';}
  return '<aside class="hp-panel" id="hp-panel" role="complementary" aria-labelledby="hp-panel-title">'+out+'<p class="small">'+hpLink('',hpT('Все темы помощи','All Help topics'))+' · <kbd>Esc</kbd> '+hpT('закрыть','close')+'</p></aside>';
}
function hpSetTriggers(root){
  var p=HP.panel;Array.prototype.slice.call(root.querySelectorAll('[aria-controls="hp-panel"]')).forEach(function(b){
    var on=!!p&&(p.k==='code'?b.getAttribute('data-code')===p.id:b.getAttribute('data-h')===p.id);b.setAttribute('aria-expanded',String(on));});
}
function hpClose(){
  var x=hpX();if(!HP.panel)return;HP.panel=null;var root=x.HV.root;if(!root)return;
  var node=root.querySelector('#hp-panel');if(node&&node.parentNode)node.parentNode.removeChild(node);hpSetTriggers(root);
  var back=HP.trigger;HP.trigger=null;if(back&&back.isConnected!==false&&back.focus)try{back.focus();}catch(e){}
}

/* ---------------- After every render of the page: fill the host, keep the panel, focus ---------------- */
function hpPaint(root){
  var x=hpX();if(!x||!root||!root.querySelector)return;hpKeys();
  var HV=x.HV,host=root.querySelector('[data-help-host]');
  if(host&&HV.help){
    var R=hpParse(HV.help.r);host.innerHTML=hpPageHTML(HV.help.r);hpMount(host);
    var form=host.querySelector('form[data-hp-search]');if(form&&form.addEventListener)form.addEventListener('submit',function(e){e.preventDefault();var q=host.querySelector('#hp-q'),v=q?String(q.value||'').trim():'';if(v)hpGo('search/'+encodeURIComponent(v.slice(0,200)));});
    if(typeof edbBind==='function')edbBind(host);  // a12-111: the search form of «База ошибок»
    if(HP.moved||(R.step||R.v)&&HP.shown!==HV.help.r){
      var sel=R.v?'#hp-v-'+R.v.replace(/[^0-9A-Za-z]+/g,'-'):R.step?(HP_GUIDED[R.id]&&x.layout()==='c'?'#hp-stepbox':'#hp-step-'+R.step):'#hp-main h1',deep=!!(R.step||R.v);
      var place=function(){var t=root.querySelector(sel);if(!t)return;try{if(deep&&t.scrollIntoView)t.scrollIntoView({block:'start'});if(t.focus)t.focus({preventScroll:!deep});}catch(e){}};
      // a linked step or version: placed now and once more after go() and a repaint have moved the focus
      place();if(deep)setTimeout(place,0);}
  }
  HP.moved=false;HP.shown=HV.help?HV.help.r:null;
  var old=root.querySelector('#hp-panel');if(old&&old.parentNode)old.parentNode.removeChild(old);
  if(HP.panel&&!HV.help&&x.layout()==='c'&&root.insertAdjacentHTML)root.insertAdjacentHTML('beforeend',hpPanelHTML(HP.panel));else if(HV.help||x.layout()!=='c')HP.panel=null;
  hpSetTriggers(root);
  // "/" or Ctrl+K: focus the search after the page has placed its own focus (go() focuses the heading)
  if(HV.hfocus){HV.hfocus=0;setTimeout(function(){var q=root.querySelector('#hp-q');if(q&&q.focus){try{q.focus();if(q.select)q.select();}catch(e){}}},0);}
}
function hpMount(host){
  Array.prototype.slice.call(host.querySelectorAll('[data-hp-custom]')).forEach(function(slot){var t=hpTopic(slot.getAttribute('data-hp-custom'));if(!t)return;
    try{var node=t.custom();if(node)slot.appendChild(node);}catch(e){slot.textContent='UI-HELP-TOPIC-FAILED';}});
}
function hpKeys(){
  if(HP.keys||typeof document==='undefined'||!document.addEventListener)return;HP.keys=true;
  document.addEventListener('keydown',function(e){if(e.key!=='Escape')return;var x=hpX();if(HP.panel){hpClose();return;}if(HP.drawer&&x&&x.HV.help)hpDrawer(false);});
}
function hpDrawer(open){
  var x=hpX(),root=x.HV.root;HP.drawer=!!open;if(!root)return;var box=root.querySelector('.hp-a'),btn=root.querySelector('.hp-treebtn');
  if(box&&box.classList)box.classList.toggle('drawer',HP.drawer);if(btn)btn.setAttribute('aria-expanded',String(HP.drawer));
  var f=HP.drawer?root.querySelector('#hp-tree [aria-current="page"]')||root.querySelector('#hp-tree a'):btn;if(f&&f.focus)try{f.focus();}catch(e){}
}

/* ---------------- Navigation and actions ---------------- */
function hpGo(r){
  var x=hpX();r=String(r||'');if(!x.HV.help){x.open(r);return;}
  HP.drawer=false;HP.moved=true;x.HV.help.r=r;x.setHash();try{window.scrollTo(0,0);}catch(e){}x.render();
}
function hpBack(){
  var x=hpX(),k=hpOrigin();HP.panel=null;
  x.go(function(){if(['ch','auto','srv','log','sys'].indexOf(k)>=0){x.HV.view='console';x.HV.tab=k;}else if(x.HV.view!=='console')x.HV.page=k;});x.setHash();
}
/* "?" and code chips: A opens the article or code page; C opens the side panel (on the Help page it navigates). */
function hpOpen(k,id,el){
  var x=hpX();if(k!=='code'&&!hpTopic(id)){hpGo('');return;}
  var r=k==='code'?'code/'+id:'t/'+id;
  if(x.layout()==='a'||x.HV.help){hpGo(r);return;}
  if(HP.panel&&HP.panel.k===k&&HP.panel.id===id){hpClose();return;}
  HP.panel={k:k,id:id};HP.trigger=el||null;hpPaint(x.HV.root);
  var h=x.HV.root&&x.HV.root.querySelector('#hp-panel-title');if(h&&h.focus)try{h.focus();}catch(e){}
}
function hpCopy(text,done){var x=hpX();x.copyText(text,function(ok){x.toast(ok?(done||hpT('Скопировано','Copied')):hpT('Выделите текст и скопируйте вручную','Select the text and copy it by hand'));});}
function hpAct(act,a){
  var x=hpX(),g=function(n){return a.getAttribute?a.getAttribute(n):null;};
  if(act==='hpgo')return hpGo(g('data-r'));
  if(act==='hpback')return hpBack();
  if(act==='hplay'){var v=g('data-v')==='a'?'a':'c';x.HV.hlay=v;x.store.set(x.key,v);HP.panel=null;x.render();return;}
  if(act==='hpdrawer')return hpDrawer(g('data-v')==='1');
  if(act==='hpclose')return hpClose();
  if(act==='hpcopy')return hpCopy(g('data-copy'));
  if(act==='hplink'){var l=window.location;return hpCopy(l.protocol+'//'+l.host+l.pathname+l.search+'#help/'+g('data-r'),hpT('Ссылка скопирована','Link copied'));}
  if(act==='hpprompt'){var t=hpTopic(g('data-h'));if(t)hpCopy(helpDiagnosticPrompt(t),hpT('Промпт для ИИ скопирован','AI prompt copied'));return;}
  if(act==='hpstep'){var id=g('data-h'),n=Number(g('data-n'))||1;HP.step[id]=n;x.HV.help.r='t/'+id+'/'+n;x.setHash();x.render();return;}
  if(act==='hpall'){HP.list[g('data-h')]=g('data-v')==='1';x.render();return;}
  if(act==='hpjump'&&typeof hsJump==='function')return hsJump(g('data-j'));
  if(act==='hpedbretry'&&typeof EDB!=='undefined'){EDB.err=null;x.render();return;}  // a12-111: read the database file again
}
var HELP_PAGE={paint:hpPaint,open:hpOpen,act:hpAct,go:hpGo,
  // pure builders for the tests
  html:hpPageHTML,panel:hpPanelHTML,parse:hpParse,steps:hpSteps,state:HP,cat:hpCat,ctx:HP_CTX,
  search:function(q){return typeof hsSearch==="function"?hsSearch(q):hpFind(q);}};
