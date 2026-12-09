// a12-19 free route behaviour on the page (optional module lanes<N>.js): the dispatcher line of a free-route move with its country
// change and code, the level-2 decision «would borrow donor X» with FREE-ROUTE-L2-PENDING (never applied), and the card of
// «Многополосный режим» with the last exit country change, its server line and the check address verdict.
'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/lanes'+number+'.js'),'utf8');
const cases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/lane_free_cases.json'),'utf8'));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function load(lang){
  const modals=[];const sandbox={baseclass:{extend:o=>o},Date,Number,Math,Array,String,JSON,Object,Promise};vm.createContext(sandbox);
  const f=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox);
  return {api:f.create({t:(ru,en)=>lang==='ru'?ru:en,esc,modal:o=>{modals.push(o);return {};},rpcCall:()=>()=>Promise.resolve({})}),modals};
}
const move=cases.decide[0];
const all=cases.all.find(c=>c.name.startsWith('level 2'));
const view=JSON.parse(JSON.stringify(move.view));
view.enabled=true;view.dispatch=move.expect;view.dispatches=[move.expect];view.borrow=all.expect.borrow;
view.apply={phase:'DONE',kind:'server',lane_id:7001,time:1762700000,note:null,country_change:{from:'DE',to:'PL'},server_line:'WireGuard · Poland · 185.12.34.66 (10_6)',check:{state:'blocked',http:451,bytes:0,country:'PL'}};
for(const lang of ['ru','en']){
  const {api}=load(lang);
  const h=api.html({st:{lanes:view}});
  assert(h.includes(lang==='ru'?'свободный маршрут: свои серверы недоступны':'free route: own servers unavailable'),lang+' free-route reason in words');
  assert(h.includes('<b>DE → PL</b> <a class="code" href="#" data-act="code" data-code="LANE-COUNTRY-CHANGED">'),lang+' country change with its code');
  assert(h.includes(lang==='ru'?'взял бы туннель 7003 полосы 7003':'would borrow the tunnel 7003 of lane 7003')&&h.includes('data-code="FREE-ROUTE-L2-PENDING"'),lang+' level 2 decision only');
  assert(h.includes(lang==='ru'?'(в этой версии не выполняется)':'(not applied in this version)'),lang+' says it is not applied');
  const s=api.lw.statsHTML({st:{lanes:view},inv:{settings:{lanes_config:[{lane_id:7001,free_route:2,check_url:'',purpose:'Видео',priority:5}]}}},
    {summary:[{lane_id:7001,lamp:'r',current:null,switches:0,minutes_without_vpn:0}],lanes:{'7001':{ladder:[],switches:{count:0,by_reason:{},last:[]},latency:{count:0}}},audit:[]});
  assert(s.includes(lang==='ru'?'Последняя смена страны выхода: ':'Last exit country change: ')&&s.includes('<b>DE → PL</b> · WireGuard · Poland · 185.12.34.66 (10_6)'),lang+' statistics card: last country change with the server line');
  assert(s.includes('data-code="LANE-CHECK-BLOCKED"')&&s.includes('data-code="FREE-ROUTE-L2-PENDING"'),lang+' statistics card: check verdict and the level 2 decision');
}
assert(!/data-act="(?!code"|lanes")/.test(src),'no switching action on the page: the free route runs only in the router');
console.log('PASS: free route on the page - reason, DE → PL with LANE-COUNTRY-CHANGED, level 2 «would borrow» (FREE-ROUTE-L2-PENDING, not applied), statistics card (RU/EN)');
