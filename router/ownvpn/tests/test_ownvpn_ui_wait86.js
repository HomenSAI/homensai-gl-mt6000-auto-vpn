// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// a12-86 (stand -83 26.11 21:32): the owner's «enable» waits while GL still switches (status.enable VPN-OWN-310, mode off). The window
// «Свой VPN» (router/ui/ownvpn.js) shows the wait with its code, keeps reading the status past the old 40 reads (up to
// 12 min) and stops at the final code; it never presses anything again. A press during the wait (answer 310) reads on as well.
// usage: node router/ownvpn/tests/test_ownvpn_ui_wait86.js [<router>]
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=process.argv[2]||path.join(__dirname,'..','..');
const box={};
vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(root,'ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')+
  '\nthis.OV_CODES=OV_CODES;this.ovCreate=ovCreate;',box);
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
for(const c of ['VPN-OWN-310','VPN-OWN-311','VPN-OWN-312'])assert(box.OV_CODES[c],c+' in the page code table');
for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='ru'?ru:en;
  const ov=box.ovCreate({t,esc});
  let h=ov.html({mode:'off',full_control:FC,enable:{code:'VPN-OWN-310',t:1,wait:600}});
  assert(h.includes('data-ov-enable="VPN-OWN-310"')&&h.includes('005-015-310'),lang+' the wait: code + numeric code');
  assert(h.includes('data-ov-enable-wait="1"')&&h.includes(t('Включение ждёт','Enabling is waiting')),lang+' the wait explained');
  // a12-108 UI audit: the wait is cancelled by its own button (RPC ownvpn restore with the mode off -> VPN-OWN-312), not by the hidden «return»
  assert(h.includes('data-ov="enable_cancel"')&&h.includes(t('отменяет его (VPN-OWN-312)','cancels it (VPN-OWN-312)')),lang+' how to cancel');
  h=ov.html({mode:'off',full_control:FC,enable:{code:'VPN-OWN-311',t:2}});
  assert(h.includes('005-015-311')&&!h.includes('data-ov-enable-wait'),lang+' the final code, no wait line');
  h=ov.html({mode:'on',full_control:FC,enable:{code:'VPN-OWN-310',t:1}});
  assert(!h.includes('data-ov-enable-wait'),lang+' no wait line once the mode is on');
}
function fakeBox(){
  const b={html:'',querySelector:()=>slot,addEventListener(){}};
  const slot={set innerHTML(v){b.html=v;},get innerHTML(){return b.html;}};
  return b;
}
const flush=()=>new Promise(r=>setImmediate(r));
(async()=>{
  const t=(ru,en)=>ru;
  for(const first of ['VPN-OWN-135','VPN-OWN-310']){
    let saved={full_control:FC,mode:'off'},mb=null;const calls=[],timers=[];
    const rpcCall=(m)=>(...a)=>{calls.push([m,a]);
      if(m==='ownvpn_status')return Promise.resolve(saved);
      if(a[0]==='enable'){saved=Object.assign({},saved,{enable:{code:first,t:1}});
        return Promise.resolve({done:first==='VPN-OWN-135',code:first,status:saved});}
      return Promise.resolve({done:false,code:'VPN-OWN-130',status:saved});};
    const ov=box.ovCreate({t,esc,rpcCall,ownStatus:()=>rpcCall('ownvpn_status')(),modal:()=>(mb=fakeBox()),later:(f)=>timers.push(f)});
    const m=ov.open();await flush();
    m.click({target:{closest:()=>({getAttribute:()=>'enable'})}});await flush();await flush();
    assert(mb.html.includes(first.slice(-3))&&timers.length===1,first+': answered, the status is read again later');
    saved=Object.assign({},saved,{enable:{code:'VPN-OWN-310',t:2,wait:600}});
    let reads=0;
    while(timers.length&&reads<60){timers.shift()();await flush();await flush();reads++;}
    assert.strictEqual(reads,60,first+': 60 reads (3 min) of the wait and still reading (the old limit was 40)');
    assert(mb.html.includes('data-ov-enable-wait="1"'),first+': the wait shown');
    assert.strictEqual(calls.filter(c=>c[0]==='ownvpn').length,1,first+': one press only');
    saved=Object.assign({},saved,{mode:'on',enable:{code:'VPN-OWN-051',t:3}});
    timers.shift()();await flush();await flush();
    assert(mb.html.includes('data-ov-enable="VPN-OWN-051"')&&!mb.html.includes('data-ov-enable-wait'),first+': the final code');
    assert.strictEqual(timers.length,0,first+': reading stops at the final code');
    // a wait that never ends: the reads are bounded (240 = 12 min), nothing pressed again
    saved={full_control:FC,mode:'off',enable:{code:'VPN-OWN-310',t:1}};
    const t2=[];let mb2=null;
    const ov2=box.ovCreate({t,esc,rpcCall:(mm)=>(...a)=>Promise.resolve(mm==='ownvpn'?{done:false,code:'VPN-OWN-310',status:saved}:saved),
      ownStatus:()=>Promise.resolve(saved),modal:()=>(mb2=fakeBox()),later:(f)=>t2.push(f)});
    const m2=ov2.open();await flush();
    m2.click({target:{closest:()=>({getAttribute:()=>'enable'})}});await flush();await flush();
    let n=0;while(t2.length&&n<1000){t2.shift()();await flush();await flush();n++;}
    assert(n>=200&&n<=241,first+': bounded reads ('+n+')');
  }
  console.log('PASS a12-86 own VPN window: the enable wait (VPN-OWN-310) shown and read until the final code');
})().catch(e=>{console.error(e);process.exit(1);});
