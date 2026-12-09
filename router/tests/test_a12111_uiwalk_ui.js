// a12-111 UI walk (owner 01.12 ~07:00 «Интерфейс проверь. Менюшки, чтобы все работали. Все проверь полностью»; private/fix-a1270/ui111/
// UI-WALK-111.ru.md): the defects found by the user walk of the built page (RU / EN × 360 / 768 / 940 / 1280) stay fixed.
//  - a PIN / phrase window stays open on a wrong value (a short PIN, PINs that differ, a short recovery phrase): the button keeps the modal
//    (keep) and closes it only after a good value - before, the window closed first and the toast told the owner to start again
//  - «Флешка»: the router flash wear «~1,2 %» like «Система», the stick sizes with the decimal comma, the history is a stack of cards on a
//    phone (data-l), the passport is one column on a phone; the trust window names the mode chosen; the code range carries its numbers
//  - codes with the numeric code and the decoding: «Как запустить» of «Сравнение методов» (VPN-OWN-641), its toasts (640 / 641), the unknown
//    stick card (VPN-OWN-413), the window column «Пауза сервера после отказа» (VPN-OWN-127)
//  - «Серверы и линии»: one WireGuard account a line (its «Удалить аккаунт…» next to it), the legend items only are blocks (the decoding of
//    VPN-OWN-056 was cut at the card edge on a phone), «Новая полоса…»: each field under its caption
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT,CSS}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const KNOWN={vendor:'SanDisk',model:'Ultra Fit',size_mb:14800,label:'HSDATA',sn:'5D74',weak:0,seen:'2026-11-30'};
const HIST=[{sn:'5372',vendor:'Kingston',model:'DataTraveler',size_mb:7400,label:'HSLOGS',weak:0,first:'2026-11-30',last:'2026-11-30',state:'unknown',how:'seen'}];
const ST=over=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:'on',usb_logs:1,stops:{master:'on',rules:{}}},
  logs:{setting:1,target:'usb',free_mb:900,fs:'ext4',dir:'HomenSAI/GL-MT3000'},glog:{on:true,usb_days:7,usb:{oldest:1796000000000}},flash_wear:{pct_max:1.2,rated:30000,max_ec:360},
  stick:{mode:'A',pin:1,pin_t:1796000000,tries:5,hist:HIST,known:KNOWN},shadow:{on:true,days:7,k:1}},CAR,over||{});
