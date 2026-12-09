// a12-80 (Fable review 25.11.2026, FABLE-REVIEW-a1280): the page parts of H1/M1/M3/M4/L1-L3/L5/L6, the owner's order of the server lists
// and the Auto tab with «Свой VPN» (Nano). The shipped page is driven, every mutation of the review (U1-U12, U14) must fail here.
'use strict';
const assert=require('assert');
const {load,strip}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
// an absolute instant: 25.11.2026 14:30:05 in Europe/Berlin (UTC+1), the fixed zone of the page's times (core.js fmtTime) - the test
// passes under any zone of the host (CI of 7b94a0ff in UTC printed 15:30:05 against a local 14:30)
const NOW=Date.UTC(2026,10,25,13,30,5);
const hm=ms=>new Date(ms).toLocaleTimeString('ru-RU',{timeZone:'Europe/Berlin',hour:'2-digit',minute:'2-digit',hour12:false});
assert.deepEqual([hm(NOW),hm(NOW-3600000)],['14:30','13:30'],'the expected Berlin times');
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const S=(id,x)=>Object.assign({id:id,host:'10.0.0.'+id.slice(1),country:'de',tunnel:'t1',usable:true},x);
const ON=x=>Object.assign({mode:'on',code:'VPN-OWN-015',clock:10000,full_control:FC,settings:{bridge:'on'},
  channels:[{channel:'c1',role:'pair',tunnel:'t1',dev:'ovw1',server:'s5',host:'10.0.0.5',port:51820}],
  tunnels:[{tunnel:'t1',dev:'ovw1',server:'s5',rtt:31,loss:0,fails:0}],ovpn:{v1:{dev:'ovo1',verdict:'alive',connecting:false,host:'10.9.0.1',held:{}}},
  servers:[S('s5')],warm:{},ctl:{},blocked:{},
  events:[[6400,'VPN-OWN-012','channel=old'],[9990,'VPN-OWN-055','all=dead'],[10000,'VPN-OWN-034','channel=c1 to=t1'],[10000,'VPN-OWN-159','tried=3'],[10000,'VPN-OWN-020','kind=x']]},x);
function root(over){let html='';return Object.assign({set innerHTML(x){html=x;},get innerHTML(){return html;},className:'',setAttribute(){},removeAttribute(){},
  addEventListener(){},contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[]},over||{});}
function el(dataset){const a={},cl=new Set();return {dataset:dataset,attrs:a,setAttribute(k,v){a[k]=v;},getAttribute:k=>a[k],removeAttribute(k){delete a[k];},classList:{toggle(k,v){if(v)cl.add(k);else cl.delete(k);}}};}
async function page(lang,st,opts){const p=load(Object.assign({lang,answers:Object.assign({ownvpn_status:()=>st},(opts||{}).answers)},opts&&opts.load));
  p.T.HV.root=(opts||{}).root||null;p.T.B.ovcard();await flush();return p;}
const act=(p,d,x)=>{p.T.HV.root=p.T.HV.root||root();const a=Object.assign({dataset:d,tagName:'BUTTON',getAttribute:()=>null},x);
  p.T.onClick({target:{closest:()=>a},preventDefault(){},stopPropagation(){}});};
