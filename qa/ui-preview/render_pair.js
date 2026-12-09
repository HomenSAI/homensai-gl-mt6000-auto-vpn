// a13-125 (owner 05.12 «сам проверь»): renders the home cards + the order table of the own-VPN page from the offline fixture into one static HTML
// file with the product stylesheet, for a headless-browser screenshot (no router). usage: node qa/ui-preview/render_pair.js <out.html> [ru|en]
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm');
const {load,ROOT}=require('../../router/tests/approved_page');
const out=process.argv[2],lang=process.argv[3]||'ru';
const c={location:{search:'?sc=own'},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
const s=JSON.parse(JSON.stringify(c.fixtureOwn()));
s.tunnels.push({tunnel:'t4',dev:'ovw4',server:'s30',cost:0,loss:0,rtt:120,fails:0,ok_since:(Number(s.clock)||0)-100,provider:'proton'});
s.servers=(s.servers||[]).concat([{id:'s30',host:'203.0.113.30:51820',name:'de696.nordvpn.com',tunnel:'t4',country:'de',usable:true}]);
s.tunnels.forEach(x=>{if(x.tunnel==='t1'||x.tunnel==='t2')x.provider='nordvpn';});
s.providers={primary:'nordvpn',reserve:'proton',state:'kept',members:['t4'],list:[
  {name:'nordvpn',title:'NordVPN',role:'primary',accounts:[],wg:37,ovpn:13,go:{wg:'t1',ovpn:'v1'}},{name:'proton',title:'Proton',role:'reserve',accounts:[],wg:4,ovpn:30,go:{wg:'t4'}}]};
const P=load({lang});P.T.ovTake(s);P.T.HV.page='home';P.T.snap();
const body=P.T.B['sh.pair']();
const ver=JSON.parse(fs.readFileSync(path.join(ROOT,'VERSION.json'),'utf8')).application;
const css=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn',ver.ui_stylesheet),'utf8');
fs.writeFileSync(out,'<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;padding:24px;font:14px sans-serif;background:#f3f5f8;width:1160px}'+css+'</style></head><body><div class="hvx"><div class="card" style="padding:16px">'+body+'</div></div></body></html>');
console.log('written',out,body.length);
