// a13-158 «Нейро» (owner 27.12.2026): the brain in the header opens the panel under it; the data is read only while it is open (ownvpn_state part
// neuro), three pictures, the tables from the last learned checks, honest words (the rule decides; no data; the mode is off), RU / EN, no inline style.
'use strict';
const assert=require('assert'),fs=require('fs'),path=require('path');
const {load,ROOT}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,120));
global.window={};new Function('window',fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-neuro.js'),'utf8'))(global.window);
const VIEW=over=>{const v=global.window.fixtureNeuro();Object.assign(v.neuro,over||{});return v;};
const btn=n=>({getAttribute:k=>k==='data-n'?n:null,setAttribute(){}});
const page=(lang,ans,storage)=>load({lang,storage,answers:{ownvpn_status:()=>({mode:'on'}),ownvpn_state:a=>a[0]==='neuro'?ans():{mode:'on'}}});
const reads=p=>p.calls.filter(c=>c.method==='ownvpn_state'&&c.args[0]==='neuro').length;
(async()=>{
  for(const lang of ['ru','en']){const ru=lang==='ru';
    const p=page(lang,()=>VIEW()),T=p.T;
    assert(/data-act="neuro" data-n="open" aria-expanded="false"/.test(T.toolsHTML()),'the brain is in the header');
    assert.strictEqual(T.B['neuro.panel'](),'','closed = nothing');await flush();assert.strictEqual(reads(p),0,'closed = the router is not asked');
    T.nrAct(btn('open'));let h=T.B['neuro.panel']();await flush();
    assert.strictEqual(reads(p),1,'one read at the opening');T.B['neuro.panel']();await flush();assert.strictEqual(reads(p),1,'and not again at once');
    assert(h.includes('data-nr-panel="b"')&&h.includes(ru?'Мозг и серверы':'Brain and servers'),'the main view = the brain');
    assert.strictEqual(p.stored['homensai-vpn-neuro-open'],'1','the browser remembers it');
    const o=T.nrParts(),all=h+Object.values(o).join('');
    assert(!/style="/.test(all),'no inline style (CSP)');if(!ru)assert(!/[Ѐ-ӿ]/.test(all),'EN is clean');
    assert(o.facts.includes('<b>6</b>')&&o.facts.includes('<b>54</b>')&&o.facts.includes('<b>61</b>')&&o.facts.includes(ru?'здесь: 100':'here: 100'),'the facts');
    assert(o.note.includes(ru?'задаёт совет методов':'council of methods sets'),'it says who decides');
    assert.strictEqual((o.meth.match(/<tr>/g)||[]).length,13,'12 methods of the alarm and the head');assert(o.meth.includes(ru?'шаг рейтинга Эло':'Elo rating'));assert(o.team.includes(ru?'Прогноз сбоя ничего не переключает':'switches nothing'));
    {const c=JSON.parse(JSON.stringify(T.NR.v)),j=c.council.rival.jc,has=x=>assert(T.nrTeamHTML(c).includes(x),x);j.n=300;j.d=9;j.v=4;has(ru?'впереди Б':'B leads');has(ru?'4,5':'4.5');j.d=-9;has(ru?'−4,5':'−4.5');j.v=0;has(ru?'поровну':'even');
      j.on=true;has('<b>'+(ru?'Б':'B')+'</b>');c.council.on=false;has(ru?'Совет выключен':'council is off');c.council.log=[{t:1,s:'<i>',p:0.8,r:0.7,y:1,o:[]},5,null];assert(!T.nrTeamHTML(c).includes('<i>'));has('80 %');c.council.log={};has(ru?'ещё не было':'yet');
      for(const bad of [undefined,5,{},Object.assign({},c.council,{w:[1]}),Object.assign({},c.council,{rival:{}})]){c.council=bad;assert(T.nrTeamHTML(c).includes('small mute')&&!T.nrTeamHTML(c).includes('<table'));assert(!T.nrMethHTML(c).includes('<table'));}}
    // the numbers of the table = the plain sums over the kept checks
    const log=T.NR.v.log,err=k=>log.reduce((s,r)=>s+Math.abs(r.p[k]-r.y),0)/log.length;
    for(const k of [0,1,2])assert(o.duel.includes((err(k)*100).toFixed(1).replace('.',ru?',':'.')+' %'),'the error of '+k);
    assert.strictEqual((o.duel.match(/nr-win/g)||[]).length,1);
    // does the net help: «always yes» stands beside it; with few refusals nothing is judged and nobody is «the most exact»
    {assert(o.duel.includes(ru?'Всегда «ответит»':'Always «it answers»'));const was=T.NR.v,v=JSON.parse(JSON.stringify(was)),duel=()=>{T.NR.v=v;const d=T.nrParts().duel;T.NR.v=was;return d;},
        set=f=>{v.log=Array.from({length:100},(_,i)=>Object.assign({},log[0],f(i)));return duel();};
      let d=set(()=>({y:1,p:[0.02,0.96,0.98,0.98]}));assert(d.includes(ru?'удить о пользе сети рано':'Too early to judge'),d);assert(!d.includes('nr-win'));
      d=set(i=>({y:i%4?1:0,p:i%4?[0.5,0.75,0.95,0.95]:[0.5,0.75,0.1,0.1]}));assert(d.includes(ru?'Польза есть':'It helps'),d);assert(d.includes('nr-win'));
      d=set(i=>({y:i%4?1:0,p:[0.5,0.75,0.75,0.75]}));assert(d.includes(ru?'Пользы пока не видно':'No use seen yet'),d);
      v.log=v.log.slice(0,10);assert(duel().includes(ru?'хотя бы 20':'at least 20'));
      const skill=o2=>{const c=JSON.parse(JSON.stringify(was));Object.assign(c.council,{n:100,hit:30,err:0.1,plain:0.2},o2);return T.nrTeamHTML(c);};
      assert(skill({}).includes(ru?'Польза есть':'It helps'));assert(skill({err:0.2}).includes(ru?'Пользы пока не видно':'No use seen yet'));
      for(const o2 of [{n:10},{hit:2},{hit:98},{err:null},{plain:0}])assert(skill(o2).includes(ru?'судить рано':'too early'),JSON.stringify(o2));}
    // the net of the page = the net of the router: its forecast from the signs (2 decimals) is the kept one
    const r=log[log.length-1];if(T.NR.v.champ)assert(Math.abs(T.nrFwd(T.NR.v.w,r.x).p-r.p[2])<0.03,'the same formulas');
    assert(Math.max(...T.nrFwd(T.NR.v.w,r.x).hs.map((x,i)=>Math.abs(x-r.h[i])))<0.05,'the same neurons');
    for(const k of ['a','c','b']){T.nrAct(btn(k));h=T.B['neuro.panel']();assert(h.includes('data-nr-panel="'+k+'"')&&h.includes('data-n="'+k+'" aria-pressed="true"'));for(const s of ['facts','duel','sig','rec','team','meth','note'])assert(h.includes('data-nr="'+s+'"'),k+' keeps '+s);}
    const say=[0.1,0.5,0.65,0.9].map(x=>{T.NR.ph=x;return T.nrNow();});assert.strictEqual(new Set(say).size,4,'the sentence follows the picture');
    // a new check waits for the next turn of the picture
    const last=T.NR.last;T.nrTake(VIEW({log:VIEW().neuro.log.concat([Object.assign({},r,{t:r.t+300,s:'s9'})])}).neuro);assert.strictEqual(T.NR.last,last);assert.strictEqual(T.NR.next.s,'s9');
    // the picture finds its check in a NEW answer of the router (other objects); another net's links are never drawn as this forecast's
    assert.strictEqual(T.nrAt(JSON.parse(JSON.stringify(log)),Object.assign({},r)),log.length-1);assert.strictEqual(T.nrAt([],r),-1);
    assert(T.nrMade(T.NR.v.w,r));assert(!T.nrMade(T.NR.v.w.map(x=>-x),r));
    assert(T.nrSum(r).includes(Math.round(r.p[2]*100)+' %'));assert(h.includes('aria-live="polite" data-nr-say'),'a new check is said');
    T.nrTake(VIEW({log:[]}).neuro);assert.strictEqual(T.NR.last,null);assert.strictEqual(T.NR.next,null,'an emptied log leaves no old check behind');
    // the clock of the computer jumped back an hour: the page goes on asking
    const was=reads(p);T.NR.t=Date.now()+3600000;T.B['neuro.panel']();await flush();assert.strictEqual(reads(p),was+1,'a clock behind stops nothing');
    T.nrAct(btn('open'));assert.strictEqual(T.B['neuro.panel'](),'','pressed again = closed');
  }
  // nothing learned yet (the Lua twin writes an empty list as {}), a refused or damaged answer, rows that are not checks
  for(const [ans,re] of [[()=>VIEW({log:{}}),/Проверок ещё не было/],[()=>Promise.reject(new Error('x')),/роутер не ответил/],[()=>({neuro:{w:[1]}}),/роутер не ответил/],[()=>({}),/роутер не ответил/],
    [()=>VIEW({log:[null,5,{t:1,s:'<b>',y:3},{t:'x'}]}),/Проверок ещё не было/]]){
    const p=page('ru',ans,{'homensai-vpn-neuro-open':'1'});p.T.B['neuro.panel']();await flush();assert(re.test(p.T.nrNow()),String(ans)+' '+p.T.nrNow());p.T.nrParts();p.T.nrPaint(0);}
  {const e=VIEW().neuro.log.map(r=>Object.assign({},r,{s:'<img src=x>'})),p=page('ru',()=>VIEW({log:e,lab:true}),{'homensai-vpn-neuro-open':'1'});p.T.B['neuro.panel']();await flush();
    const o=p.T.nrParts();assert(!o.rec.includes('<img'),'the id is escaped');assert(o.note.includes('испытание'));}
  // the copy on the owner's computer: only our file goes to the router; every answer has its words
  {let sent=[];const p=load({lang:'ru',answers:{ownvpn_status:()=>({mode:'on'}),ownvpn_state:a=>a[0]==='neuro'?VIEW():{mode:'on'},ownvpn:a=>{sent.push(a);return sent.length===1?{done:true,learned:77}:{done:false,why:'less'};}}});
    for(const bad of ['','{','{"file":"x","doc":{}}','{"file":"homensai-neuro"}'])assert(/не копия сети/.test(await p.T.nrPutText(bad)),bad);
    assert.strictEqual(sent.length,0);const good=JSON.stringify({file:'homensai-neuro',v:1,doc:{check:1,brain:{}}});
    assert(/77/.test(await p.T.nrPutText(good)));assert.strictEqual(sent[0][0],'neuro_put');assert(/не меньше/.test(await p.T.nrPutText(good)));}
  console.log('a13-158 neuro ui ok');
})().catch(e=>{console.error(e);process.exit(1);});
