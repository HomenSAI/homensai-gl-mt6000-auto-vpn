// a12-107 guest (stand -106, 29.11: the owner's phone on GL's guest Wi-Fi had no internet in «Own VPN»): the path of every LAN-side network of
// GL on the SHIPPED page (Настройки › Свой VPN › Режим и мост), fed by the preview's synthetic status (qa/ui-preview/fixture-own.js, nets):
//  - the rows «Гостевая сеть» and «Клиенты VPN-сервера» are live (no «пока не поддерживается»), a network GL does not have is disabled with
//    words, every other detected network (iot) gets its own row; LAN stays the fixed «always» row (no information lost);
//  - a choice sends RPC ownvpn net:<device> 0 / 1 / 2; «direct» asks the risk first and then carries ack:'risk' (the module refuses without it);
//  - the state band says which networks go through the VPN; the wizard step «Как работает» names the networks.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const FIX=fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8');
const flush=()=>new Promise(r=>setTimeout(r,30));

async function scene(sc,opts){
  opts=opts||{};let own=null;
  const answers=Object.assign({ownvpn_status:()=>own()},opts.answers||{});
  const p=load({lang:opts.lang||'ru',query:'&sc='+sc,answers});
  const box={location:{search:'?sc='+sc},URLSearchParams,Date,Math,document:{createElement:()=>({append(){},setAttribute(){}}),createTextNode:()=>({})},window:{}};
  box.window=box;vm.createContext(box);vm.runInContext(FIX,box);own=box.fixtureOwn;
  p.T.OVS.t=0;p.T.B.ovcard();await flush();
  p.T.snap();
  return p;
}

(async()=>{
  for(const lang of ['ru','en']){
    const p=await scene('own',{lang});const T=p.T,html=T.pages.settings();
    const row=id=>{const r=T.setRow(id);assert(r,id+': a row');return T.setRowHTML(r);};
    // the guest row: live, the device and its path from the module
    const g=row('net_guest');
    assert(!/ disabled/.test(g)&&!g.includes('VPN-OWN-328'),lang+': the guest row is live');
    assert(g.includes('data-net-dev="br-guest"')&&g.includes('data-net-mode="vpn"'),lang+': the guest network and its path');
    assert(/<option value="block"/.test(g)&&/<option value="direct"/.test(g)&&/<option value="vpn" selected/.test(g),lang+': three paths, through VPN chosen');
    // the VPN server clients: GL has no such network in this scenario - disabled with words, never «not supported»
    const v=row('net_vpns');
    assert(/ disabled aria-disabled="true"/.test(v)&&v.includes('data-net-absent="net_vpns"')&&!v.includes('VPN-OWN-328'),lang+': an absent network');
    // iot: a row of its own, switched off in GL but carried
    assert(html.includes('data-row="net_x_br_iot"'),lang+': the iot row');
    const i=row('net_x_br_iot');
    assert(i.includes('data-net-dev="br-iot"')&&i.includes(lang==='ru'?'выключена в GL':'switched off in GL'),lang+': iot off in GL');
    // LAN keeps its fixed row, in the order LAN, guest, VPN server clients, the other networks
    assert(/data-row="net_lan"[\s\S]*data-row="net_guest"[\s\S]*data-row="net_vpns"[\s\S]*data-row="net_x_br_iot"[\s\S]*data-row="hold_gl"/.test(html),lang+': the order');
    // the state band names the networks through the VPN
    T.ovSt().guard={ok:true};T.snap();  // the line is said only while the firewall holds the module table (B-06)
    const band=T.infoSnap().band.prot;
    assert(band.includes(lang==='ru'?'Через VPN: LAN, гостевая сеть, iot':'Through VPN: LAN, guest network, iot'),lang+': the band');
  }
  {
    const p=await scene('own',{answers:{ownvpn:()=>({done:true,code:'VPN-OWN-150',applies:'now'})}});const T=p.T;
    assert.deepEqual(T.setCall(T.setRow('net_guest'),'block'),['ownvpn',['action','version'],['net:br-guest',2]]);
    assert.deepEqual(T.setCall(T.setRow('net_guest'),'vpn'),['ownvpn',['action','version'],['net:br-guest',0]]);
    assert.deepEqual(T.setCall(T.setRow('net_guest'),'direct'),['ownvpn',['action','version','ack'],['net:br-guest',1,'risk']]);
    assert.equal(T.setCall(T.setRow('net_vpns'),'block'),null,'an absent network sends nothing');
    assert.equal(T.setRisk(T.setRow('net_guest'),'direct'),'direct');
    assert.equal(T.setRisk(T.setRow('net_guest'),'block'),null);
    // block: saved at once through the module RPC
    assert.equal(T.setInput({dataset:{setrow:'net_guest'},value:'block'}),true);
    let n=p.calls.length;
    assert.equal(await T.setSave('net_guest'),true,'block saved');
    const c=p.calls.slice(n).filter(x=>x.method==='ownvpn');
    assert.equal(c.length,1);assert.deepEqual(c[0].args,['net:br-guest',2]);
    // direct: the risk window first, nothing sent until the owner confirms
    assert.equal(T.setInput({dataset:{setrow:'net_guest'},value:'direct'}),true);
    n=p.calls.length;const m=p.modals.length;
    assert.equal(await T.setSave('net_guest'),false,'direct waits for the confirmation');
    assert.equal(p.calls.length,n,'nothing sent');
    assert.equal(p.modals.length,m+1,'the risk window');
    const mo=p.modals[p.modals.length-1];
    assert(/мимо VPN/.test(mo.title)&&mo.body.includes('VPN-OWN-411'),'the window says the risk and its code');
    mo.buttons[1].fn();await flush();
    const c2=p.calls.slice(n).filter(x=>x.method==='ownvpn');
    assert.equal(c2.length,1);assert.deepEqual(c2[0].args,['net:br-guest',1,'risk']);
    // an absent network takes no input
    assert.equal(T.setInput({dataset:{setrow:'net_vpns'},value:'block'}),false);
  }
  {
    const p=await scene('own',{});const T=p.T;T.HV.wmode='own';T.HV.step=2;
    const w=strip(T.wizard());
    assert(w.includes('по умолчанию идут через VPN модуля')&&w.includes('Сейчас: LAN — через VPN, гостевая сеть — через VPN, iot — через VPN'),'the wizard names the networks');
  }
  console.log('PASS a12-107 guest UI: live network rows (guest, VPN server clients, every other GL network), net:<device> 0/1/2, «direct» only after the risk window (ack risk), the band and the wizard name the networks');
})().catch(e=>{console.error(e);process.exit(1);});
