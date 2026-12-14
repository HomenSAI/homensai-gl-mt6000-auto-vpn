// a12-111 (owner 30.11 ~19:05, BACKLOG-110 item 27; correction 30.11 ~22:15): the time without internet per bridge position RIGHT AT the
// bridge switch - the router's estimate status.bridge_est (py/ov_estim + the Lua twin) on the page:
//  - the row «Мост через резерв другого протокола» (Настройки › Свой VPN › Режим и мост): the label, the help, the toggle stay (no info lost);
//    under the label a live part (data-b="bridgeest"): «Мост вкл. — интернет почти всегда; переход ≤ N с» (+ the outage guard only when the
//    module has the setting) and «Мост выкл. — режим максимальной защиты (строгий перебор) — до M без интернета на переборе (OpenVPN: H хостов
//    × ~X с ≈ …; WireGuard: W серверов × S с ≈ …)», the current position marked «сейчас», the source mark, the button «Как считается»
//  - «Как считается»: the formula with the numbers now, the step table (measurement / router statistics VPN-OWN-203), the measurement sources
//  - the same part in «Режим VPN», the wizard (its own box position) and the window «Свой VPN» (ctx.bridgeEst)
//  - nothing hardcoded: another pace / host count / guard in the status = other numbers; no guard setting = no guard words
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const M={br:{s:10,src:'measured',n:0},wg:{s:13,src:'measured',n:0},ov:{s:26,src:'measured',n:0}};
// = ov_estim.estimate of 10 OpenVPN hosts (gap 120, 6 per 600 s) + 10 WireGuard servers, no statistics (test_ov_estim111 ES-4)
const EST=o=>Object.assign({v:1,bridge:'on',possible:true,hosts:10,wg:10,gap:120,pace:6,window:600,hold:1800,min_n:5,step:M,ov_s:1106,wg_s:130,off_s:1236,on_s:10},o||{});
const ST=(est,bridge)=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:bridge||'on',bridge_confirm:60,stops:{master:'on',rules:{}}},bridge_est:est},CAR);
async function page(lang,status){
  const p=load({lang,answers:{ownvpn_status:()=>status}});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();return p;
}
function click(p,ds){
  p.T.HV.root=p.T.HV.root||{contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){}};
  p.T.onClick({target:{closest:()=>({dataset:ds,getAttribute:()=>null})},preventDefault(){}});
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- the row: both positions, the current one marked, the measured mark, the button ----------
    {
      const p=await page(lang,ST(EST()));
      const row=p.T.setRow('bridge');
      assert(row&&row.est==='bridge'&&row.ctl==='toggle'&&row.save.action==='set:bridge'&&row.topic==='own-bridge',lang+' the one bridge row keeps its toggle and save');
      const h=p.T.setRowHTML(row),s=strip(h);
      assert(h.includes('data-b="bridgeest"')&&h.includes('data-setrow="bridge"')&&h.includes(ru?'Мост через резерв другого протокола':'Bridge through the reserve of the other protocol'),lang+' the estimate sits in the row, the label and the toggle stay');
      assert(s.includes(ru?'Мост вкл. — интернет почти всегда; переход ≤ 10 с':'Bridge on - internet almost always; a switch ≤ 10 s'),lang+' bridge on: «интернет почти всегда; переход ≤ N с» '+s);
      assert(s.includes(ru?'Мост выкл. — режим максимальной защиты (строгий перебор) — до ~21 мин без интернета на переборе':'Bridge off - the maximum protection mode (strict walk) - up to ~21 min without internet during a walk'),lang+' bridge off: «до M мин» '+s);
      assert(s.includes(ru?'OpenVPN: 10 хостов × ~111 с ≈ ~19 мин; WireGuard: 10 серверов × 13 с ≈ ~3 мин':'OpenVPN: 10 hosts × ~111 s ≈ ~19 min; WireGuard: 10 servers × 13 s ≈ ~3 min'),lang+' the parts of the walk '+s);
      assert(/data-best="on" data-best-cur="1"/.test(h)&&!/data-best="off" data-best-cur/.test(h)&&s.includes(ru?'сейчас':'now'),lang+' the current position (on) is marked');
      assert(s.includes(ru?'оценка по замерам 26–30.11':'estimate by the measurements 26–30.11'),lang+' the measured mark');
      assert(h.includes('data-act="bridgeest"')&&s.includes(ru?'Как считается':'How it is computed'),lang+' the button «Как считается»');
      assert(!s.includes(ru?'страж простоя':'outage guard'),lang+' no guard setting in the status = no guard words (nothing hardcoded)');
      assert(s.includes(ru?'режим максимальной защиты (строгий перебор)':'the maximum protection mode (strict walk)'),lang+' the help names the off position');
      // the popup
      click(p,{act:'bridgeest'});
      const m=p.modals[p.modals.length-1];
      assert(m&&m.title===(ru?'Время без интернета: как считается':'Time without internet: how it is computed'),lang+' «Как считается» opens the popup');
      const b=strip(m.body);
      assert(b.includes('M = T(OpenVPN) + T(WireGuard) = ~19 '+(ru?'мин':'min')+' + ~3 '+(ru?'мин':'min')+' = ~21 '+(ru?'мин':'min')+' (1236 '+(ru?'с':'s')+')'),lang+' the formula with the numbers now '+b);
      assert(b.includes(ru?'промежуток 120 с, темп 6 входов за 600 с, шаг входа 26 с':'gap 120 s, pace 6 logins per 600 s, login step 26 s'),lang+' the login rules read from the status');
      assert(b.includes(ru?'Пауза отказавшего хоста OpenVPN (сейчас 1800 с)':'The hold of a failed OpenVPN host (now 1800 s)'),lang+' the hold the module runs with');
      assert(b.includes(ru?'Стенд 26.11 (GL-MT3000, сборка -80)':'Stand 26.11 (GL-MT3000, build -80)')&&b.includes(ru?'Опыт NordVPN 30.11':'NordVPN experiment 30.11'),lang+' the measurement sources (only here)');
      assert(m.body.includes('data-best-step="br"')&&m.body.includes('data-best-step="ov"')&&b.includes(ru?'замер (своих записей роутера 0 из 5 нужных)':'measurement (router records 0 of 5 needed)'),lang+' the step table');
      assert(m.body.includes('data-cfull="VPN-OWN-175"')&&m.body.includes('005-015-175</span>) — ')&&m.body.includes('data-cfull="VPN-OWN-055"'),lang+' codes = code + numeric code + decoding');
    }
    // ---------- bridge off, the guard, the router's own statistics, another pace ----------
    {
      const live={br:{s:9,src:'live',n:7,med_ds:52,p95_ds:84},wg:M.wg,ov:M.ov};
      const p=await page(lang,ST(EST({bridge:'off',outage:180,step:live,on_s:9,pace:3,ov_s:2426,off_s:2556}),'off'));
      const h=p.T.B.bridgeest(),s=strip(h);
      assert(/data-best="off" data-best-cur="1"/.test(h)&&!/data-best="on" data-best-cur/.test(h),lang+' bridge off: the off line is the current one');
      assert(s.includes(ru?'страж простоя: не больше ~3 мин (180 с) без интернета, пока есть живой сервер':'outage guard: at most ~3 min (180 s) without internet while a live server exists'),lang+' the guard of the setting '+s);
      assert(s.includes(ru?'переход ≤ 9 с':'a switch ≤ 9 s')&&s.includes(ru?'до ~43 мин':'up to ~43 min'),lang+' another status = other numbers (recomputed by the router)');
      assert(s.includes('VPN-OWN-203')&&s.includes(ru?'Уход на мост (от отказа до моста)':'Move to the bridge (from the failure to the bridge)'),lang+' the mark names the router statistics');
      const how=strip(p.T.bridgeEstHowHTML());
      assert(how.includes(ru?'7 перех., медиана 5,2 с, p95 8,4 с':'7 transitions, median 5.2 s, p95 8.4 s'),lang+' the live step: count, median, p95 '+how);
      assert(how.includes(ru?'темп 3 входов за 600 с':'pace 3 logins per 600 s'),lang+' the pace the owner set');
      const q=await page(lang,ST(EST({outage:0})));
      assert(strip(q.T.B.bridgeest()).includes(ru?'страж простоя выключен':'the outage guard is off'),lang+' guard 0 = off');
    }
    // ---------- a13-137 F12 (owner 13.12): the bridge off + online_strict off = the move onto a fresh «yes», not the strict walk ----------
    {
      const p=await page(lang,ST(EST({bridge:'off',strict:0,online:true,now_s:10}),'off'));
      const h=p.T.B.bridgeest(),s=strip(h);
      assert(/data-best="off" data-best-cur="1"/.test(h),lang+' F12: the off line is the current one');
      assert(s.includes(ru?'Мост выкл. — сразу на член пары со свежим «да» сайтов: переход ≤ 10 с':'Bridge off - at once onto the pair member with a fresh site «yes»: a switch ≤ 10 s')&&s.includes('VPN-OWN-712 ( 005-015-712 )'),lang+' F12: the default bridge-off estimate is the move '+s);
      assert(!s.includes(ru?'режим максимальной защиты (строгий перебор) — до':'the maximum protection mode (strict walk) - up to'),lang+' F12: the strict walk is not shown as the current behaviour');
      assert(s.includes(ru?'Строгий перебор (настройка «Строгое ожидание перебора своего протокола»): до ~21 мин':'The strict walk (the setting «Strict wait for the walk of the own protocol»): up to ~21 min'),lang+' F12: the strict variant named by its setting');
      const how=strip(p.T.bridgeEstHowHTML());
      assert(how.includes(ru?'Мост выкл. при выключенном строгом ожидании (умолчание)':'Bridge off with the strict wait off (the default)'),lang+' F12: the popup explains the default '+how);
      const q=await page(lang,ST(EST({bridge:'off',strict:1,online:false,now_s:1236}),'off'));
      assert(strip(q.T.B.bridgeest()).includes(ru?'Мост выкл. — режим максимальной защиты (строгий перебор) — до ~21 мин':'Bridge off - the maximum protection mode (strict walk) - up to ~21 min'),lang+' F12: online_strict 1 keeps the strict walk');
    }
    // ---------- no second protocol, no estimate ----------
    {
      const p=await page(lang,ST(EST({possible:false,hosts:0,ov_s:0,off_s:130,on_s:130})));
      const s=strip(p.T.B.bridgeest());
      assert(s.includes(ru?'мосту некуда переключиться — в паре нет второго протокола; как без моста: до ~3 мин без интернета':'the bridge has nowhere to go - the pair has no second protocol; as without the bridge: up to ~3 min without internet'),lang+' no other protocol '+s);
      assert(!s.includes('OpenVPN:'),lang+' no OpenVPN part without hosts');
      const q=await page(lang,ST(undefined));
      assert.strictEqual(q.T.B.bridgeest(),'',lang+' no estimate from the router = nothing invented');
      const h=q.T.setRowHTML(q.T.setRow('bridge'));
      assert(h.includes('data-setrow="bridge"')&&h.includes('data-b="bridgeest"'),lang+' the row stays whole');
    }
    // ---------- «Режим VPN» and the wizard ----------
    {
      const p=await page(lang,ST(EST()));
      const o=p.T.B.ovset();
      assert(o.includes('data-act="ovbridge"')&&o.includes('data-b="bridgeest"'),lang+' «Режим VPN»: the estimate at its bridge box');
      p.T.HV.wbridge=false;
      const w=p.T.bridgeEstHTML(false);
      assert(/data-best="off" data-best-cur="1"/.test(w),lang+' the wizard marks the position of its own box');
      const src=fs.readFileSync(path.join(ROOT,'router/ui/views.js'),'utf8');
      assert(src.includes('setCodes(bridgeEstHTML(HV.wbridge!==false))'),lang+' the wizard step shows it at the box');
    }
  }
  // ---------- the window «Свой VPN»: the page's one part through ctx.bridgeEst ----------
  {
    const box={};vm.createContext(box);
    vm.runInContext(fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(ROOT,'router/ui/ownvpn.js'),'utf8')+'\nthis.ovCreate=ovCreate;',box);
    const t=(ru,en)=>ru,esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
    const st={mode:'on',full_control:FC,settings:{hold_gl:true,bridge:'on',bridge_confirm:60}};
    const ov=box.ovCreate({t,esc,modal:()=>({}),ownStatus:()=>Promise.resolve(st),bridgeEst:()=>'<div data-b="bridgeest">EST</div>'});
    const h=ov.html(st,{});
    assert(h.includes('<tr data-ov-best="1"><td colspan="2"><div data-b="bridgeest">EST</div></td></tr>')&&h.includes('Мост через резерв другого протокола на время перебора'),'the window shows the part under its bridge row');
    const ov2=box.ovCreate({t,esc,modal:()=>({}),ownStatus:()=>Promise.resolve(st)});
    assert(!ov2.html(st,{}).includes('data-ov-best'),'an older page without ctx.bridgeEst: nothing');
    const lz=fs.readFileSync(path.join(ROOT,'router/ui/restore_hook.js'),'utf8');
    assert(lz.includes('bridgeEst:function(){return bridgeEstPart();}'),'the page hands its part to the window');
  }
  console.log('a12-111 bridge estimate UI: OK');
})().catch(e=>{console.error(e);process.exit(1);});
