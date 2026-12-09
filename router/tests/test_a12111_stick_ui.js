// a12-111 (owner 29.11 13:48 «Флешка» page accepted; owner 29.11 / 30.11 stick trust A/C, PIN with the Telegram recovery): the page
// «Настройки › Флешка» (ui/stick.js) and the PIN gate of the stick actions.
//  - status.stick {mode, pin, tries, locked, reset, hist, known} + status.logs / glog / flash_wear -> passport, trust, PIN, history
//  - trust A/C, «Использовать эту флешку», «Забыть флешку», «Подготовить», «Безопасно извлечь» ask the PIN when one is set (password field)
//  - RPC ownvpn usb_trust / usb_pin (set | clear | reset-ask | reset) / usb_eject / usb_stick with token = the PIN
'use strict';
const assert=require('assert');
const {load,strip}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const KNOWN={vendor:'SanDisk',model:'Ultra Fit',size_mb:14800,label:'HSDATA',sn:'5D74',weak:0,seen:'2026-11-30'};
const HIST=[{sn:'5372',vendor:'Kingston',model:'DataTraveler',size_mb:7400,label:'HSLOGS',weak:0,first:'2026-11-30',last:'2026-11-30',state:'unknown',how:'seen'},
  {sn:'5D74',vendor:'SanDisk',model:'Ultra Fit',size_mb:14800,label:'HSDATA',weak:0,first:'2026-11-29',last:'2026-11-30',state:'trusted',how:'first'}];
const ST=over=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:'on',usb_logs:1,usb_warn_new:1,stops:{master:'on',rules:{}}},
  logs:{setting:1,target:'usb',free_mb:900,fs:'ext4',dir:'HomenSAI/GL-MT3000'},glog:{on:true,usb_days:7,usb:{oldest:1796000000000}},flash_wear:{pct_max:1.2},
  stick:{mode:'A',pin:1,pin_t:1796000000,tries:5,hist:HIST,known:KNOWN}},CAR,over||{});
