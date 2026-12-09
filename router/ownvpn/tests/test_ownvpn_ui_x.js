// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// Own VPN module, 23.11 (2): the page «Свой VPN» shows and SAVES the settings of the golden rule (warm, warm_every,
// warm_fresh, warm_best, server_first, first_total, the lane's other protocol), shows the freshness of the background check of
// the spare servers (RU/EN) and the Help topic own-vpn describes the rule and the codes VPN-OWN-148 / 149 / 150 / 151.
// usage: node router/ownvpn/tests/test_ownvpn_ui_x.js <router>
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=process.argv[2]||path.join(__dirname,'..','..');
const box={};
vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(root,'ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')+
  '\nthis.OV_CODES=OV_CODES;this.ovCreate=ovCreate;',box);
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const STATUS={mode:'on',code:'VPN-OWN-015',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},
  settings:{warm:'on',server_first:'on',warm_every:240,warm_fresh:300,warm_best:2,first_total:0},
  lanes:[{set:'dst_net7749',other_protocol:false},{set:'<b>x</b>',other_protocol:true}],
  warm:{s2:{state:'alive',ago:100,fresh:true,host:'198.51.100.7',country:'de',tunnel:'t1'},
    s3:{state:'dead',ago:45,fresh:true,host:'198.51.100.8',country:'<i>',tunnel:'t1'},
    s9:{state:'alive',ago:3000,fresh:false,host:null,country:null,tunnel:null}}};
for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='ru'?ru:en;
  const ov=box.ovCreate({t,esc});
  const h=ov.html(STATUS);
  // the settings are shown as saved; the defaults are the module's (nothing is preset by the page)
  // owner 23.11 (one source of truth): the product's own values are only SHOWN (no input, nothing to save); warm_best is the only number saved
  assert(!h.includes('data-ov-set="set:server_first"')&&!h.includes('data-ov-set="set:warm"')&&!h.includes('data-ov-set="set:warm_every"')&&!h.includes('data-ov-set="set:first_total"'),lang+' no copy of a product setting to edit');
  assert((h.match(/data-ov-prod="1"/g)||[]).length===9,lang+' nine shown values (a12-94: + warm_best and hold_gl, shown only; a12-107: + where the logs go)');
  for(const v of ['240','300','0'])assert(h.includes('<td class="mono">'+v+'</td>'),lang+' shown '+v);
  assert(h.includes(t('Настройки › Свой VPN › Режим и мост','Settings › Own VPN › Mode and bridge')),lang+' where to change them (a12-94 A-16)');
  assert(!h.includes('data-ov-set=')&&h.includes('<td class="mono">2</td>'),lang+' warm_best shown only (a12-94 A-12)');
  assert(h.includes('data-ov-lane-op="dst_net7749"')&&/data-ov-lane-op="dst_net7749">[^]*?(—|-) (выкл|off)</.test(h),lang+' lane other protocol off (shown)');
  assert(h.includes('data-ov-lane-op="&lt;b&gt;x&lt;/b&gt;"')&&!h.includes('<b>x</b>'),lang+' lane names escaped');
  assert(h.includes(t('Золотое правило','Golden rule')),lang+' title');
  assert(h.includes(t('при следующем включении режима','at the next start of the mode')),lang+' applies later');
  // the freshness of the check: alive / dead, how long ago, stale
  assert(h.includes('data-ov-warm="s2"')&&h.includes(t('жив','alive'))&&h.includes(t('мёртв','dead')),lang+' alive / dead');
  assert(h.includes('45'+t(' с',' s')+t(' назад',' ago'))&&h.includes('2'+t(' мин',' min')+t(' назад',' ago')),lang+' seconds and minutes ago');
  assert(h.includes('50'+t(' мин',' min'))&&h.includes(t('устарело','stale')),lang+' minutes + stale');
  assert(h.includes(t('берётся первым','taken first')),lang+' fresh alive goes first');
  assert(h.includes('&lt;i&gt;')&&!h.includes('<i>'),lang+' country escaped');
  // owner 23.11: like the product (return policy, walk order, 30 min exclusion) and the one-owner watch of GL scripts
  const PR=Object.assign({},STATUS,{product:{applied:{},return_primary:'never',return_after:120,server_order:'fastest',block_steps:[1800]},gl_failover:{running:['vpn-failover-watcher.sh'],profiles:'abc123',changed:true}});
  const ph=ov.html(PR);
  assert(ph.includes('data-ov-product="1"')&&ph.includes(t('не возвращаться, держать рабочий канал','no return, keep the working channel'))&&ph.includes(t('сначала самый быстрый','the fastest first'))&&ph.includes('30'+t(' мин.',' min.')),lang+' like the product');
  assert(ov.html(Object.assign({},PR,{product:{return_primary:'always',return_after:150,server_order:'list',block_steps:[1800]}})).includes(t('через 150 с стабильной работы','after 150 s of stable work')),lang+' return after N s');
  assert(ph.includes('data-ov-glfailover="1"')&&ph.includes('vpn-failover-watcher.sh')&&ph.includes('VPN-OWN-152')&&ph.includes('005-015-152'),lang+' GL scripts found: code 152 with numeric code');
  assert(ov.html(Object.assign({},PR,{gl_failover:{running:[],profiles:null,changed:false,hotplug:true}})).includes('99-vpn-client-tunnel-switch')&&ov.html(Object.assign({},PR,{gl_failover:{running:[],profiles:null,changed:false,hotplug:true}})).includes('data-ov-glfailover="1"'),lang+' GL hotplug back: shown');
  assert(ov.html(Object.assign({},PR,{gl_failover:{running:{},profiles:null,changed:false}})).includes('data-ov-glfailover="0"')&&!ov.html(Object.assign({},PR,{gl_failover:{running:{},profiles:null,changed:false}})).includes('VPN-OWN-152 '),lang+' none found (cjson empty object)');
  assert(ov.html(Object.assign({},STATUS,{warm:{}})).includes('data-ov-warm="none"'),lang+' nothing checked yet');
  assert(!ov.html({mode:'off',full_control:{setting:false,consent:0,warning_version:1}}).includes('data-ov-set'),lang+' no settings without a status');
  // request(): only whole non-negative numbers for the two kinds of setting
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('set:warm_every',120))),{action:'set:warm_every',version:120});
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('lane:dst_net7749',1))),{action:'lane:dst_net7749',version:1});
  for(const bad of [['set:warm',-1],['set:warm',1.5],['set:warm',NaN],['set:warm','1'],['set:bad key',1],['lane:',1],['tick',1]])
    assert.strictEqual(ov.request(bad[0],bad[1]),null,lang+' refused '+bad.join());
}
// the modal: a tick / a number saves through the RPC `ownvpn` and shows the answer code
function fakeBox(){const b={html:'',listeners:{},querySelector:()=>slot,addEventListener:(k,f)=>{b.listeners[k]=f;}};
  const slot={set innerHTML(v){b.html=v;},get innerHTML(){return b.html;}};return b;}
