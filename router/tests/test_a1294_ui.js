// a12-94 (owner 27.11, cross-matrix UI review -93: private/fix-a1270/UI-REVIEW-93-A.ru.md / -B.ru.md): the page side of the fixes.
//  A-01 / A-02 / B-02 / B-03  ONE rule for every return to GL: the question says whether Auto starts and what hold_gl does; restore / off run
//                             in the background; the window takes the same rule (ctx.returnGl); paused answers are «paused»
//  A-03                       an account protection (and the master switch, the login values past the owner decision) asks first, names
//                             the risk and VPN-OWN-326; the router's note code stays on the row
//  A-04                       the header lamps «Интернет» / «Свой VPN» follow the carrying tunnel (all dead = red with its code)
//  B-06                       «LAN всегда через VPN» / «IPv6 закрыт» only with the mode on AND the firewall table found (status.guard)
//  B-04 / A-12                one range per setting: the module's OV_BOUNDS on every module row; the window shows, never edits
//  A-10                       the return policy row sends the SAVED recovery set (never the unsaved Auto draft)
//  A-11                       the lane character hook builds lanes_character and saves through setup_response with the saved metric
//  A-13 / A-14                «Сейчас» from status.settings.stops_now with its unit; the OpenVPN rows link to their own section
//  A-15                       a toast is code + numeric code + decoding
//  A-17 / A-18                the held block names VPN-OWN-324; «пока не поддерживается» with VPN-OWN-328
//  B-09 / B-13                the enable button only with the mode off; the window says when it stopped following
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const ST=over=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:'on',bridge_confirm:60,stops:{master:'on',rules:{}}}},CAR,over||{});
const ROOTN={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){}};
const click=(P,v,act)=>(P.T.HV.root=P.T.HV.root||ROOTN,P.T.onClick({target:{closest:()=>({dataset:{act:act||'ovmode',v},getAttribute:k=>k==='data-v'?v:null})},preventDefault(){}}));
const bg=checked=>({querySelector:s=>s==='[data-ret-auto]'?{checked}:null});
async function page(lang,status,answers){
  const p=load({lang,answers:Object.assign({ownvpn_status:()=>status},answers||{})});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();return p;
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- A-02 / B-03: the switch «GL + Авто» asks the ONE return question ----------
    {
      const p=await page(lang,ST(),{ownvpn:()=>({done:true,code:'VPN-OWN-163'})});
      click(p,'gl');
      const m=p.modals[p.modals.length-1];
      assert(m&&/GL/.test(m.title)&&m.body.includes('data-ret-hold="on"')&&!m.body.includes('data-ret-auto'),lang+' A-02: the question names the block of hold_gl; a12-97 B-05: no «start Auto after the return» box');
      assert(m.body.includes(ru?'интернета у сети не будет':'no internet')&&m.body.includes(ru?'Снять блокировку':'Remove the block'),lang+' A-02: the words of the block and the way out');
      assert(!p.calls.some(c=>c.method==='ownvpn'),lang+' nothing sent before the answer');
      m.buttons.find(b=>b.cls==='pri').fn(bg(false));
      for(let i=0;i<10&&!p.calls.some(c=>c.method==='ownvpn');i++)await flush();
      const rs=p.calls.find(c=>c.method==='ownvpn');
      assert(rs&&rs.args[0]==='restore',lang+' the return through restore (background, VPN-OWN-163)');await flush();await flush();
      assert(p.toasts.some(x=>/VPN-OWN-163 \(005-015-163\) — /.test(x)),lang+' A-15: the toast is code + numeric code + decoding');
      // hold_gl off: the question says the network goes as GL is set up
      const q=await page(lang,ST({settings:{hold_gl:false,bridge:'on'}}));click(q,'gl');
      assert(q.modals[q.modals.length-1].body.includes('data-ret-hold="off"'),lang+' A-02: hold_gl off is said too');
      // A-17: while the block holds, «Свой VPN» says why it cannot come back (VPN-OWN-324)
      const h=await page(lang,ST({mode:'restoring',hold:{since:1,devs:['wgclient1'],miss:'wgclient1'}}));
      h.T.snap();const band=h.T.B['sh.state']();
      assert(band.includes('data-hold-own')&&band.includes('VPN-OWN-324'),lang+' A-17: the held block names VPN-OWN-324');
    }
    // ---------- A-04: the header lamps ----------
    {
      let p=await page(lang,ST());let s=p.T.infoSnap();
      assert(s.hdr.net.lamp==='g'&&s.hdr.second.lamp==='g',lang+' A-04: a carrying tunnel = green');
      p=await page(lang,ST({tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:4}]}));s=p.T.infoSnap();
      assert(s.band.key==='all-dead'&&s.hdr.net.lamp==='r'&&s.hdr.net.code==='VPN-OWN-055'&&s.hdr.second.lamp==='r',lang+' A-04: all dead = both red, «Интернет» with its code');
      assert(p.T.B['sh.hlamps']().includes('data-hl-code'),lang+' A-04: the code is drawn by the lamp');
      p=await page(lang,ST({channels:[],tunnels:[]}));s=p.T.infoSnap();
      assert(s.hdr.second.lamp!=='g'&&s.hdr.net.lamp!=='g',lang+' A-04: the mode alone is never green');
    }
    // ---------- B-06: the protection chips follow the firewall ----------
    {
      const chip=async st=>{const p=await page(lang,st);p.T.HV.page='settings';p.T.HV.sset='mode';const h=p.T.pages.settingsOne();return (h.match(/id="st-net_lan" data-fixed="([a-z]+)"/)||[])[1];};
      assert.equal(await chip(ST({guard:{nft:true,ipt:null,ok:true}})),'on',  // a95 F94-05: the module's ok
      lang+' B-06: mode on + the table found = «всегда»');
      assert.equal(await chip(ST({guard:{nft:false,ipt:null}})),'missing',lang+' B-06: the table missing = not confirmed');
      assert.equal(await chip(ST()),'unknown',lang+' B-06: no firewall data = unknown');
      assert.equal(await chip(ST({mode:'restoring',hold:{since:1,devs:[],miss:null}})),'switching',lang+' B-06: switching is never «always»');
      const p=await page(lang,ST({mode:'enabling'}));
      assert(!/IPv6 (наружу закрыт|out blocked)/.test(p.T.infoSnap().band.prot),lang+' B-06: the band claims no protection while switching');
    }
    // ---------- B-04 / A-12: one range (OV_BOUNDS); the window only shows ----------
    {
      const p=await page(lang,ST());
      const T=p.T,row=T.setRow('bridge_back');
      assert(T.setValid(row,5)&&T.setValid(row,3600)&&!T.setValid(row,3601)&&!T.setValid(row,0),lang+' B-04: bridge_confirm 1..3600 = the module');
      assert(T.setRowHTML(row).includes('min="1" max="3600"'),lang+' B-04: the field carries the module bounds');
      for(const id of ['flap_window','bridge_window','warm_best','warm','warm_every','warm_fresh','first_total','net_freeze','return_stable','return_member','acc_limit','acc_other'])
        assert(T.setRow(id),lang+' A-09 / A-12 / B-05: the row '+id+' has its one place in the table');
      const ft=T.setRow('first_total');assert(T.setValid(ft,0)&&T.setValid(ft,10)&&!T.setValid(ft,5),lang+' first_total: 0 or 10..600');
      assert.deepEqual(T.setCall(T.setRow('warm_every'),300),['setup_detector',['server_warm_every'],[300]],lang+' B-05: the detector key');
      assert.deepEqual(T.setCall(T.setRow('net_freeze'),true).slice(0,2),['setup_response',['metric','net_freeze_reboot']],lang+' A-09: a shared product switch');
      // A-10: the saved recovery set, never the unsaved Auto draft
      const d=T.draft();d.fails=9;
      const c=T.setCall(T.setRow('return_primary'),'healthy_primary');
      assert(c[0]==='setup_recovery'&&c[2][c[1].indexOf('failures')]!==9&&c[2][c[1].indexOf('return_policy')]==='healthy_primary',lang+' A-10: the saved set with this one value');
    }
    // ---------- A-03 / A-13 / A-14: the stops ----------
    {
      const STOPS=fs.readFileSync(path.join(ROOT,'router/ui/stops_data.js'),'utf8');const box={};vm.createContext(box);vm.runInContext(STOPS+';this.R=OV_STOPS;',box);
      const guard=box.R.find(r=>r[11]===true&&r[8]&&!r[9]);assert(guard,'an account guard row');
      const withVal=box.R.find(r=>r[10]==='s'&&!Array.isArray(r[3]));
      const now={};now[withVal[0]]=777;
      const p=await page(lang,ST({settings:{hold_gl:true,bridge:'on',stops:{master:'on',rules:{}},stops_now:now}}),{ownvpn:()=>({done:true,code:'VPN-OWN-150',note:'VPN-OWN-326',applies:'now'})});
      const h=p.T.ssetStops();
      assert(new RegExp('data-stop="'+withVal[0]+'"[^]*?data-stop-now="set">777 '+(ru?'с':'s')).test(h),lang+' A-13: «Сейчас» from stops_now with its unit');
      assert(h.includes('data-act="setgo" data-sec="4"')||!p.T.SETTINGS_TABLE.some(x=>x.sec===4&&box.R.some(r=>'own.'+r[0]===x.read)),lang+' A-14: an OpenVPN rule links to its own section');
      assert(h.includes('data-stop-guard'),lang+' A-03: the account guards are marked');
      assert(p.T.setInput({dataset:{setrow:'stop_'+guard[0]},checked:false,value:''}));
      const n=p.calls.length,m0=p.modals.length;
      assert.equal(await p.T.setSave('stop_'+guard[0]),false,lang+' A-03: asks first');
      const m=p.modals[m0];assert(m&&m.body.includes('VPN-OWN-326')&&m.buttons.some(b=>b.cls==='danger'),lang+' A-03: the risk with its code');
      assert.equal(p.calls.length,n,lang+' A-03: nothing sent before the answer');
      m.buttons.find(b=>b.cls==='danger').fn();for(let i=0;i<5;i++)await flush();
      const c=p.calls.slice(n).find(x=>x.method==='ownvpn');assert(c&&c.args[0]==='stop:'+guard[0]&&c.args[1]===0,lang+' A-03: saved after «I understand the risk»');
      assert(p.T.SET_STATE['stop_'+guard[0]].note==='VPN-OWN-326',lang+' A-03: the router note stays on the row (code + decoding)');
      // the login pace past the owner decision asks too
      assert(p.T.setInput({dataset:{setrow:'ovpn_per10'},value:'8'}));const m1=p.modals.length;await p.T.setSave('ovpn_per10');
      assert(p.modals.length===m1+1,lang+' A-03: more than 6 logins in 10 minutes asks first');
    }
    // ---------- A-11: the lane character ----------
    {
      const p=await page(lang,ST());p.T.HV.inv=p.T.HV.inv||{};p.T.HV.inv.settings=Object.assign({},p.T.HV.inv.settings||{},{lanes_character:'7749:fast 10:stable',response_metric:'icmp-9.9.9.9'});
      const H=p.T.svHooks().laneChar;
      assert.equal(H.get('dst_net7749'),'fast');assert.equal(H.get('dst_net5'),'normal');assert.equal(H.get('bad'),null);
      const n=p.calls.length;const r=await H.save('dst_net7749','stable');
      const c=p.calls.slice(n).find(x=>x.method==='setup_response');
      assert(c&&c.args[0]==='icmp-9.9.9.9'&&c.args[1]==='10:stable 7749:stable',lang+' A-11: lanes_character rebuilt, the saved metric kept');
      assert(r&&(r.done===true||r.code),lang+' A-11: an answer');
    }
  }
  // ---------- Nano n94 X1: every exit of the page's enable / return path that sends nothing tells the window why ----------
  {
    const OFF={mode:'off',code:'VPN-OWN-129',full_control:FC,settings:{hold_gl:true}};
    const mk=async (scn,st)=>{const p=load({lang:'ru',scn,answers:{ownvpn_status:()=>st,ownvpn:()=>({done:true,code:'VPN-OWN-135'})}});p.T.OVS.t=0;p.T.B.ovcard();await flush();return p;};
    const J=x=>JSON.parse(JSON.stringify(x));
    // Auto runs: the question «Остановить Auto и включить» closed without its action (Отмена / Escape / beside) -> {cancelled}
    let p=await mk('ok',OFF),got=[];p.T.ovEnableAsk(OFF,(r,w)=>got.push([r,w]));
    const m=p.modals[p.modals.length-1];assert(m&&/Auto/.test(m.title)&&typeof m.onClose==='function','X1: the Auto question');
    m.onClose();await flush();
    assert.deepStrictEqual(J(got),[[null,{cancelled:true}]],'X1: the cancelled question frees the window');
    assert(!p.calls.some(c=>c.method==='ownvpn'),'X1: nothing sent after a cancel');
    // its action pressed: onClose (the modal calls it first) is no cancel; a second press meanwhile -> {busy}
    got=[];p.T.ovEnableAsk(OFF,(r,w)=>got.push([r,w]));const m2=p.modals[p.modals.length-1];m2.onClose();m2.buttons.find(b=>b.cls==='pri').fn();await flush();
    assert.deepStrictEqual(got,[],'X1: a confirmed question is no cancel');
    const g2=[];p.T.ovEnableAsk(OFF,(r,w)=>g2.push([r,w]));
    assert.deepStrictEqual(J(g2),[[null,{busy:true}]],'X1: a switch already running -> busy, said to the window');
    // ovEnable refused before the RPC: Auto still running -> VPN-OWN-047
    p=await mk('ok',OFF);got=[];p.T.ovEnable((r,w)=>got.push([r,w]));
    assert.deepStrictEqual(J(got),[[null,{code:'VPN-OWN-047'}]],'X1: Auto running -> 047 to the window');
    // no valid confirmation (Auto off) -> VPN-OWN-130, never a second window over the waiting one
    const NC=Object.assign({},OFF,{full_control:{setting:true,consent:0,warning_version:1,allowed:true,code:null}});
    p=await mk('off',NC);got=[];p.T.ovEnable((r,w)=>got.push([r,w]));
    assert.deepStrictEqual(J(got),[[null,{code:'VPN-OWN-130'}]],'X1: no confirmation -> 130 to the window');
    // the return question closed without its action -> {cancelled}
    p=await mk('ok',ST());got=[];p.T.ovReturnAsk({action:'restore',answered:(r,w)=>got.push([r,w])});p.modals[p.modals.length-1].onClose();await flush();
    assert.deepStrictEqual(J(got),[[null,{cancelled:true}]],'X1: the return question cancelled');
  }
  // ---------- the window: the one return rule, the enable through the page, B-09, B-13, the paused answers ----------
  {
    const box={};vm.createContext(box);
    vm.runInContext(fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(ROOT,'router/ui/ownvpn.js'),'utf8')+'\nthis.ovCreate=ovCreate;',box);
    const t=(r)=>r,esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
    let html='';const fake={querySelector:()=>slot,addEventListener(){}},slot={set innerHTML(v){html=v;},get innerHTML(){return html;}};
    let st=ST(),asked=[],enabled=[],timers=[],ov2Why=null;const calls=[];
    const ov=box.ovCreate({t,esc,modal:()=>fake,ownStatus:()=>Promise.resolve(st),later:(f)=>{timers.push(f);},
      rpcCall:(m)=>(...a)=>{calls.push([m].concat(a));return Promise.resolve({done:true,code:'VPN-OWN-231',status:Object.assign({},st,{hold:null,mode:'off'})});},
      returnGl:o=>{asked.push(o);},enableOwn:(s,after)=>{if(ov2Why)return after(null,ov2Why);enabled.push(s);after({done:true,code:'VPN-OWN-135',status:Object.assign({},st,{mode:'off',enable:{code:'VPN-OWN-135'}})});},autoRunning:()=>true,goSettings:()=>{}});
    const w=ov.open();await flush();
    const press=(k,checked)=>w.click({target:{closest:s=>s==='[data-ov]'?{checked,getAttribute:a=>a==='data-ov'?k:null}:null}});
    assert(html.includes('data-ov="restore"')&&!html.includes('data-ov="enable"'),'B-09 / B-02: mode on - the return button, no enable');
    assert(html.includes('Разрешить «Свой VPN»')&&html.includes('data-ov-allowed="1"')&&html.includes('Режим сейчас: '),'A-07: the permission and the mode are said apart');
    press('restore');assert(asked.length===1&&asked[0].action==='restore'&&asked[0].auto===false,'A-02: the window asks the page\'s one question (Auto not ticked)');
    press('full_control',false);assert(asked.length===2&&asked[1].action==='off','A-01: unticking with the mode on = the same return (off), never sent at once');
    assert.equal(calls.length,0,'nothing sent by the window itself');
    // the answer of the page: a paused return is «paused», not «refused»
    asked[0].answered({done:false,code:'VPN-OWN-144',status:st});await flush();
    assert(html.includes('data-ov-answer="paused"')&&html.includes('005-015-144'),'B-02: a paused return is shown as paused');
    asked[1].answered({done:true,code:'VPN-OWN-163',status:Object.assign({},st,{full_control:Object.assign({},FC,{off_pending:true})})});await flush();
    assert(html.includes('data-ov-off-pending="1"')&&html.includes('005-015-325'),'A-01: the permission is withdrawn after the return (VPN-OWN-325)');
    // B-13: the reading ends -> the window says so with a button
    st=ST({restore:{code:'VPN-OWN-163'}});  // the return still runs in the background
    while(timers.length){timers.shift()();await flush();}
    assert(html.includes('data-ov-poll-stopped="1"')&&html.includes('data-ov="reload"'),'B-13: the end of the reading is said');
    // mode off: the enable goes through the page (Auto is stopped there after a question)
    st=ST({mode:'off'});await w.load();
    assert(html.includes('data-ov="enable"')&&html.includes('Остановить Auto и включить'),'A-08: with Auto running the button says it stops Auto');
    press('enable');await flush();
    assert(enabled.length===1&&html.includes('005-015-135'),'A-08: the enable through the page path, the window follows');
    // Nano n94 X1: the page path sent nothing -> the window is free again and says why (code + numeric + decoding); later presses work
    for(const [why,mark] of [[{cancelled:true},'data-ov-answer="cancelled"'],[{busy:true},'data-ov-answer="busy"'],[{code:'VPN-OWN-047'},'005-015-047']]){
      ov2Why=why;press('enable');await flush();
      assert(html.includes(mark)&&!html.includes('Выполняется…')&&!w.state().busy,'X1: '+JSON.stringify(why)+' frees the window');
    }
    ov2Why=null;press('refresh');assert(html.includes('data-ov-refresh-ask="1"'),'X1: a later press still works');press('refresh_no');
    // B-07: «Снять блокировку» answered 015 with no block left = done
    st=ST({mode:'restoring',hold:{since:1764115200,devs:['wgclient1'],miss:null}});await w.load();
    assert(html.includes('data-ov-hold-own="1"')&&html.includes('005-015-324'),'A-17: the window names VPN-OWN-324 in the hold');
  }
  console.log('PASS a12-94: one return rule, account protections ask, lamps / chips follow the tunnels and the firewall, one range per setting, the window shows and follows');
})().catch(e=>{console.error(e);process.exit(1);});
