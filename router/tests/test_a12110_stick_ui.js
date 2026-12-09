// 30.11 (a12-110; owner 30.11 ~13:00 «Флешку, которая изначально используется, записать (серийный номер) во флеш роутера; если флешка
// поменялась - предупреждение ... использовать ли эту флешку или нет»): the page side of the stick identity.
//  - status.logs.unk {token, dev, new, was, refused}: the card «Флешка неизвестна» with both sticks (the last 4 characters of a serial only)
//    and «Использовать эту флешку» / «Не использовать» -> RPC ownvpn usb_stick text=accept|refuse name=<token>
//  - «Забыть флешку…» (a confirmation) -> RPC ownvpn usb_stick text=forget
//  - the row «Предупреждать о новой флешке» (usb_warn_new, on by default) in section 1
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const ST=over=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:'on',usb_logs:1,usb_warn_new:1,stops:{master:'on',rules:{}}}},CAR,over||{});
const UNK={token:'u100',dev:'/dev/sda1',new:{vendor:'Kingston',model:'DataTraveler',size_mb:7400,label:'HSLOGS',sn:'5372',weak:0},
  was:{vendor:'SanDisk',model:'Ultra Fit',size_mb:14800,label:'HSLOGS',sn:'5D74',weak:0,seen:'2026-11-29'}};
async function page(lang,status){
  const p=load({lang,answers:{ownvpn_status:()=>status}});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();return p;
}
function click(p,ds){
  p.T.HV.root=p.T.HV.root||{contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){}};
  p.T.onClick({target:{closest:()=>({dataset:ds,getAttribute:()=>null})},preventDefault(){}});
}
async function call(p,what){
  for(let i=0;i<20&&!p.calls.some(c=>c.method==='ownvpn'&&c.args[0]==='usb_stick'&&c.args[2]===what);i++)await flush();
  return p.calls.find(c=>c.method==='ownvpn'&&c.args[0]==='usb_stick'&&c.args[2]===what);
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    {
      const p=await page(lang,ST({logs:{setting:1,target:'internal',why:'unknown',code:'VPN-OWN-413',unk:UNK}}));
      const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
      assert(h.includes('data-usb-unknown="u100"')&&h.includes(ru?'Флешка неизвестна':'The stick is unknown')&&h.includes('VPN-OWN-413'),lang+' the card of the unknown stick');
      assert(h.includes('5372')&&h.includes('5D74')&&h.includes('Kingston')&&h.includes('SanDisk')&&h.includes('2026-11-29'),lang+' both sticks (last 4 of the serials, the last use)');
      assert(h.includes('data-act="usbstick" data-do="accept" data-token="u100"')&&h.includes('data-act="usbstick" data-do="refuse" data-token="u100"'),lang+' the two buttons');
      assert(h.includes(ru?'Использовать эту флешку':'Use this stick')&&h.includes(ru?'Не использовать':'Do not use'),lang+' the button words');
      assert(h.includes(ru?'неизвестная флешка ждёт вашего решения':'an unknown stick waits for your choice'),lang+' the logs line names the code');
      click(p,{act:'usbstick',do:'accept',token:'u100'});
      const c=await call(p,'accept');
      assert(c&&c.args[3]==='u100'&&c.params.includes('text')&&c.params.includes('name'),lang+' RPC ownvpn usb_stick text=accept name=u100');
      const q=await page(lang,ST({logs:{setting:1,target:'internal',why:'unknown',code:'VPN-OWN-413',unk:UNK}}));
      click(q,{act:'usbstick',do:'refuse',token:'u100'});
      const d=await call(q,'refuse');
      assert(d&&d.args[3]==='u100',lang+' RPC ownvpn usb_stick text=refuse');
    }
    {
      const p=await page(lang,ST({logs:{setting:1,target:'internal',why:'refused',unk:Object.assign({refused:1},UNK)}}));
      const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
      assert(h.includes('data-usb-unknown')&&!h.includes('data-do="accept"')&&h.includes(ru?'Не использовать»':'Do not use»'),lang+' refused: no buttons until removed');
      const q=await page(lang,ST({logs:{setting:1,target:'usb',free_mb:900}}));
      assert(!q.T.setRowHTML(q.T.setRow('usb_logs')).includes('data-usb-unknown'),lang+' no card for a known stick');
      const r=await page(lang,ST({logs:{setting:0,target:'internal',unk:UNK}}));
      assert(!r.T.setRowHTML(r.T.setRow('usb_logs')).includes('data-usb-unknown'),lang+' no card while the stick is off');
    }
    {
      const p=await page(lang,ST({logs:{setting:1,target:'usb',free_mb:900}}));
      const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
      assert(h.includes('data-act="usbforget"'),lang+' «Забыть флешку…»');
      const ms=[];p.T.HV.testModal=o=>{ms.push(o);return {remove(){}};};
      click(p,{act:'usbforget'});
      assert(ms[0]&&ms[0].body.includes('VPN-OWN-414'),lang+' the confirmation');
      ms[0].buttons[1].fn();
      const c=await call(p,'forget');
      assert(c&&c.args[3]==='',lang+' RPC ownvpn usb_stick text=forget');
      const row=p.T.setRow('usb_warn_new');
      assert(row&&row.sec===1&&row.ctl==='toggle'&&row.def===true&&row.save.kind==='ownvpn'&&row.save.action==='set:usb_warn_new',lang+' the setting row (on by default)');
      assert(row.help[0].includes('VPN-OWN-413')&&!/[А-Яа-яЁё]/.test(row.help[1]),lang+' the help RU / EN');
    }
  }
  console.log('test_a12110_stick_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
