// a13-137 «единое ядро данных» (owner 12.12.2026): CI guard «страница только из ядра». The page reads «Свой VPN» through ONE method (ownvpn_state);
// with a state every lamp, card, tile and list of «Свой VPN» is a field of that state:
//   - no ownvpn_status / ownvpn_view call in router/ui, exactly one state read (info.js infoOwnRead);
//   - the page-side state math from raw fields (fails>0, ctl.loss, the probe ring, transitions gap_ds, the raw ovprobe) never GROWS (a ratchet of
//     the legacy reader of an older router package; ovRingLoss is gone);
//   - the main tile «время с VPN» and the page «Статистика» show the SAME stats24.vpn_pct;
//   - the full journal reaches every row of one second (the stable id cursor: a repeated id is never added twice, two ids of one second both stay);
//   - a state that is not fresh shows no green / red current lamp, one top line with its reason and «по состоянию на ЧЧ:ММ»;
//   - «Работающие линии · N» = only the lanes the router says are alive; the OpenVPN card «N · отвечают A · не отвечают B» + «ни один сервер не ответил».
'use strict';
const assert=require('assert'),fs=require('fs'),path=require('path');
const {load,strip}=require('./approved_page');
const ROOT=path.resolve(__dirname,'..','..'),UI=path.join(ROOT,'router/ui');
const flush=()=>new Promise(r=>setTimeout(r,30));
const code=f=>fs.readFileSync(path.join(UI,f),'utf8').replace(/\/\*[\s\S]*?\*\//g,'').replace(/\/\/[^\n]*/g,'');

// ---------------- (1) one read method, no raw-field math added ----------------
const files=fs.readdirSync(UI).filter(n=>n.endsWith('.js'));
let reads=0;
for(const f of files){
  const s=code(f);
  assert(!/rpcCall\(\s*'ownvpn_(status|view)'/.test(s),f+': no ownvpn_status / ownvpn_view call (the one read is ownvpn_state)');
  reads+=(s.match(/rpcCall\('ownvpn_state',\[\]\)/g)||[]).length;
  assert(!/ovRingLoss|\.ring\.replace/.test(s),f+': the page counts no probe ring');
}
assert.strictEqual(reads,1,'exactly one state read (info.js infoOwnRead)');
const RAW={fails:/\.fails\s*>\s*0/g,ctlLoss:/ctl\)?\.loss/g,ring:/\.ring\b/g,gap:/gap_ds/g,ovprobe:/\bovprobe\b|probe\.hosts/g};
// the legacy reader (an answer without meta = a module status of an older package): these counts may only go DOWN
const MAX={'indicators.js':{ovprobe:1},'info.js':{fails:3,ctlLoss:3,gap:1},'restore_hook.js':{fails:2},'shell.js':{ctlLoss:3}};
for(const f of files){const s=code(f);
  for(const k in RAW){const n=(s.match(RAW[k])||[]).length,m=(MAX[f]||{})[k]||0;assert(n<=m,f+': '+n+' raw-field uses «'+k+'» (at most '+m+'): draw the field of the state instead');}}

// ---------------- (2) the page draws the state ----------------
const H0=Math.floor(1765598400/3600)*3600-23*3600;
function hours(){const h=[];for(let i=0;i<24;i++)h.push({from:H0+i*3600,to:H0+(i+1)*3600,observed_s:i===23?3600:0,down_s:i===23?100:0,by_path:i===23?{'NordVPN|wg|0|0':3500}:{}});return h;}
function state(over){
  const s={meta:{v:1,seq:7,boot:'b1',made_at:1765600000,up:500,daemon:{alive:true,pid_ok:true,pid:9},clock_synced:true,fresh:true,stale_reason:null,tick_s:10,stale_after_s:30,source:'daemon',age_s:2},
    headline:{level:'ok',key:'ok',code:null,numeric:null,text:'VPN работает',text_en:'VPN works',icons:['wg']},
    mode:{now:'own',raw:'on',switching:null,full_control:null},internet:{lan:'up',wan:'up',via:null,down_since:null},protection:{state:'ok'},
    pair:{channel:'c1',carrier:{tunnel:'t1',proto:'wg',state:'alive',why:'answers',server:'s1',name:'de1.example',host:'203.0.113.1',port:51820,country:'de',provider:'NordVPN',
        since:1765599000,facts:{tunnel:{ms:40,loss:0},icmp:null},servers:{n:2,alive:2,unchecked:0,dead:0},lane:null},
      reserve:{tunnel:'v1',proto:'ovpn',state:'dead',why:'fails',server:null,name:'nl1.example',host:'198.51.100.1',port:1194,country:'nl',provider:'NordVPN',since:null,
        facts:{tunnel:{ms:null,loss:null},icmp:null},servers:{n:2,alive:0,unchecked:0,dead:2},lane:null},bridge:{on:true,active:false,via:null,from:null,since:null,budget_spent:false}},
    lanes:[{id:'c2',n:1,set:'dst_net1',name:'Украина: банки',enabled:true,state:'alive',why:'answers',via:{tunnel:'t2',server:'s5',name:'ua71.example',proto:'wg',follow:false},
        country:'ua',targets:{domains:16,nets:0},hold:null,since:1765599500,facts:{tunnel:{ms:63,loss:0}}},
      {id:'c3',n:2,set:'dst_net2',name:'Польша',enabled:true,state:'dead',why:'fails',via:{tunnel:'t3',server:'s7',name:'pl1.example',proto:'wg',follow:false},
        country:'pl',targets:{domains:4,nets:0},hold:null,since:null,facts:{tunnel:{ms:null,loss:null}}}],
    servers:[{id:'s1',name:'de1.example',host:'203.0.113.1',proto:'wg',provider:'NordVPN',country:'de',tunnel:'t1',role:'carrier',state:'alive',why:'answers',since:1765599000,facts:{icmp:{ms:41,loss:0,at:1765599990,old:false},tunnel:{ms:40,loss:0},probe:null}},
      {id:'s5',name:'ua71.example',host:'203.0.113.5',proto:'wg',provider:'NordVPN',country:'ua',tunnel:'t2',role:'lane',state:'alive',why:'answers',since:1765599500,facts:{icmp:null,tunnel:{ms:63,loss:0},probe:null}},
      {id:'h1',name:'nl1.example',host:'198.51.100.1',proto:'ovpn',provider:'NordVPN',country:'nl',tunnel:'v1',role:'spare',state:'dead',why:'probe',since:null,facts:{icmp:null,tunnel:null,probe:{result:'dead'}}},
      {id:'h2',name:'nl2.example',host:'198.51.100.2',proto:'ovpn',provider:'NordVPN',country:'nl',tunnel:'v1',role:'spare',state:'dead',why:'probe',since:null,facts:{icmp:null,tunnel:null,probe:{result:'dead'}}}],
    ovpn_hosts:{total:2,answer:0,silent:2,unchecked:0,silent_names:['nl1.example','nl2.example'],none_answered:true,checked_at:1765599900},
    stats24:{window:{from:H0,to:H0+86400},observed_s:3600,vpn_s:3500,down_s:100,vpn_pct:97.2,gaps:{n:1,longest_s:100,now_down_since:null},
      transitions:{n:3,avg_s:4.2,max_s:null,gap_s:6,complete:true},hours:hours(),traffic:null},
    journal:{rev:'1765599990|490#1',tail:[{id:'1765599990|490#1',t:1765599990,code:'VPN-OWN-034',numeric:'005-015-034',fields:'tunnel=t1',n:1,level:'s',short:false}]},
    news:null,
    detail:{mode:'on',clock:500,channels:[{channel:'c1',role:'pair',tunnel:'t1',server:'s1'}],tunnels:[],ovpn:{},servers:[],lanes:[],events:[],settings:{bridge:'on'}}};
  return Object.assign(s,over||{});
}
async function page(lang,st){
  const p=load({lang,answers:{ownvpn_state:()=>JSON.parse(JSON.stringify(st))}});
  p.T.B.ovcard();await flush();p.T.snap();
  return p;
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // a13-149 (owner 22.12 «чтобы интерфейс правильно показывал всю статистику»): the breaks are ONE number on the statistics page and the status
    // panel; the statistics page lists the switches of the 24 hours per kind (never the totals since the last reset), the lines apart
    {const S=state();S.stats24.gaps={n:45,longest_s:307,now_down_since:null,short:25,min_s:10,lanes:29};
      S.stats24.transitions={n:33,avg_s:42.8,max_s:172,gap_s:741.6,complete:true,lanes:17,kinds:[{kind:'server-change',n:7,avg_s:22.9,max_s:118.4}]};
      S.stats24.switch_kinds=[{kind:'server-change',n:914,avg_ds:879,max_ds:26354,last_ds:38,last_wall:1765599000}];S.stats24.switch_since=1765000000;
      S.detail.netloss={day:45,short:25,longest_ds:3067,lanes:29,min_s:10,week:207,week_part:true,last:{w0:1765599000,ds:378,cause:'server',code:'VPN-OWN-092'}};
      const p=await page(lang,S),h=p.T.B['sh.stats24'](),l=strip(p.T.B['sh.ploss']()),tr=strip(p.T.B['sh.trans']()),cell=k=>strip((h.match(new RegExp('<tr data-s24-row="'+k+'">.*?</tr>'))||[''])[0]);
      assert(/ 45 *$/.test(cell('breaks'))&&/ 25 *$/.test(cell('short'))&&/10/.test(cell('breaks')),lang+' the breaks of the page: '+cell('breaks')+' / '+cell('short'));
      assert(l.includes(ru?'за 24 часа: 45 · за 7 дней: не меньше 207':'in 24 hours: 45 · in 7 days: at least 207'),lang+' the same number on the panel: '+l);
      assert(cell('longest').includes(ru?'5 мин 7 с':'5 min 7 s'),lang+' the longest: '+cell('longest'));
      const sw=strip((h.match(/<table class="shtab shcards" data-s24-sw>[\s\S]*?<\/table>/)||[''])[0]);
      assert(/ 7 /.test(sw)&&!sw.includes('914')&&strip(h).includes(ru?'Линии посчитаны отдельно: 17':'The lines are counted apart: 17'),lang+' the switches of the day: '+sw);
      assert(tr.includes('914')&&/2025/.test(tr),lang+' the totals with the date of the last reset: '+tr.slice(-160));}
    // Codex r7 #4: an empty list of the day comes from the Lua core as {}: a quiet pair with two switches of the lines shows them, never the totals
    {const S=state();S.stats24.transitions={n:0,avg_s:null,max_s:0,gap_s:0,complete:true,lanes:2,kinds:{}};S.stats24.switch_kinds=[{kind:'server-change',n:914,avg_ds:879,max_ds:26354,last_ds:38}];
      const p=await page(lang,S),x=strip(p.T.B['sh.stats24']());assert(!x.includes('914')&&x.includes(ru?'Линии посчитаны отдельно: 2':'The lines are counted apart: 2'),lang+' a quiet pair: '+x.slice(-200));}
    // fresh: the router's verdicts are drawn
    {const p=await page(lang,state()),T=p.T;
      assert(p.calls.some(c=>c.method==='ownvpn_state'),lang+' the state is read');
      assert(!p.calls.some(c=>c.method==='ownvpn_status'||c.method==='ownvpn_view'),lang+' no former read');
      assert(T.ovState()&&T.ovState().meta.seq===7,lang+' the store holds the state');
      const o=T.infoSnap();
      assert.strictEqual(o.band.lamp,'g',lang+' band = headline level ok');
      assert.strictEqual(T.LAMP.own(),'g',lang+' the header lamp = headline level');
      assert.strictEqual(o.hdr.net.lamp,'g',lang+' «Интернет» = internet.lan up');
      // the same percent on the main tile and on «Статистика»
      const pct=ru?'97,2 %':'97.2 %';
      assert.strictEqual(o.day.tiles[0][0],pct,lang+' the main tile shows stats24.vpn_pct');
      const sh=T.B['sh.stats24']();
      assert(sh.includes('data-s24-pct="97.2"')&&strip(sh).includes(pct.replace(' %','')),lang+' «Статистика» shows the same vpn_pct');
      // the lanes: alive first; the working-lanes block shows ONLY the alive lane
      assert.deepStrictEqual(o.lanes.list.map(l=>l.st),['ok','dead'],lang+' the lanes from the state');
      const w=T.B['sh.work']();
      assert((w.match(/data-lh-w="/g)||[]).length===1&&w.includes('data-lh-w="c2"')&&!w.includes('data-lh-w="c3"'),lang+' «Работающие линии»: the alive lane only');
      assert(w.includes(ru?'Работающие линии':'Working lanes')&&w.includes('· 1')&&w.includes('ua71.example')&&w.includes('63 '+(ru?'мс':'ms'))&&w.includes(ru?'16 сайтов':'16 sites'),lang+' the tile: name, server, ms, sites');
      assert(w.includes('data-act="lhgo"'),lang+' «Все линии →»');
      // the OpenVPN card: honest counts + the names + the red none-answered line
      assert(w.includes('data-ov-hosts="2"')&&/<b>2<\/b> · [^<]*<b>0<\/b> · [^<]*<b>2<\/b>/.test(w),lang+' «N · отвечают A · не отвечают B»');
      assert(w.includes('data-ov-none')&&w.includes('nl1.example')&&w.includes('nl2.example'),lang+' the names and «ни один сервер не ответил»');
      // the server lists from state.servers
      assert.deepStrictEqual(o.servers.ovpn.map(s=>s.state),['dead','dead'],lang+' the OpenVPN hosts = the router verdicts');
      // the events from the journal tail of the state
      assert(o.events.length===1&&o.events[0].code==='VPN-OWN-034'&&o.events[0].id==='1765599990|490#1',lang+' the events = journal.tail');
    }
    // stale: one top line, grey lamps, «по состоянию на», no green tile
    {const st=state();st.meta.fresh=false;st.meta.stale_reason='daemon';st.headline={level:'nodata',key:'stale',code:null,numeric:null,text:'Нет свежих данных: служба модуля не работает',text_en:'No fresh data: the module service is not running',icons:[],was:'ok'};
      st.internet={lan:'unknown',wan:'unknown',via:null,down_since:null};
      const p=await page(lang,st),T=p.T,o=T.infoSnap();
      assert(T.ovStale(),lang+' stale');
      assert(o.nodata&&o.nodata.reason==='stale'&&o.nodata.text.includes(ru?'служба модуля не работает':'the module service is not running'),lang+' ONE line with the reason');
      assert(o.nodata.text.includes(ru?'по состоянию на':'as of'),lang+' «по состоянию на ЧЧ:ММ»');
      for(const lamp of [o.band.lamp,o.hdr.net.lamp,o.hdr.second.lamp,T.LAMP.own(),T.LAMP.ov()])assert(lamp!=='g'&&lamp!=='r',lang+' no green / red current lamp: '+lamp);
      assert(o.lanes.list.every(l=>l.st==='none'),lang+' the lanes are not claimed');
      const w=T.B['sh.work']();
      assert(!w.includes('data-lh-w=')&&!w.includes('data-ov-none'),lang+' no green tile, no red claim while stale');
      assert(T.B['sh.stats24']().includes('data-s24-asof'),lang+' the history says «по состоянию на»');
    }
    // a13-149 (Codex 149 #5): the guard chip of «Режим и мост» - green only on a fresh state
    {const chip=async f=>{const st=state();st.detail.guard={nft:true,ipt:null,ok:true};f(st);const p=await page(lang,st),T=p.T;T.HV.page='settings';T.HV.sset='mode';
        const h=T.pages.settingsOne(),m=h.match(/<span class="([a-z ]+)" id="st-net_lan" data-fixed="([a-z]+)">([^<]*)</);return m&&m.slice(1);};
      const ok=await chip(()=>{});
      assert.deepStrictEqual(ok&&ok.slice(0,2),['chip ok','on'],lang+' fresh and guard.ok = confirmed');
      for(const [why,f] of [['the daemon stopped',st=>{st.meta.fresh=false;st.meta.stale_reason='daemon';}],['the age',st=>{st.meta.age_s=31;}]]){
        const s=await chip(f);
        assert.deepStrictEqual(s&&s.slice(0,2),['chip','stale'],lang+' '+why+': no green «confirmed» on old data');
        assert(s[2].includes(ru?'нет свежих данных':'no fresh data')&&s[2].includes(ru?'по состоянию на':'as of'),lang+' '+why+': says so with the time');
      }
    }
  }
  {
    const st=state();st.mode.raw='unknown';st.headline={level:'bad',key:'mode-unknown',code:'VPN-OWN-227',text:'Режим неизвестен'};
    const x=(await page('ru',st)).T.infoSnap();
    assert.strictEqual(x.band.code,'VPN-OWN-227');assert.notStrictEqual(x.src,'gl');
    const fresh=state();fresh.pair.reserve.state='alive';
    const y=(await page('ru',fresh)).T.infoSnap();
    assert.notStrictEqual(y.reserve.lamp,'g');
    assert.strictEqual(y.primary.rows.find(r=>r[0]==='Страна')[1],'Германия');
  }
  {
    const st=state();st.internet.lan='down';
    Object.assign(st.pair.reserve,{proto:'wg',server:'s2',tunnel:'t2',state:'alive'});
    st.ready={fresh_s:120,items:[{key:'t2',server:'s1',state:'yes',age:5,fresh:true}]};
    const o=(await page('ru',st)).T.infoSnap();
    assert(!o.primary.active&&!o.primary.label.includes('несёт трафик'));
    assert.notStrictEqual(o.reserve.lamp,'g');
    st.ready.items[0].server='s2';
    assert.strictEqual((await page('ru',st)).T.infoSnap().reserve.lamp,'g');
  }
  for(const lang of ['ru','en']){
    const st=state();
    st.internet.lan='down';st.headline={key:'wan',level:'bad',text:'WAN',text_en:'WAN',code:'VPN-OWN-060',icons:[]};
    st.detail.guard={ok:true};st.protection={state:'broken',why:'ipt'};
    st.detail.events=[[400,'VPN-OWN-034','']];st.journal.tail=[];
    st.detail.transitions={day:{n:999},kinds:[{kind:'obsolete',n:999}]};
    st.stats24.switch_kinds=[{kind:'fresh',n:3}];
    st.detail.traffic={now:1,minutes:1,bins:[[1,2],[3,4]]};
    Object.assign(st.pair.reserve,{why:'VPN-OWN-126',auth_wait_s:800});
    Object.assign(st.lanes[1],{why:'VPN-OWN-126',auth_wait_s:800});
    const T=(await page(lang,st)).T,o=T.infoSnap(),html=T.B['sh.stats24']();
    assert.strictEqual(o.events.length,0);assert.strictEqual(o.hdr.net.lamp,'r');
    assert.strictEqual(o.lanes.pair.lamp,'r');assert.strictEqual(o.hdr.net.code,'VPN-OWN-060');
    assert.strictEqual(o.reserve.sw,null);
    assert.deepStrictEqual(o.trans.rows.map(r=>r.kind),['fresh']);
    assert.strictEqual(o.reserve.pick,null);assert.strictEqual(o.reserve.code,'VPN-OWN-113');assert.strictEqual(o.lanes.list[1].code,'VPN-OWN-113');
    assert(!/IPv6/.test(o.band.prot));assert(html.includes('data-s24-kind="fresh"')&&!html.includes('obsolete'));
    assert(html.includes('data-s24-tr="none"'));assert(!T.B.ovstrip().includes('WireGuard'));
    st.pair.reserve.state='alive';st.pair.reserve.ready_for_s=null;
    st.ready={fresh_s:120,items:[{key:'v1',age:1,state:'yes',fresh:true}]};
    assert.strictEqual((await page(lang,st)).T.infoSnap().reserve.lamp,'n');
  }
  // ---------------- (3) the journal: the stable id cursor ----------------
  {const p=load({lang:'ru'}),T=p.T;T.JF.rows=[];T.JF.ids={};
    T.jfAdd([[1765599990,'VPN-OWN-034','a=1',1,'1765599990|490#1'],[1765599990,'VPN-OWN-034','a=2',1,'1765599990|490#2']]);
    T.jfAdd([[1765599990,'VPN-OWN-034','a=2',1,'1765599990|490#2'],[1765599989,'VPN-OWN-012','b=1',1,'1765599989|489#1']]);
    assert.deepStrictEqual(T.JF.rows.map(r=>r.id),['1765599990|490#1','1765599990|490#2','1765599989|489#1'],'every row of one second is reached once (no loss, no repeat)');
    const sh=fs.readFileSync(path.join(UI,'shell.js'),'utf8');
    assert(/if\(tok!==JF\.tok\)return;/.test(sh)&&/var tok=\+\+JF\.tok;/.test(sh),'C16: the answer of an older period is dropped by its token');
    assert(/JF\.loading&&!reset/.test(sh),'C16: a new period never waits for the old answer');
  }
  // a13-142 F4: a late answer (same boot, same daemon process, a lower seq) never replaces the newer state; another daemon run / boot is taken
  {
    const st=state();st.meta.seq=9;
    const T=(await page('ru',st)).T;
    const old=state();old.meta.seq=8;old.headline=Object.assign({},old.headline,{text:'OLD'});
    assert.strictEqual(T.ovTakeState(old),false,'F4: a late answer of the same daemon run is dropped');
    assert.strictEqual(T.ovState().meta.seq,9,'F4: the newer state stays');
    const same=state();same.meta.seq=9;
    assert.strictEqual(T.ovTakeState(same),true,'F4: the same snapshot read again is taken (its age changed)');
    const re=state();re.meta.seq=1;re.meta.daemon=Object.assign({},re.meta.daemon,{pid:10});
    assert.strictEqual(T.ovTakeState(re),true,'F4: another daemon process (a restart / an install) is taken');
    const nb=state();nb.meta.seq=0;nb.meta.boot='b2';
    assert.strictEqual(T.ovTakeState(nb),true,'F4: another boot is taken');
  }
  console.log('PASS: a13-137 the page draws only the state (one read, same percent, stable journal cursor, stale = grey)');
})().catch(e=>{console.error(e);process.exit(1);});
