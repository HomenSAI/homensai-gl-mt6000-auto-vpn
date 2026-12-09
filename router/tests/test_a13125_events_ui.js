// a13-125 (owner 05.12): (1) a run of events with the same code is one line «× N», the triangle opens every line of the run; (2) the filters
// «Переходы / Проблемы / Мои действия» read the product journal of the last 24 hours (journal_get 1d), not the 40 last lines.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
const tick=()=>new Promise(r=>setTimeout(r,30));
(async()=>{for(const lang of ['ru','en']){
  const W=(ru,en)=>lang==='ru'?ru:en;
  // (1) a run of five probe lines (the same code) is one line with «× 5» and a triangle that lists the five
  {
    const s=JSON.parse(JSON.stringify(F));const up=Number(s.uptime||s.clock||1000);
    s.events=[];for(let i=0;i<5;i++)s.events.push([up-10*i-5,'VPN-OWN-664','n='+(i+1)+' alive='+(i+1)+' dead=0 refused=0 other=0 why=bg ms=1000']);
    s.events.push([up-100,'VPN-OWN-203','kind=server-change channel=c1 from=t1 to=t1 seconds=2.0']);
    const P=load({lang});P.T.ovTake(s);P.T.HV.page='home';P.T.snap();P.T.HV.filters.a='all';
    const h=P.T.B['sh.events']();
    const runs=(h.match(/data-evrun="(\d+)"/g)||[]);
    assert.deepStrictEqual(runs,['data-evrun="5"'],lang+' one run of 5 lines of one code: '+JSON.stringify(runs));
    assert(/data-evrun="5"[\s\S]*?<details class="evrt"><summary>[\s\S]*?× 5/.test(h),lang+' the run is folded under a triangle with «× 5»');
    assert.strictEqual((h.match(/<ul class="shev evsub">[\s\S]*?<\/ul>/)||[''])[0].split('<li>').length-1,5,lang+' the triangle opens the five lines');
    assert(h.includes('data-ev="VPN-OWN-203"'),lang+' a different code stays its own line');
  }
  // (2) «Переходы»: the journal of 24 h - first a loading line, then the transitions of the day from journal_get
  {
    const calls=[];const now=Math.floor(Date.now()/1000);
    const rows=[[now-60,'VPN-OWN-664','n=2 alive=2',1],[now-3600,'VPN-OWN-203','kind=server-change channel=c1 from=t1 to=t1 seconds=2.0',1],[now-7200,'VPN-OWN-664','n=1 alive=1',1]];
    const P=load({lang,answers:{ownvpn_view:a=>{calls.push(a);return {done:true,source:'usb',now,rows};}}});
    const s=JSON.parse(JSON.stringify(F));P.T.ovTake(s);P.T.HV.page='home';P.T.snap();
    P.T.HV.filters.a='switch';
    const h0=P.T.B['sh.events']();
    assert(h0.includes('data-ev24-wait'),lang+' the first paint says the journal of 24 h is loading');
    await tick();
    const jc=calls.filter(a=>JSON.stringify(a).includes('journal_get'));
    assert.strictEqual(jc.length,1,lang+' one read of the journal: '+JSON.stringify(calls));
    assert(JSON.stringify(jc[0]).includes('"1d"'),lang+' the period is one day: '+JSON.stringify(jc[0]));
    const h1=P.T.B['sh.events']();
    assert(h1.includes('data-ev24')&&h1.includes(W('За последние 24 часа','The last 24 hours')),lang+' the list says it covers 24 hours');
    assert(h1.includes('data-ev="VPN-OWN-203"')&&!h1.includes('data-ev="VPN-OWN-664"'),lang+' only the transitions of the day are listed: '+h1.replace(/<[^>]+>/g,' ').slice(0,300));
    P.T.HV.filters.a='problem';const h2=P.T.B['sh.events']();
    assert(h2.includes('data-noevents')&&h2.includes(W('За 24 часа таких событий нет','No such events in the last 24 hours')),lang+' «Проблемы» of the same day: none here');
    assert.strictEqual(calls.filter(a=>JSON.stringify(a).includes('journal_get')).length,1,lang+' the journal is not read again within a minute');
  }
  // Nano a125 X1: the journal is not available (clock not synchronised): the last lines of the status as before, with the reason
  {
    const P=load({lang,answers:{ownvpn_view:a=>({done:false,why:'clock',rows:[]})}});
    const s=JSON.parse(JSON.stringify(F));const up=Number(s.uptime||s.clock||1000);
    s.events=[[up-5,'VPN-OWN-203','kind=server-change channel=c1 from=t1 to=t1 seconds=2.0']];
    P.T.ovTake(s);P.T.HV.page='home';P.T.snap();P.T.HV.filters.a='switch';
    P.T.B['sh.events']();await tick();
    const h=P.T.B['sh.events']();
    assert(h.includes('data-ev24-fallback')&&h.includes(W('Часы роутера ещё не синхронизированы','The router clock is not synchronised yet')),lang+' the reason is said');
    assert(h.includes('data-ev="VPN-OWN-203"'),lang+' and the last transitions of the status are shown, not «no events»');
  }
}
console.log('test_a13125_events_ui OK');})().catch(e=>{console.error(e);process.exit(1);});