const ids=h=>(h.match(/<tr data-ov-g="\d"><td><i[^>]*><\/i><\/td><td class="mono">([^<]+)/g)||[]).map(x=>x.replace(/.*>/,''));
(async()=>{
  const realNow=Date.now;
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---- M1: a mode the page does not know is never «GL leads»; the switch is dead
    for(const st of [ON({mode:'unknown'}),ON({mode:'frozen'}),ON({mode:null}),{done:false,status:null}]){
      const p=await page(lang,st),h=p.T.B.ovcard();
      assert(h.includes('data-ov-lead="unknown"')&&!h.includes('data-ov-lead="gl"'),lang+' unknown mode');
      assert(!/data-act="ovmode"(?![^>]*disabled)[^>]*>/.test(h),lang+' the mode buttons are disabled');
      assert(!strip(h).includes(ru?'VPN ведёт GL':'GL runs VPN'),lang+' no claim about GL');
      act(p,{act:'ovmode',v:'own'});assert.equal(p.modals.length,0,lang+' nothing is offered');
    }
    assert((await page(lang,ON({mode:'off'}))).T.B.ovcard().includes('data-ov-lead="gl"'),lang+' off = GL');

    // ---- U1-U3, L3 (rewritten a12-82, owner 26.11 decision 26: the 8 tabs became the menu of 5; «Эксперимент» is a folded block of Settings):
    // the Settings page (real render map, menu, #set of the old console still lands there), the experimental block inside it
    {
      const p=await page(lang,ON());const r=root();p.T.HV.root=r;p.T.HV.wiz=false;p.T.HV.view='f5';p.T.HV.page='settings';
      p.T.render();
      assert(r.innerHTML.includes('data-act="page" data-p="settings" aria-current="page"'),lang+' menu');
      assert(r.innerHTML.includes('data-sec="1"')&&r.innerHTML.includes('data-row="hold_gl"')&&!r.innerHTML.includes('data-b="ovch"'),lang+' the page shows the settings');
      // a12-83: the experimental settings are a folded block of Settings › Система
      p.T.HV.sset='system';p.T.render();assert(r.innerHTML.includes('data-open="fold-exp"'),lang+' L3: the experimental settings are a folded block of Settings');p.T.HV.sset=null;
      const b=load({lang,hash:'#set',answers:{ownvpn_status:()=>ON()}}),br=root();
      b.c.HVX.boot(br,[b.inventory,b.status]);
      assert.equal(b.T.HV.view+'/'+b.T.HV.page,'f5/settings',lang+' #set');
    }

    // ---- U4, L1: the header lamp: colour and words from the module
    for(const [st,c,word] of [[ON(),'g',ru?'Трафик идёт через WireGuard':'Traffic goes through WireGuard'],
      [ON({tunnels:[{tunnel:'t1',dev:'ovw1',server:'s5',fails:5}]}),'r',ru?'не отвечает: WireGuard':'does not answer: WireGuard']]){
      const lamp=el({lamp:'ov',hl:ru?'Интернет':'Internet'});
      const p=await page(lang,st,{load:{scn:'down'}});
      p.T.HV.root=root({querySelectorAll:q=>q==='[data-lamp]'?[lamp]:[]});p.T.paintLive();
      assert.equal(p.T.LAMP.ov(),c,lang+' lamp colour');
      assert(lamp.attrs['aria-label'].includes(word)&&lamp.attrs.title.includes(word),lang+' lamp words: '+lamp.attrs['aria-label']);
      assert(!lamp.attrs['aria-label'].includes(p.T.overall().title),lang+' not the Auto words');
    }

    // ---- U5, L6, U8, U9, U12, L5: the journal and the last switch
    Date.now=()=>NOW;
    try{
      const p=await page(lang,ON()),m=await page(lang,ON(),{root:root({querySelector:q=>q==='.modal-bg'?{}:null})});
      const ch=strip(p.T.B.ovch()),log=strip(p.T.B.ovlog());
      assert(log.includes(hm(NOW))&&log.includes(hm(NOW-3600000)),lang+' event times: '+log);
      m.T.HV.root=null;
      assert.equal(m.T.B.ovlog(),p.T.B.ovlog(),lang+' L6: an open window never moves the times');
      assert(p.T.B.ovch().indexOf('VPN-OWN-034')>0&&p.T.B.ovch().indexOf('VPN-OWN-034')<p.T.B.ovch().indexOf('VPN-OWN-012'),lang+' the newest switch first');
      assert(ch.includes('channel=c1 to=t1'),lang+' its fields');
      for(const x of ['VPN-OWN-159','VPN-OWN-055','VPN-OWN-020'])assert(!p.T.B.ovch().includes(x)&&!p.T.B.ovlog().includes(x),lang+' L5: '+x+' is no switch');
      act(p,{act:'ovlog',v:'all'});assert(p.T.B.ovlog().includes('VPN-OWN-020')&&p.T.B.ovlog().includes('VPN-OWN-159'),lang+' all events');
      act(p,{act:'ovlog',v:'sw'});assert(!p.T.B.ovlog().includes('VPN-OWN-020'),lang+' back to switches');
      const n=await page(lang,ON({events:[[1,'VPN-OWN-020','']]}));
      const none=ru?'В последних событиях модуля переходов нет':'No switches among the last events';
      assert(n.T.B.ovch().includes(none)&&n.T.B.ovlog().includes(none),lang+' L5: the words are not wider than the data');
    }finally{Date.now=realNow;}

    // ---- U9, U10: nothing from the router is markup
    const X='<img src=x onerror=1>"\'';
    const x=await page(lang,ON({servers:[{id:X,host:X,country:X,tunnel:X}],ovpn:{[X]:{verdict:'dead',host:X,held:{[X+'2']:99999},code:X}},events:[[1,'VPN-OWN-034',X]]}));
    for(const k of ['ovch','ovsrv','ovlog'])assert(!x.T.B[k]().includes('<img'),lang+' escaped: '+k);

    // ---- the owner's order (25.11) + U7, U11, L2, L9
    const st=ON({
      servers:[S('s1',{usable:false}),S('s2'),S('s3'),S('s4'),S('s5'),S('s6'),S('s7'),S('s8'),S('s9'),S('s10'),S('s11',{usable:false}),null,{host:'x'},S('constructor',{host:'c'})],
      warm:{s2:{state:'dead',ago:30,fresh:true},s4:{state:'alive',ago:60,fresh:true},s6:{state:'alive',ago:30,fresh:true},s7:{state:'alive',ago:5000,fresh:false},
        s8:{state:'alive',ago:100,fresh:true},s10:{state:'alive',ago:10,fresh:true},s11:{state:'alive',ago:10,fresh:true}},
      blocked:{s3:10600,s10:10120},
      ctl:{rank:{s1:[9,0,0.1],s2:[1,9,0.2],s3:[1,1,0.3],s4:[2,0,4.5],s5:[4,0,2.1],s6:[5,0,1.2],s8:[3,1,0.4],s10:[1,1,0.2]},failed_at:{t1:{s8:9950,s6:9000}}}});
    const p=await page(lang,st),h=p.T.B.ovsrv();
    // working: s6 1.2, s5 2.1 (carrying), s4 4.5; not checked: s9 / constructor (no value) and s7 (stale); paused: s10 0.2, s3 0.3; no answer: s2 0.2, s8 0.4; off: s1, s11
    assert.deepEqual(ids(h),['s6','s5','s4','s7','s9','constructor','s10','s3','s2','s8','s1','s11'],lang+' order');
    const row=id=>h.slice(h.indexOf('>'+id+'<')-60,h.indexOf('</tr>',h.indexOf('>'+id+'<')));
    const lamp=id=>/lamp (\w)/.exec(row(id))[1];
    assert.equal(['s6','s5','s7','s9','s10','s2','s8','s1'].map(lamp).join(''),'ggnnrrrn',lang+' lamps');
    assert(row('s5').includes(ru?'несёт трафик · RTT 31 мс':'carrying · RTT 31 ms'),lang+' RTT is called RTT');
    assert(row('s10').includes(ru?'ещё 2 мин':'2 min left'),lang+' the pause');
    assert(row('s1').includes(ru?'выключен':'off:'),lang+' unusable');
    assert(row('s8').includes(ru?'не ответил при последней попытке':'no answer at the last attempt'),lang+' a failed attempt after the check');
    assert(!row('constructor').includes('native code'),lang+' L9');
    const head=strip(h);
    assert(head.includes(ru?'Оценка скорости':'Speed estimate')&&head.includes(ru?'отказ считается за 30 с; это не пинг':'a failure counts as 30 s; it is not a ping'),lang+' the value is named');
    // L2: the carrier's tunnel does not answer: red, no «carrying» claim, below the working ones; an unusable carrier that works is working
    const d=await page(lang,ON({servers:[S('s5'),S('s6')],tunnels:[{tunnel:'t1',server:'s5',fails:5}],warm:{s6:{state:'alive',ago:1,fresh:true}}})),dh=d.T.B.ovsrv();
    assert.deepEqual(ids(dh),['s6','s5'],lang+' a dead carrier is a problem server');
    assert(/lamp r"><\/i><\/td><td class="mono">s5/.test(dh)&&dh.includes(ru?'назначен, не отвечает':'assigned, no answer'),lang+' L2');
    const q=await page(lang,ON({channels:[{channel:'c1',role:'pair',tunnel:'t9',server:'s5'}],tunnels:[]}));
    assert(/data-ov-g="1"><td><i class="lamp n"/.test(q.T.B.ovsrv()),lang+' no tunnel data = no claim');
    // OpenVPN: working, being connected, paused (the member, then held hosts), no answer, unusable
    const o=await page(lang,ON({ovpn:{v1:{verdict:'dead',host:'h1',code:'VPN-OWN-167',held:{}},v2:{verdict:'dead',host:'h2',code:'VPN-OWN-120',held:{h7:10300,h8:9000}},
      v3:{verdict:'dead',host:'h3',code:'VPN-OWN-174',held:{}},v4:{verdict:'connecting',connecting:true,host:'h4',held:{}},v5:{verdict:'alive',host:'h5',held:{}},
      v6:{verdict:'dead',host:'h6',code:'VPN-OWN-127',held:{h6:10060}},v7:{verdict:'dead',host:null,code:'VPN-OWN-126',held:{}}}})),oh=o.T.B.ovsrv();
    const hosts=(oh.match(/data-ov-g="(\d)"><i[^>]*><\/i> <b>[^<]*<\/b> <span class="mono">([^<]*)/g)||[]).map(z=>z.replace(/.*data-ov-g="(\d)".*>/,'$1:'));
    assert.deepEqual(hosts,['0:h5','1:h4','2:h3','2:h6','2:h7','3:h2','3:—','4:h1'],lang+' OpenVPN order');
    assert(oh.includes(ru?'Скорость серверов OpenVPN модуль не измеряет':'measures no speed of OpenVPN'),lang+' no invented speed');

    // ---- U14 (a12-82, rewritten): GL leads -> the snapshot is Auto's
    const g=await page(lang,ON({mode:'off'}));g.T.snap();assert.equal(g.T.infoSnap().src,'gl',lang+' GL: Auto data');

    // ---- U6, Nano (a12-82, rewritten: no Auto tab any more): with «Свой VPN» no page offers Start or the failure test; the Auto line says
    // «Auto не используется»; a forced call is refused with the code
    const own=await page(lang,ON(),{load:{scn:'off'}});own.T.snap();
    for(const k of ['home','settings','servers','log'])assert(!own.T.pages[k]().includes('data-act="auto"')&&!own.T.pages[k]().includes('data-act="fault"'),lang+' no Start, no failure test: '+k);
    assert.equal(own.T.infoSnap().autoLine.text,ru?'Auto не используется — ведёт свой VPN':'Auto is not used - own VPN runs',lang+' the note');
    own.T.toggleAuto();own.T.faultTest();
    assert(own.modals.length===2&&own.modals.every(z=>JSON.stringify(z).includes('VPN-OWN-176'))&&!own.calls.some(z=>/start/.test(z.method)),lang+' refused with the code');
    const run=await page(lang,ON());  // the fixture's Auto runs
    assert(run.T.B.ovautostop().includes('data-act="ovautostop"'),lang+' a running Auto can be stopped');
    run.T.toggleAuto();assert(run.modals.length===1&&!JSON.stringify(run.modals).includes('VPN-OWN-176'),lang+' the switch still asks to stop');
    g.T.snap();const ga=g.T.pages.home()+g.T.B['sh.state']()+g.T.pages.servers();  // a12-82: Start in the state card, the failure test on «Серверы и линии»
    assert(ga.includes('data-act="auto"')&&ga.includes('data-act="fault"'),lang+' GL: as before');

    // ---- M3: a part is written only when its text changed (the browser normalises innerHTML)
    let writes=0;const node={dataset:{b:'ovset'},set innerHTML(v){writes++;},get innerHTML(){return 'normalised';}};
    const w=await page(lang,ON(),{answers:{ownvpn:()=>({done:false,code:'VPN-OWN-014'})}});
    w.T.HV.root=root({querySelectorAll:z=>z==='[data-b]'||z==='[data-b="ovset"]'?[node]:[]});
    w.T.paintLive();w.T.paintLive();w.T.paintLive();
    assert.equal(writes,1,lang+' M3: written once');
    act(w,{act:'ovbridge'},{tagName:'INPUT',checked:false});await flush();
    assert.equal(writes,2,lang+' M3: a refused bridge press is put back to the router\'s value');
    assert(w.T.B.ovset().includes('checked=""'),lang+' the box');
  }
  console.log('PASS a12-80 Fable page: M1 M3 L1 L2 L3 L5 L6 L9, the server order, the Auto tab');
})().catch(e=>{console.error(e);process.exit(1);});
