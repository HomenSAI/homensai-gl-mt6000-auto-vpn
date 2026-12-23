// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// Stage Б part 2/4: the page section «Свой VPN» (router/ui/ownvpn.js + ownvpn_data.js), its modal (open: RPC
// ownvpn_status / ownvpn) and the Help topic own-vpn in router/help_panel.inc.js.
// usage: node router/ownvpn/tests/test_ownvpn_ui.js <router> <cases_b1.json>
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=process.argv[2]||path.join(__dirname,'..','..');
const cases=JSON.parse(fs.readFileSync(process.argv[3]||path.join(__dirname,'ov_cases_b1.json'),'utf8'));
const box={};
vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(root,'ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')+
  '\nthis.OV_CODES=OV_CODES;this.OV_WARNING=OV_WARNING;this.ovCreate=ovCreate;',box);
assert(!/OV_HELP_TOPIC/.test(fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')),'one copy of the Help topic (help_panel.inc.js)');
// a95 F94-03: the window's local time with the zone (UTC±h[:mm]) for this machine, built independently of ownvpn.js ltime
function localZoned(w){const d=new Date(w*1000),p=n=>(n<10?'0':'')+n,z=-d.getTimezoneOffset(),zh=Math.floor(Math.abs(z)/60),zm=Math.abs(z)%60;
  return p(d.getDate())+'.'+p(d.getMonth()+1)+' '+p(d.getHours())+':'+p(d.getMinutes())+' UTC'+(z<0?'−':'+')+zh+(zm?':'+p(zm):'');}
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
let n=0;
for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='ru'?ru:en;
  const ov=box.ovCreate({t,esc,lastCode:()=>'VPN-OWN-051'});  // a13-152: the last event is the newest one of the state, never the constant code of the status
  // the warning is the module's own text and version (ov_mode.WARNING via the shared cases b1)
  assert.strictEqual(box.OV_WARNING.version,cases.warning_version);
  assert.strictEqual(box.OV_WARNING[lang],cases.warning[lang]);
  // default: unticked, no warning, nothing saved by ticking/cancelling
  let h=ov.html({full_control:{setting:false,consent:0,warning_version:1,allowed:false,code:'VPN-OWN-129'},mode:'off'});
  assert(h.includes('data-ov="full_control">'),lang+' unticked by default');
  assert(!h.includes('data-ov="confirm"'),lang+' no confirm before the owner ticks');
  assert(h.includes('VPN-OWN-129')&&h.includes('005-015-129'),lang+' code + numeric code');
  assert(h.includes(esc(t(box.OV_CODES['VPN-OWN-129'][2],box.OV_CODES['VPN-OWN-129'][3]))),lang+' decoding');
  assert.strictEqual(ov.request('tick'),null);assert.strictEqual(ov.request('cancel'),null);
  // ticked in the view -> the warning with a separate confirm; only confirm writes the current version
  h=ov.html({full_control:{setting:false,consent:0,warning_version:1}},{ticked:true});
  assert(h.includes(esc(box.OV_WARNING[lang]))&&h.includes('data-ov="confirm"')&&h.includes('role="alert"'),lang+' warning + confirm');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('confirm'))),{action:'confirm',version:cases.warning_version});
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('off'))),{action:'off',version:0});
  assert(!h.includes('data-ov="enable"'),lang+' no enable button before the confirmation');
  // on + an older confirmation (the text changed) = asked again with 130
  h=ov.html({full_control:{setting:true,consent:0,warning_version:1,allowed:false,code:'VPN-OWN-130'},mode:'off'});
  assert(h.includes('data-ov="confirm"')&&h.includes('005-015-130'),lang+' stale consent asks again');
  assert(!ov.confirmed({full_control:{setting:true,consent:0,warning_version:1}}));
  // owner 26.11 (14): the held block after the return to GL - code, since (UTC), GL clients, what is missing, «Снять блокировку»
  h=ov.html({mode:'restoring',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},settings:{hold_gl:true,bridge:'on'},
    hold:{since:1764115200,reason:'owner',devs:['wgclient1','<x>'],miss:'wgclient1:probe'}});
  assert(h.includes('data-ov-hold="1"')&&h.includes('005-015-229')&&h.includes('005-015-232'),lang+' hold block with its codes');
  // a12-94 A-22: local time with its zone; a95 F94-03: the expected text is computed for the zone of THIS machine (no TZ=UTC needed)
  assert(h.includes(localZoned(1764115200)),lang+' since in local time with the zone: '+localZoned(1764115200));
  assert(h.includes('&lt;x&gt;')&&!h.includes('<x>'),lang+' GL client names escaped');
  // a95 F94-01: an off whose return was rolled back: the permission stays and the window says the real outcome (code + numeric + decoding)
  {const o=ov.html({mode:'on',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null,off_pending:false,
      off_result:{code:'VPN-OWN-329',cause:'VPN-OWN-139',why:'rolled-back',mode:'on',t:1}}});
    assert(o.includes('data-ov-off-result="VPN-OWN-329"')&&o.includes('005-015-329')&&o.includes('005-015-139'),lang+' F94-01: the outcome with its cause');
    assert(!o.includes('data-ov-off-pending'),lang+' F94-01: no «returns in the background» any more');
    const q=ov.html({mode:'on',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null,off_pending:false,off_result:{code:'VPN-OWN-329',why:'lost'}}});
    assert(q.includes('data-ov-off-result="VPN-OWN-329"')&&!q.includes('005-015-139'),lang+' F94-01: no cause = the code alone');
    // a96 B95-03: after a successful return (mode off) the old outcome «the mode works as before» is not shown
    const g=ov.html({mode:'off',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null,off_pending:false,off_result:{code:'VPN-OWN-329',why:'lost'}}});
    assert(!g.includes('data-ov-off-result'),lang+' B95-03: no 329 with the mode off');}
  assert(h.includes('wgclient1:probe')&&h.includes('data-ov="hold_release"'),lang+' missing + release button');
  assert(h.includes(t('Снять блокировку','Remove the block')),lang+' button text');
  assert(!h.includes('data-ov-set="set:hold_gl"')&&/Держать блокировку до VPN GL при возврате[^<]*<\/td><td class="mono">вкл<|Hold the block until GL's VPN on the return[^<]*<\/td><td class="mono">on</.test(h),lang+' the setting on by default (shown only, a12-94 A-12)');
  assert(!ov.html({mode:'on',settings:{hold_gl:false}}).includes('data-ov-set="set:hold_gl" checked'),lang+' the setting off');
  assert(!ov.html({mode:'on',hold:null}).includes('data-ov-hold'),lang+' no hold block without a hold');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('hold_release'))),{action:'hold_release',version:0});
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('set:hold_gl',0))),{action:'set:hold_gl',version:0});
  // on + confirmed + OpenVPN members (escaped names, verdicts, host pause with 127)
  h=ov.html({mode:'on',code:'VPN-OWN-051',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},
    ovpn:{v1:{dev:'ovo1',verdict:'alive',code:'VPN-OWN-109',host:'<b>x</b>',held:{}},
      v2:{dev:null,verdict:'connecting',connecting:true,code:null,host:null,held:{'203.0.113.11':1091}}}});
  assert(!h.includes('data-ov="confirm"'),lang+' confirmed: no warning');
  assert(h.includes('&lt;b&gt;x&lt;/b&gt;')&&!h.includes('<b>x</b>'),lang+' GL names escaped');
  assert(h.includes(t('работает','working'))&&h.includes(t('подключается','connecting')),lang+' verdicts');
  assert(h.includes('005-015-109')&&h.includes('005-015-127')&&h.includes('005-015-051'),lang+' codes with numbers');
  assert(h.includes('data-act="help" data-h="own-vpn"'),lang+' help button');
  // a12-80 (owner 25.11): the OpenVPN list - working, being checked, paused, no answer, unusable; Fable M1: an unknown mode is not «off»
  h=ov.html({mode:'unknown',clock:1000,full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},ovpn:{v1:{verdict:'dead',code:'VPN-OWN-167'},
    v2:{verdict:'dead',code:'VPN-OWN-120'},v3:{verdict:'dead',code:'VPN-OWN-120',host:'h',held:{h:1100}},v4:{verdict:'connecting',connecting:true},v5:{verdict:'alive'}}});
  assert.deepStrictEqual(h.match(/<tr><td class="mono">v\d/g).map(x=>x.slice(-2)),['v5','v4','v3','v2','v1'],lang+' OpenVPN order');
  assert(h.includes('<strong>'+t('неизвестен','unknown'))&&!h.includes(t('VPN ведёт GL)','(GL runs VPN)')),lang+' unknown mode');
  const card=ov.codeCard('VPN-OWN-132');
  assert(card.includes('005-015-132')&&card.includes(esc(t(box.OV_CODES['VPN-OWN-132'][6],box.OV_CODES['VPN-OWN-132'][7]))),lang+' card: what to do');
  n++;
}
// the modal: status read; ticking/cancel never write; confirm writes {confirm, version}; unticking a saved setting writes off
function fakeBox(){
  const b={html:'',listeners:[],querySelector:()=>slot,addEventListener:(k,f)=>b.listeners.push(f)};
  const slot={set innerHTML(v){b.html=v;},get innerHTML(){return b.html;}};
  return b;
}
const flush=()=>new Promise(r=>setImmediate(r));
(async()=>{
  const t=(ru,en)=>ru;
  const calls=[];let mb=null;
  let saved={full_control:{setting:false,consent:0,warning_version:1,allowed:false,code:'VPN-OWN-129'},mode:'off'};
  const rpcCall=(m,params)=>(...a)=>{calls.push([m,params,a]);
    if(m==='ownvpn_status')return Promise.resolve(saved);
    if(a[0]==='confirm'&&a[1]===box_v){saved={full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},mode:'off'};
      return Promise.resolve({done:true,code:'VPN-OWN-133',status:saved});}
    if(a[0]==='enable'){saved=Object.assign({},saved,{mode:'enabling',enable:{code:'VPN-OWN-135',t:1}});
      return Promise.resolve({done:true,code:'VPN-OWN-135',status:saved});}
    if(a[0]==='restore'){saved=Object.assign({},saved,{mode:'off'});
      return Promise.resolve({done:true,code:'VPN-OWN-058',status:saved});}
    if(a[0]==='off'){saved={full_control:{setting:false,consent:0,warning_version:1,allowed:false,code:'VPN-OWN-129'},mode:'off'};
      return Promise.resolve({done:true,code:'VPN-OWN-134',status:saved});}
    return Promise.resolve({done:false,code:'VPN-OWN-130',status:saved});};
  const box_v=box.OV_WARNING.version;
  const timers=[];
  const ov=box.ovCreate({t,esc,rpcCall,ownStatus:()=>rpcCall('ownvpn_status',[])(),modal:()=>(mb=fakeBox()),later:(f,ms)=>timers.push([f,ms])});
  const m=ov.open();await flush();
  assert.deepStrictEqual(calls.map(c=>c[0]),['ownvpn_status'],'opening only reads');
  assert(mb.html.includes('data-ov="full_control">')&&!mb.html.includes('data-ov="confirm"'),'modal: unticked by default');
  const press=(k,checked)=>m.click({target:{closest:()=>({checked,getAttribute:()=>k})}});
  press('full_control',true);await flush();
  assert(mb.html.includes('data-ov="confirm"')&&calls.length===1,'ticking shows the warning, writes nothing');
  press('cancel');await flush();
  assert(!mb.html.includes('data-ov="confirm"')&&calls.length===1,'cancel writes nothing');
  press('full_control',true);press('confirm');await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[1])),['ownvpn',['action','version'],['confirm',box_v]]);
  assert(mb.html.includes('data-ov-answer="done"')&&mb.html.includes('005-015-133'),'answer: code + numeric code');
  assert(mb.html.includes('data-ov="full_control" checked'),'saved setting shown ticked');
  // part 5: step 2 is a separate button; the confirmation itself enabled nothing
  assert(mb.html.includes('data-ov="enable"')&&!mb.html.includes('data-ov="restore"')&&calls.length===2,'enable after confirm; no return button while the mode is off (a12-94 B-02 / B-09)');
  press('enable');await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[2])),['ownvpn',['action','version'],['enable',0]]);
  assert(mb.html.includes('005-015-135')&&!mb.html.includes('data-ov="enable"'),'enable: 135 + no second enable button');
  assert.strictEqual(timers.length,1,'the status is read again later');
  saved=Object.assign({},saved,{mode:'on',enable:{code:'VPN-OWN-051',t:2}});
  timers.shift()[0]();await flush();await flush();
  assert.strictEqual(calls[3][0],'ownvpn_status');
  assert(mb.html.includes('data-ov-enable="VPN-OWN-051"')&&mb.html.includes('005-015-051'),'final enable code shown');
  assert.strictEqual(timers.length,0,'polling stops at the final code');
  assert(mb.html.includes('data-ov="restore"')&&!mb.html.includes('data-ov="enable"'),'mode on: the return button, no enable (B-09)');
  press('restore');await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[4])),['ownvpn',['action','version'],['restore',0]]);
  assert(mb.html.includes('005-015-058'),'restore answered with 058');
  // -73 indep: «Обновить из GL» = action refresh (in the background: 173, then the status is read again until the final code)
  assert(mb.html.includes('data-ov="refresh"'),'the refresh button');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ov.request('refresh'))),{action:'refresh',version:0});
  saved=Object.assign({},saved,{store:{servers:12,tunnels:5,lists:2,how:'import',last_sync:'diff',refresh:null}});
  const n0=calls.length;
  press('refresh');await flush();
  assert(calls.length===n0&&mb.html.includes('data-ov-refresh-ask="1"'),'B-03: «Обновить из GL» asks first (the glDlg words), sends nothing');
  press('refresh_yes');await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[n0])),['ownvpn',['action','version'],['refresh',0]]);
  assert(mb.html.includes('data-ov-store="12"')&&mb.html.includes('005-015-169'),'the copy of the module and the GL difference shown');
  calls.splice(n0,1);
  calls.splice(2,3);
  press('full_control',false);await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[2])),['ownvpn',['action','version'],['off',0]]);
  assert(mb.html.includes('005-015-134'),'off answered with 134');
  // a lost answer: result unknown, the status is read again, nothing is repeated
  const lostRpc=(m)=>()=>m==='ownvpn'?Promise.reject(new Error('x')):Promise.resolve(saved);
  const lost=box.ovCreate({t,esc,modal:()=>(mb=fakeBox()),rpcCall:lostRpc,ownStatus:()=>lostRpc('ownvpn_status')()});
  const m2=lost.open();await flush();
  m2.click({target:{closest:()=>({checked:true,getAttribute:()=>'full_control'})}});
  m2.click({target:{closest:()=>({getAttribute:()=>'confirm'})}});await flush();await flush();await flush();
  assert(mb.html.includes('data-ov-answer="unknown"'),'lost answer = result unknown');
  // every module code is in the page table with its numeric code
  const codes=Object.keys(box.OV_CODES);
  assert(codes.length>=134);
  codes.forEach(k=>assert.strictEqual(box.OV_CODES[k][0],'005-015-'+k.slice(8),k));
  // the Help topic: one copy, in help_panel.inc.js, HELP_TOPICS shape
  const hp=fs.readFileSync(path.join(root,'help_panel.inc.js'),'utf8');
  const i=hp.indexOf("HELP_TOPICS.push({id:'own-vpn'");assert(i>0,'help topic own-vpn');
  const hb={HELP_TOPICS:[]};vm.createContext(hb);
  vm.runInContext(hp.slice(i),hb);  // the last topic of the file
  const h=hb.HELP_TOPICS[0];
  assert(h.id==='own-vpn'&&h.title.length===2&&h.when.length===2&&h.steps.every(s=>s.t.length===2));
  console.log('OWNVPN-UI OK '+n+' languages, '+codes.length+' codes, modal + help');
})().catch(e=>{console.error(e);process.exit(1);});
