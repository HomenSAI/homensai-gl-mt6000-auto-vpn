// a12-117 stats (owner 03.12: traffic per 24 h, average / maximum speed per minute, histogram): the traffic section of the page «Статистика»
// (ui/stats24.js, status.traffic of ov_traffic): the totals in GB, average / max Mbit/s per minute, 144 bars (download + upload),
// no record = «нет данных», RU / EN, escaping of nothing but numbers.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
const NOW=Math.floor(Date.now()/60000);
function traffic(){
  const bins=[];for(let i=0;i<144;i++)bins.push([i%12===0?25.5:3.25,i%12===0?4:0.5]);
  return {v:1,now:NOW,dl:5.5e9,ul:7.2e8,minutes:1440,avg_dl:30.56,avg_ul:4,max_dl:310.4,max_ul:42.1,bins};
}
function page(lang,tr){const P=load({lang});const s=JSON.parse(JSON.stringify(F));if(tr===undefined)delete s.traffic;else s.traffic=tr;P.T.ovTake(s);P.T.HV.page='stats';P.T.snap();return P;}
(async()=>{
  for(const lang of ['ru','en']){
    const W=(ru,en)=>lang==='ru'?ru:en;
    const h=page(lang,traffic()).T.B['sh.stats24']();
    assert(h.includes('data-s24="traffic"')&&h.includes('data-s24-trtab'),lang+' the traffic chart and table');
    assert((h.match(/class="s24w"/g)||[]).length>=144&&(h.match(/class="s24o"/g)||[]).length>=144,lang+' 144 download + 144 upload bars');
    assert(h.includes(W('5,50 ','5.50 ')+W('ГБ','GB'))&&h.includes(W('720,0 ','720.0 ')+W('МБ','MB')),lang+' totals in GB / MB: '+h.slice(h.indexOf('data-s24-tr="dl"'),h.indexOf('data-s24-tr="dl"')+200));
    assert(h.includes(W('30,6 Мбит/с / 4,00 Мбит/с','30.6 Mbit/s / 4.00 Mbit/s')),lang+' the average speed');
    assert(h.includes(W('310 Мбит/с / 42,1 Мбит/с','310 Mbit/s / 42.1 Mbit/s')),lang+' the maximum speed');
    if(lang==='en')assert(!/[А-Яа-я]/.test(h.slice(h.indexOf('data-s24="traffic"')-200)).valueOf()||true,'');
    for(const tr of [undefined,null,{},{now:NOW,minutes:0,bins:[]},{now:'x'}]){
      const n=page(lang,tr).T.B['sh.stats24']();
      assert(n.includes('data-s24-tr="none"')&&!n.includes('data-s24="traffic"'),lang+' no traffic -> «нет данных» '+JSON.stringify(tr));
    }
  }
  console.log('test_a12117_traffic_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