async function page(lang,status,answer){
  const p=load({lang,answers:{ownvpn_status:()=>status,ownvpn:answer||(()=>({done:true,code:'VPN-OWN-623'}))}});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  p.ms=[];p.T.HV.testModal=o=>{p.ms.push(o);return {remove(){}};};p.ts=[];p.T.HV.testToast=m=>{p.ts.push(m);};
  return p;
}
function el(ds){return {dataset:ds,getAttribute:n=>{const k=n.replace(/^data-/,'');return ds[k]!==undefined?String(ds[k]):null;}};}
function click(p,ds){
  p.T.HV.root=p.T.HV.root||{contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){}};
  p.T.onClick({target:{closest:()=>el(ds)},preventDefault(){}});
}
function bg(vals){return {querySelector:sel=>{for(const k of Object.keys(vals))if(sel.includes(k))return {value:vals[k],checked:true,getAttribute:()=>null};return null;}};}
async function rpc(p,action,n){
  for(let i=0;i<30&&p.calls.filter(c=>c.method==='ownvpn'&&c.args[0]===action).length<(n||1);i++)await flush();
  const all=p.calls.filter(c=>c.method==='ownvpn'&&c.args[0]===action);return all[(n||1)-1];
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    { // the page
      const p=await page(lang,ST());
      assert(p.T.SSET_PROD.some(x=>x[0]==='stick'),lang+' «Флешка» is a Settings sub-page');
      const h=p.T.B['stick.page']();
      for(const need of ['data-stick-page','data-stick-passport','data-stick-trust','data-stick-pin','data-stick-history','data-stick-glog','data-stick-wear','data-stick-free','data-stick-fsck'])
        assert(h.includes(need),lang+' '+need);
      assert(h.includes('5D74')&&h.includes('5372')&&h.includes('SanDisk'),lang+' the passport and the history (last 4 of a serial)');
      assert(h.includes('data-k="trust" data-v="A" aria-pressed="true"')&&h.includes('data-k="trust" data-v="C" aria-pressed="false"'),lang+' the trust mode A is on');
      assert(h.includes(ru?'PIN-код задан':'The PIN is set')&&h.includes('data-k="pinclear"')&&h.includes('data-k="forgot"'),lang+' the PIN state and actions');
      assert(h.includes('data-k="eject"')&&h.includes('INDEX.html')&&h.includes('900'),lang+' eject, INDEX.html, the free space');
      assert(h.includes('data-act="sset" data-v="system"'),lang+' the link to the flash-wear indicator');
      assert(!/[0-9a-f]{32}/.test(h),lang+' never a hash or a salt');
      const s=p.T.pages.settingsOne;p.T.HV.page='settings';p.T.HV.sset='stick';
      assert(s().includes('data-stick-page'),lang+' Settings › Флешка renders the page');
      // trust C with the PIN
      click(p,{act:'stick',k:'trust',v:'C'});
      assert(p.ms.length===1&&p.ms[0].body.includes('data-stk-pin'),lang+' the PIN window');
      p.ms[0].buttons[1].fn(bg({'data-stk-pin':'12'}));
      assert(!p.calls.some(c=>c.method==='ownvpn'&&c.args[0]==='usb_trust'),lang+' not 4 digits: nothing sent');
      p.ms[0].buttons[1].fn(bg({'data-stk-pin':'1234'}));
      const c=await rpc(p,'usb_trust');
      assert(c&&c.args[2]==='C'&&c.args[4]==='1234'&&c.params.includes('token'),lang+' RPC usb_trust text=C token=PIN');
      // eject
      click(p,{act:'stick',k:'eject'});
      p.ms[p.ms.length-1].buttons[1].fn(bg({}));
      p.ms[p.ms.length-1].buttons[1].fn(bg({'data-stk-pin':'1234'}));
      const e=await rpc(p,'usb_eject');
      assert(e&&e.args[4]==='1234',lang+' RPC usb_eject with the PIN');
      // the unknown stick: accept asks the PIN, refuse does not
      const q=await page(lang,ST({logs:{setting:1,target:'internal',why:'unknown',code:'VPN-OWN-413',unk:{token:'u100',dev:'/dev/sda1',new:HIST[0],was:KNOWN}}}));
      click(q,{act:'usbstick',do:'refuse',token:'u100'});
      const r=await rpc(q,'usb_stick');
      assert(r&&r.args[2]==='refuse'&&r.args[4]==='',lang+' «Не использовать» needs no PIN');
      click(q,{act:'usbstick',do:'accept',token:'u100'});
      assert(q.ms.length===1&&q.ms[0].body.includes('data-stk-pin'),lang+' «Использовать» asks the PIN');
      q.ms[0].buttons[1].fn(bg({'data-stk-pin':'4321'}));
      const a=await rpc(q,'usb_stick',2);
      assert(a&&a.args[2]==='accept'&&a.args[3]==='u100'&&a.args[4]==='4321',lang+' RPC usb_stick accept with the PIN');
    }
    { // no PIN: set it, forgot flow, the actions go at once
      const p=await page(lang,ST({stick:{mode:'C',pin:0,hist:[]}}));
      const h=p.T.B['stick.page']();
      assert(h.includes(ru?'PIN-код не задан':'No PIN')&&h.includes(ru?'Пока ни одной':'None yet')&&!h.includes('data-k="pinclear"'),lang+' no PIN, empty history');
      click(p,{act:'stick',k:'trust',v:'A'});
      const c=await rpc(p,'usb_trust');
      assert(c&&c.args[2]==='A'&&c.args[4]==='',lang+' without a PIN the trust mode goes at once');
      click(p,{act:'stick',k:'pinset'});
      const m=p.ms[p.ms.length-1];
      assert(m.body.includes('VPN-OWN-626')&&!m.body.includes('data-stk-cur'),lang+' set: Telegram needed, no current PIN field');
      m.buttons[1].fn(bg({'data-stk-new1':'2468','data-stk-new2':'2469'}));
      assert(!p.calls.some(x=>x.args[0]==='usb_pin'),lang+' the PINs differ: nothing sent');
      m.buttons[1].fn(bg({'data-stk-new1':'2468','data-stk-new2':'2468'}));
      const s=await rpc(p,'usb_pin');
      assert(s&&s.args[2]==='set'&&s.args[3]==='2468'&&s.args[4]==='',lang+' RPC usb_pin set');
      click(p,{act:'usbforget'});
      p.ms[p.ms.length-1].buttons[1].fn();
      const f=await rpc(p,'usb_stick');
      assert(f&&f.args[2]==='forget',lang+' forget without a PIN goes at once');
    }
    { // forgot the PIN: the code to Telegram, then the code + the new PIN
      const p=await page(lang,ST(),()=>({done:true,code:'VPN-OWN-627'}));
      click(p,{act:'stick',k:'forgot'});
      p.ms[p.ms.length-1].buttons[1].fn();
      const a=await rpc(p,'usb_pin');
      assert(a&&a.args[2]==='reset-ask',lang+' reset-ask');
      for(let i=0;i<20&&p.ms.length<2;i++)await flush();
      const m=p.ms[p.ms.length-1];
      assert(m.body.includes('data-stk-code'),lang+' step 2: the code field');
      m.buttons[1].fn(bg({'data-stk-code':'7kq2-m9xd','data-stk-new1':'1357','data-stk-new2':'1357'}));
      const b=await rpc(p,'usb_pin',2);
      assert(b&&b.args[2]==='reset'&&b.args[3]==='1357'&&b.args[4]==='7kq2-m9xd',lang+' reset with the code');
      const h=strip(p.T.B['stick.page']());
      assert(!h.includes('1357'),lang+' a PIN is never painted');
    }
  }
  console.log('test_a12111_stick_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
