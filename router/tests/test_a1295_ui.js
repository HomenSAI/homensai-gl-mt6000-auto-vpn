// a12-95 (Fable final review of -94: private/fix-a1270/FABLE-REVIEW-94-UI.ru.md; critics' lows UI-REVIEW-93-A / -B): the page side.
//  F94-02  with «GL + Авто» the «Свой VPN» sub-pages «Режим и мост» and «Остановки» are reachable and editable (the window's link lands on
//          rows that exist), with the note that the values act at the next start of «Свой VPN»
//  F94-05  «всегда · подтверждено» only on status.guard.ok (the module's own verdict)
//  F94-06  a save the page asked the risk for carries ack:'risk'
//  F94-10  «Auto после возврата» is shown in the band with its time limit and «Отменить»; an expired one never starts Auto
//  A-20    with «Свой VPN» «Добавить VPN» leads to «Серверы и линии»
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const ST=over=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:'on',bridge_confirm:60,stops:{master:'on',rules:{}}}},CAR,over||{});
async function own(lang,status){const p=load({lang,answers:{ownvpn_status:()=>status}});p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();return p;}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- F94-02: GL + Auto keeps the own-VPN settings reachable and editable ----------
    {
      const p=load({lang});p.T.snap();
      assert.equal(p.T.infoSnap().src,'gl',lang+' the GL scene');
      assert.deepEqual(p.T.ssetList().map(x=>x[0]),['auto','mode','servers','rules','stops','journal','system','stick','tg'],lang+' F94-02: GL sub-pages keep «Режим и мост» and «Остановки»');
      p.T.HV.page='settings';p.T.HV.sset=null;let h=p.T.pages.settingsOne();
      assert(h.includes('data-sset="auto"')&&h.includes('data-v="mode"')&&h.includes('data-v="stops"'),lang+' F94-02: «Режим и Auto» is the default and links both pages');
      assert(h.includes('data-own-off'),lang+' F94-02: the tab group says «Свой VPN (выключен)»');
      p.T.HV.sset='mode';h=p.T.pages.settingsOne();
      assert(h.includes('data-sset="mode"')&&h.includes('data-own-off-note')&&h.includes('data-row="bridge"')&&h.includes('data-row="hold_gl"'),lang+' F94-02: the window link lands on the bridge / hold rows');
      assert(/id="st-bridge"[^>]*data-setrow="bridge"/.test(h)&&!/id="st-bridge"[^>]*disabled/.test(h),lang+' F94-02: the bridge row is editable while GL leads');
      assert(h.includes(ru?'Настройки › Свой VPN › ':'Settings › Own VPN › '),lang+' F94-02: the crumb names «Свой VPN»');
      p.T.HV.sset='stops';h=p.T.pages.settingsOne();
      assert(h.includes('data-sset="stops"')&&h.includes('data-stops')&&h.includes('data-own-off-note'),lang+' F94-02: «Остановки» with GL leading');
      // A-20: with GL leading the product's «Добавить VPN-канал» stays
      assert(p.T.vpnAddBtn().includes('data-act="vpnadd"'),lang+' A-20: GL keeps «Добавить VPN-канал»');
    }
    {
      const p=await own(lang,ST());
      assert.deepEqual(p.T.ssetList().map(x=>x[0]),['mode','servers','rules','stops','journal','system','stick','tg'],lang+' own VPN: the sub-pages as before');
      p.T.HV.page='settings';p.T.HV.sset='mode';const h=p.T.pages.settingsOne();
      assert(!h.includes('data-own-off-note'),lang+' own VPN: no «выключен» note');
      assert(p.T.vpnAddBtn().includes('data-vpnadd-own')&&p.T.vpnAddBtn().includes('data-v="servers"'),lang+' A-20: own VPN adds files on «Серверы и линии»');
    }
    // ---------- F94-05: the chip follows status.guard.ok ----------
    {
      const chip=async st=>{const p=await own(lang,st);p.T.HV.page='settings';p.T.HV.sset='mode';const h=p.T.pages.settingsOne();return (h.match(/id="st-net_lan" data-fixed="([a-z]+)"/)||[])[1];};
      assert.equal(await chip(ST({guard:{nft:true,ipt:null,ok:true}})),'on',lang+' F94-05: ok = confirmed');
      assert.equal(await chip(ST({guard:{nft:true,ipt:false,ok:false}})),'missing',lang+' F94-05: the iptables part lost = not confirmed');
      assert.equal(await chip(ST({guard:{nft:false,ipt:true,ok:false}})),'missing',lang+' F94-05: no nft table = not confirmed');
    }
    // ---------- F94-06: the risk confirmation travels with the request ----------
    {
      const p=await own(lang,ST()),T=p.T;
      const pace=T.SETTINGS_TABLE.find(r=>r.save&&r.save.action==='set:ovpn_login_pace');
      assert(pace,'the pace row');
      assert.deepEqual(T.setCall(pace,7),['ownvpn',['action','version','ack'],['set:ovpn_login_pace',7,'risk']],lang+' F94-06: a risky save carries ack');
      assert.deepEqual(T.setCall(pace,4),['ownvpn',['action','version'],['set:ovpn_login_pace',4]],lang+' F94-06: a safe save does not');
      assert.deepEqual(T.setCall(T.setRow('bridge'),false),['ownvpn',['action','version'],['set:bridge',0]],lang+' F94-06: the bridge needs no ack');
    }
    // ---------- F94-10 superseded by a12-97 B-05: no «Auto после возврата» promise any more (Auto is off in this release) ----------
    {
      const p=load({lang,scn:'off',autoRetired:true});p.T.snap();const T=p.T;
      T.OVT.autoAfter=true;T.OVT.autoUntil=Date.now()+5*60*1000;T.snap();  // a stale flag of an older page code changes nothing
      const b=T.B['sh.bandr']();
      assert(!b.includes('data-auto-after')&&!b.includes('autoafteroff'),lang+' B-05: the band never promises Auto after the return');
      assert(b.includes('data-auto-retired="VPN-INST-187"')&&/VPN-INST-187 \(005-003-187\) — /.test(b.replace(/<[^>]*>/g,'')),lang+' B-05: the band says Auto is off with code (numeric code) — decoding');
      assert(T.ovAutoAfterLeft===undefined,lang+' B-05: the promise timer is gone');
    }
  }
  console.log('PASS: a12-95 page: GL keeps the own-VPN settings editable, guard.ok chip, risk ack, Auto-after limit, add-VPN by mode');
})().catch(e=>{console.error(e);process.exit(1);});