const flush=()=>new Promise(r=>setImmediate(r));
(async()=>{
  const t=(ru,en)=>ru;
  const calls=[];let mb=null,saved=JSON.parse(JSON.stringify(STATUS));
  const rpcCall=(m,params)=>(...a)=>{calls.push([m,params,a]);
    if(m==='ownvpn_status')return Promise.resolve(saved);
    const bad=a[1]===5000;
    if(!bad){const k=a[0].split(':');if(k[0]==='set')saved.settings[k[1]]=(k[1]==='warm'||k[1]==='server_first')?(a[1]?'on':'off'):a[1];}
    return Promise.resolve({done:!bad,code:bad?'VPN-OWN-151':'VPN-OWN-150',status:saved});};
  const ov=box.ovCreate({t,esc,rpcCall,ownStatus:()=>rpcCall('ownvpn_status',[])(),modal:()=>(mb=fakeBox()),later:()=>{}});
  const m=ov.open();await flush();
  assert(!mb.html.includes('data-ov-set=')&&mb.html.includes('data-ov-prod="1"'),'modal shows the settings (a12-94 A-12: shown only; the handlers below stay for an older page)');
  assert.deepStrictEqual(calls.map(c=>c[0]),['ownvpn_status'],'opening only reads');
  // a12-84 integ: the fake field answers getAttribute like a real one - data-ov-set = its key, min / max = the page's own bounds of the
  // field (warm_best 1..2, small84 numOk), every other attribute absent (before: every name returned the key, so min/max were NaN)
  const el=(k,extra)=>({target:{closest:s=>s==='[data-ov-set]'?Object.assign({getAttribute:a=>a==='data-ov-set'?k:(k==='set:warm_best'&&a==='min'?'1':k==='set:warm_best'&&a==='max'?'2':null)},extra):null}});
  m.click(el('lane:dst_net7749',{type:'checkbox',checked:true}));await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[1])),['ownvpn',['action','version'],['lane:dst_net7749',1]]);
  assert(mb.html.includes('005-015-150')&&mb.html.includes('data-ov-answer="done"'),'saved: code 150 with its numeric code');
  m.click(el('set:warm_best',{type:'number',value:'1'}));await flush();
  assert.strictEqual(calls.length,2,'a click into a number field saves nothing');
  m.change(el('set:warm_best',{type:'number',value:'1'}));await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[2])),['ownvpn',['action','version'],['set:warm_best',1]]);
  m.change(el('set:warm_best',{type:'number',value:'5000'}));await flush();await flush();
  assert(mb.html.includes('005-015-151')&&mb.html.includes('data-ov-answer="refused"'),'refused: code 151');
  const n=calls.length;
  m.change(el('set:warm_best',{type:'number',value:'abc'}));await flush();
  assert.strictEqual(calls.length,n,'a non-number is never sent');
  assert(mb.html.includes('005-015-151'),'a non-number shows 151');
  m.click(el('lane:dst_net7749',{type:'checkbox',checked:true}));await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[calls.length-1])),['ownvpn',['action','version'],['lane:dst_net7749',1]]);
  // Nano ov72-3 X2: a lane name the router would not accept is never sent, and the click is not swallowed silently
  const n2=calls.length;
  m.click(el('lane:bad name',{type:'checkbox',checked:true}));await flush();
  assert.strictEqual(calls.length,n2,'an invalid name is never sent');
  assert(mb.html.includes('005-015-151')&&mb.html.includes('data-ov-answer="refused"'),'an invalid name shows 151');
  // Nano ov72-3 X1: an edit during a running save is not dropped silently
  let release=null;
  const slowRpc=(mm)=>()=>mm==='ownvpn_status'?Promise.resolve(saved):new Promise(r=>{release=r;});
  const slow=box.ovCreate({t,esc,modal:()=>(mb=fakeBox()),later:()=>{},rpcCall:slowRpc,ownStatus:()=>slowRpc('ownvpn_status')()});
  const m3=slow.open();await flush();
  m3.click(el('lane:dst_net7749',{type:'checkbox',checked:true}));await flush();
  m3.change(el('set:warm_best',{type:'number',value:'2'}));await flush();
  assert(mb.html.includes('data-ov-answer="busy"'),'an edit during a save is answered, not dropped');
  release({done:true,code:'VPN-OWN-150',status:saved});await flush();await flush();
  assert(mb.html.includes('005-015-150'),'the running save finishes');
  // the Help topic: the golden rule, the background check, the saved settings and the codes 148 / 149 / 150 / 151
  const hp=fs.readFileSync(path.join(root,'help_panel.inc.js'),'utf8');
  const i=hp.indexOf("HELP_TOPICS.push({id:'own-vpn'");assert(i>0,'help topic own-vpn');
  const hb={HELP_TOPICS:[]};vm.createContext(hb);vm.runInContext(hp.slice(i),hb);
  const topic=hb.HELP_TOPICS[0];
  assert(topic.steps.every(s=>s.t.length===2),'every step has RU + EN');
  const text=JSON.stringify(topic.steps);
  for(const c of ['VPN-OWN-148','VPN-OWN-149','VPN-OWN-150','VPN-OWN-151','VPN-OWN-152'])assert(text.includes(c),'help mentions '+c);
  for(const c of ['VPN-OWN-148','VPN-OWN-149','VPN-OWN-150','VPN-OWN-151','VPN-OWN-152'])assert(box.OV_CODES[c],c+' is in the page table');
  assert(/Own VPN/.test(text)&&/Свой VPN/.test(text)&&/30 minutes/.test(text)&&/30 минут/.test(text),'help: the card, the product behaviour');
  assert(/same channel/i.test(text)&&/тот же канал|того же канала|ТОГО ЖЕ канала/i.test(text),'help states the golden rule in both languages');
  console.log('OWNVPN-UI-X OK 2 languages, settings + freshness + help');
})().catch(e=>{console.error(e);process.exit(1);});
