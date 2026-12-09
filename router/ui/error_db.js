/* Error database (a12-32, owner 15.11.2026): former product code -> HomenSAI/ERROR-DATABASE code and numeric code, read from
   the compact table the package carries (homensai-vpn/errdb.txt, built from vendor/errors checked against errors.lock). One
   place: the code card (codeCatalogueBodyHTML) shows a [data-errdb] line that errorDbFill() writes once the table is read. */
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
/* a12-70 (owner 22.11.2026): a SUPERSEDED code (wrong meaning found by research) is never deleted: errorDbSuperseded(code) gives
   {by: former code of the replacement, hit: [database code, numeric code] of it, ru, en reason} or null. */
function errorDbSuperseded(code){
  if(!ERRDB||!ERRDB.s||typeof code!=='string'||!Object.prototype.hasOwnProperty.call(ERRDB.s,code))return null;
  var s=ERRDB.s[code];return {by:s.by,hit:errorDbOf(s.by),ru:s.ru,en:s.en};
}
function errorDbHTML(code,lang){
  var hit=errorDbOf(code),en=lang==='en';if(!hit)return '';
  var sp=errorDbSuperseded(code);
  if(sp)return '<s><a class="mono" href="'+ERRDB_SITE+hit[0]+'" target="_blank" rel="noopener">'+hit[0]+'</a></s> · '+(en?'Numeric code ':'Цифровой код ')+hit[1]+' ('+(en?'former code ':'прежний код ')+'<s>'+catalogueEscape(code)+'</s>)'
    +'<br><strong>'+(en?'The code is invalid, replaced by ':'Код недействителен, заменён на ')+(sp.hit?'<a class="mono" href="'+ERRDB_SITE+sp.hit[0]+'" target="_blank" rel="noopener">'+sp.hit[0]+'</a> ('+catalogueEscape(sp.by)+')':catalogueEscape(sp.by))+'</strong> — '+catalogueEscape(en?sp.en:sp.ru)+errorDbOffline(hit[0],en);
  return '<a class="mono" href="'+ERRDB_SITE+hit[0]+'" target="_blank" rel="noopener">'+hit[0]+'</a> · '+(en?'Numeric code ':'Цифровой код ')+hit[1]+' ('+(en?'former code ':'прежний код ')+catalogueEscape(code)+')'+errorDbOffline(hit[0],en);
}
/* a12-111: the offline link of the database entry (#err-CODE opens «База ошибок» of Help from any page, no internet needed) */
function errorDbOffline(db,en){return ' · <a href="#err-'+catalogueEscape(db)+'" data-errdb-offline>'+(en?'entry in the error database (offline)':'запись в базе ошибок (без интернета)')+'</a>';}
function errorDbFill(root){
  if(typeof document==='undefined')return;
  [].forEach.call((root||document).querySelectorAll('[data-errdb]'),function(n){var h=errorDbHTML(n.getAttribute('data-errdb'),n.getAttribute('data-lang'));if(h){n.innerHTML=h;n.hidden=false;}});
}
/* a12-111 errdb-final: ERRDB_DONE - callbacks run once the table is read (the main page repaints its codes, views.boot) */
var ERRDB_DONE=[];
function errorDbLoad(){
  if(ERRDB_LOAD||typeof fetch!=='function')return ERRDB_LOAD;
  var url=typeof L!=='undefined'&&L.resource?L.resource('homensai-vpn/errdb.txt'):'/luci-static/resources/homensai-vpn/errdb.txt';
  ERRDB_LOAD=fetch(url).then(function(r){return r.ok?r.text():'';}).then(function(t){ERRDB=errorDbParse(t);errorDbFill();
    ERRDB_DONE.splice(0).forEach(function(fn){try{fn();}catch(e){}});},function(){});
  return ERRDB_LOAD;
}
/* a12-111 errdb-final (owner 01.12: the database «не загружается сразу в память ..., к ней обращаются по мере работы»): the page no
   longer reads errdb.txt at boot. The first time a former product code needs its database code / numeric code (info.js codeNum / codeDb)
   the table is read ONCE; until then and when it cannot be read (offline) the code is still shown, clickable, with its title from
   the page catalogue - only the numeric code waits. A failed read is not repeated (ERRDB_LOAD stays). Database / own codes never need it. */
function errorDbNeed(code){
  if(ERRDB||ERRDB_LOAD||typeof code!=='string'||!code||/^VPN-[A-Z]+-\d{3}$/.test(code))return;
  errorDbLoad();
}
function errorDbSlot(code,lang){
  errorDbLoad();var h=errorDbHTML(code,lang);
  return '<p class="small code-db" data-errdb="'+catalogueEscape(code)+'" data-lang="'+(lang==='en'?'en':'ru')+'"'+(h?'':' hidden')+'>'+h+'</p>';
}
/* a12-82 (owner 26.11, decision 26 (4)): every code the main page shows gets its numeric code once the file is read (the own VPN codes
   carry theirs in the page, OV_TITLES); the words stay in the optional module. a12-111 errdb-final: read on demand (errorDbNeed), not at boot. */
