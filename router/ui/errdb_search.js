/* «База ошибок» (a12-111, owner 01.12.2026: «Базу ошибок интегрировать в пакет ... на странице роутера она не загружается сразу в память,
   а лежит файлом и к ней обращаются по мере работы. Без интернета должен работать поиск по ключевым словам, по кодам ошибок. Все ошибки
   должны иметь ссылки»). The whole database ships as ONE static file of the package, homensai-vpn/errdb-full.txt (router/errdb_build.py,
   one record per line, RU/EN/UK/DE). This part of the Help module fetches it only when the route help/errdb is opened (never at boot,
   never with the Help module itself), from the router only (no other address), and searches it in the browser:
     a database code VPN-OWN-150, a numeric code 005-015-150 or 015-150, a record number 150, an area VPN-OWN, a former product code
     WAN-001 (a family member PAIR-X too), or words in Russian / English / Ukrainian / German.
   Every record has an offline anchor id="err-<CODE>" and the link #err-<CODE> (views.js opens it from any page) plus the public page
   of the database as an optional online link. A superseded record says «недействителен, заменён на X» with the link to X; a retired
   one «не выдаётся, оставлен для старых журналов». Pure rendering: no RPC, no setting, no control. */
var EDB={rows:null,load:null,err:null,ver:'',by:null};
var EDB_SITE='https://homensai.github.io/ERROR-DATABASE/errors/';
var EDB_FIELDS=['code','number','status','level','aliases','by','since','status_since','title_ru','title_en','title_uk','title_de','cause_ru','cause_en','cause_uk','cause_de','action_ru','action_en','action_uk','action_de','reason_ru','reason_en'];
var EDB_LANGS=['ru','en','uk','de'];
var EDB_MAX=60;
/* a12-111 errdb-final: the code of «the database file was not read» (VPN-OWN-677 OWN-ERRDB-UNREADABLE, number reserved by
   scripts/reserve_codes.py). Its numeric code and decoding come from OV_CODES of this module (the file itself is what failed), the
   link opens its code card (offline). */
var EDB_UNREADABLE='VPN-OWN-677';
function edbUnreadableHTML(en){
  var c=EDB_UNREADABLE,o=typeof OV_CODES!=='undefined'&&Object.prototype.hasOwnProperty.call(OV_CODES,c)?OV_CODES[c]:null;
  return '<a class="code mono" href="#help/code/'+c+'" data-act="code" data-code="'+c+'">'+c+'</a>'+(o?' (<span class="mono cnum">'+hpE(o[0])+'</span>) — '+hpE(en?o[3]:o[2]):'');
}
/* a12-111 errdb-final (item 5): the general Help search shows the database records too. The file is read at the first search (once,
   like «База ошибок»), the results page is painted again when it arrives; a failure says so with the code and is never retried by
   the repaint (the button «Повторить»). Returns the HTML of the section «В базе ошибок». */
