/* Experiment page «Эксперимент» (2.1.0-alpha11; R8 alpha12: all 20 scientific methods, the unswitchable ones greyed with the reason): an optional module (exp<N>.js), fetched only when the page opens; the first
   screen carries only its loader (router/ui/exp_hook.js). The router runs the experiment (experiment_control.py); this module
   only reads rpc experiment, starts and stops. Golden grid (F1): status 38.2 % / results 61.8 %, charts 610 x 377 (φ),
   spacing from the Fibonacci tokens of fib-base.css. CSP: markup with classes only, no style attributes, no eval.
   ctx: t, esc, rpcCall, HV, toast, modal (the page's own helpers). Every advantage is "higher = better for the scientific
   arm": the charts draw it above (green, "лучше ↑") or below (red, "хуже ↓") the zero line, which is our settings. */
function expCreate(ctx){
var t=ctx.t,esc=ctx.esc;
var S={data:null,host:null,timer:null,busy:false,err:null,metric:null,
  form:{mode:'method',method:null,curve:0.5,duration:86400,report:3600,tg:false,tgp:21600}};
/* the section «Экспериментальные настройки» of this page (router/ui/experimental.js, same module) */
var XS=xsCreate(ctx,function(){return S.data;},function(){paint();});
var W=610,H=377,PL=55,PR=13,PT=21,PB=34;   /* golden chart: 610/377 = 1.618; paddings from the Fibonacci series */

function T(pair){return Array.isArray(pair)?t(pair[0],pair[1]):String(pair==null?'':pair);}
function num(x,d){if(x==null||!isFinite(x))return '—';var s=(Math.round(x*Math.pow(10,d||0))/Math.pow(10,d||0)).toFixed(d||0);return t(s.replace('.',','),s);}
function sign(x){return x>0?'+':x<0?'−':'±';}
function pct(x){return x==null||!isFinite(x)?'—':sign(Math.round(x))+num(Math.abs(x),0)+' %';}
function span(sec){sec=Math.max(0,Math.round(sec||0));var h=Math.floor(sec/3600),m=Math.floor(sec%3600/60);
  if(h>=48)return Math.floor(h/24)+' '+t('сут','d')+' '+(h%24)+' '+t('ч','h');return h+' '+t('ч','h')+' '+(m<10?'0':'')+m+' '+t('мин','min');}
function hours(h){if(h==null)return '—';return h<48?'≈ '+num(h,h<10?1:0)+' '+t('ч','h'):'≈ '+num(h/24,0)+' '+t('сут','days')+' ('+num(h,0)+' '+t('ч','h')+')';}
function when(ts){try{return new Date(ts*1000).toLocaleString(t('ru-RU','en-GB'),{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});}catch(e){return String(ts);}}
function cat(){return (S.data||{}).catalogue||{methods:[],metrics:{},curve:[]};}
function methodOf(id){return cat().methods.filter(function(m){return m.id===id;})[0]||null;}
function metricTitle(k){var m=cat().metrics[k];return m?T(m.title):k;}
function ex(){return (S.data||{}).experiment;}
function active(){var e=ex();return !!e&&(e.status==='running'||e.status==='paused'||e.status==='stopping');}
function nowSec(){return Date.now()/1000;}
var STATE_TXT={'tested-worse':['проверен: хуже','tested: worse','bad'],'tested-better':['проверен: лучше','tested: better','ok'],
  'tested-same':['проверен: так же','tested: the same','acc'],'not-tested':['не проверен','not tested','warn']};
var VERDICT={better:['лучше наших настроек','better than our settings','ok'],worse:['хуже наших настроек','worse than our settings','bad'],
  same:['так же, как наши настройки','the same as our settings','acc'],inconclusive:['данных недостаточно для вывода','not enough data for a conclusion','warn']};
var REC={experimental:['оставить экспериментальные настройки','keep the experimental settings'],standard:['оставить стандартные настройки','keep the standard settings'],wait:['данных пока недостаточно','not enough data yet']};

/* ---------------- charts (inline SVG, classes only) ---------------- */
function scale(lo,hi){var m=Math.max(10,Math.abs(lo),Math.abs(hi));var step=m<=20?5:m<=50?10:m<=100?25:50;return Math.ceil(m/step)*step;}
function advChart(rows,key){
  var pts=rows.map(function(r,i){var v=(r.m||{})[key];return v&&v[0]!=null?{i:i,t:r.t,a:v[0],lo:v[1],hi:v[2]}:null;}).filter(Boolean);
  if(!pts.length)return '<p class="mute small">'+t('Точек пока нет: первая появится после первого периода отчёта.','No points yet: the first one appears after the first reporting period.')+'</p>';
  var lo=Math.min.apply(null,pts.map(function(p){return p.lo!=null?p.lo:p.a;})),hi=Math.max.apply(null,pts.map(function(p){return p.hi!=null?p.hi:p.a;}));
  var M=scale(lo,hi),n=Math.max(rows.length,2),iw=W-PL-PR,ih=H-PT-PB;
  var x=function(i){return PL+(rows.length<2?iw/2:i*iw/(n-1));},y=function(v){v=Math.max(-M,Math.min(M,v));return PT+(M-v)/(2*M)*ih;};
  var z=y(0),band='',pre='';
  var withCi=pts.filter(function(p){return p.lo!=null&&p.hi!=null;});
  if(withCi.length>1)band='<polygon class="ex-band" points="'+withCi.map(function(p){return x(p.i).toFixed(1)+','+y(p.hi).toFixed(1);}).concat(withCi.slice().reverse().map(function(p){return x(p.i).toFixed(1)+','+y(p.lo).toFixed(1);})).join(' ')+'"/>';
  var ci=withCi.map(function(p){return '<line class="ex-ci" x1="'+x(p.i).toFixed(1)+'" x2="'+x(p.i).toFixed(1)+'" y1="'+y(p.hi).toFixed(1)+'" y2="'+y(p.lo).toFixed(1)+'"/>';}).join('');
  var line=pts.length>1?'<polyline class="ex-adv" points="'+pts.map(function(p){return x(p.i).toFixed(1)+','+y(p.a).toFixed(1);}).join(' ')+'"/>':'';
  var dots=pts.map(function(p){return '<circle class="ex-pt '+(p.a>=0?'up':'dn')+'" cx="'+x(p.i).toFixed(1)+'" cy="'+y(p.a).toFixed(1)+'" r="5"><title>'+esc(when(p.t)+': '+pct(p.a)+(p.lo!=null?' ['+pct(p.lo)+' … '+pct(p.hi)+']':''))+'</title></circle>';}).join('');
  var grid=[M,M/2,0,-M/2,-M].map(function(v){return '<line class="axis" x1="'+PL+'" x2="'+(W-PR)+'" y1="'+y(v).toFixed(1)+'" y2="'+y(v).toFixed(1)+'"/><text x="'+(PL-5)+'" y="'+(y(v)+4).toFixed(1)+'" text-anchor="end">'+(v>0?'+':'')+num(v,0)+'</text>';}).join('');
  var lab=rows.length?[0,rows.length-1].filter(function(v,i,a){return a.indexOf(v)===i;}).map(function(i){return '<text x="'+x(i).toFixed(1)+'" y="'+(H-8)+'" text-anchor="'+(i?'end':'start')+'">'+esc(when(rows[i].t))+'</text>';}).join(''):'';
  return '<svg class="chart ex-chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+esc(t('Преимущество научного метода над нашими настройками, %: выше нуля — лучше, ниже — хуже','Advantage of the scientific method over our settings, %: above zero is better, below is worse'))+'">'+
    '<rect class="ex-up" x="'+PL+'" y="'+PT+'" width="'+iw+'" height="'+(z-PT).toFixed(1)+'"/><rect class="ex-down" x="'+PL+'" y="'+z.toFixed(1)+'" width="'+iw+'" height="'+(PT+ih-z).toFixed(1)+'"/>'+
    grid+band+ci+'<line class="ex-zero" x1="'+PL+'" x2="'+(W-PR)+'" y1="'+z.toFixed(1)+'" y2="'+z.toFixed(1)+'"/>'+line+dots+lab+
    '<text class="ex-dir up" x="'+(PL+8)+'" y="'+(PT+16)+'">'+t('лучше ↑','better ↑')+'</text><text class="ex-dir dn" x="'+(PL+8)+'" y="'+(PT+ih-8)+'">'+t('хуже ↓','worse ↓')+'</text>'+
    '<text class="ex-dir" x="'+(W-PR-8)+'" y="'+(z-6).toFixed(1)+'" text-anchor="end">'+t('0 = наши настройки','0 = our settings')+'</text></svg>';
}
function rawChart(rows,key){
  var pts=rows.map(function(r,i){var v=(r.m||{})[key];return v&&(v[3]!=null||v[4]!=null)?{i:i,o:v[3],s:v[4]}:null;}).filter(Boolean);
  if(!pts.length)return '';
  var max=Math.max.apply(null,pts.map(function(p){return Math.max(p.o||0,p.s||0);}).concat([1e-9]))*1.1,n=Math.max(rows.length,2),iw=W-PL-PR,ih=H-PT-PB;
  var x=function(i){return PL+(rows.length<2?iw/2:i*iw/(n-1));},y=function(v){return PT+ih-(v/max)*ih;};
  var series=function(k,cls){var p=pts.filter(function(q){return q[k]!=null;});return (p.length>1?'<polyline class="'+cls+'" points="'+p.map(function(q){return x(q.i).toFixed(1)+','+y(q[k]).toFixed(1);}).join(' ')+'"/>':'')+p.map(function(q){return '<circle class="'+cls+' pt" cx="'+x(q.i).toFixed(1)+'" cy="'+y(q[k]).toFixed(1)+'" r="3"/>';}).join('');};
  var grid=[0,max/2,max].map(function(v){return '<line class="axis" x1="'+PL+'" x2="'+(W-PR)+'" y1="'+y(v).toFixed(1)+'" y2="'+y(v).toFixed(1)+'"/><text x="'+(PL-5)+'" y="'+(y(v)+4).toFixed(1)+'" text-anchor="end">'+num(v,v<10?1:0)+'</text>';}).join('');
  var unit=cat().metrics[key]?T(cat().metrics[key].unit):'';
  return '<svg class="chart ex-chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+esc(metricTitle(key)+', '+unit+': '+t('наши настройки и научный метод за те же периоды','our settings and the scientific method over the same periods'))+'">'+grid+series('o','ex-o')+series('s','ex-s')+'</svg>'+
    '<div class="legend"><span><i class="ex-lo"></i>'+t('наши настройки','our settings')+'</span><span><i class="ex-ls"></i>'+t('научный метод','scientific method')+'</span><span>'+esc(unit)+'</span></div>';
}

/* ---------------- texts ---------------- */
function summary(r){
  if(!r||r.adv==null)return t('Данных пока нет.','No data yet.');
  var dir=r.adv>=0?t('лучше','better'):t('хуже','worse'),arrow=r.adv>=0?'↑':'↓';
  return arrow+' '+t('сейчас на ','now ')+num(Math.abs(r.adv),0)+' % '+dir+(r.lo!=null?' ['+pct(r.lo)+' … '+pct(r.hi)+']':'');
}
function stopText(e,now){var el=Math.min(now,e.ends)-e.started,left=Math.max(0,e.ends-now);
  return t('Вы уверены, что хотите прервать эксперимент? Прошло ','Are you sure you want to stop the experiment? Elapsed ')+span(el)+t(', осталось ',', remaining ')+span(left)+'.';}
function lampOf(e){if(!e)return 'n';if(e.end_code||e.status==='failed')return 'r';if(e.status==='running'||e.status==='paused'||e.status==='stopping')return 'y';return e.status==='completed'?'g':'n';}
function statusWord(e){if(!e)return t('Эксперимент не идёт','No experiment is running');
  return {running:t('Эксперимент идёт','Experiment running'),paused:t('Пауза','Paused'),completed:t('Эксперимент завершён','Experiment finished'),
    stopping:t('Останавливается: настройки возвращаются','Stopping: the settings are being put back'),interrupted:t('Эксперимент прерван — результат частичный','Experiment stopped — partial result'),failed:t('Эксперимент не удался','Experiment failed')}[e.status]||e.status;}
function nameOf(e){if(e.spec&&e.spec.curve!=null)return t('Научная кривая, положение ','Science curve, position ')+num(e.spec.curve,2);var m=methodOf(e.spec&&e.spec.method);return m?T(m.title):(e.spec&&e.spec.method||'—');}
function designText(d){return d==='shadow'?t('тень: научный детектор считает решения на тех же пробах, ничего не переключая — без риска','shadow: the scientific detector decides on the same probes without switching anything — no risk'):
  t('чередование: периоды «наши настройки» и «научный метод» в случайном порядке, с паузой-промывкой после каждой смены','crossover: periods "our settings" and "scientific method" in random order, with a washout after every change');}
function valueText(v){return v===true?t('вкл.','on'):v===false?t('выкл.','off'):v==null?'—':String(v);}

/* ---------------- views ---------------- */
function statusCard(){
  var e=ex(),now=nowSec(),h='<section class="card hero ex-status" data-o="1"><div class="hline"><i class="lamp l '+lampOf(e)+'"></i><h2>'+statusWord(e)+'</h2></div>';
  if(!e)return h+'<p class="small">'+t('Выберите метод или положение научной кривой, длительность и нажмите «Запустить эксперимент». Роутер сам сравнит научный метод с вашими настройками и покажет, лучше он или хуже.','Choose a method or a science-curve position, a duration and press "Start experiment". The router compares the scientific method with your settings and shows whether it is better or worse.')+'</p>'+
    '<p class="small mute">'+t('Auto не включается экспериментом. Если для смены настройки Auto нужно остановить, роутер остановит его и включит снова, только если он был включён. После эксперимента или «Остановить» ваши настройки возвращаются точно.','The experiment never turns Auto on. When a setting needs Auto stopped, the router stops it and starts it again only if it was on. After the experiment or "Stop" your settings come back exactly.')+'</p></section>';
  var el=Math.min(now,e.ends)-e.started,left=Math.max(0,e.ends-now),run=active();
  h+='<p class="ex-name"><b>'+esc(nameOf(e))+'</b></p><dl class="ex-dl">'+
    '<dt>'+t('Начат','Started')+'</dt><dd>'+esc(when(e.started))+'</dd>'+
    '<dt>'+t('Прошло','Elapsed')+'</dt><dd data-ex="elapsed">'+span(run?el:(e.ended||now)-e.started)+'</dd>'+
    (run?'<dt>'+t('Осталось (оценка)','Remaining (estimate)')+'</dt><dd data-ex="left">'+span(left)+'</dd>':'<dt>'+t('Окончен','Ended')+'</dt><dd>'+esc(when(e.ended||now))+'</dd>')+
    '<dt>'+t('Схема','Design')+'</dt><dd>'+designText(e.design)+'</dd>'+
    (e.design!=='shadow'&&run?'<dt>'+t('Сейчас','Now')+'</dt><dd>'+(e.arm==='s'?t('период научного метода','scientific method period'):e.arm==='o'?t('период наших настроек','our settings period'):t('ожидание спокойного момента','waiting for a calm moment'))+'</dd>':'')+
    '</dl><progress class="ex-prog" max="'+Math.round(e.duration)+'" value="'+Math.round(Math.min(e.duration,run?el:e.duration))+'" aria-label="'+t('Ход эксперимента','Experiment progress')+'"></progress>';
  var notes=(e.notes||[]).filter(function(c){return /^[A-Z][A-Z0-9_-]+$/.test(c);});
  if(e.end_code)h+='<p class="small ex-bad" role="alert">'+t('Настройки не удалось вернуть автоматически: ','The settings could not be put back automatically: ')+'<a class="code" href="#" data-act="code" data-code="'+esc(e.end_code)+'">'+esc(e.end_code)+'</a></p>';
  if(notes.length)h+='<p class="small mute">'+t('Отметки: ','Notes: ')+notes.map(function(c){return '<a class="code" href="#" data-act="code" data-code="'+esc(c)+'">'+esc(c)+'</a>';}).join(' ')+'</p>';
  if((e.gaps||[]).length)h+='<p class="small mute">'+t('Пропуски данных (монитор не отвечал или роутер перезагружался): ','Data gaps (monitor silent or router rebooted): ')+e.gaps.length+'</p>';
  if(e.telegram)h+='<p class="small mute">Telegram: '+t('каждые ','every ')+span(e.telegram)+(e.telegram_code?' · <a class="code" href="#" data-act="code" data-code="'+esc(e.telegram_code)+'">'+esc(e.telegram_code)+'</a>':'')+'</p>';
  if(run&&e.status!=='stopping')h+='<button class="btn" data-ex-act="stop">'+t('Остановить эксперимент','Stop experiment')+'</button>';
  else if(!run)h+='<button class="btn sm ghost" data-ex-act="new">'+t('Новый эксперимент','New experiment')+'</button>';
  return h+'</section>';
}
/* the science card of a catalogue method (owner rule 08.11.2026): plain name, science, short description, what the experiment
   changes; the code id small and grey. The cards live in XS_DATA.cards (experiment_methods.json -> experimental_settings). */
function sciCard(m){
  var c=xsExpCard(m.id);if(!c)return '';
  var set=m.settings&&typeof m.settings==='object'?Object.keys(m.settings).map(function(k){return k+' → '+String(m.settings[k]);}).join(', '):'';
  return '<div class="small"><b>'+t('Метод: ','Method: ')+esc(T([c.name.ru,c.name.en]))+'</b></div><div class="tiny mute">'+t('Наука: ','Science: ')+esc(T([c.science.ru,c.science.en]))+'</div>'+
    '<div class="small">'+esc(T([c.what.ru,c.what.en]))+'</div>'+(m.available===false?offHTML(m.unavailable):'<div class="tiny">'+t('Что меняет: ','What it changes: ')+
    (set?esc(set)+t(' (в периоды научного метода; после опыта ваши настройки возвращаются)',' (in the scientific-method periods; after the experiment your settings come back)'):t('на роутере ничего: метод считается в тени рядом с вашими настройками','nothing on the router: the method is computed in the shadow next to your settings'))+
    ' · <code class="mute">'+esc(m.id)+'</code></div>')+(m.available!==false&&m.note?noteHTML(m.note):'');
}
/* R8: a method the router cannot switch (no product setting) or that needs the owner's own typed consent first (turbo):
   shown greyed with the router's reason and code, never startable from here */
function codeLink(c){return (ctx.codeFull&&ctx.codeFull(c))||'<a class="code" href="#" data-act="code" data-code="'+esc(c)+'">'+esc(c)+'</a>';}  // a12-108: + numeric code
function offHTML(u){u=u||{};return '<p class="tiny ex-warn" role="note">'+esc(T(u.why||['Недоступно на этом роутере.','Not available on this router.']))+' '+codeLink(u.code||'EXPERIMENT-NOT-SWITCHABLE')+'</p>';}
function noteHTML(c){return '<div class="tiny mute">'+t('Сейчас запуск будет отклонён: ','A start would be refused now: ')+codeLink(c)+'</div>';}
function canRun(m){return !!m&&m.available!==false;}
function methodsHTML(){
  var f=S.form;
  return '<div class="ex-tw"><table class="tbl ex-methods"><thead><tr><th></th><th>'+t('Метод','Method')+'</th><th>'+t('Состояние','State')+'</th><th>'+t('Нужно времени','Time needed')+'</th></tr></thead><tbody>'+
    cat().methods.map(function(m){var st=STATE_TXT[m.state]||STATE_TXT['not-tested'];
      return '<tr'+(canRun(m)?'':' class="mute" aria-disabled="true"')+'><td><input type="radio" name="ex-m" id="ex-m-'+esc(m.id)+'" data-ex-set="method" value="'+esc(m.id)+'"'+(f.method===m.id?' checked':'')+(canRun(m)?'':' disabled')+'></td>'+
      '<td><label for="ex-m-'+esc(m.id)+'"><b>'+esc(T(m.title))+'</b></label>'+sciCard(m)+'<div class="small mute">'+esc(T(m.what))+'</div><div class="tiny mute">'+(m.design==='shadow'?t('тень, без риска','shadow, no risk'):t('чередование периодов','alternating periods'))+' · '+t('главная мера: ','primary measure: ')+esc(metricTitle(m.primary))+'</div></td>'+
      '<td><span class="chip '+st[2]+'">'+t(st[0],st[1])+'</span>'+(canRun(m)?'':'<div class="tiny">'+t('недоступен','not available')+'</div>')+'</td><td class="num">'+hours(m.needed&&m.needed.hours)+
      (m.state==='not-tested'?'<div class="tiny mute">'+t('можно проверить самому','you can test it yourself')+'</div>':'')+'</td></tr>';}).join('')+'</tbody></table></div>'+
    '<p class="tiny mute">'+t('Время — расчёт мощности: эффект, который стоит заметить, частоты событий ','Time is a power calculation: the effect worth detecting, event rates ')+((cat().baseline||{}).source==='router'?t('по журналу этого роутера','from this router\'s journal'):t('по допущениям симуляции (журнал роутера ещё короткий)','from simulation assumptions (the router journal is still short)'))+', α = '+num(cat().alpha,2)+', '+t('мощность ','power ')+num(cat().power,1)+'.</p>';
}
function curveRow(){var rows=cat().curve||[],i=Math.round(S.form.curve*(rows.length-1));return rows[Math.max(0,Math.min(rows.length-1,i))]||{t:0,values:{},methods:[],ours:{}};}
function curveHTML(){
  var r=curveRow(),keys=Object.keys(r.values||{});
  return '<div class="f"><label for="ex-curve">'+t('Научная кривая','Science curve')+': <b data-ex="curve-t">'+num(r.t,2)+'</b></label>'+
    '<input type="range" id="ex-curve" min="0" max="1" step="0.05" value="'+r.t+'" data-ex-set="curve" class="ex-range">'+
    '<div class="row sb tiny mute"><span>0 · '+t('ваши настройки','your settings')+'</span><span>1 · '+t('все непроверенные методы','all untested methods')+'</span></div></div>'+
    '<div data-ex="curve-vec">'+curveVec(r,keys)+'</div>'+
    '<p class="small ex-note">'+t('Связка: одна кривая включает несколько методов сразу. Результат покажет, лучше ли вся связка, но не скажет, какой метод дал эффект — для этого после эксперимента запустите их по одному.','A bundle: one curve turns on several methods at once. The result shows whether the whole bundle is better, but not which method caused the effect — for that, run them one at a time afterwards.')+'</p>'+
    '<details class="more"><summary>'+t('Формула кривой','Curve formula')+'</summary><p class="small">'+esc(cat().curve_about||'')+'</p></details>';
}
function curveVec(r,keys){
  if(!keys.length)return '<p class="small mute">'+t('В положении 0 ничего не меняется. Сдвиньте ползунок.','Position 0 changes nothing. Move the slider.')+'</p>';
  return '<div class="ex-tw"><table class="tbl ex-vec"><thead><tr><th>'+t('Параметр','Parameter')+'</th><th>'+t('Ваше значение','Your value')+'</th><th>'+t('На кривой','On the curve')+'</th></tr></thead><tbody>'+
    keys.map(function(k){return '<tr><td class="mono">'+esc(k)+'</td><td>'+esc(valueText((r.ours||{})[k]))+'</td><td><b>'+esc(valueText(r.values[k]))+'</b></td></tr>';}).join('')+'</tbody></table></div>';
}
function optionList(values,cur,label){return values.map(function(v){return '<option value="'+v+'"'+(v===cur?' selected':'')+'>'+label(v)+'</option>';}).join('');}
function durLabel(v){return v<86400?t('1 час','1 hour'):v===86400?t('1 сутки','1 day'):(v/86400)+' '+t('суток','days');}
function repLabel(v){return v===3600?t('каждый час','every hour'):v===21600?t('каждые 6 часов','every 6 hours'):t('каждые сутки','every day');}
function formCard(){
  var f=S.form,c=cat(),design=f.mode==='curve'?'crossover':((methodOf(f.method)||{}).design||'shadow');
  var blockers=((S.data||{}).blockers||{})[design==='shadow'?'shadow':'live']||[];
  var m=methodOf(f.method),need=f.mode==='method'&&m&&m.needed?m.needed.hours:null,ready=f.mode==='curve'?f.curve>0:canRun(m);
  return '<section class="card ex-form" data-o="2"><h2>'+t('Новый эксперимент','New experiment')+'</h2>'+
    '<div class="filters" role="group" aria-label="'+t('Что проверять','What to test')+'">'+[['method',t('Один метод','One method')],['curve',t('Научная кривая','Science curve')]].map(function(x){return '<button data-ex-act="mode" data-v="'+x[0]+'" aria-pressed="'+(f.mode===x[0])+'">'+x[1]+'</button>';}).join('')+'</div>'+
    (f.mode==='curve'?curveHTML():methodsHTML())+
    '<div class="ex-grid"><div class="f"><label for="ex-dur">'+t('Длительность','Duration')+'</label><select id="ex-dur" data-ex-set="duration">'+optionList(c.durations||[],f.duration,durLabel)+'</select></div>'+
    '<div class="f"><label for="ex-rep">'+t('Период отчёта (точка на графике)','Reporting period (a chart point)')+'</label><select id="ex-rep" data-ex-set="report">'+optionList((c.reports||[]).filter(function(v){return v<=f.duration;}),f.report,repLabel)+'</select></div></div>'+
    '<div class="f"><label><input type="checkbox" data-ex-set="tg"'+(f.tg?' checked':'')+'> '+t('Отправлять результаты эксперимента в Telegram','Send the experiment results to Telegram')+'</label>'+
    (f.tg?'<select data-ex-set="tgp" aria-label="'+t('Период отправки','Sending period')+'">'+optionList((c.telegram||[]).filter(function(v){return v>0;}),f.tgp,repLabel)+'</select>':'')+
    '<div class="h">'+t('Плюс итоговое сообщение в конце или при остановке. Только числа и коды, без секретов; нужен настроенный Telegram.','Plus a final message at the end or on stop. Numbers and codes only, no secrets; Telegram must be set up.')+'</div></div>'+
    (need&&need*3600>f.duration?'<p class="small ex-warn">'+t('Для уверенного вывода нужно ','A confident conclusion needs ')+hours(need)+t(' — за выбранное время результат, вероятно, будет «данных недостаточно».',' — within the chosen time the result will probably be "not enough data".')+'</p>':'')+
    (blockers.length?'<p class="small ex-bad" role="alert">'+t('Сейчас запуск невозможен: ','A start is not possible now: ')+blockers.map(function(c){return '<a class="code" href="#" data-act="code" data-code="'+esc(c)+'">'+esc(c)+'</a>';}).join(' ')+'</p>':'')+
    (S.err?'<p class="small ex-bad" role="alert">'+t('Роутер отказал: ','The router refused: ')+'<a class="code" href="#" data-act="code" data-code="'+esc(S.err)+'">'+esc(S.err)+'</a></p>':'')+
    '<button class="btn pri" data-ex-act="start"'+(!ready||blockers.length||S.busy?' disabled':'')+'>'+t('Запустить эксперимент','Start experiment')+'</button></section>';
}
function resultsCard(){
  var e=ex(),rep=(S.data||{}).report;if(!e||!rep)return '';
  var order=rep.order||[],key=S.metric&&order.indexOf(S.metric)>=0?S.metric:rep.primary,r=(rep.metrics||{})[key],pr=(rep.metrics||{})[rep.primary];
  var v=VERDICT[rep.verdict]||VERDICT.inconclusive,final=!rep.provisional;
  var h='<section class="card ex-res" data-o="2"><h2>'+t('Результаты','Results')+(final?'':' <span class="chip">'+t('предварительно','provisional')+'</span>')+'</h2>'+
    '<p class="ex-sum '+(pr&&pr.adv!=null?(pr.adv>=0?'up':'dn'):'')+'" aria-live="polite"><b>'+esc(metricTitle(rep.primary))+':</b> '+esc(summary(pr))+'</p>'+
    (final?'<p><span class="chip '+v[2]+'">'+t(v[0],v[1])+'</span>'+(e.status==='interrupted'?' <span class="chip warn">'+t('прерван досрочно — вывод по неполным данным','stopped early — conclusion from partial data')+'</span>':'')+'</p>':
      '<p class="small mute">'+t('Решение — только в конце: промежуточные числа меняются, ранняя остановка по ним завышает уверенность.','The decision comes at the end: interim numbers move, stopping on them overstates confidence.')+'</p>')+
    '<p class="small">'+t('Рекомендация: ','Recommendation: ')+'<b>'+t.apply(null,REC[rep.recommend]||REC.wait)+'</b> <span class="tiny mute">('+t('экспериментальные — только если весь интервал выше 0; стандартные — если весь ниже 0','experimental only if the whole interval is above 0; standard if the whole interval is below 0')+')</span></p>'+
    (e.inverted?'<p class="small">'+t('Ваша настройка уже совпадала с методом, поэтому «научный» вариант здесь — обратное значение: ','Your setting already equalled the method, so the «scientific» arm here is the inverse value: ')+'<code>'+esc(JSON.stringify(e.science||{}))+'</code></p>':'')+
    '<div class="filters" role="tablist" aria-label="'+t('Мера','Measure')+'">'+order.map(function(k){return '<button data-ex-act="metric" data-v="'+esc(k)+'" aria-pressed="'+(k===key)+'">'+esc(metricTitle(k))+(k===rep.primary?' ★':'')+'</button>';}).join('')+'</div>'+
    '<h3>'+t('Преимущество над нашими настройками, % (выше — лучше)','Advantage over our settings, % (higher is better)')+'</h3>'+advChart(rep.buckets||[],key)+
    '<p class="small">'+esc(metricTitle(key))+': '+esc(summary(r))+'</p>'+
    '<h3>'+t('Наши настройки и научный метод за те же периоды','Our settings and the scientific method over the same periods')+'</h3>'+rawChart(rep.buckets||[],key)+
    tableHTML(rep)+(e.spec&&e.spec.curve!=null?splitHTML(e):'')+extraHTML(e)+'</section>';
  return h;
}
/* a12-71: a shadow experiment with several detector methods - every extra method has its own report (same probes) */
function extraHTML(e){
  var reps=(S.data||{}).reports,ids=(e.methods||[]).slice(1);if(!reps||typeof reps!=='object'||!ids.length)return '';
  return '<h3>'+t('Другие детекторы этого эксперимента (те же пробы)','Other detectors of this experiment (the same probes)')+'</h3>'+
    ids.map(function(id){var r=reps[id];if(!r||!r.metrics)return '';var m=methodOf(id),v=VERDICT[r.verdict]||VERDICT.inconclusive;
      return '<div class="ex-extra" data-ex-method="'+esc(id)+'"><p class="small"><b>'+esc(m?T(m.title):id)+'</b> · '+esc(metricTitle(r.primary))+': '+esc(summary((r.metrics||{})[r.primary]))+
        (r.provisional?'':' <span class="chip '+v[2]+'">'+t(v[0],v[1])+'</span>')+'</p>'+tableHTML(r)+'</div>';}).join('');
}
function tableHTML(rep){
  return '<div class="ex-tw"><table class="tbl ex-tbl"><thead><tr><th>'+t('Мера','Measure')+'</th><th>'+t('Наши','Ours')+'</th><th>'+t('Научный','Scientific')+'</th><th>'+t('Преимущество','Advantage')+'</th><th>'+t('Интервал 95 %','95 % interval')+'</th><th>p</th></tr></thead><tbody>'+
    (rep.order||[]).map(function(k){var r=rep.metrics[k]||{},u=cat().metrics[k]?T(cat().metrics[k].unit):'';
      return '<tr><td>'+esc(metricTitle(k))+(k===rep.primary?' ★':'')+'</td><td class="num">'+num(r.ours,2)+' '+esc(u)+'</td><td class="num">'+num(r.science,2)+' '+esc(u)+'</td><td class="num '+(r.adv>0?'ex-up-t':r.adv<0?'ex-dn-t':'')+'">'+(r.adv>0?'↑ ':r.adv<0?'↓ ':'')+pct(r.adv)+'</td><td class="num">'+(r.lo!=null?pct(r.lo)+' … '+pct(r.hi):'—')+'</td><td class="num">'+(r.p!=null?num(r.p,3):'—')+(r.p_holm!=null?' <span class="tiny mute">(Holm '+num(r.p_holm,3)+')</span>':'')+'</td></tr>';}).join('')+
    '</tbody></table></div><p class="tiny mute">'+t('★ — главная мера, заданная до начала. Остальные проверены с поправкой Холма на множественные сравнения. Доли — в процентных пунктах.','★ — the primary measure, fixed before the start. The others are corrected for multiple comparisons (Holm). Shares are in percentage points.')+'</p>';
}
function splitHTML(e){
  return '<div class="ex-split"><p class="small ex-note">'+t('Это результат связки методов: он не говорит, какой из них дал эффект. Проверьте их по одному:','This is the result of a bundle: it does not tell which method caused the effect. Test them one at a time:')+'</p><div class="row">'+
    (e.methods||[]).map(function(id){var m=methodOf(id);return '<button class="btn sm" data-ex-act="split" data-v="'+esc(id)+'"'+(active()?' disabled':'')+'>'+esc(m?T(m.title):id)+'</button>';}).join('')+'</div></div>';
}
function pageHTML(){
  if(!S.data)return '<div class="panel-h"><h1 tabindex="-1">'+t('Эксперимент','Experiment')+'</h1></div>'+(S.err?'<p role="alert">'+esc(S.err)+' <button class="btn sm" data-ex-act="reload">'+t('Повторить','Retry')+'</button></p>':'<p role="status">'+t('Загрузка…','Loading…')+'</p>')+XS.html();
  var left=statusCard(),right=active()||(ex()&&!S.fresh)?resultsCard():formCard();
  return '<div class="panel-h"><h1 tabindex="-1">'+t('Эксперимент','Experiment')+'</h1><span class="small mute">'+t('сравнение научных методов с вашими настройками на этом роутере','scientific methods compared with your settings on this router')+'</span></div>'+
    '<div class="gold ex-page"><div class="gcol gl">'+left+'</div><div class="gcol gr">'+right+'</div></div>'+XS.html();
}

/* ---------------- actions ---------------- */
function paint(){if(S.host&&S.host.isConnected!==false)S.host.innerHTML=pageHTML();}
function load(){return ctx.rpcCall('experiment')().then(function(d){S.data=d&&d.catalogue?d:null;if(!S.data)S.err='EXPERIMENT-READ-FAILED';else if(S.err==='EXPERIMENT-READ-FAILED')S.err=null;
  if(S.data&&!S.form.method){var first=S.data.catalogue.methods.filter(function(m){return m.state==='not-tested'&&canRun(m);})[0]||S.data.catalogue.methods.filter(canRun)[0];S.form.method=first&&first.id;}
  paint();return d;},function(){S.err='EXPERIMENT-READ-FAILED';paint();});}
function startArgs(){var f=S.form,a={duration:f.duration,report:Math.min(f.report,f.duration),telegram:f.tg?f.tgp:0};if(f.mode==='curve')a.curve=f.curve;else a.method=f.method;return a;}
function start(){
  if(S.busy)return Promise.resolve();var m0=S.form.mode==='method'?methodOf(S.form.method):null;if(m0&&!canRun(m0)){S.err=(m0.unavailable||{}).code||'EXPERIMENT-NOT-SWITCHABLE';paint();return Promise.resolve();}
  S.busy=true;S.err=null;paint();var a=startArgs();
  return ctx.rpcCall('experiment_start',['method','curve','duration','report','telegram'])(a.method,a.curve,a.duration,a.report,a.telegram).then(function(r){
    S.busy=false;if(r&&r.started){S.fresh=false;ctx.toast(t('Эксперимент запущен. Его можно остановить в любой момент.','Experiment started. You can stop it at any time.'));}else S.err=(r&&r.code)||'EXPERIMENT-START-FAILED';return load();
  },function(){S.busy=false;S.err='EXPERIMENT-START-UNCONFIRMED';return load();});
}
function stop(){
  var e=ex();if(!e)return;
  ctx.modal({title:t('Остановить эксперимент?','Stop the experiment?'),body:'<p>'+esc(stopText(e,nowSec()))+'</p><p class="small mute">'+t('Ваши настройки вернутся точно. Все собранные данные сохранятся, результат будет показан как «прерван».','Your settings come back exactly. All collected data is kept; the result is shown as "stopped".')+'</p>',
    buttons:[{t:t('Продолжить эксперимент','Continue the experiment')},{t:t('Остановить','Stop'),cls:'danger',fn:function(){return confirmStop();}}]});
}
function confirmStop(){
  S.busy=true;return ctx.rpcCall('experiment_stop')().then(function(r){S.busy=false;
    if(r&&r.stopped)ctx.toast(r.pending?t('Эксперимент останавливается, ваши настройки возвращаются…','The experiment is stopping, your settings are being put back…'):r.restored?t('Эксперимент остановлен, настройки возвращены.','Experiment stopped, settings restored.'):t('Эксперимент остановлен, но настройки не вернулись: ','Experiment stopped, but the settings did not come back: ')+(r.code||''));
    else S.err=(r&&r.code)||'EXPERIMENT-STOP-FAILED';return load();},function(){S.busy=false;S.err='EXPERIMENT-STOP-UNCONFIRMED';return load();});
}
function onClick(ev){var a=ev.target.closest&&ev.target.closest('[data-ex-act]');if(!a||!S.host.contains(a))return;ev.preventDefault();if(a.disabled)return;var v=a.getAttribute('data-v');
  ({start:start,stop:stop,reload:load,mode:function(){S.form.mode=v;S.err=null;paint();},metric:function(){S.metric=v;paint();},
    new:function(){S.fresh=true;S.err=null;paint();},split:function(){S.fresh=true;S.form.mode='method';S.form.method=v;paint();}}[a.getAttribute('data-ex-act')]||function(){})();}
function onInput(ev){var el=ev.target,k=el.getAttribute&&el.getAttribute('data-ex-set');if(!k)return;var f=S.form;
  if(k==='method'){f.method=el.value;S.err=null;if(ev.type==='change')paint();return;}
  if(k==='curve'){f.curve=Number(el.value);var r=curveRow(),tv=S.host.querySelector('[data-ex="curve-t"]'),vec=S.host.querySelector('[data-ex="curve-vec"]');if(tv)tv.textContent=num(r.t,2);if(vec)vec.innerHTML=curveVec(r,Object.keys(r.values||{}));
    if(ev.type==='change')paint();return;}
  if(k==='tg'){f.tg=el.checked;paint();return;}
  if(ev.type!=='change')return;
  f[k]=Number(el.value);if(k==='duration'&&f.report>f.duration)f.report=3600;paint();}
function tick(){if(!S.host||S.host.isConnected===false){clearInterval(S.timer);S.timer=null;return;}
  if(typeof document!=='undefined'&&document.hidden)return;if(active())load();}
function mount(host){
  S.host=host;host.addEventListener('click',onClick);host.addEventListener('input',onInput);host.addEventListener('change',onInput);
  XS.mount(host);paint();load();if(!S.timer)S.timer=setInterval(tick,30000);
}
return {mount:mount,_test:{S:S,XS:XS,pageHTML:pageHTML,methodsHTML:methodsHTML,formCard:formCard,canRun:canRun,advChart:advChart,rawChart:rawChart,summary:summary,stopText:stopText,hours:hours,
  start:start,stop:stop,confirmStop:confirmStop,load:load,onClick:onClick,onInput:onInput,curveRow:curveRow,startArgs:startArgs,span:span}};
}
