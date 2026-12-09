// a12-84 (stand -83, private/ownvpn/ovtest-83/BATCH1-ANALYSIS.ru.md §4 finding 4): the «Свой VPN» window (router/ui/ownvpn.js) -
// the warm_best field «1–2» had min=1 but no max=2: a 3 went to the router and came back VPN-OWN-151. Now the field carries the router's
// bounds (py/ov_main MIN_SETTING / MAX_SETTING) and every number field of the window is checked like a number row of the settings table
// (shell.js setValid): a whole number within the field's min..max, else NOTHING is sent and the window says VPN-OWN-151.
// No browser: the window over a fake modal (like test_a1283_edge_ui.js E82-11).
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const ROOT=path.resolve(__dirname,'..','..');
const flush=()=>new Promise(r=>setTimeout(r,30));
(async()=>{
  const box={};vm.createContext(box);
  vm.runInContext(fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(ROOT,'router/ui/ownvpn.js'),'utf8')+'\nthis.ovCreate=ovCreate;',box);
  const t=(ru,en)=>ru,esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
  const st={mode:'on',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},
    settings:{hold_gl:true,bridge:'on',bridge_confirm:60,bridge_flap:2,bridge_flap_window:600,bridge_budget:3,bridge_window:3600,bridge_stable:300,walk_fresh:120,warm_best:1}};
  const calls=[];let html='';
  const fake={querySelector:()=>slot,addEventListener(){}},slot={set innerHTML(v){html=v;},get innerHTML(){return html;}};
  const ov=box.ovCreate({t,esc,modal:()=>fake,ownStatus:()=>Promise.resolve(st),
    rpcCall:()=>(...a)=>{calls.push(a);return Promise.resolve({done:true,code:'VPN-OWN-150',applies:'now',status:st});}});
  // the field itself
  const h=ov.html(st,{});
  // a12-94 (owner decision 5, A-12): the window only SHOWS warm_best (one place of change: Настройки › Свой VPN › Режим и мост)
  assert(!h.includes('data-ov-set=')&&h.includes('Запасных серверов на канал (1–2)</td><td class="mono">1</td>'),'warm_best is shown, never edited in the window');
  // the check, like shell.js setValid
  const field=(value,min,max,key)=>{const a={min:String(min),max:max==null?null:String(max)};const inv={};
    return {type:'number',value,getAttribute:k=>k==='data-ov-set'?key:(a[k]===undefined?null:a[k]),setAttribute:(k,v)=>{inv[k]=v;},inv};};
  for(const [v,ok] of [['1',true],['2',true],[' 2 ',true],['3',false],['0',false],['-1',false],['1.5',false],['',false],['abc',false],['1e0',true]])
    assert.strictEqual(ov.numOk(field(v,1,2,'set:warm_best')),ok,'numOk '+JSON.stringify(v));
  assert.strictEqual(ov.numOk(field('7',1,null,'set:x')),true,'no max: only the min holds');
  // the window: an out-of-range value is never sent, a valid one is
  const w=ov.open();await flush();
  const change=f=>w.change({target:{closest:sel=>sel==='[data-ov-set]'?f:null}});
  let f=field('3',1,2,'set:warm_best');change(f);await flush();
  assert.strictEqual(calls.length,0,'warm_best 3: nothing sent');
  assert(html.includes('data-ov-range="1"')&&html.includes('VPN-OWN-151'),'warm_best 3: the window says VPN-OWN-151');
  assert.strictEqual(f.inv['aria-invalid'],'true','the field is marked invalid');
  change(field('1.5',1,2,'set:warm_best'));await flush();
  assert.strictEqual(calls.length,0,'a fraction: nothing sent (before: parseInt sent 1)');
  change(field('0',1,3600,'set:bridge_confirm'));await flush();
  assert.strictEqual(calls.length,0,'a bridge row out of its range: nothing sent');
  change(field('2',1,2,'set:warm_best'));await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls)),[['set:warm_best',2]],'warm_best 2: saved');
  assert(!html.includes('data-ov-range="1"'),'the answer of the router replaces the refusal');
  console.log('PASS a12-84: the window field warm_best 1..2 and the range check of every number field (nothing out of range is sent)');
})().catch(e=>{console.error(e);process.exit(1);});
