// a13-125 (owner 05.12 «слева время налезло на текст»): renders the events card with the filter «Переходы» (journal of 24 h: date + time) and a folded
// run into a static HTML file with the product stylesheet, for a headless screenshot. usage: node qa/ui-preview/render_events.js <out.html>
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm');
const {load,ROOT}=require('../../router/tests/approved_page');
const out=process.argv[2];
const c={location:{search:'?sc=own'},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
const s=JSON.parse(JSON.stringify(c.fixtureOwn()));const now=Math.floor(Date.now()/1000);
const rows=[[now-60,'VPN-OWN-012','tunnel=t1 server=s1 all_dead=false phase=COMMITTED',1],[now-70,'VPN-OWN-012','tunnel=t1 server=s2',1],
 [now-1200,'VPN-OWN-203','kind=bridge-back channel=c1 from=t1 to=v1 seconds=661.2 tried=1',1],[now-1210,'VPN-OWN-034','channel=c1 to=v1 from=t1 phase=COMMITTED bridge=back',1],
 [now-1300,'VPN-OWN-203','kind=server-change channel=c1 from=t1 to=t1 seconds=600',1]];
(async()=>{
  const P=load({lang:'ru',answers:{ownvpn_view:a=>({done:true,source:'usb',now,rows})}});
  P.T.ovTake(s);P.T.HV.page='home';P.T.snap();P.T.HV.filters.a='switch';P.T.B['sh.events']();
  await new Promise(r=>setTimeout(r,40));
  const body=P.T.B['sh.events']();
  const ver=JSON.parse(fs.readFileSync(path.join(ROOT,'VERSION.json'),'utf8')).application;
  const css=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn',ver.ui_stylesheet),'utf8');
  fs.writeFileSync(out,'<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;padding:24px;font:14px sans-serif;background:#f3f5f8;width:520px}'+css+'</style></head><body><div class="hvx"><section class="card" style="padding:16px">'+body+'</section></div></body></html>');
  console.log('written',out);
})();
