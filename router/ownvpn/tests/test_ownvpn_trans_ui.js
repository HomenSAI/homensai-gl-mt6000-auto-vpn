// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// Own VPN module, a12-82 (owner 26.11): the page shows the transition statistics the module measured itself (status.transitions:
// per kind count · average · worst · last), RU/EN, the Lua twin's JSON quirks (null omitted, an empty list as {}), names escaped.
// usage: node router/ownvpn/tests/test_ownvpn_trans_ui.js <router>
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=process.argv[2]||path.join(__dirname,'..','..');
const box={};
vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(root,'ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')+
  '\nthis.OV_CODES=OV_CODES;this.ovCreate=ovCreate;',box);
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const W=1764150000;
const d=new Date(W*1000),p=n=>(n<10?'0':'')+n;
const stamp=' · '+p(d.getDate())+'.'+p(d.getMonth()+1)+' '+p(d.getHours())+':'+p(d.getMinutes());  // the local time of the browser
const BASE={mode:'on',code:'VPN-OWN-015',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null}};
const ST=Object.assign({},BASE,{transitions:{total:6,recent:{},kinds:[
  {kind:'server-change',n:4,avg_ds:263,max_ds:402,last_ds:120,last_wall:W},
  {kind:'bridge-start',n:1,avg_ds:15,max_ds:15,last_ds:15},  // Lua: last_wall omitted
  {kind:'<b>new</b>',n:1,avg_ds:7,max_ds:7,last_ds:7}]}});
for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='ru'?ru:en;
  const ov=box.ovCreate({t,esc});
  const h=ov.html(ST);
  assert(h.includes('<h4>'+t('Переходы','Transitions')+'</h4>'),lang+' title');
  for(const c of [t('Вид','Kind'),t('Число','Count'),t('Среднее','Average'),t('Худшее','Worst'),t('Последний','Last')])assert(h.includes('<th>'+c+'</th>'),lang+' column '+c);
  const s=t(' с',' s');
  assert(h.includes('<tr data-ov-trans="server-change"><td>'+t('смена сервера','server change')+'</td><td>4</td><td>26.3'+s+'</td><td>40.2'+s+'</td><td>12.0'+s+stamp+'</td></tr>'),lang+' server change row');
  assert(h.includes('<tr data-ov-trans="bridge-start"><td>'+t('мост включён','bridge start')+'</td><td>1</td><td>1.5'+s+'</td><td>1.5'+s+'</td><td>1.5'+s+'</td></tr>'),lang+' no wall time = no stamp');
  assert(h.includes('&lt;b&gt;new&lt;/b&gt;')&&!h.includes('<b>new</b>'),lang+' an unknown kind is escaped');
  assert(h.includes(t('время без WAN не считается','time without the WAN is not counted')),lang+' the WAN note');
  // nothing yet: the Lua twin sends kinds as {} (an empty table), Python as []; no transitions field at all (an older module)
  for(const x of [{kinds:{},recent:{},total:0},{kinds:[],recent:[],total:0},undefined,null,'x']){
    const e=ov.html(Object.assign({},BASE,{transitions:x}));
    assert(e.includes('data-ov-trans="none"')&&!e.includes('class="table ov-trans"'),lang+' empty '+JSON.stringify(x));
    assert(e.includes('VPN-OWN-203'),lang+' names the code');
  }
}
console.log('ok test_ownvpn_trans_ui');
