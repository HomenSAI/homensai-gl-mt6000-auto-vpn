// Experiment page (2.1.0-alpha11) on the SHIPPED files: the optional module exp<N>.js (router/ui/experiment.js) evaluated as
// packaged, and its loader in the main page (router/ui/exp_hook.js). No browser, no router: the rpc answers are fixtures of
// the experiment_control.read_reply shape. Covers the form (methods with state + hours needed, science curve with the
// parameter vector and the bundle note), start arguments, Telegram option, the running view (times, lamp, summary
// "now 12 % better [...]", the advantage chart up = better with zero line / green-red areas / band, the raw chart with
// legend, the table), the stop dialog (confirmation text with elapsed/remaining, cancel does nothing), the interrupted
// partial result, split follow-ups of a bundle, RU/EN and CSP (no style attributes); R8: all 20 methods with science cards, the
// unswitchable ones (flow-reset, lua-fast-detect, turbo without the owner's typed consent) greyed with the reason, never started.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {pageSource,ROOT,app,load}=require('./approved_page');
const number=app.ui_module.replace(/^dashboard/,'');
const file=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/exp'+number+'.js');
assert(fs.existsSync(file),'exp module generated');
assert(app.ui_lazy_modules.indexOf('homensai-vpn/exp'+number+'.js')>=0,'exp module declared in VERSION.json');
const moduleText=fs.readFileSync(file,'utf8');
assert(!/\sstyle\s*=/.test(moduleText)&&!/\beval\s*\(|new Function/.test(moduleText),'CSP-ready module');

// ---- main page: the loader only ----
const page=pageSource();
assert(page.indexOf("EXP={n:'homensai-vpn.exp"+number+"'")>=0,'the page names the module of this release');
assert(page.indexOf('function expCreate')<0&&page.indexOf('function stopText')<0,'no Experiment page code in the first screen');
const hook=fs.readFileSync(path.join(ROOT,'router/ui/exp_hook.js'),'utf8');
assert(Buffer.byteLength(hook)<700,'loader stays tiny: '+Buffer.byteLength(hook)+' B');
{
  // a12-82 (owner 26.11 decision 26, rewritten): the 8 tabs became the menu of 5; «Эксперимент» is the folded block «Экспериментальные
  // настройки (N) — не используются» of Settings and hosts the page module only when opened
  const P=load({});P.T.snap();const st=P.T.pages.settings();
  assert(st.includes('data-open="fold-exp"')&&st.includes('data-exp-later')&&!st.includes('data-exp-host'),'Settings: the folded block, nothing loaded while closed');
  P.T.HV.open['fold-exp']=true;assert(P.T.pages.settings().includes('data-exp-host'),'opened: it hosts the page');
}

// ---- the module ----
const T0=1800000000;
function fixture(over){
  const methods=[
    {id:'hmm-fast',kind:'detector',design:'shadow',state:'not-tested',title:['Быстрый детектор HMM-fast','Fast HMM detector (HMM-fast)'],what:['Уходит раньше.','Leaves earlier.'],primary:'delay',secondary:['false_rate'],effect:0.25,needed:{hours:297.7}},
    {id:'reserve-probe-60',kind:'policy',design:'crossover',state:'tested-better',title:['Редкие проверки резерва (60 с)','Rarer reserve checks (60 s)'],what:['Меньше нагрузки.','Less load.'],primary:'probe_load',secondary:[],effect:0.2,needed:{hours:2.4}},
    {id:'flap-halflife',kind:'policy',design:'crossover',state:'not-tested',title:['Пауза возврата: полураспад','Return pause: half-life'],what:['Штраф затухает.','A penalty fades.'],primary:'departures',secondary:[],effect:0.3,needed:{hours:7116.3}}];
  const metrics={delay:{title:['Задержка обнаружения','Detection delay'],unit:['с','s']},false_rate:{title:['Ложные срабатывания в сутки','False alarms per day'],unit:['/сут','/day']},
    probe_load:{title:['Нагрузка проб в час','Probe load per hour'],unit:['/ч','/h']},departures:{title:['Уходы на резерв в сутки','Departures per day'],unit:['/сут','/day']}};
  const curve=[];for(let i=0;i<21;i++){const t=i/20,v={};if(t>=0.1)v.reserve_probe_interval=t>=0.2?60:120;if(t>=0.3)v.heartbeat_quorum=true;if(t>=0.9)v.failure_model='hmm-fast';curve.push({t,values:v,methods:[],ours:{reserve_probe_interval:0,heartbeat_quorum:false,failure_model:'hmm'}});}
  return Object.assign({v:1,now:T0,catalogue:{methods,metrics,alpha:0.05,power:0.8,baseline:{source:'prior'},curve,curve_about:'t in [0,1] ...',durations:[3600,86400,172800,604800],reports:[3600,21600,86400],telegram:[0,3600,21600,86400]},
    experiment:null,report:null,live:null,runner:false,blockers:{shadow:[],live:[]}},over||{});
}
function running(status,extra){
  const buckets=[];for(let i=0;i<6;i++)buckets.push({t:T0+i*3600,m:{probe_load:[i%2?-8:12+i,i%2?-20:-3,i%2?4:27,700,620]}});
  return fixture(Object.assign({experiment:{id:'a'.repeat(32),spec:{method:'reserve-probe-60'},methods:['reserve-probe-60'],design:'crossover',primary:'probe_load',secondary:[],effect:0.2,
      ours:{reserve_probe_interval:0},science:{reserve_probe_interval:60},started:T0,ends:T0+86400,duration:86400,report:3600,telegram:21600,plan:{period:3600,washout:600,order:'AB'},
      status:status||'running',arm:'s',gaps:[],notes:['EXPERIMENT-PERIOD-B'],telegram_last:null,telegram_code:null,restored:null,ended:status&&status!=='running'?T0+7200:null,end_code:null},
    report:{metrics:{probe_load:{adv:12,lo:-3,hi:27,p:0.12,ours:700,science:616}},order:['probe_load'],buckets,primary:'probe_load',provisional:!status||status==='running',verdict:'inconclusive',recommend:'wait'}},extra||{}));
}
function make(lang,data,answers){
  const calls=[],modals=[],toasts=[];let locale=lang||'ru';
  const t=(ru,en)=>locale==='en'?(en===undefined?ru:en):ru;
  const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const ctx={t,esc,toast:m=>toasts.push(m),modal:o=>{modals.push(o);return {};},
    rpcCall:(method,params)=>(...args)=>{calls.push({method,params,args});const a=(answers||{})[method];return Promise.resolve(a?a(args):method==='experiment'?data:{});}};
  const sandbox={console,Date,Math,JSON,Promise,Object,Array,Number,String,Boolean,isFinite,setInterval:()=>1,clearInterval(){},document:{hidden:false}};
  vm.createContext(sandbox);sandbox.baseclass={extend:o=>o};
  const mod=vm.runInContext('(function(){'+moduleText.replace(/^\/\/.*\n/,'')+'})()',sandbox);
  const api=mod.create(ctx);
  const host={innerHTML:'',isConnected:true,listeners:{},addEventListener(k,f){this.listeners[k]=f;},querySelector(){return null;},contains(){return true;}};
  return {api,T:api._test,host,calls,modals,toasts,setLang:l=>{locale=l;}};
}
function strip(h){return String(h).replace(/<[^>]*>/g,' ').replace(/&#39;|&quot;|&amp;|&lt;|&gt;/g,' ').replace(/\s+/g,' ');}
function click(m,act,v){const el={getAttribute:k=>k==='data-ex-act'?act:k==='data-v'?v:null,disabled:false};el.closest=()=>el;m.T.onClick({target:el,preventDefault(){}});}
const flush=()=>new Promise(r=>setTimeout(r,10));

(async()=>{
  // 1. the form: every method with its state and the time an experiment needs
  {const m=make('ru',fixture(),{experiment_start:()=>({started:true,id:'b'.repeat(32)})});m.api.mount(m.host);await flush();const h=m.host.innerHTML,s=strip(h);
    assert(/Новый эксперимент/.test(s)&&/Запустить эксперимент/.test(s),'form shown');
    assert(/не проверен/.test(s)&&/проверен: лучше/.test(s),'states shown');
    assert(/≈ 12 сут \(298 ч\)/.test(s)&&/≈ 2,4 ч/.test(s),'hours needed (power calculation): '+s.match(/≈[^≈]{0,20}/g));
    assert(/можно проверить самому/.test(s),'user can test it himself');
    assert(/class="gold ex-page"/.test(h)&&/gcol gl/.test(h)&&/gcol gr/.test(h),'golden grid 38.2 / 61.8');
    assert(/lamp l n/.test(h),'status lamp (grey, idle)');
    assert(!/\sstyle\s*=/.test(h),'no style attributes');
    assert(/данных недостаточно|Для уверенного вывода нужно/.test(s),'duration shorter than needed: warned');
    // start a shadow method, 1 day, Telegram every 6 h
    m.T.S.form.tg=true;click(m,'start');await flush();
    const st=m.calls.find(c=>c.method==='experiment_start');
    assert.deepEqual(st.params,['method','curve','duration','report','telegram']);
    assert.deepEqual(st.args,['hmm-fast',undefined,86400,3600,21600],'start arguments');
    assert(m.toasts.length===1,'started toast');}
  // 2. blockers disable the button and link the codes
  {const m=make('ru',fixture({blockers:{shadow:['EXPERIMENT-MONITOR-DOWN'],live:['EXPERIMENT-MONITOR-DOWN']}}));m.api.mount(m.host);await flush();
    assert(/data-ex-act="start" disabled/.test(m.host.innerHTML)&&/data-code="EXPERIMENT-MONITOR-DOWN"/.test(m.host.innerHTML),'refused start shown');}
  // 3. the science curve: slider, parameter vector, bundle note
  {const m=make('ru',fixture());m.api.mount(m.host);await flush();click(m,'mode','curve');const s=strip(m.host.innerHTML);
    assert(/type="range"/.test(m.host.innerHTML)&&/Научная кривая/.test(s),'curve slider');
    assert(/reserve_probe_interval/.test(s)&&/Связка/.test(s)&&/по одному/.test(s),'vector + bundle note');
    m.T.S.form.curve=1;m.T.onInput({type:'change',target:{getAttribute:()=>'curve',value:'1'}});
    assert(/hmm-fast/.test(m.host.innerHTML),'t = 1 shows the detector');
    click(m,'start');await flush();const st=m.calls.find(c=>c.method==='experiment_start');
    assert.deepEqual(st.args,[undefined,1,86400,3600,0],'curve start');}
  // 4. running: times, results, charts up = better
  {const m=make('ru',running());m.api.mount(m.host);await flush();const h=m.host.innerHTML,s=strip(h);
    assert(/Эксперимент идёт/.test(s)&&/lamp l y/.test(h),'running lamp');
    assert(/Начат/.test(s)&&/Прошло/.test(s)&&/Осталось \(оценка\)/.test(s),'start / elapsed / remaining');
    assert(/↑ сейчас на 12 % лучше \[−3 % … \+27 %\]/.test(s),'summary sentence: '+s.match(/сейчас[^\]]*\]/));
    assert(/class="ex-up"/.test(h)&&/class="ex-down"/.test(h)&&/class="ex-zero"/.test(h),'green above / red below / zero line');
    assert(/лучше ↑/.test(s)&&/хуже ↓/.test(s)&&/0 = наши настройки/.test(s),'axis labelled better/worse');
    assert(/ex-band/.test(h)&&/ex-pt up/.test(h)&&/ex-pt dn/.test(h),'band and per-bucket points, not colour-only (titles)');
    assert(/<title>/.test(h),'point values readable');
    assert(/class="ex-o"/.test(h)&&/class="ex-s"/.test(h)&&/наши настройки/.test(s)&&/научный метод/.test(s),'raw panel with legend');
    assert(/предварительно/.test(s)&&/Решение — только в конце/.test(s),'provisional');
    assert(/данных пока недостаточно/.test(s)&&/весь интервал выше 0/.test(s),'recommendation with its rule');
    assert(/viewBox="0 0 610 377"/.test(h),'golden chart ratio');
    assert(/Holm|Холм/.test(s),'multiple comparisons noted');}
  // 5. the stop dialog
  {const m=make('ru',running(),{experiment_stop:()=>({stopped:true,restored:true})});m.api.mount(m.host);await flush();
    click(m,'stop');assert.equal(m.modals.length,1);const body=strip(m.modals[0].body);
    assert(/Вы уверены, что хотите прервать эксперимент\? Прошло .* осталось .*\./.test(body),'confirmation text: '+body);
    assert(/Все собранные данные сохранятся/.test(body),'data kept');
    assert(!m.calls.some(c=>c.method==='experiment_stop'),'nothing before confirmation');
    m.modals[0].buttons[1].fn();await flush();
    assert(m.calls.some(c=>c.method==='experiment_stop'),'stopped after confirmation');assert(/настройки возвращены/.test(m.toasts[0]));
    assert.equal(m.T.stopText({started:T0,ends:T0+86400},T0+3600),'Вы уверены, что хотите прервать эксперимент? Прошло 1 ч 00 мин, осталось 23 ч 00 мин.');}
  // 5b. a stop that must stop/start Auto finishes in a detached step: the page says so and offers no second Stop
  {const m=make('ru',running(),{experiment_stop:()=>({stopped:true,pending:true})});m.api.mount(m.host);await flush();
    click(m,'stop');m.modals[0].buttons[1].fn();await flush();assert(/останавливается/.test(m.toasts[0]),'pending stop told');
    const d=running('stopping');const m2=make('ru',d);m2.api.mount(m2.host);await flush();
    assert(/Останавливается: настройки возвращаются/.test(strip(m2.host.innerHTML))&&!/data-ex-act="stop"/.test(m2.host.innerHTML),'stopping state');}
  // 6. interrupted: partial result with the same charts and an honest note
  {const d=running('interrupted');d.report.verdict='inconclusive';const m=make('ru',d);m.api.mount(m.host);await flush();const s=strip(m.host.innerHTML);
    assert(/прерван — результат частичный/.test(s)&&/прерван досрочно/.test(s)&&/ex-chart/.test(m.host.innerHTML),'partial result');
    assert(/Новый эксперимент/.test(s),'a new experiment can be prepared');}
  // 7. a bundle offers split follow-ups
  {const d=running('completed');d.experiment.spec={curve:0.6};d.experiment.methods=['reserve-probe-60','flap-halflife'];const m=make('ru',d);m.api.mount(m.host);await flush();
    const s=strip(m.host.innerHTML);assert(/не говорит, какой из них дал эффект/.test(s)&&/data-ex-act="split" data-v="flap-halflife"/.test(m.host.innerHTML),'split follow-ups');
    click(m,'split','flap-halflife');assert.equal(m.T.S.form.method,'flap-halflife');assert(/Новый эксперимент/.test(strip(m.host.innerHTML)));}
  // 8. English
  {const m=make('en',running());m.api.mount(m.host);await flush();const s=strip(m.host.innerHTML);
    assert(/better ↑/.test(s)&&/worse ↓/.test(s)&&/Stop experiment/.test(s)&&/now 12 % better/.test(s),'English');
    click(m,'stop');assert(/Are you sure you want to stop the experiment\? Elapsed/.test(m.modals[0].body));}
  // 9. a refused start shows the router's code
  {const m=make('ru',fixture(),{experiment_start:()=>({started:false,code:'EXPERIMENT-ACTIVE'})});m.api.mount(m.host);await flush();click(m,'start');await flush();
    assert(/data-code="EXPERIMENT-ACTIVE"/.test(m.host.innerHTML),'refusal code');}
  // 10. R8: all 20 methods of the catalogue, each with its science card (name + science + description); the ones the router
  // cannot switch are greyed with the router's reason + code and can never be started; turbo asks the owner to type the consent himself
  {const cat=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/experiment_methods.json'),'utf8'));
    assert.equal(cat.methods.length,19,'19 methods in the catalogue (a12-65: advisor-advice in removed)');
    const off={'flow-reset':{code:'EXPERIMENT-NOT-SWITCHABLE',why:cat.methods.find(x=>x.id==='flow-reset').unavailable.why},
      'lua-fast-detect':{code:'EXPERIMENT-NOT-SWITCHABLE',why:cat.methods.find(x=>x.id==='lua-fast-detect').unavailable.why},
      'turbo':{code:'EXPERIMENT-TURBO-ACK-OWNER',why:cat.methods.find(x=>x.id==='turbo').requires.why}};
    const methods=cat.methods.map(x=>Object.assign({},x,{needed:{hours:10},available:!off[x.id],unavailable:off[x.id]||null,note:x.id==='cusum-trigger'?'EXPERIMENT-NO-DIFFERENCE':null}));
    const d=fixture();d.catalogue.methods=methods;d.catalogue.metrics=cat.metrics;
    const m=make('ru',d,{experiment_start:()=>({started:true,id:'c'.repeat(32)})});m.api.mount(m.host);await flush();const h=m.host.innerHTML,s=strip(h);
    assert.equal((h.match(/name="ex-m"/g)||[]).length,19,'19 method rows');
    for(const x of cat.methods){const card=cat.experimental_settings.cards.find(c=>c.experiments.indexOf(x.id)>=0);assert(card,'card of '+x.id);
      assert(s.indexOf(strip(card.name.ru).trim())>=0&&s.indexOf(strip(card.science.ru).trim().slice(0,40))>=0,'name + science of '+x.id);}
    for(const id of Object.keys(off))assert(new RegExp('id="ex-m-'+id+'" data-ex-set="method" value="'+id+'" disabled').test(h),id+' radio disabled');
    assert((h.match(/aria-disabled="true"/g)||[]).length===3,'three greyed rows');
    assert(/data-code="EXPERIMENT-NOT-SWITCHABLE"/.test(h)&&/data-code="EXPERIMENT-TURBO-ACK-OWNER"/.test(h),'reason codes linked');
    assert(/flow_reset 0/.test(s)&&/никогда не набирает согласие за вас/.test(s),'honest reasons (UCI only; the owner types the turbo consent)');
    assert(/Сейчас запуск будет отклонён/.test(s)&&/data-code="EXPERIMENT-NO-DIFFERENCE"/.test(h),'a known refusal shown before the start');
    assert(m.T.S.form.method&&m.T.canRun(methods.find(x=>x.id===m.T.S.form.method)),'the default choice can run');
    // a forced choice of an unavailable method never reaches the router
    m.T.S.form.method='turbo';m.T.S.fresh=true;click(m,'start');await flush();
    assert(!m.calls.some(c=>c.method==='experiment_start'),'no rpc for an unavailable method');assert(/data-code="EXPERIMENT-TURBO-ACK-OWNER"/.test(m.host.innerHTML));
    assert(/data-ex-act="start" disabled/.test(m.T.formCard()),'button disabled for it');
    // the newly startable ones go through
    for(const id of ['primary-stable-30','return-hold-reserve','probe-spread-off','slider-zero','slider-reliable','server-pick-bayes','cusum-trigger','rtt-watch']){
      m.T.S.form.method=id;m.T.S.err=null;m.T.S.busy=false;click(m,'start');await flush();
      const st=m.calls.filter(c=>c.method==='experiment_start').pop();assert(st&&st.args[0]===id,'start '+id);}
    const en=make('en',d);en.api.mount(en.host);await flush();const se=strip(en.host.innerHTML);
    assert(/not available/.test(se)&&/never types the consent for you/.test(se)&&/A start would be refused now/.test(se),'English reasons');}
  // a12-71: one shadow experiment with several detector methods - each extra method has its own report block
  {const d=running('running',{reports:{'reserve-probe-60':{metrics:{},order:[],primary:'probe_load',provisional:true},
      'hmm-fast':{metrics:{delay:{adv:30,lo:5,hi:55,p:0.02,ours:20,science:14}},order:['delay'],buckets:[],primary:'delay',provisional:true,verdict:'inconclusive',recommend:'wait'}}});
    d.experiment.methods=['reserve-probe-60','hmm-fast'];
    const m=make('ru',d);m.api.mount(m.host);await flush();const h=m.host.innerHTML;
    assert(h.includes('Другие детекторы этого эксперимента')&&h.includes('data-ex-method="hmm-fast"')&&h.includes('Быстрый детектор HMM-fast'),'extra method report');
    const one=make('ru',running());one.api.mount(one.host);await flush();assert(!one.host.innerHTML.includes('Другие детекторы'),'single method: no extra block');}
  console.log('PASS: Experiment page module (form, hours, curve, start, charts up = better, stop dialog, partial result, split, RU/EN, CSP, 20 methods with disabled reasons) and its loader');
})().catch(e=>{console.error(e);process.exit(1);});
