// a12-54 (U1): while Auto is coming back after a power-on, status.boot_return carries the two ready texts (boot_return.py / .lua) and the
// line under the Auto indicator shows the one of the page language first; without the field (or a damaged one) the line is unchanged.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const TEXT={est:200,uptime:90,left:110,longer:false,stage:'gl',
  ru:'Auto возвращается: ~110 с · ждём, пока GL.iNet закончит свой запуск · Справка: «После включения интернет есть, а Auto возвращается ~3 минуты»',
  en:'Auto is returning: ~110 s · waiting for GL.iNet to finish its start · Help: "Internet is back after power-on but Auto takes ~3 minutes"'};
const LONGER={est:200,uptime:260,left:null,longer:true,stage:'channels',ru:'Auto возвращается: дольше обычного · проверяем оба канала',en:'Auto is returning: longer than usual · checking both channels'};
function detail(lang,field){
  const p=load({lang,scn:'ok',mutate:({status})=>{if(field!==undefined)status.boot_return=field;}});p.T.snap();
  return p.T.autoDetail();
}
let n=0;
for(const lang of ['ru','en']){
  const base=detail(lang,undefined);
  let d=detail(lang,TEXT);
  assert(d.startsWith(TEXT[lang]),lang+': the countdown comes first: '+d);
  assert(/110/.test(d)&&!/-\d/.test(d.split(' · ')[0]),lang+': a positive number');n++;
  assert.equal(d.slice(TEXT[lang].length),base?' · '+base:'',lang+': the old line follows unchanged');n++;
  d=detail(lang,LONGER);
  assert(d.startsWith(LONGER[lang])&&/longer than usual|дольше обычного/.test(d)&&!/\d+ ?(с|s)\b/.test(LONGER[lang]),lang+': longer than usual, no number');n++;
  for(const bad of [null,{},{en:5},'x',[]]){assert.equal(detail(lang,bad),base,lang+': no line for '+JSON.stringify(bad));n++;}
}
console.log('PASS: the countdown of Auto return after a power-on: '+n+' checks, RU and EN');