async function page(lang,status){
  const p=load({lang,answers:{ownvpn_status:()=>status,ownvpn:()=>({done:true,code:'VPN-OWN-623'})}});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  p.ms=[];p.T.HV.testModal=o=>{p.ms.push(o);return {remove(){}};};p.ts=[];p.T.HV.testToast=m=>{p.ts.push(m);};
  return p;
}
function click(p,ds){
  p.T.HV.root=p.T.HV.root||{contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){}};
  p.T.onClick({target:{closest:()=>({dataset:ds,getAttribute:n=>{const k=n.replace(/^data-/,'');return ds[k]!==undefined?String(ds[k]):null;}})},preventDefault(){}});
}
// a modal background: the typed values + a _drop that records the close
function bg(vals){const b={dropped:0,_drop(){b.dropped++;},querySelector:sel=>{for(const k of Object.keys(vals))if(sel.includes(k))return {value:vals[k],checked:true,getAttribute:()=>null};return null;}};return b;}
const src=f=>fs.readFileSync(path.join(ROOT,'router/ui',f),'utf8');
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    { // the PIN window keeps its place on a wrong PIN and closes on a good one
      const p=await page(lang,ST());
      click(p,{act:'stick',k:'trust',v:'C'});
      const m=p.ms[0];assert(m&&m.buttons[1].keep===true,lang+' the PIN button keeps the window');
      assert(m.title.includes('C'),lang+' the trust window names the mode chosen');
      let b=bg({'data-stk-pin':'12'});m.buttons[1].fn(b);
      assert.equal(b.dropped,0,lang+' a short PIN: the window stays');assert(p.ts.some(x=>/4/.test(x)),lang+' a short PIN: the toast says 4 digits');
      b=bg({'data-stk-pin':'1234'});m.buttons[1].fn(b);assert.equal(b.dropped,1,lang+' a good PIN closes the window');
      click(p,{act:'stick',k:'pinset'});const s=p.ms[p.ms.length-1];assert(s.buttons[1].keep===true,lang+' «Сохранить PIN» keeps the window');
      b=bg({'data-stk-new1':'2468','data-stk-new2':'2469','data-stk-cur':'1234'});s.buttons[1].fn(b);assert.equal(b.dropped,0,lang+' PINs differ: the window stays');
      b=bg({'data-stk-new1':'2468','data-stk-new2':'2468','data-stk-cur':'1234'});s.buttons[1].fn(b);assert.equal(b.dropped,1,lang+' PINs equal: closed');
      // «Флешка»: the wear like «Система», sizes with the decimal comma, the history cards, the code range with its numbers
      const h=p.T.B['stick.page']();
      assert(h.includes(ru?'~1,2 %':'~1.2 %'),lang+' the flash wear «~1,2 %» like «Система»');
      assert(h.includes(ru?'14,5 ГБ':'14.5 GB')&&h.includes(ru?'7,2 ГБ':'7.2 GB'),lang+' the stick sizes with the decimal '+(ru?'comma':'point'));
      assert(/<table class="tbl shtab shcards small" data-stick-histtab>/.test(h)&&h.includes('data-l="'+(ru?'Даты':'Dates')+'"'),lang+' the history is a stack of cards on a phone');
      assert(h.includes('005-015-620…632'),lang+' the code range carries its numbers');
      // the unknown stick: the code with its number and decoding
      const q=await page(lang,ST({logs:{setting:1,target:'internal',why:'unknown',code:'VPN-OWN-413',unk:{token:'u1',dev:'/dev/sda1',new:HIST[0],was:KNOWN}}}));
      const u=q.T.B['stick.page']();assert(/data-cfull="VPN-OWN-413"/.test(u)&&u.includes('005-015-413'),lang+' VPN-OWN-413 with its number and decoding');
      assert(!u.includes('</b> (VPN-OWN-413)'),lang+' no bare «(VPN-OWN-413)»');
    }
  }
  // the source-level parts (the comparison card, the window, «Серверы и линии», the CSS of the phone layout)
  const sh=src('shadow.js');
  assert(/function shadowHowHTML\(\)\{return setCodes\(/.test(sh),'«Как запустить»: VPN-OWN-641 with its number and decoding');
  assert(sh.includes("codeText('VPN-OWN-641')")&&sh.includes("codeText('VPN-OWN-640')")&&!/\(VPN-OWN-64[01]\)'/.test(sh),'the run / stop toasts carry the code text');
  assert(src('ownvpn.js').includes('Пауза сервера после отказа — VPN-OWN-127 (005-015-127)'),'the window column: the code with its number');
  const ov=src('ovservers.js');
  assert(ov.includes("(p==='wg'?' '+acBtn(a):'');}).join(p==='wg'?'<br>':'; ')"),'one WireGuard account a line, its button next to it');
  assert((ov.match(/class="lbl lnf"/g)||[]).length===3,'«Новая полоса…»: the name, the sites and the place each on its line');
  const css=src('ovservers.css')+src('shell.css');
  assert(css.includes('.hvx .svp .legend2>span{display:inline-block;max-width:100%}')&&!css.includes('.hvx .svp .legend2 span{display:inline-flex'),'only the legend items are blocks');
  assert(css.includes('[data-stick-passport] .kv{grid-template-columns:minmax(0,1fr)')&&css.includes('.shtab.shcards[data-shadow-tab] td:first-child{display:block}'),'the phone layout of the passport and the method cell');
  // the built page carries the same CSS (generated ui<N>.css)
  const built=fs.readFileSync(CSS,'utf8');assert(built.includes('legend2>span')&&built.includes('data-stick-histtab'),'the generated stylesheet is rebuilt');
  assert(/keep:true,fn:function\(bg\)\{\s*var p1=/.test(src('shell.js'))||src('shell.js').includes("{t:t('Создать ключ','Create the key'),keep:true,fn:function(bg){"),'the recovery phrase window stays open on a wrong phrase');
  console.log('PASS: a12-111 UI walk - PIN windows stay on a wrong value, «Флешка» on a phone, codes with numbers, accounts a line, the legend, «Новая полоса»');
})().catch(e=>{console.error(e);process.exit(1);});
