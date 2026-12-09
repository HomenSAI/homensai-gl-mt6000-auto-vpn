// a12-118 (owner 03.12): the server pickers of the two channel cards (primary AND reserve) and the band button «Переключить сервер».
//  - both cards carry the list of servers (best first), the box «Автоматически лучший сервер» (off by default: the list is usable) and
//    «Переключиться сюда»; the reserve (OpenVPN) takes its hosts from status.hosts;
//  - the band button opens the page's global modal(): in a12-117 shOwnPickDlg called dlg(), a function LOCAL to ovservers.js, so the press
//    threw a ReferenceError and nothing opened - a static check that shell.js never calls a function that exists only inside another file;
//  - the live log of the page «Настройки › Система» shows the module's events in the own mode.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
(async()=>{
  const sh=fs.readFileSync(path.join(ROOT,'router/ui/shell.js'),'utf8');
  const code=sh.replace(/\/\*[\s\S]*?\*\//g,'').replace(/\/\/[^\n]*/g,'');
  assert(!/[^A-Za-z0-9_.]dlg\(/.test(code),'shell.js must not call dlg() (local to ovservers.js)');
  assert(/function shOwnPickDlg\(\)[\s\S]*?modal\(/.test(sh),'the band button opens the global modal()');
  for(const lang of ['ru','en']){
    const W=(ru,en)=>lang==='ru'?ru:en;
    const P=load({lang});const s=JSON.parse(JSON.stringify(F));P.T.ovTake(s);P.T.HV.page='home';P.T.snap();
    const h=P.T.B['sh.pair']();
    assert((h.match(/data-pick-auto=/g)||[]).length>=2,lang+' both cards have the box «the best server»');
    assert((h.match(/data-pick-sel=/g)||[]).length>=2,lang+' both cards have the list');
    assert(!/data-pick-sel="[^"]*"[^>]*disabled/.test(h),lang+' the list is usable by default');
    assert(!/data-pick-auto="[^"]*" checked/.test(h),lang+' the box is off by default');
    assert((h.match(/data-act="picknow"/g)||[]).length>=2,lang+' both cards have «'+W('Переключиться сюда','Switch here')+'»');
    assert(h.includes(W('Автоматически лучший сервер','Automatically the best server')),lang+' the box text');
  }
  console.log('test_a12118_picker_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
