/* «Экспериментальные настройки» / "Experimental settings" (owner rule 07.11.2026): a section of the Experiment page, in the same
   optional module exp<N>.js (router/build_sidebar_ui.py puts XS_DATA = experiment_methods.json -> experimental_settings in front
   of the module; that catalogue is the one source of truth). The main page carries only a link from Settings (xsLink).
   Per method: a two-way choice "ours" / "scientific" (the chosen one takes 61.8 %, HomenS.AI Style Fibonacci rule 3) and next
   to it what the simulator predicted and what the router measured (n, date, interval, agreement); a method linked to a
   catalogue experiment also shows that experiment's state and the hours it needs, read from rpc experiment (the Experiment
   page's own data, getData()). Each method is a golden-grid row (.gold: 38.2 % state and choice / 61.8 % numbers, F1).
   Rejected methods are greyed with the reason and no choice; proven ones point to the normal settings.
   Saving uses the product's own RPCs with their router-side guards: setup_recovery (Auto off), setup_detector (Auto off only for
   its stop options), setup_response, advisor_settings; the calls that need Auto off go first, so a CONFIG-STOP-AUTO-FIRST
   refusal writes nothing and the page explains how to stop Auto. Nothing here starts Auto or accepts the terms.
   ctx: t, esc, rpcCall, toast, modal (the page's helpers, as for the Experiment page). CSP: classes only, no style attributes. */
var XP_ARMS=['ours','scientific'];
var XP_UNIT_RU={'':'',s:'с',min:'мин','%':'%','/day':'/сут','/h':'/ч','s/day':'с/сут','J/day':'J/сут','/channel-day':'/канал·сут',processes:'процессов',switches:'переключений'};
var XP_INTERVAL={wilson95:['Wilson 95 %','Вильсон 95 %'],poisson95:['Poisson 95 %','Пуассон 95 %'],'median-order95':['median 95 %','медиана 95 %'],range:['min–max','мин–макс'],ci95:['95 % CI','95 % ДИ'],sd:['±SD','±СО'],reported:['as reported','как в отчёте']};
var XP_AGREE={agree:['ok','agrees','совпало'],disagree:['bad','disagrees','не совпало'],partial:['warn','partly agrees','совпало частично'],pending:['','router: pending','роутер: ожидается'],'n/a':['','not comparable','не сравнимо']};
var XP_STATUS={experimental:['warn','experimental','эксперимент'],proven:['ok','proven','доказан'],rejected:['bad','rejected','отвергнут']};
var XP_STATE={'tested-worse':['bad','tested: worse','проверен: хуже'],'tested-better':['ok','tested: better','проверен: лучше'],'tested-same':['','tested: the same','проверен: так же'],'not-tested':['','not tested yet','пока не проверен']};
var XP_RPC_ARGS={failure_model:'failure_model',recovery_primary_stable:'primary_stable',recovery_rescue_stable:'rescue_stable',recovery_return_policy:'return_policy',recovery_flap_model:'flap_model',slider_fast:'fast',advisor_mode:'mode'};
/* the stored recovery rules setup_recovery needs (its 7 required fields), with the inventory defaults (recovery_settings.DEFAULTS) */
var XP_REC_BASE={failures:['recovery_failures',3],successes:['recovery_successes',2],cooldown:['recovery_cooldown',60],min_dwell:['recovery_min_dwell',60],
  return_policy:['recovery_return_policy','hold_reserve'],primary_successes:['recovery_primary_successes',2],primary_stable:['recovery_primary_stable',120],priority_member:['recovery_priority_member','primary']};
