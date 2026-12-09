// a13-119 (owner 03.12): the scheme «variant = provider + protocol» on the page: the provider of a WireGuard tunnel from status.tunnels[].provider
// (Proton shown when it carries), the labels of the cards while the reserve provider carries, «общий с полосой N», the spare variants under the cards.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
const tick=()=>new Promise(r=>setImmediate(r));
const J=x=>JSON.parse(JSON.stringify(x));
// a13-124 (owner 05.12 «Вариант C»): the order is a table provider x protocol; one entry per cell
const cellsOf=h=>h.split('<div class="vcell').slice(1).map(c=>({k:(c.match(/data-v-k="([^"]+)"/)||[])[1],n:(c.match(/class="vbig">([^<]*)</)||[])[1],off:/^[^>]*data-v-off/.test(c),role:(c.match(/^[^>]*data-v-role="([^"]+)"/)||[])[1],extra:/^[^>]*data-v-extra/.test(c),html:c}));
(async()=>{for(const lang of ['ru','en']){
  const W=(ru,en)=>lang==='ru'?ru:en;
  const P=load({lang});
  const s=JSON.parse(JSON.stringify(F));
  // the pair is carried by a Proton WireGuard tunnel t4; the lane's tunnel t2 is also the pair's reserve member
  s.tunnels.push({tunnel:'t4',dev:'ovw4',server:'s30',cost:0,loss:0,rtt:120,fails:0,ok_since:(Number(s.clock)||0)-100,provider:'proton'});
  s.tunnels.forEach(x=>{if(x.tunnel==='t1'||x.tunnel==='t2')x.provider='nordvpn';});
  s.channels[0].tunnel='t4';s.channels[0].dev='ovw4';s.channels[0].server='s30';
  s.providers={primary:'nordvpn',reserve:'proton',state:'carrying',list:[
    {name:'nordvpn',title:'NordVPN',role:'primary',accounts:[],wg:25,ovpn:11,go:{wg:'t1',ovpn:'v1'}},{name:'proton',title:'Proton',role:'reserve',accounts:[],wg:4,ovpn:0,go:{wg:'t4'}},{name:'mullvad',title:'Mullvad',role:'none',accounts:[],wg:3,ovpn:0}]};
  P.T.ovTake(s);P.T.HV.page='home';P.T.snap();
  const h=P.T.B['sh.pair']();
  assert(h.includes('Proton'),lang+' Proton is named while it carries');
  assert(h.includes(W('Резервный провайдер · несёт трафик','Reserve provider · carries traffic')),lang+' the carrier card says the reserve provider carries');
  assert(h.includes(W('Основной провайдер · возврат','Main provider · return')),lang+' the other card is the way back');
  assert(h.includes('data-sh="variants"'),lang+' the variants block is under the cards');
  assert(h.includes('Mullvad')&&h.includes(W('не выбран резервным','not chosen as reserve')),lang+' a provider that is not the reserve is a spare variant');
  assert(h.includes(W('Порядок вариантов (в таком порядке модуль их перебирает)','The order of the variants (the module tries them in this order)')),lang+' the block is named');
  assert(h.includes('data-act="vfirst"')&&h.includes(W('Сделать первым','Make first')),lang+' the other protocol of a provider can be made the first one');
  // review A07: the cards and the buttons are counted, not just found; the carrier is exactly one, and it has no «switch here now»
  const cells=cellsOf(h),cards=cells.filter(c=>!c.off);
  assert.strictEqual(cells.length,6,lang+' a13-124: 3 providers x 2 protocols = 6 cells');
  assert.deepStrictEqual(cards.map(c=>c.k),['nordvpn|wg','nordvpn|ovpn','proton|wg','mullvad|wg'],lang+' a13-124: 4 variants = 4 live cells (Nord WG, Nord OpenVPN, Proton WG, Mullvad WG)');
  assert.deepStrictEqual(cells.filter(c=>c.off).map(c=>c.k),['proton|ovpn','mullvad|ovpn'],lang+' a provider without servers of a protocol is a greyed cell');
  const carry=cards.filter(c=>c.role==='carry').map(c=>c.html);
  assert.strictEqual(carry.length,1,lang+' exactly one variant carries the traffic');
  assert(!carry[0].includes('data-act="vgo"'),lang+' the carrying variant has no «switch here now»');
  const gos=(h.match(/data-act="vgo" data-tun="[^"]*" data-proto="[^"]*"/g)||[]);
  assert.deepStrictEqual(gos.sort(),['data-act="vgo" data-tun="t1" data-proto="WireGuard"','data-act="vgo" data-tun="v1" data-proto="OpenVPN"'].sort(),lang+' a13-123 / review A03: a button exactly for the variants the module gave a channel (Nord WG t1, Nord OpenVPN v1); Mullvad has none, the carrier has none');
  assert(h.includes(W('Перейти сюда сейчас','Switch here now'))&&h.includes('class="vmatrix"'),lang+' the button text and the table');
  // a13-125 (owner 05.12 «в свою рамку, карточки одинаковые»): the section is framed, the cells hold no buttons, the actions are rows under the table
  assert(/<section class="card vframe shspares" data-sh="variants">/.test(h),lang+' the order is its own framed section');
  assert(cellsOf(h).every(c=>!/class="btn/.test(c.html.split('</div>')[0])),lang+' no button inside a cell: the cells are the same compact cards');
  assert(h.includes('class="vacts"')&&/data-v-row="nordvpn\|wg"[\s\S]*data-act="vgo"/.test(h),lang+' the actions of a variant are a row under the table');
  // review A01: the numbers are the order the owner SAVED; a variant outside the order follows without a number
  const so1=JSON.parse(JSON.stringify(s));so1.providers.variants=[{provider:'proton',proto:'wg'},{provider:'nordvpn',proto:'ovpn'},{provider:'nordvpn',proto:'wg'}];
  const PO=load({lang});PO.T.ovTake(so1);PO.T.HV.page='home';PO.T.snap();
  const ho=PO.T.B['sh.pair']();
  const seq=cellsOf(ho).filter(c=>!c.off).map(c=>c.n+' '+c.k);
  assert.deepStrictEqual(seq,['3 nordvpn|wg','2 nordvpn|ovpn','1 proton|wg','! mullvad|wg']  /* a13-126: mullvad is no main / reserve provider: the red card «!» (VPN-OWN-704) */,lang+' review A01: the cards follow the saved order, the extra one is last and unnumbered: '+JSON.stringify(seq));
  assert(ho.includes('data-v-extra="1"'),lang+' the variant outside the order is marked');
  assert(!h.includes(W('Общий с','Shared with')),lang+' no lane shares the carrier: no «shared» row');
  s.lanes[0].tunnel='t4';  // the first lane now runs on the tunnel of the pair
  s.clock=(Number(s.clock)||0)+10;
  const P2=load({lang});P2.T.ovTake(JSON.parse(JSON.stringify(s)));P2.T.HV.page='home';P2.T.snap();
  const h2=P2.T.B['sh.pair']();
  assert(h2.includes(W('Общий с','Shared with'))&&h2.includes(W('полосой 1','lane 1')),lang+' the card of a tunnel shared with lane 1 says so');
  // Nord carries, Proton WireGuard is kept up as the reserve provider: it is a spare variant with its own list and «Переключиться сюда»
  const sp=JSON.parse(JSON.stringify(F));
  sp.tunnels.push({tunnel:'t4',dev:'ovw4',server:'s30',cost:0,loss:0,rtt:120,fails:0,ok_since:(Number(sp.clock)||0)-100,provider:'proton'});
  sp.servers=(sp.servers||[]).concat([{id:'s30',host:'203.0.113.30:51820',name:'US-FREE#30',tunnel:'t4',country:'us',usable:true}]);
  sp.providers={primary:'nordvpn',reserve:'proton',state:'kept',members:['t4'],list:[
    {name:'nordvpn',title:'NordVPN',role:'primary',accounts:[],wg:25,ovpn:11,go:{wg:'t1',ovpn:'v1'}},{name:'proton',title:'Proton',role:'reserve',accounts:[],wg:4,ovpn:0,go:{wg:'t4'}}]};
  const P4=load({lang});P4.T.ovTake(sp);P4.T.HV.page='home';P4.T.snap();
  const hp=P4.T.B['sh.pair']();
  const at=hp.indexOf('data-sh="variants"');
  assert(at>0&&hp.slice(at).includes('Proton')&&hp.slice(at).includes('data-pick-sel="t4"')&&hp.slice(at).includes('data-act="picknow"'),lang+' the Proton spare has the list and «Switch here»');
  // a13-120: the reserve provider can be PREFERRED (it takes the network and keeps it): the button, then the state with the way back
  assert(hp.slice(at).includes('data-act="vprefer"')&&hp.slice(at).includes('data-on="1"')&&hp.slice(at).includes(W('Предпочитать','Prefer')),lang+' the reserve provider has «Prefer»');
  const sq=JSON.parse(JSON.stringify(sp));sq.providers.list[1].prefer=true;
  const P5=load({lang});P5.T.ovTake(sq);P5.T.HV.page='home';P5.T.snap();
  const hq=P5.T.B['sh.pair']();
  assert(hq.includes('data-v-prefer="1"')&&hq.includes('data-on="0"')&&hq.includes(W('Не предпочитать','Do not prefer')),lang+' a preferred reserve provider says so and can be un-preferred');
  assert(!/data-act="vprefer"[^>]*data-prov="nordvpn"/.test(hq)&&!/data-prov="nordvpn"[^>]*data-act="vprefer"/.test(hq),lang+' only the reserve provider is preferable');
  // a13-122: the order editor - four rows, every provider + protocol the copy can run, «Save the order»
  assert(hp.includes('data-sh="vord"')&&hp.includes('data-act="vsave"'),lang+' the order table and the save button');
  const hpc=cellsOf(hp);
  assert.deepStrictEqual(hpc.filter(c=>!c.off).map(c=>c.k),['nordvpn|wg','nordvpn|ovpn','proton|wg'],lang+' the clickable cells are the variants the copy can run');
  assert(hpc.find(c=>c.k==='proton|ovpn').off&&!hpc.find(c=>c.k==='proton|ovpn').html.includes('data-act="vcell"'),lang+' Proton has no OpenVPN here: no click');
  assert(hp.includes(W('Нажмите на номер в карточке','Click the number on a card')),lang+' the table says how to choose');
  assert(hp.includes('data-v-auto'),lang+' a13-124: no saved order = the order the module runs now, marked automatic');
  // a13-124: clicks - a free cell takes the next place, a second click takes it off and the others move up, four places at most; «Save» sends op variants
  {
    const calls=[];const PC=load({lang,answers:{ownvpn:(...a)=>{calls.push(a);return {done:true,code:'VPN-OWN-170'};}}});
    const sc=JSON.parse(JSON.stringify(sp));sc.edit_rev=7;PC.T.ovTake(sc);PC.T.HV.page='home';PC.T.snap();
    const start=J(PC.T.shVcur());
    assert.deepStrictEqual(start,['nordvpn|wg','nordvpn|ovpn','proton|wg'],lang+' the start is the automatic order: '+JSON.stringify(start));
    PC.T.shVcell('nordvpn|wg');assert.deepStrictEqual(J(PC.T.shVcur()),['nordvpn|ovpn','proton|wg'],lang+' a second click takes a variant off, the others move up');
    PC.T.shVcell('nordvpn|wg');assert.deepStrictEqual(J(PC.T.shVcur()),['nordvpn|ovpn','proton|wg','nordvpn|wg'],lang+' a click puts it on the next free place');
    assert(cellsOf(PC.T.shVariants()).find(c=>c.k==='nordvpn|ovpn').n==='1',lang+' the table repaints with the new numbers');
    PC.T.shVcell('proton|wg');PC.T.shVcell('nordvpn|ovpn');assert.deepStrictEqual(J(PC.T.shVcur()),['nordvpn|wg'],lang+' one left');
    PC.toasts.length=0;PC.T.shVordSave(null);assert.strictEqual(calls.length,0,lang+' one variant is not an order: no RPC');assert(PC.toasts.length===1,lang+' and the page says why');
    PC.T.shVcell('proton|wg');PC.T.shVordSave(null);await tick();
    assert.strictEqual(calls.length,1,lang+' «Save» sends one edit');
    const ops=J(calls[0][0][3]);assert.strictEqual(calls[0][0][0],'edit',lang+' the action');assert.strictEqual(calls[0][0][1],7,lang+' the base revision');
    assert.deepStrictEqual(ops,[{op:'variants',order:[{provider:'nordvpn',proto:'wg'},{provider:'proton',proto:'wg'}]}],lang+' op variants in the clicked order: '+JSON.stringify(calls[0]));
    PC.T.shVundo();assert.deepStrictEqual(J(PC.T.shVcur()),start,lang+' «Discard» returns to the order of the router');
  }
  // review A07: the handler of «Switch here now» - the exact RPC, no RPC for paused servers, the three kinds of answer
  {
    const calls=[];let answer={done:true,code:'VPN-OWN-150'};
    const PG=load({lang,answers:{ownvpn:a=>{calls.push(a);return answer;}}});
    const sg=JSON.parse(JSON.stringify(s));
    PG.T.ovTake(sg);PG.T.HV.page='home';PG.T.snap();const msgs=PG.toasts;
    const t1srv=(sg.servers||[]).filter(x=>x.tunnel==='t1'&&x.usable!==false&&x.enabled!==false).map(x=>x.id);
    assert(t1srv.length>0,lang+' the fixture has servers on t1');
    PG.T.shGoNow('t1','WireGuard',null);await tick();await tick();
    assert.strictEqual(calls.length,1,lang+' one RPC');
    assert.strictEqual(calls[0][0],'server_now',lang+' the action');assert.strictEqual(calls[0][1],'t1',lang+' the tunnel of the variant');
    assert(t1srv.includes(calls[0][2]),lang+' a server of THAT channel: '+calls[0][2]);
    answer={done:true,accepted:true,phase:'REQUESTED',moves_lan:false,code:'VPN-OWN-150'};
    PG.T.ovTake(JSON.parse(JSON.stringify(sg)));PG.T.snap();  // the refresh after the first call re-reads the status: put the scene back
    PG.T.shGoNow('t1','WireGuard',null);await tick();await tick();
    const m2=msgs[msgs.length-1];
    assert(m2.startsWith(W('Запрос принят','Request accepted'))&&!m2.includes(W('Не переключено','Not switched'))&&m2.includes(W('перенос трафика не запрошен','no traffic move was requested')),lang+' review A02: a REQUESTED answer is «accepted», not a refusal, and says the LAN is not moved: '+m2);
    answer={done:false,accepted:false,code:'VPN-OWN-131'};
    PG.T.ovTake(JSON.parse(JSON.stringify(sg)));PG.T.snap();
    PG.T.shGoNow('t1','WireGuard',null);await tick();await tick();
    assert(msgs[msgs.length-1].startsWith(W('Не переключено','Not switched')),lang+' a refusal is a refusal: '+msgs[msgs.length-1]);
    // review A04: every server of the channel is paused -> no RPC at all, and it says why
    const calls2=[];
    const PQ=load({lang,answers:{ownvpn:a=>{calls2.push(a);return {done:true,code:'VPN-OWN-150'};}}});
    const sq2=JSON.parse(JSON.stringify(s));sq2.blocked={};t1srv.forEach(id=>{sq2.blocked[id]=(Number(sq2.clock)||0)+1000;});
    PQ.T.ovTake(sq2);PQ.T.HV.page='home';PQ.T.snap();const msgs2=PQ.toasts;
    PQ.T.shGoNow('t1','WireGuard',null);await tick();await tick();
    assert.strictEqual(calls2.length,0,lang+' review A04: a paused channel gets no request');
    assert(msgs2.length===1&&msgs2[0].includes(W('на паузе','paused')),lang+' and the page says why: '+JSON.stringify(msgs2));
  }
  // round 2 (Codex audit 2): A02 the words of every answer, A03 the label, A04 one eligibility rule on every path, A01 a vanished variant
  {
    let ans={};
    const P6=load({lang,answers:{ownvpn:()=>ans}});
    const sg=JSON.parse(JSON.stringify(s));sg.providers.list[0].go_lan={wg:true,ovpn:false};
    const reseed=()=>{P6.T.ovTake(JSON.parse(JSON.stringify(sg)));P6.T.HV.page='home';P6.T.snap();};
    reseed();const msgs=P6.toasts;
    const go=async a=>{ans=a;reseed();P6.T.shGoNow('t1','WireGuard',null);await tick();await tick();return msgs[msgs.length-1];};
    let m=await go({done:false,accepted:true,phase:'NOOP',code:'VPN-OWN-150',lan_phase:'CARRIER',server_phase:'NOOP'});
    assert(m.startsWith(W('Уже выбрано','Already chosen')),lang+' round 2 A02: the same server again is a NOOP, not a refusal: '+m);
    m=await go({done:false,accepted:false,phase:'REFUSED',code:'VPN-OWN-131',server_phase:'COMMITTED',lan_phase:'REFUSED'});
    assert(m.startsWith(W('Сервер канала сменён, трафик не переведён','The channel server was changed, the traffic was not moved')),lang+' round 2 A02: a half done command is told as it is: '+m);
    m=await go({done:false,accepted:false,phase:'REFUSED',code:'VPN-OWN-131',server_phase:'REQUESTED',lan_phase:'REFUSED'});
    assert(m.startsWith(W('Запрос смены сервера принят, перенос трафика отклонён','Server change requested, traffic move refused')),lang+' R3: pending server request and refused LAN are both reported: '+m);
    m=await go({done:true,accepted:true,phase:'COMMITTED',moves_lan:false,code:'VPN-OWN-150',lan_phase:'NONE',server_phase:'COMMITTED'});
    assert(m.startsWith(W('Переключено','Switched'))&&m.includes(W('не переведён','not moved')),lang+' round 2 A02: a committed change of a channel that does not carry the LAN says so: '+m);
    m=await go({done:false,accepted:true,phase:'COMMITTED',moves_lan:true,code:'VPN-OWN-150',lan_phase:'COMMITTED',server_phase:'COMMITTED'});
    assert(m.startsWith(W('Переключено','Switched')),lang+' round 2 A02: committed + accepted is «switched» although done is false: '+m);
    // A03: a variant whose channel does not carry the LAN is not called «switch here now»
    reseed();const hb=P6.T.B['sh.pair']();
    assert(hb.includes(W('Сменить сервер канала','Change the channel server'))&&hb.includes(W('Перейти сюда сейчас','Switch here now')),lang+' round 2 A03: the button says what it does (pair channel: switch; other channel: change its server)');
    // R3: every mapped spare gets the same exact-server picker; the two main cards retain theirs.
    const extra=JSON.parse(JSON.stringify(sg));
    extra.channels[0].tunnel='t4';
    const pvrow=extra.providers.list.find(p=>p.name==='nordvpn');
    pvrow.go={wg:'t1',ovpn:'v1'};
    const PE=load({lang});PE.T.ovTake(extra);PE.T.HV.page='home';PE.T.snap();
    const eh=PE.T.B['sh.pair']();
    assert(eh.includes('data-pick-sel="t1"'),lang+' R3: a mapped WireGuard variant has an exact-server picker');
    // A01: a saved variant that is gone is told, the others keep their numbers in order
    const sv=JSON.parse(JSON.stringify(sg));sv.providers.variants=[{provider:'mullvad',proto:'ovpn'},{provider:'proton',proto:'wg'},{provider:'nordvpn',proto:'wg'}];
    const PV=load({lang});PV.T.ovTake(sv);PV.T.HV.page='home';PV.T.snap();const hv=PV.T.B['sh.pair']();
    assert(hv.includes('data-v-missing')&&hv.includes('mullvad · OpenVPN'),lang+' round 2 A01: the vanished saved variant is named');
    const seq2=cellsOf(hv).filter(c=>/^\d$/.test(c.n||'')).sort((a,b)=>a.n-b.n).map(c=>c.n+' '+c.k);
    assert.deepStrictEqual(seq2.slice(0,2),['1 proton|wg','2 nordvpn|wg'],lang+' the remaining saved variants are numbered in their order: '+JSON.stringify(seq2));
    // A04: the card picker and the dialog use the one rule (a paused server is not sent, not selectable)
    const F2=JSON.parse(JSON.stringify(F));
    const tun=(F2.channels&&F2.channels[0]&&F2.channels[0].tunnel)||'t1';
    const srv=(F2.servers||[]).filter(x=>x.tunnel===tun&&x.usable!==false&&x.enabled!==false).map(x=>x.id);
    assert(srv.length>=2,lang+' the fixture has two servers on the carrier '+tun);
    const calls3=[];const P7=load({lang,answers:{ownvpn:a=>{calls3.push(a);return {done:true,accepted:true,phase:'COMMITTED',moves_lan:true,code:'VPN-OWN-150'};}}});
    const f3=JSON.parse(JSON.stringify(F2));f3.blocked={};f3.blocked[srv[0]]=(Number(f3.clock)||0)+1000;
    P7.T.ovTake(f3);P7.T.HV.page='home';P7.T.snap();
    const sel={value:srv[0],options:[{value:srv[0]}]},autoBox={checked:false};
    P7.c.document.querySelector=q=>q.includes('data-pick-sel')?sel:q.includes('data-pick-auto')?autoBox:null;
    P7.T.shPickNow(tun);await tick();await tick();
    assert.strictEqual(calls3.length,0,lang+' round 2 A04: a paused server chosen in the card list is not sent');
    assert(P7.toasts.length===1&&P7.toasts[0].includes(W('на паузе','paused')),lang+' and the page says why: '+JSON.stringify(P7.toasts));
    autoBox.checked=true;P7.T.shPickNow(tun);await tick();await tick();
    assert.strictEqual(calls3.length,1,lang+' «the best server» takes an eligible one');
    assert.strictEqual(calls3[0][1],tun);assert.notStrictEqual(calls3[0][2],srv[0],lang+' round 2 A04: never the paused one: '+calls3[0][2]);
    // the dialog: the paused option is disabled, the answer is told with the same words
    const P8=load({lang,answers:{ownvpn:()=>({done:false,accepted:true,phase:'REQUESTED',moves_lan:true,code:'VPN-OWN-150'})}});
    P8.T.ovTake(JSON.parse(JSON.stringify(f3)));P8.T.HV.page='home';P8.T.snap();
    P8.T.shOwnPickDlg();
    assert.strictEqual(P8.modals.length,1,lang+' the dialog opens');
    const body=P8.modals[0].body;
    assert(new RegExp('<option value="'+srv[0]+'" disabled').test(body),lang+' round 2 A04: the paused server is listed but cannot be chosen');
    const dmsg={innerHTML:'',textContent:''},dsel={value:srv[1]};
    const bg={querySelector:q=>q==='#shown-pick'?dsel:q==='#shown-msg'?dmsg:null,querySelectorAll:()=>[]};
    P8.modals[0].buttons[1].fn(bg);await tick();await tick();
    assert(dmsg.innerHTML.startsWith(W('Запрос принят','Request accepted')),lang+' round 2 A02: the dialog says «accepted» for a REQUESTED answer, not «done»: '+dmsg.innerHTML);
  }
  // round 4 (independent review): an OpenVPN channel the module runs no executor for (the cold reserve) gets NO button and NO picker, only the reason;
  // a refusal «ovpn-not-running» from the router is told in those words (the daemon would have dropped the request after «accepted»)
  {
    const sc=JSON.parse(JSON.stringify(s));sc.ovpn={};
    const PC=load({lang});PC.T.ovTake(sc);PC.T.HV.page='home';PC.T.snap();const hc=PC.T.B['sh.pair']();
    assert(!/data-act="vgo" data-tun="v1"/.test(hc)&&!hc.includes('data-pick-sel="v1"'),lang+' round 4: a cold OpenVPN channel has neither the button nor the picker');
    assert(hc.includes('data-v-cold')&&hc.includes(W('холодный резерв','cold reserve')),lang+' round 4: and the card says why (a limitation, not an error)');
    const hw=P.T.B['sh.pair']();
    assert(/data-act="vgo" data-tun="v1"/.test(hw),lang+' round 4: with the executor running (status.ovpn has v1) the same variant keeps its button');
    const PR=load({lang,answers:{ownvpn:()=>({done:false,accepted:false,phase:'REFUSED',code:'VPN-OWN-328',why:'ovpn-not-running'})}});
    PR.T.ovTake(JSON.parse(JSON.stringify(s)));PR.T.HV.page='home';PR.T.snap();
    PR.T.shGoNow('t1','WireGuard',null);await tick();await tick();
    const mr=PR.toasts[PR.toasts.length-1];
    assert(mr.startsWith(W('Канал OpenVPN не запущен','The OpenVPN channel is not running'))&&mr.includes(W('холодный резерв','cold reserve')),lang+' round 4: the refusal is told as it is: '+mr);
  }  // the module is off after it went back to GL: the band says WHY (the last return / restore / off event of the journal)
  const so=JSON.parse(JSON.stringify(F));so.mode='off';so.channels=[];so.tunnels=[];so.lanes=[];
  so.events=[[(Number(so.clock)||0)-50,'VPN-OWN-145','reason=no_gl_vpn']];
  const P3=load({lang});P3.T.ovTake(so);P3.T.HV.page='home';P3.T.snap();
  const hs=P3.T.B['sh.state']();
  assert(P3.T.B['sh.pair']().includes(W('IP-адрес','IP address')),lang+' the cards of «GL + Авто» have the IP row');
  assert(hs.includes('VPN-OWN-145')&&hs.includes(W('«Свой VPN» выключен','«Own VPN» is off')),lang+' the off band says why: '+hs.replace(/<[^>]+>/g,' ').slice(0,300));
}
console.log('test_a12119_variants_ui OK');})().catch(e=>{console.error(e);process.exit(1);});