var EDB_IN_SEARCH=8;
function edbSearchSectionHTML(q){
  var en=hpLang()==='en',lang=en?'en':'ru',all=hpLink('errdb/'+encodeURIComponent(q),en?'Open in the error database':'Открыть в базе ошибок');
  var head='<h2 class="edb-in-search">'+(en?'In the error database':'В базе ошибок')+'</h2>';
  if(!EDB.rows){
    if(EDB.err)return head+'<p class="note warn small" role="alert">'+edbUnreadableHTML(en)+' <span class="mono small">('+hpE(EDB.err)+')</span> <button type="button" class="btn sm" data-act="hpedbretry">'+(en?'Try again':'Повторить')+'</button></p>';
    edbLoad().then(edbRepaintSearch,edbRepaintSearch);
    return head+'<p class="small" role="status" aria-live="polite">'+(en?'Reading the database from the router…':'Читаю базу с роутера…')+'</p>';
  }
  var res=edbFind(q),shown=res.rows.slice(0,EDB_IN_SEARCH);
  if(!shown.length)return head+'<p class="small mute">'+(en?'No record of the database matches.':'В базе ошибок совпадений нет.')+'</p>';
  return head+'<p class="small" role="status">'+(en?'Records: ':'Записей: ')+res.rows.length+(res.rows.length>shown.length?' · '+all:'')+'</p><ul class="edb-list">'+shown.map(function(r){return edbRowHTML(r,lang);}).join('')+'</ul>';
}
function edbRepaintSearch(){var x=hpX();if(x&&x.HV&&x.HV.help&&/^search\//.test(x.HV.help.r))x.render();}
function edbUrl(){return typeof L!=='undefined'&&L.resource?L.resource('homensai-vpn/errdb-full.txt'):'/luci-static/resources/homensai-vpn/errdb-full.txt';}
function edbUnesc(s){return String(s).replace(/\\(.)/g,function(m,c){return c==='n'?'\n':c;});}
/* text -> [record]; a record: the fields of EDB_FIELDS (UK/DE empty -> EN) + al (aliases array) */
function edbParse(text){
  var rows=[],by=Object.create(null);EDB.ver='';
  String(text||'').split('\n').forEach(function(line){
    if(line.slice(0,2)==='v '){EDB.ver=line.split(' ')[1]||'';return;}
    if(line.slice(0,4)!=='VPN-')return;
    var p=line.split('\t');if(p.length!==EDB_FIELDS.length)return;
    var r={};EDB_FIELDS.forEach(function(k,i){r[k]=edbUnesc(p[i]);});
    ['title','cause','action'].forEach(function(k){['uk','de'].forEach(function(l){if(!r[k+'_'+l])r[k+'_'+l]=r[k+'_en'];});});
    r.al=r.aliases?r.aliases.split(','):[];rows.push(r);by[r.code]=r;by[r.number]=r;});
  EDB.by=by;return rows;
}
/* The file is fetched once, at the first use; a failure is remembered for the message and retried at the next opening. */
function edbLoad(){
  if(EDB.rows)return Promise.resolve(EDB.rows);
  if(EDB.load)return EDB.load;
  if(typeof fetch!=='function'){EDB.err='fetch';return Promise.reject(new Error('fetch'));}
  EDB.err=null;
  EDB.load=fetch(edbUrl(),{credentials:'same-origin',cache:'default'}).then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.text();})
    .then(function(t){var rows=edbParse(t);if(!rows.length)throw new Error('empty');EDB.rows=rows;EDB.load=null;return rows;},
      function(e){throw e;}).catch(function(e){EDB.err=String(e&&e.message||e);EDB.load=null;throw e;});
  return EDB.load;
}
function edbFold(s){return String(s==null?'':s).toLowerCase().replace(/ё/g,'е').replace(/[‐‑‒–—−]/g,'-');}
function edbIdx(r){if(!r.ix)r.ix=edbFold([r.code,r.number,r.aliases.replace(/,/g,' '),r.title_ru,r.title_en,r.title_uk,r.title_de,r.cause_ru,r.cause_en,r.cause_uk,r.cause_de,r.action_ru,r.action_en,r.action_uk,r.action_de,r.reason_ru,r.reason_en].join(' \u0001 '));return r.ix;}
function edbTitles(r){if(!r.it)r.it=edbFold([r.title_ru,r.title_en,r.title_uk,r.title_de].join(' '));return r.it;}
/* A word of the query: a word of 6+ letters matches its forms (the last one or two letters are cut: «серверы» finds «сервер»). */
function edbStem(w){return w.length>=8?w.slice(0,-2):w.length>=6?w.slice(0,-1):w;}
function edbPad(n){n=String(n);while(n.length<3)n='0'+n;return n;}
/* q -> {kind: 'one' | 'list' | 'none', rows, how}; rows of EDB.rows */
function edbFind(q){
  var rows=EDB.rows||[],raw=String(q==null?'':q).trim(),up=raw.toUpperCase().replace(/\s+/g,''),m;
  if(!raw)return {kind:'list',rows:[],how:'empty'};
  if((m=/^VPN-([A-Z]+)-(\d{1,3})$/.exec(up))){var hit=EDB.by['VPN-'+m[1]+'-'+edbPad(m[2])];return hit?{kind:'one',rows:[hit],how:'code'}:{kind:'none',rows:[],how:'code'};}
  if(/^\d{3}-\d{3}-\d{3}$/.test(up)){var n=EDB.by[up];return n?{kind:'one',rows:[n],how:'number'}:{kind:'none',rows:[],how:'number'};}
  if((m=/^(\d{1,3})-(\d{1,3})$/.exec(up))){var tail='-'+edbPad(m[1])+'-'+edbPad(m[2]);return edbMany(rows.filter(function(r){return r.number.slice(-8)===tail;}),'number');}
  if(/^\d{1,3}$/.test(up)){var t3='-'+edbPad(up);return edbMany(rows.filter(function(r){return r.number.slice(-4)===t3;}),'number');}
  if((m=/^VPN-([A-Z]+)-?$/.exec(up))){var pre='VPN-'+m[1]+'-',area=rows.filter(function(r){return r.code.indexOf(pre)===0;});if(area.length)return edbMany(area,'area');}  // VPN-MTU: no area, a former code
  // a former product code: exact alias first, then the longest family 'X-*' of it
  if(/^[A-Z0-9][A-Z0-9_-]*\*?$/.test(up)&&up.indexOf('-')>0){
    var ex=rows.filter(function(r){return r.al.indexOf(up)>=0;});
    if(ex.length)return edbMany(ex,'alias');
    var best=null,len=-1,c=up.replace(/\*$/,'');
    rows.forEach(function(r){r.al.forEach(function(a){if(a.slice(-1)==='*'&&c.indexOf(a.slice(0,-1))===0&&a.length-1>len){len=a.length-1;best=r;}});});
    if(best)return {kind:'one',rows:[best],how:'family'};
  }
  var words=edbFold(raw).split(/[^0-9a-zа-яіїєґäöüß*-]+/).filter(function(w){return w.length>1||/\d/.test(w);});
  if(!words.length)return {kind:'none',rows:[],how:'words'};
  var scored=[];rows.forEach(function(r){var ix=edbIdx(r),tt=edbTitles(r),s=0;
    for(var i=0;i<words.length;i++){var w=edbStem(words[i]);if(ix.indexOf(w)<0)return;s+=tt.indexOf(w)>=0?3:1;}
    scored.push([s,r]);});
  scored.sort(function(a,b){return b[0]-a[0]||(a[1].number<b[1].number?-1:1);});
  return edbMany(scored.map(function(x){return x[1];}),'words');
}
function edbMany(list,how){return list.length===1?{kind:'one',rows:list,how:how}:list.length?{kind:'list',rows:list,how:how}:{kind:'none',rows:[],how:how};}
function edbL(r,k,lang){return r[k+'_'+(lang==='en'?'en':'ru')]||r[k+'_en']||'';}
function edbStatusHTML(r,lang){
  var en=lang==='en';
  if(r.status==='superseded'){var to=EDB.by&&EDB.by[r.by];
    return '<p class="note warn"><strong>'+(en?'The code is invalid, replaced by ':'Код недействителен, заменён на ')+edbLink(r.by)+(to?' — '+hpE(edbL(to,'title',lang)):'')+'</strong>'+(r.status_since?' ('+(en?'since ':'с ')+hpE(r.status_since)+')':'')+(edbReason(r,lang)?'<br>'+(en?'Reason: ':'Причина: ')+hpE(edbReason(r,lang)):'')+'</p>';}
  if(r.status==='retired')return '<p class="note">'+(en?'Not emitted, kept for old journals':'Не выдаётся, оставлен для старых журналов')+(r.status_since?' ('+(en?'since ':'с ')+hpE(r.status_since)+')':'')+(edbReason(r,lang)?'. '+hpE(edbReason(r,lang)):'')+'</p>';
  return '';
}
function edbReason(r,lang){return lang==='en'?r.reason_en||r.reason_ru:r.reason_ru||r.reason_en;}
/* The offline link of a code (#err-CODE: works without the internet, from any page) */
function edbLink(code){return '<a class="code mono" href="#err-'+hpE(code)+'">'+hpE(code)+'</a>';}
function edbStatusChip(r,lang){var en=lang==='en';return r.status==='superseded'?'<span class="chip bad">'+(en?'invalid':'недействителен')+'</span>':r.status==='retired'?'<span class="chip">'+(en?'retired':'не выдаётся')+'</span>':'<span class="chip ok">'+(en?'active':'действует')+'</span>';}
function edbSteps(text){return '<ol class="code-steps">'+catalogueSteps(text).map(function(s){return '<li>'+hpE(s)+'</li>';}).join('')+'</ol>';}
function edbEntryHTML(r,lang){
  var en=lang==='en',other=en?'ru':'en',names={ru:'Русский',en:'English',uk:'Українська',de:'Deutsch'};
  var langs=EDB_LANGS.filter(function(l){return l!==(en?'en':'ru');});
  var s='<article class="card edb-rec'+(r.status==='superseded'?' edb-sup':'')+'" id="err-'+hpE(r.code)+'" tabindex="-1" data-edb="'+hpE(r.code)+'">'+
    '<div class="hp-codehead"><span class="hp-codebig">'+(r.status==='superseded'?'<s>'+hpE(r.code)+'</s>':hpE(r.code))+'</span> <span class="mono cnum">'+hpE(r.number)+'</span> '+edbStatusChip(r,lang)+'</div>'+
    '<h2>'+hpE(edbL(r,'title',lang))+'</h2>'+edbStatusHTML(r,lang)+
    '<h3>'+(en?'What it means':'Что это значит')+'</h3><p>'+hpE(edbL(r,'cause',lang))+'</p>'+
    '<h3>'+(en?'What to do':'Что делать')+'</h3>'+edbSteps(edbL(r,'action',lang))+
    '<p class="small">'+(r.al.length?(en?'Product codes: ':'Коды продукта: ')+r.al.map(function(a){return a.slice(-1)==='*'?'<span class="mono">'+hpE(a)+'</span>':'<a class="code mono" href="#help/code/'+hpE(a)+'" data-act="code" data-code="'+hpE(a)+'">'+hpE(a)+'</a>';}).join(' ')+' · ':'')+
      (en?'Level: ':'Уровень: ')+hpE(r.level)+(r.since?' · '+(en?'since ':'с версии базы ')+hpE(r.since):'')+'</p>'+
    '<p class="small edb-links"><a href="#err-'+hpE(r.code)+'">'+(en?'Link to this entry (works offline)':'Ссылка на эту запись (работает без интернета)')+'</a> · '+
      '<a href="'+EDB_SITE+hpE(r.code)+'" target="_blank" rel="noopener">'+(en?'Public page of the database (online)':'Страница в общей базе (нужен интернет)')+'</a> · '+
      '<button type="button" class="btn sm ghost" data-act="hpcopy" data-copy="'+hpE(r.code+' ('+r.number+') — '+edbL(r,'title',lang))+'">'+(en?'Copy code and title':'Скопировать код и название')+'</button></p>'+
    '<details class="edb-langs"><summary>'+(en?'Other languages':'Другие языки')+' ('+langs.map(function(l){return l.toUpperCase();}).join(', ')+')</summary>'+
      langs.map(function(l){return '<section lang="'+l+'"><h4>'+names[l]+'</h4><p><b>'+hpE(r['title_'+l])+'</b></p><p>'+hpE(r['cause_'+l])+'</p>'+edbSteps(r['action_'+l])+'</section>';}).join('')+'</details>'+
    '</article>';
  return s;
}
function edbRowHTML(r,lang){
  return '<li id="err-'+hpE(r.code)+'-row"><a class="code mono" href="#err-'+hpE(r.code)+'">'+(r.status==='superseded'?'<s>'+hpE(r.code)+'</s>':hpE(r.code))+'</a> <span class="mono small cnum">'+hpE(r.number)+'</span> '+
    (r.status!=='active'?edbStatusChip(r,lang)+' ':'')+hpE(edbL(r,'title',lang))+(r.al.length?' <span class="small mute mono">'+hpE(r.al.slice(0,3).join(' '))+(r.al.length>3?' …':'')+'</span>':'')+'</li>';
}
function edbFormHTML(q){
  var en=hpLang()==='en';
  return '<form class="hp-search edb-search" role="search" data-edb-search><label class="vh" for="edb-q">'+(en?'Search the error database':'Поиск по базе ошибок')+'</label>'+
    '<input id="edb-q" type="search" maxlength="200" enterkeyhint="search" autocomplete="off" placeholder="'+hpE(en?'Code, number or words: VPN-OWN-150, 005-015-150, 150, WAN-001, DNS':'Код, номер или слова: VPN-OWN-150, 005-015-150, 150, WAN-001, нет интернета')+'" value="'+hpE(q||'')+'">'+
    '<button type="submit" class="btn sm">'+(en?'Find':'Найти')+'</button></form>';
}
function edbAreasHTML(lang){
  var n=Object.create(null),order=[];(EDB.rows||[]).forEach(function(r){var a=r.code.split('-')[1];if(!n[a]){n[a]=0;order.push(a);}n[a]++;});
  return '<p class="small">'+(lang==='en'?'Areas: ':'Области: ')+order.map(function(a){return hpLink('errdb/VPN-'+a,'<span class="mono">VPN-'+hpE(a)+'</span> <span class="chip">'+n[a]+'</span>');}).join(' ')+'</p>';
}
/* The page of the route help/errdb[/<query>]: the search, the results or one entry. Loads the file at the first call. */
function edbPageHTML(q){
  var lang=hpLang(),en=lang==='en',head=hpCrumbs([[en?'Error database':'База ошибок','errdb']].concat(q?[[q]]:[]))+
    '<h1 tabindex="-1">'+(en?'Error database':'База ошибок')+'</h1><p class="mute small">'+(en?'The whole HomenS.AI error database of this version is on the router: the search works without the internet. Every code has its own link.':'Вся база ошибок HomenS.AI этой версии лежит на роутере: поиск работает без интернета. У каждого кода есть своя ссылка.')+'</p>'+edbFormHTML(q);
  if(!EDB.rows){
    // a failed read is shown with a retry button and never retried by the repaint itself (no request loop)
    if(EDB.err)return head+'<p class="note warn" role="alert">'+edbUnreadableHTML(en)+'<br>'+(en?'The database file was not read from the router: ':'Файл базы не прочитан с роутера: ')+hpE(EDB.err)+'. '+(en?'The codes of the page stay in «Error codes». ':'Коды страницы остаются в «Коды ошибок». ')+hpLink('codes',en?'Error codes':'Коды ошибок')+' <button type="button" class="btn sm" data-act="hpedbretry">'+(en?'Try again':'Повторить')+'</button></p>';
    edbLoad().then(edbRepaint,edbRepaint);
    return head+'<p role="status" aria-live="polite">'+(en?'Reading the database from the router…':'Читаю базу с роутера…')+'</p>';
  }
  var res=edbFind(q);
  var meta='<p class="small mute" role="status">'+(en?'Records: ':'Записей: ')+EDB.rows.length+(EDB.ver?(en?' · database version ':' · версия базы ')+hpE(EDB.ver):'')+'</p>';
  if(!q)return head+meta+edbAreasHTML(lang);
  if(res.kind==='one')return head+(res.how==='family'?'<p class="small mute">'+(en?'The code belongs to a family: ':'Код входит в семейство: ')+hpE(res.rows[0].al.filter(function(a){return a.slice(-1)==='*';}).join(' '))+'</p>':'')+edbEntryHTML(res.rows[0],lang);
  if(res.kind==='none')return head+meta+'<p>'+(en?'Nothing found for «':'Ничего не найдено по «')+hpE(q)+(en?'». Check the code or try other words.':'». Проверьте код или попробуйте другие слова.')+'</p>'+edbAreasHTML(lang);
  var shown=res.rows.slice(0,EDB_MAX);
  return head+'<p class="small" role="status">'+(en?'Found: ':'Найдено: ')+res.rows.length+(res.rows.length>shown.length?(en?' · showing the first ':' · показаны первые ')+shown.length:'')+'</p><ul class="edb-list">'+shown.map(function(r){return edbRowHTML(r,lang);}).join('')+'</ul>';
}
function edbRepaint(){var x=hpX();if(x&&x.HV&&x.HV.help&&/^errdb(\/|$)/.test(x.HV.help.r))x.render();}
/* The submit of the search form of the page (hpPaint) */
function edbBind(host){
  var form=host&&host.querySelector&&host.querySelector('form[data-edb-search]');
  if(form&&form.addEventListener)form.addEventListener('submit',function(e){e.preventDefault();var q=host.querySelector('#edb-q'),v=q?String(q.value||'').trim().slice(0,200):'';hpGo('errdb'+(v?'/'+encodeURIComponent(v):''));});
}