/* a science card of XS_DATA.cards by its id (also used by the Experiment page for its catalogue methods) */
function xsCard(id){return (XS_DATA.cards||[]).filter(function(c){return c.id===id;})[0]||null;}
function xsExpCard(eid){return (XS_DATA.cards||[]).filter(function(c){return (c.experiments||[]).indexOf(eid)>=0;})[0]||null;}
function xsCreate(ctx,getData,repaint){
  var t=ctx.t,esc=ctx.esc,D=XS_DATA,X={ed:{},inv:null,err:null,busy:false,open:true,fold:false,host:null};
  function L(o){return o?t(o.ru,o.en):'';}
  function S(){return X.inv||{};}
  /* an experiment of the Experiment page is running/paused/stopping: the settings must not change under it */
  function busyExp(){var d=getData(),e=d&&d.experiment;return !!e&&(e.status==='running'||e.status==='paused'||e.status==='stopping');}
  function opts(m){return Object.keys(m.arms.ours.value);}
  function togglable(m){return m.status==='experimental'&&m.save.rpc!=='none'&&opts(m).length>0;}
  /* the arm the router runs now: 'ours' / 'scientific', '' unknown, or the other stored value */
  function cur(m){
    var s=S(),ks=opts(m);if(!ks.length||!X.inv)return '';
    for(var i=0;i<2;i++){var a=XP_ARMS[i];if(ks.every(function(k){return s[k]===m.arms[a].value[k];}))return a;}
    return ks.some(function(k){return s[k]===undefined||s[k]===null;})?'':ks.map(function(k){return String(s[k]);}).join(', ');
  }
  function sel(m){return Object.prototype.hasOwnProperty.call(X.ed,m.id)?X.ed[m.id]:cur(m);}
  function changed(){return D.methods.filter(function(m){return togglable(m)&&Object.prototype.hasOwnProperty.call(X.ed,m.id)&&X.ed[m.id]!==cur(m);});}
  function fmt(x){if(x===null||x===undefined)return '—';var s=Math.abs(x)>=100&&x%1===0?String(x):String(Math.round(x*100)/100);if(s.charAt(0)==='-')s='−'+s.slice(1);return t(s.replace('.',','),s);}
  function unit(u){return u?' '+t(XP_UNIT_RU[u]===undefined?u:XP_UNIT_RU[u],u):'';}
  function meas(x,u){if(!x)return '—';var o=x.value!==null&&x.value!==undefined?fmt(x.value)+unit(u):'';
    if(x.ci)o+=' ['+fmt(x.ci[0])+'–'+fmt(x.ci[1])+', '+t(XP_INTERVAL[x.interval][1],XP_INTERVAL[x.interval][0])+']';
    if(x.n)o+=' n='+x.n;if(x.text)o+=(o?' · ':'')+L(x.text);return o;}
  function chip(cls,txt){return '<span class="chip'+(cls?' '+cls:'')+'">'+esc(txt)+'</span>';}
  function arms(src,u){return t('наш ','ours ')+esc(meas(src.ours,u))+'; '+t('научный ','scientific ')+esc(meas(src.scientific,u));}
  function hours(h){if(h==null||!isFinite(h))return '—';return h<48?'≈ '+fmt(Math.round(h*10)/10)+' '+t('ч','h'):'≈ '+fmt(Math.round(h/24))+' '+t('сут','days')+' ('+fmt(Math.round(h))+' '+t('ч','h')+')';}
  function metric(x){
    var r=x.router,run=r&&D.runs[r.run],a=XP_AGREE[x.agreement];
    return '<li><b>'+esc(L(x.label))+'</b><br>'+t('Симуляция предсказала: ','Simulation predicted: ')+arms(x.simulation,x.unit)+' <span class="mute">('+esc(L(x.simulation.scenario))+')</span><br>'+
      (r?t('На роутере измерили: ','On the router we measured: ')+arms(r,x.unit)+' <span class="mute">('+esc(run.router+' '+run.version+', '+run.date+(run.kind==='trace-replay'?t(', переигрывание реальных данных',', replay of real data'):''))+')</span>':t('На роутере: замеров пока нет','On the router: no measurement yet'))+
      ' '+chip(a[0],t(a[2],a[1]))+'</li>';
  }
  /* the linked on-router experiment of the catalogue: its state and the hours it needs (rpc experiment) */
  function linked(m){
    if(!m.experiment)return '';
    var d=getData(),e=d&&d.catalogue?d.catalogue.methods.filter(function(x){return x.id===m.experiment;})[0]:null,st=XP_STATE[e?e.state:'']||null;
    return '<p class="tiny">'+t('Опыт на этом роутере: ','Experiment on this router: ')+(e?esc(Array.isArray(e.title)?t(e.title[0],e.title[1]):String(e.title))+' · '+chip(st?st[0]:'',st?t(st[2],st[1]):String(e.state))+
      (e.needed&&e.needed.hours!=null?' · '+t('нужно ','needs ')+esc(hours(e.needed.hours))+(e.needed.source==='prior'?t(' (по априорным частотам)',' (from prior rates)'):''):''):t('нет данных','no data'))+
      ' · '+t('проверяется вариант «','tests the arm "')+(m.experiment_arm==='ours'?t('наш','ours'):t('научный','scientific'))+t('» против ваших настроек','" against your settings')+'</p>';
  }
  function choice(m){
    var c=cur(m),v=sel(m),dflt=m.default_arm;
    if(m.status!=='experimental')return '<p class="small">'+esc(L(m.status_note))+'</p>';
    var now=c==='ours'||c==='scientific'?L(m.arms[c].label):c?t('другое значение: ','another value: ')+c:t('нет данных','no data');
    if(!togglable(m))return '<p class="small">'+t('Сейчас: ','Now: ')+esc(now)+'</p><p class="tiny mute">'+t('Меняется здесь: ','Changed here: ')+esc(L(m.save.where))+'</p>';
    return '<div class="presets" role="radiogroup" aria-label="'+esc(L(m.title))+'">'+XP_ARMS.map(function(a){
      return '<label><input type="radio" name="xp-'+m.id+'" value="'+a+'" data-xp="'+m.id+'"'+(v===a?' checked':'')+(X.inv?'':' disabled')+'><b>'+(a==='ours'?t('Наш метод','Our method'):t('Научный метод','Scientific method'))+'</b><small>'+esc(L(m.arms[a].label))+(a===dflt?' · '+t('по умолчанию','default'):'')+'</small></label>';}).join('')+'</div>'+
      '<p class="tiny mute">'+t('Сейчас на роутере: ','Now on the router: ')+esc(now)+(m.save.stop?' · <b>'+t('нужен выключенный Auto','needs Auto off')+'</b>':'')+'</p>';
  }
  /* the science card (owner rule 08.11.2026): plain name, the science it comes from, a short description and what the choice
     changes (from the product default to the other arm); the code ids only small and grey */
  function change(m){var a=m.default_arm,b=a==='ours'?'scientific':'ours',k=opts(m).join(', ');return (k?k+': ':'')+L(m.arms[a].label)+' → '+L(m.arms[b].label);}
  function sci(m){
    var c=xsCard(m.card);if(!c)return '<p class="tiny mute">'+esc(L(m.what))+'</p>';
    return '<p class="small xsc"><b>'+t('Метод: ','Method: ')+esc(L(c.name))+'</b><br><span class="mute">'+t('Наука: ','Science: ')+esc(L(c.science))+'</span></p><p class="small">'+esc(L(c.what))+'</p>'+
      '<p class="tiny">'+t('Что меняет: ','What it changes: ')+esc(change(m))+'</p><p class="tiny mute">'+esc(L(m.what))+' · <code class="mute">'+esc(m.id)+'</code></p>';
  }
  function card(m){
    var st=XP_STATUS[m.status],v=m.verdict;
    return '<div class="gold xpm'+(m.status==='rejected'?' rej':'')+'" data-xpm="'+m.id+'"><div class="gcol gl"><h3>'+esc(L(m.title))+' '+chip(st[0],t(st[2],st[1]))+'</h3>'+sci(m)+choice(m)+linked(m)+'</div>'+
      '<div class="gcol gr"><ul class="xpl">'+m.metrics.map(metric).join('')+'</ul><p class="tiny mute">'+t('Вердикт исследования: ','Study verdict: ')+esc(v.simulation+(v.registry?' / '+v.registry:''))+' — '+esc(L(v.note))+
      (m.status==='experimental'?' · '+esc(L(m.status_note)):'')+' · <a href="#" data-act="help" data-h="experimental-settings">'+t('Справка','Help')+'</a></p></div></div>';
  }
  function sum(){
    var off=D.methods.filter(function(m){return togglable(m)&&cur(m)&&cur(m)!==m.default_arm;}).length,measured=D.methods.filter(function(m){return m.metrics.some(function(x){return x.router;});}).length;
    return t(D.methods.length+' методов · не по умолчанию: '+off+' · с замерами роутера: '+measured,D.methods.length+' methods · not default: '+off+' · with router data: '+measured)+(changed().length?' · '+t('не сохранено','not saved'):'');
  }
  /* a12-82 (owner 26.11.2026): only the methods the product uses (data: shown "used") stay open; every other one, the rejected
     ones last, goes into one collapsed block at the bottom, closed on every page load (X.fold keeps it only across repaints) */
  function used(m){return m.shown==='used'&&m.status!=='rejected';}
  function folded(){
    var live=D.methods.filter(function(m){return !used(m)&&m.status!=='rejected';}),rej=D.methods.filter(function(m){return m.status==='rejected';}),n=live.length+rej.length;
    if(!n)return '';
    return '<details class="xsf" data-xs-fold'+(X.fold?' open':'')+'><summary>'+t('Остальные экспериментальные настройки ('+n+') — не используются','Other experimental settings ('+n+') — not in use')+'</summary>'+
      '<p class="tiny mute">'+t('Продукт сейчас работает без них; они остаются здесь и сохраняются как раньше.','The product runs without them now; they stay here and save as before.')+'</p>'+
      live.map(card).join('')+(rej.length?'<h3 class="xph">'+t('Отвергнутые методы (не предлагаются)','Rejected methods (not offered)')+'</h3>'+rej.map(card).join(''):'')+'</details>';
  }
  function html(){
    return '<details class="sec xs" id="xs" data-xs-sec'+(X.open?' open':'')+'><summary><span class="t"><b>'+t('Экспериментальные настройки','Experimental settings')+'</b><span data-xs-sum>'+esc(sum())+'</span></span></summary><div class="body"><div class="h8"></div>'+
      '<p class="small">'+esc(L(D.intro))+'</p><p class="tiny mute">'+t('Данные: ','Data: ')+esc(D.updated)+' · '+t('числа симулятора — прогноз, а не измерение; доказанные методы переходят в обычные настройки','simulator numbers are predictions, not measurements; proven methods move to the normal settings')+'</p>'+
      (X.inv?'':'<p class="small mute" role="status">'+(X.err?'<a class="code" href="#" data-act="code" data-code="'+esc(X.err)+'">'+esc(X.err)+'</a> · '+t('текущие значения роутера не прочитаны','the router values were not read'):t('Чтение текущих значений роутера…','Reading the router values…'))+'</p>')+
      D.methods.filter(used).map(card).join('')+folded()+
      '<div class="savebar"><button class="btn pri sm" data-xa="save"'+(X.busy||!X.inv?' disabled':'')+'>'+t('Сохранить','Save')+'</button><button class="btn sm ghost" data-xa="discard">'+t('Отменить','Discard')+'</button><span class="dirty" data-xp-dirty'+(changed().length?'':' hidden')+'>'+t('есть несохранённые изменения','unsaved changes')+'</span>'+
      '<span class="tiny mute fb100">'+t('Отправляются только изменённые методы. Методы с пометкой «нужен выключенный Auto» роутер примет только при остановленном Auto. Сохранение никогда не включает Auto.','Only changed methods are sent. Methods marked "needs Auto off" are accepted by the router only with Auto stopped. Saving never starts Auto.')+'</span></div></div></details>';
  }
  function mark(){var n=changed().length>0;if(!X.host||!X.host.querySelectorAll)return;[].forEach.call(X.host.querySelectorAll('[data-xp-dirty]'),function(x){x.hidden=!n;});[].forEach.call(X.host.querySelectorAll('[data-xs-sum]'),function(x){x.textContent=sum();});}
  function input(el){var m=D.methods.filter(function(x){return x.id===el.dataset.xp;})[0];if(!m||!togglable(m))return;if(el.value===cur(m))delete X.ed[m.id];else X.ed[m.id]=el.value;mark();}
  function readInv(){return ctx.rpcCall('inventory')().then(function(r){if(r&&r.settings&&typeof r.settings==='object'){X.inv=r.settings;X.err=null;}else X.err=(r&&r.error)||'RPC-INVENTORY-UNAVAILABLE';repaint();},function(){X.err='RPC-INVENTORY-UNAVAILABLE';repaint();});}
  /* the calls of one save: the product's own RPCs with only the changed options; the Auto-off ones first */
  function calls(ch){
    if(!X.inv)return null;  /* the stored rules were not read: never build a write from the built-in defaults */
    var s=S(),by={},out=[];
    ch.forEach(function(m){var g=by[m.save.rpc]=by[m.save.rpc]||{};var v=m.arms[X.ed[m.id]].value;Object.keys(v).forEach(function(k){g[k]=v[k];});});
    if(by.setup_recovery){var rec={};Object.keys(XP_REC_BASE).forEach(function(k){var b=XP_REC_BASE[k],v=s[b[0]];rec[k]=v===undefined||v===null||v===''?b[1]:(k==='return_policy'||k==='priority_member'?v:Number(v));});
      Object.keys(by.setup_recovery).forEach(function(k){rec[XP_RPC_ARGS[k]]=by.setup_recovery[k];});out.push(['setup_recovery',rec]);}
    if(by.setup_detector){var stop=Object.keys(by.setup_detector).filter(function(k){return k==='retry_backoff'||k==='parallel_recheck';});
      var det=by.setup_detector;if(stop.length&&stop.length<Object.keys(det).length){var a={},b={};Object.keys(det).forEach(function(k){(stop.indexOf(k)>=0?a:b)[k]=det[k];});out.push(['setup_detector',a]);out.push(['setup_detector',b]);}
      else out.push(['setup_detector',det]);}
    if(by.setup_response)out.push(['setup_response',{metric:s.response_metric||'icmp-1.1.1.1',server_pick_model:by.setup_response.server_pick_model}]);
    if(by.advisor_settings){var adv={mode:s.advisor_mode||'advice',window:Number(s.advisor_window)||7};Object.keys(by.advisor_settings).forEach(function(k){adv[XP_RPC_ARGS[k]]=by.advisor_settings[k];});out.push(['advisor_settings',adv]);}
    var needs=function(c){return c[0]==='setup_recovery'||(c[0]==='setup_detector'&&('retry_backoff' in c[1]||'parallel_recheck' in c[1]));};
    return out.filter(needs).concat(out.filter(function(c){return !needs(c);}));
  }
  function send(list){
    var done=0;
    return list.reduce(function(p,c){return p.then(function(){var k=Object.keys(c[1]);return ctx.rpcCall(c[0],k).apply(null,k.map(function(x){return c[1][x];})).then(function(r){if(!(r&&r.saved===true))throw {code:(r&&r.code)||'SETUP-SAVE-FAILED',done:done};done++;});});},Promise.resolve());
  }
  function fail(e){
    var code=e&&e.code?String(e.code):'SETUP-SAVE-UNCONFIRMED',link='<a class="code" href="#" data-act="code" data-code="'+esc(code)+'">'+esc(code)+'</a>';
    ctx.modal({title:t('Не сохранено','Not saved'),body:code==='CONFIG-STOP-AUTO-FIRST'?
      '<p>'+t('Эти методы меняются только при выключенном Auto (','These methods change only with Auto off (')+link+t('). Ничего не записано. Выключите Auto переключателем вверху страницы и нажмите «Сохранить» ещё раз; включать Auto обратно будете вы — сама программа его не включит.','). Nothing was written. Turn Auto off with the switch at the top of the page and press "Save" again; you turn Auto back on yourself — the program never turns it on.')+'</p>':
      '<p>'+t('Роутер не принял изменение: ','The router did not accept the change: ')+link+(e&&e.done?' · '+t('часть методов уже сохранена, значения перечитаны','some methods were already saved, the values were read again'):'')+'</p>'});
  }
  function save(){
    var ch=changed();if(!ch.length){ctx.toast(t('Нечего сохранять: все методы такие, как на роутере.','Nothing to save: every method is as on the router.'));return Promise.resolve(null);}
    if(X.busy){ctx.toast(t('Сохранение уже идёт. Дождитесь ответа роутера.','A save is already in progress. Wait for the router.'));return Promise.resolve(null);}
    if(!X.inv){ctx.toast(t('Текущие значения роутера не прочитаны; сохранение отменено, чтобы не затереть ваши правила.','The router values were not read; the save is cancelled so your stored rules are not overwritten.'));return Promise.resolve(null);}
    if(busyExp()){ctx.toast(t('Идёт эксперимент: экспериментальные настройки сейчас не сохраняются. Дождитесь его конца или остановите его.','An experiment is active: experimental settings cannot be saved now. Wait for it to end or stop it.'));return Promise.resolve(null);}
    X.busy=true;repaint();
    /* the inventory was read at mount: read it again right before building the calls (it may have changed since) */
    return readInv().then(function(){
      if(X.err||!X.inv){X.busy=false;repaint();ctx.toast(t('Текущие значения роутера не прочитаны; сохранение отменено, чтобы не затереть ваши правила.','The router values were not read; the save is cancelled so your stored rules are not overwritten.'));return null;}
      var ch2=changed();if(!ch2.length){X.busy=false;repaint();ctx.toast(t('Нечего сохранять: все методы такие, как на роутере.','Nothing to save: every method is as on the router.'));return null;}
      return send(calls(ch2)).then(function(){X.ed={};ctx.toast(t('Сохранено. Роутер подтвердил.','Saved. Confirmed by the router.'));},fail)
        .then(function(){X.busy=false;return readInv();},function(){X.busy=false;return readInv();});
    });
  }
  function act(name){if(name==='save')return save();if(name==='discard'){X.ed={};repaint();}}
  function mount(host){
    if(X.host!==host){X.host=host;
      host.addEventListener('change',function(e){var el=e.target;if(el&&el.dataset&&el.dataset.xp)input(el);});
      host.addEventListener('click',function(e){var a=e.target&&e.target.closest&&e.target.closest('[data-xa]');if(a&&host.contains(a)){e.preventDefault();if(!a.disabled)act(a.dataset.xa);}});
      host.addEventListener('toggle',function(e){var d=e.target;if(!d||!d.hasAttribute)return;if(d.hasAttribute('data-xs-sec'))X.open=d.open;else if(d.hasAttribute('data-xs-fold'))X.fold=d.open;},true);}
    if(!X.inv)readInv();
  }
  return {html:html,mount:mount,sum:sum,input:input,act:act,save:save,calls:calls,changed:changed,cur:cur,readInv:readInv,state:X,data:D};
}
