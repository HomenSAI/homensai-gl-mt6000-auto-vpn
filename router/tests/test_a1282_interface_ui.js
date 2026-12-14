// a12-82 (owner 26.11.2026 decisions 22-27, «протестируй все настройки и индикации»): the approved interface Ф-5 «Один экран» (+ the view
// Ф-1 «Золотая сетка 2») on the SHIPPED page in a vm, fed by the preview's synthetic scenarios (qa/ui-preview/fixture-own.js):
//  (a) EVERY row of the ONE settings data table (ui/settings_table.js): renders in both views and both languages with its «?», validates its
//      range, sends exactly its RPC / field on Save, shows unsaved / saved / refused, a pending row does nothing;
//  (b) EVERY indication per scenario: state band (lamp, words, code), channel cards, header lamps, the Auto line, the held country, the held
//      block of the return to GL, «нет данных» said once; every code = code + numeric code + decoding; the server-list order; the version and
//      design line; the router-model sentence;
//  (c) ONE information module: ui/info.js is the only caller of the status RPCs (status, ownvpn_status) in every page source.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,strip,pageSource,ROOT,app}=require('./approved_page');
const FIX=fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8');
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const flush=()=>new Promise(r=>setTimeout(r,30));
const UI=path.join(ROOT,'router/ui');

/* the shipped page with one scenario of the preview as the router's answers */
async function scene(sc,opts){
  opts=opts||{};let own=null;
  const fail=()=>{throw new Error('OFFLINE-NO-ANSWER');};
  const answers=Object.assign({ownvpn_status:()=>{const r=own();if(r==='reject')fail();return r;}},sc==='noanswer'?{status:fail,inventory:fail}:{},opts.answers||{});
  const p=load({lang:opts.lang||'ru',query:'&sc='+sc,answers,mutate:opts.mutate||(()=>{})});
  const box={location:{search:'?sc='+sc},URLSearchParams,Date,Math,document:{createElement:()=>({append(){},setAttribute(){}}),createTextNode:()=>({})},window:{}};
  box.window=box;vm.createContext(box);vm.runInContext(FIX,box);own=box.fixtureOwn;
  if(sc==='noanswer'){p.T.HV.st={rpc_error:'RPC-UNAVAILABLE'};p.T.HV.inv={error:'RPC-INVENTORY-UNAVAILABLE',settings:{},profiles:[],servers:[]};}
  p.T.ERRDB(ERRDB);
  p.T.OVS.t=0;p.T.B.ovcard();await flush();
  if(opts.view)p.T.HV.view=opts.view;
  p.T.snap();
  return p;
}
const SCN=['own','bridge','alldead','holdwait','glhold','noanswer','gl'];

(async()=>{
// ---------------- (c) ONE information module ----------------
{
  for(const f of fs.readdirSync(UI).filter(n=>/\.js$/.test(n))){
    const s=fs.readFileSync(path.join(UI,f),'utf8').replace(/\/\*[\s\S]*?\*\//g,'').replace(/\/\/[^\n]*/g,'');
    const calls=(s.match(/statusCall\(\)|rpcCall\('ownvpn_status'|rpcCall\('ownvpn_state',\[\]\)|rpcCall\('status'\)|rpcCall\("status"\)|'ownvpn_status',\[\]\)\(/g)||[]).length;
    // a12-97 B-01: + the one binding of the legacy status reader to the page's RPC wrapper (statusRpc=rpcCall('status'))
    if(f==='info.js')assert.equal(calls,3,'info.js holds the two readers (statusCall, ownvpn_state - a13-137 the one state read) and the binding of the legacy status reader');
    else assert.equal(calls,0,f+': no status RPC outside the information module');
  }
  const page=pageSource();
  assert.equal((page.match(/rpcCall\('ownvpn_state',\[\]\)/g)||[]).length,1,'the shipped page: one ownvpn_state call (a13-137: the one state read)');assert.equal((page.match(/rpcCall\('ownvpn_(status|view)'/g)||[]).length,0,'the shipped page: no ownvpn_status / ownvpn_view call');
  assert.equal((page.match(/statusCall\(\)/g)||[]).length,1,'the shipped page: one status call (infoAutoRead)');
  for(const m of fs.readdirSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn')).filter(n=>/(ownvpn|ovservers|lanes)293\.js$/.test(n))){
    const s=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn',m),'utf8').replace(/\/\/[^\n]*/g,'');
    assert(!/rpcCall\('ownvpn_status'|rpcCall\('status'\)/.test(s),m+': the optional module reads the status through ctx (ownStatus / autoStatus)');
  }
  // every live part of the main page is a binding of the snapshot (sh.*), the page builders call no RPC
  const p=await scene('own');const before=p.calls.length;
  for(const k of ['home','servers','settings','log','help'])p.T.pages[k]();
  for(const b of ['sh.state','sh.bandr','sh.pair','sh.events','sh.day','sh.trans','sh.lines','sh.hlamps','sh.srv'])p.T.B[b]();
  assert.equal(p.calls.filter(c=>/status/.test(c.method)).length-p.calls.slice(0,before).filter(c=>/status/.test(c.method)).length,0,'drawing asks no status');
  console.log('PASS (c): one information module - info.js is the only caller of status / ownvpn_status; optional modules read through ctx; drawing calls nothing');
}

// ---------------- (a) EVERY setting of the data table ----------------
{
  const p0=await scene('own');const T0=p0.T;const rows=T0.SETTINGS_TABLE;
  assert(rows.length>=20,'the table has the rows of the 7 sections');
  assert.deepEqual([...new Set(rows.map(r=>r.sec))].sort(),[1,2,3,4,5,6,7],'rows of the data sections (6 = the Telegram section of the product; a12-110: its row tg_max_hour, the rest is the tg block of the product)');
  const ids=new Set();
  for(const r of rows){
    assert(!ids.has(r.id),'unique id '+r.id);ids.add(r.id);
    for(const k of ['label','help'])assert(Array.isArray(r[k])&&r[k].length===2&&r[k][0]&&r[k][1]&&/[А-Яа-я]/.test(r[k][0])&&!/[А-Яа-я]/.test(r[k][1]),r.id+': '+k+' RU and EN');
    assert(['toggle','number','select','mode','link','info'].indexOf(r.ctl)>=0,r.id+': control type');
    assert(r.save&&r.save.kind,r.id+': save kind');
    if(r.ctl==='number')assert(Number.isInteger(r.min)&&Number.isInteger(r.max)&&r.min<r.max&&((r.def>=r.min&&r.def<=r.max)||(r.zero===true&&r.def===0)),r.id+': range and default');
    if(r.ctl==='select')assert(r.opts.length>=2&&r.opts.some(o=>o[0]===r.def),r.id+': options and default');
  }
  const pend=rows.filter(r=>r.save.kind==='pending').map(r=>r.id);
  // a12-82: the bridge branch landed - fails_needed, the flapping server, walk_fresh, the way back, the budget and its calm way back are LIVE
  // a12-82: the OpenVPN logins branch landed - the gap, the pace, the refused-login pause and the unclean pause are LIVE too
  // E82-10 (review -82): the LAN is always through VPN (the backend never leaves br-lan «direct»): a fixed row, not a pending choice
  // a12-107: the per-network path landed - the guest network and the VPN server clients are LIVE (ownvpn net:<device>), no pending row is left
  assert.deepEqual(pend,[],'the pending rows (backend not in this build)');
  assert.equal(rows.find(r=>r.id==='net_lan').ctl,'info','net_lan: always through VPN');
  for(const lang of ['ru','en'])for(const view of ['f5','f1']){
    const p=await scene('own',{lang,view});const html=p.T.pages.settings(),text=strip(html);
    for(const r of rows){
      const row=p.T.setRowHTML(r);
      assert(html.includes('data-row="'+r.id+'"'),lang+'/'+view+' '+r.id+': rendered');
      assert(text.includes(strip(r.label[lang==='ru'?0:1].replace(/'/g,' ')).trim()),lang+'/'+view+' '+r.id+': label');
      assert(row.includes('data-act="sethelp" data-id="'+r.id+'"')&&row.includes('shhelp" hidden data-help-of="'+r.id+'"')&&strip(row).includes(strip(r.help[lang==='ru'?0:1].replace(/'/g,' ')).trim().slice(0,40)),lang+'/'+view+' '+r.id+': «?» with the plain help, closed');
      if(r.save.kind==='pending')assert(/ disabled aria-disabled="true"/.test(row)&&row.includes(lang==='ru'?'пока не поддерживается':'not supported yet')&&row.includes('VPN-OWN-328'),r.id+': pending = disabled with the words and its code (a12-94 A-18)');
    }
    assert(!/ИНОГДА|иногда|ЭКСПЕРТ|class="lvl /.test(html.replace(/data-open="fold-expert"[\s\S]*$/,'')),lang+'/'+view+': no level badges');
    assert(!/class="lvl /.test(html),lang+'/'+view+': no level badge anywhere in Settings');
    // a12-83 (owner 26.11 decision 30): the sections live on the sub-pages of the mockup (Режим и мост: 1-3 + 5; Остановки: OpenVPN logins;
    // Система; Уведомления в Telegram)
    for(const [ru,en] of [['Режим и защита','Mode and protection'],['Переключение серверов','Server switching'],['Мост и возврат','Bridge and return'],['Входы OpenVPN','OpenVPN logins'],['Страны и линии','Countries and lines'],['Язык, тема, вид, версия','Language, theme, view, version']])
      assert(text.includes(lang==='ru'?ru:en),lang+'/'+view+': section '+ru);
    assert(/Экспертные настройки продукта \(\d+\)|Expert settings of the product \(\d+\)/.test(text)&&/Экспериментальные настройки \(\d+\) — не используются|Experimental settings \(\d+\) — not in use/.test(text)&&/Что свой VPN забрал у GL\?|What did own VPN take from GL\?/.test(text),lang+'/'+view+': three folded blocks');
    assert(!/<details class="shfold"[^>]* open/.test(html),lang+'/'+view+': folded = closed by default');
  }
  // pending rows do nothing
  for(const id of pend){const p=await scene('own');const r=p.T.SETTINGS_TABLE.find(x=>x.id===id);const n=p.calls.length;
    assert.equal(p.T.setInput({dataset:{setrow:id},checked:true,value:r.ctl==='number'?String(r.def+1):'direct'}),false,id+': input ignored');
    assert(!p.T.SET_STATE[id],id+': no state');assert.equal(await p.T.setSave(id),false,id+': save does nothing');assert.equal(p.calls.length,n,id+': no RPC');}
  // ranges: every number row validates min/max/whole numbers
  for(const r of rows.filter(x=>x.ctl==='number')){assert(T0.setValid(r,r.min)&&T0.setValid(r,r.max)&&T0.setValid(r,r.def),r.id+' in range');
    assert(!T0.setValid(r,r.min-1)&&!T0.setValid(r,r.max+1)&&!T0.setValid(r,r.min+0.5)&&!T0.setValid(r,NaN),r.id+' out of range refused');}
  // the live rows: exactly their RPC on Save, unsaved -> saved, refused -> the code with numeric and decoding
  const LIVE=[['hold_gl',{checked:true},['ownvpn',['action','version'],['set:hold_gl',1]]],['bridge',{checked:false},['ownvpn',['action','version'],['set:bridge',0]]],
    ['server_first',{checked:false},['setup_detector',['server_first'],[false]]],
    // a12-82: the bridge rows - the module setting set:<key> with the number (ov_main.cmd_setting, PAGE_SAVE)
    ['fails_needed',{value:'4'},['ownvpn',['action','version'],['set:fails_needed',4]]],['flap_replace',{value:'3'},['ownvpn',['action','version'],['set:bridge_flap',3]]],
    ['walk_fresh',{value:'180'},['ownvpn',['action','version'],['set:walk_fresh',180]]],['bridge_back',{value:'90'},['ownvpn',['action','version'],['set:bridge_confirm',90]]],
    ['bridge_budget',{value:'5'},['ownvpn',['action','version'],['set:bridge_budget',5]]],['bridge_stable',{value:'600'},['ownvpn',['action','version'],['set:bridge_stable',600]]],
    // a12-82: the OpenVPN login rows - the module setting set:ovpn_<key> (ov_main.cmd_setting -> settings.ovpn, ov_ovpn.page_set)
    ['ovpn_gap',{value:'180'},['ownvpn',['action','version'],['set:ovpn_login_gap',180]]],['ovpn_per10',{value:'4'},['ownvpn',['action','version'],['set:ovpn_login_pace',4]]],
    ['ovpn_pause',{value:'600'},['ownvpn',['action','version'],['set:ovpn_auth_pause',600]]],['ovpn_unclean',{value:'90'},['ownvpn',['action','version'],['set:ovpn_unclean_pause',90]]],
    // a12-112 outage (owner 30.11): the outage guard and the hold of a failed OpenVPN host
    ['outage_max',{value:'240'},['ownvpn',['action','version'],['set:outage_max',240]]],['ovpn_fail_hold',{value:'300'},['ownvpn',['action','version'],['set:ovpn_fail_hold',300]]]];
  { // the bridge rows show the module's own values (ownvpn_status.settings) and their defaults are the ov_stops defaults
    const p=await scene('own');const S=p.T.ovSt().settings;
    const DEF={fails_needed:2,bridge_flap:2,walk_fresh:120,bridge_confirm:60,bridge_budget:3,bridge_stable:300,warm_best:2,bridge_flap_window:600,bridge_window:3600,  // a12-94: + the rows moved from the window
      outage_max:180,ovpn_fail_hold:180,ovpn_later_round:0,  // a12-112 outage (ov_stops outage_max / ovpn_soft_backoff)
      ovpn_login_gap:120,ovpn_login_pace:6,ovpn_auth_pause:300,ovpn_unclean_pause:60,ovpn_sessions_default:2,  // a12-82: + the OpenVPN login rows (ov_stops); a12-111 onesession
      // a12-110 analogs: the quality / throughput / signal / Telegram rows = the module defaults (py/ov_main SETTINGS, both twins)  golden3 (H-2): tput_rate 0 = off by default
      q_fail_loss:40,q_fail_rtt:1000,q_rec_loss:10,q_rec_rtt:500,q_min:10,q_hold:60,probe_need:1,tput_rate:0,tput_every:900,tput_bytes:262144,
      tput_timeout:15,signal_max:2,tg_max_hour:6,test_window:6,test_batch:4,  // a12-110 integ: + the continuous test
      glog_flash_hours:2,glog_flash_hours_nostick:24,glog_usb_days:10,flash_rated_cycles:30000,shadow_days:7,net_min_s:10,  // a12-111 stick week: glog_usb_days 10, net_min_s; a12-111 glog / wear / shadow (py/ov_main SETTINGS)
      provider_return_after:120,provider_bridge_after:180,reserve_plan:1,  // a12-111 item 31: the reserve provider (py/ov_prov SETTINGS = lua/ov_prov)
      ovpn_probe_fresh:600,ovpn_probe_every:60,ovpn_session_gap:0,autopool_max:10,autopool_every:86400,online_carrier:5,online_reserve:15,online_sweep:30,online_fresh:120};  // a13-137 stage 5: the readiness map (py/ov_online SETTINGS)
  // a12-111 nordpool: the provider auto-pool rows  // a12-111 sessgap: the pause after a session close (0 = off)  // a12-111 ovprobe: the freshness of a probe answer (py/ov_main SETTINGS, ov_ovprof.PROBE_FRESH)
    // a96 B95-05: warm_best = the module default 2 (py/ov_main SETTINGS, ov_ctl DEFAULTS; no ov_stops rule)
    const RANGE={ovpn_sessions_default:[1,20],ovpn_login_gap:[0,900],ovpn_login_pace:[1,20],ovpn_auth_pause:[60,1800],ovpn_unclean_pause:[0,900],ovpn_fail_hold:[60,1800],ovpn_later_round:[0,1800],ovpn_session_gap:[0,120],
      outage_max:[60,1800],online_carrier:[2,300],online_reserve:[5,900],online_sweep:[10,3600],online_fresh:[30,120]};  // a13-137: ov_online.BOUNDS (F7: fresh at most 120 s)
  // ov_ovpn.PAGE; a12-112: ov_main MIN/MAX_SETTING
    for(const r of p.T.SETTINGS_TABLE.filter(x=>x.save.kind==='ownvpn'&&x.ctl==='number')){const k=r.save.action.slice(4);
      assert.equal(r.read,'own.'+k,r.id+': reads the module value');assert.equal(r.def,DEF[k],r.id+': the ov_stops default');
      assert.equal(p.T.setRead(r),S[k],r.id+': shows the router value');
      if(RANGE[k])assert.deepEqual([r.min,r.max],RANGE[k],r.id+': the range the module accepts');
      assert.notEqual(S[k],undefined,r.id+': the router status carries it');}
    assert.deepEqual(p.T.SETTINGS_TABLE.filter(x=>x.sec===4).map(x=>x.id),['ovpn_gap','ovpn_session_gap','ovpn_sess','ovpn_per10','ovpn_pause','ovpn_unclean','ovpn_fail_hold','ovpn_later','acc_limit','acc_other'],'the OpenVPN section rows (a12-94 A-09: + the account sessions shared with Auto)');
    S.bridge_confirm=90;assert.equal(p.T.setRead(p.T.SETTINGS_TABLE.find(x=>x.id==='bridge_back')),90,'a changed router value is shown');
  }
  for(const lang of ['ru','en'])for(const [id,input,want] of LIVE){
    const p=await scene('own',{lang,answers:{ownvpn:()=>({done:true,code:'VPN-OWN-150'}),setup_detector:()=>({saved:true})}});
    assert(p.T.setInput({dataset:{setrow:id},checked:input.checked,value:input.value||''}),id+': input taken');
    let row=p.T.setRowHTML(p.T.SETTINGS_TABLE.find(x=>x.id===id));
    assert(row.includes('data-setstate="dirty"')&&row.includes('data-act="setsave" data-id="'+id+'"'),lang+' '+id+': unsaved with Save / Undo');
    const n=p.calls.length;assert.equal(await p.T.setSave(id),true,id+': saved');
    const c=p.calls.slice(n);assert.equal(c.length,1,id+': one call');assert.deepEqual([c[0].method,c[0].params,c[0].args],want,id+': exactly its RPC');
    row=p.T.setRowHTML(p.T.SETTINGS_TABLE.find(x=>x.id===id));assert(row.includes('data-setstate="saved"'),lang+' '+id+': saved state');
    // refused by the router: the code is shown with its numeric code and decoding, nothing claimed
    const q=await scene('own',{lang,answers:{ownvpn:()=>({done:false,code:'VPN-OWN-151'}),setup_detector:()=>({saved:false,code:'CONFIG-STOP-AUTO-FIRST'})}});
    q.c.HV_FIXTURE_ADVISOR_OFF=true;  // the preview fixture would accept every setup_detector
    q.T.setInput({dataset:{setrow:id},checked:input.checked,value:input.value||''});await q.T.setSave(id);
    row=q.T.setRowHTML(q.T.SETTINGS_TABLE.find(x=>x.id===id));
    assert(row.includes('data-setstate="err"')&&/data-cfull="[A-Z0-9-]+"[\s\S]*class="mono cnum">\d{3}-\d{3}-\d{3}<[\s\S]*class="cdec">[^<]+</.test(row),lang+' '+id+': refused with code + numeric + decoding: '+strip(row).slice(-300));
    // undo puts the router value back
    q.T.setInput({dataset:{setrow:id},checked:input.checked,value:input.value||''});q.T.setUndo(id);assert(!q.T.SET_STATE[id],id+': undo');
  }
  { // the recovery rule (a select): setup_recovery with the whole rule set and only return_policy changed
    const p=await scene('own',{answers:{setup_recovery:()=>({saved:true})}});
    p.T.setInput({dataset:{setrow:'return_primary'},value:'priority_channel'});const n=p.calls.length;await p.T.setSave('return_primary');
    const c=p.calls.slice(n);assert.equal(c.length,1);assert.equal(c[0].method,'setup_recovery');
    assert.equal(c[0].args[c[0].params.indexOf('return_policy')],'priority_channel','only the field of the row changes');
    assert.deepEqual(c[0].params,['failures','successes','cooldown','min_dwell','return_policy','primary_successes','primary_stable','attempt_limit','attempt_window','rescue_stable','priority_member']);
    // an option that is not in the list is never sent
    p.T.setInput({dataset:{setrow:'return_primary'},value:'evil'});assert.equal(p.T.setValid(p.T.SETTINGS_TABLE.find(x=>x.id==='return_primary'),'evil'),false);
  }
  { // the browser rows (language, theme, view): no RPC, applied and kept in this browser
    const p=await scene('own');const n=p.calls.filter(c=>c.method.indexOf('setup_')===0).length;
    p.T.setInput({dataset:{setrow:'view'},value:'f1'});assert.equal(p.T.HV.view,'f1');assert.equal(p.stored['homensai-vpn-view'],'f1');
    p.T.setInput({dataset:{setrow:'theme'},value:'dark'});assert.equal(p.T.HV.theme,'dark');assert.equal(p.stored['homensai-vpn-theme'],'dark');
    p.T.setInput({dataset:{setrow:'lang'},value:'en'});assert.equal(p.stored['homensai-vpn-language'],'en');
    assert.equal(p.calls.filter(c=>c.method.indexOf('setup_')===0&&c.method!=='setup_appearance').length,n,'no product setting written by the browser rows');
  }
  { // the mode row is the owner's switch (never pressed here), the link row goes to «Серверы и линии», IPv6 is a fixed rule
    const p=await scene('own');const s=p.T.pages.settings();
    assert(p.T.B['sh.mode']().includes('data-act="ovmode" data-v="own"')&&p.T.B['sh.mode']().includes('data-act="ovmode" data-v="gl"'),'mode: the switch');
    assert(/data-row="lines"[\s\S]*data-act="page" data-p="servers"/.test(s),'link to Servers and lines');
    assert(/data-row="ipv6_block"[\s\S]*data-fixed/.test(s),'IPv6: a fixed rule, not a control');
    assert(!p.calls.some(c=>/terms_accept|native_start|ownvpn$/.test(c.method)),'nothing pressed for the owner');
  }
  console.log('PASS (a): '+rows.length+' settings rows ('+pend.length+' pending) - render RU/EN in Ф-5/Ф-1 with «?», ranges, exact RPC per row, unsaved/saved/refused, undo, pending rows inert');
}

// ---------------- (b) EVERY indication per scenario ----------------
const want={
  own:{key:'ok',lamp:'g',code:null,p:'g',r:'g',second:'own',auto:/Auto не используется — ведёт свой VPN/},
  bridge:{key:'bridge',lamp:'g',code:'VPN-OWN-175',p:'g',second:'own',auto:/Auto не используется/},  // a12-112 (owner 02.12): the bridge carries the LAN = green, the icon «мост» says how
  alldead:{key:'all-dead',lamp:'r',code:'VPN-OWN-055',p:'r',second:'own',auto:/Auto не используется/},
  holdwait:{key:'hold-wait',lamp:'r',code:'VPN-OWN-194',p:'r',second:'own',auto:/Auto не используется/},
  glhold:{key:'gl-hold',lamp:'y',code:'VPN-OWN-232',second:'own',auto:/Auto не используется/},
  noanswer:{nodata:'no-answer'},
  gl:{key:'primary',lamp:'g',second:'auto',auto:/Auto/}};  // overall(): the internet works on the primary
for(const sc of SCN){
  const p=await scene(sc);const S=p.T.infoSnap(),w=want[sc];
  if(w.nodata){
    assert.equal(S.nodata&&S.nodata.reason,w.nodata,sc+': the reason');
    // the reason is said ONCE at the top: on the home page the banner's first-run notice (the inventory did not answer either), elsewhere sh.nodata
    p.T.HV.page='home';const top=p.T.B.banner()+p.T.B['sh.nodata'](),cards=p.T.B['sh.state']()+p.T.B['sh.pair']()+p.T.B['sh.day']()+p.T.B['sh.events']();
    const home=top+cards;
    assert.equal((strip(top).match(/не отвечает|Нет ответа роутера/g)||[]).length,1,sc+': one notice at the top: '+strip(top).slice(0,300));
    assert.equal((strip(p.T.B['sh.state']()+p.T.B['sh.day']()+p.T.B['sh.events']()).match(/нет данных/gi)||[]).length,0,sc+': no «нет данных» repeated in the band / 24 h / events: '+strip(cards).slice(0,300));
    p.T.HV.page='settings';assert(/Нет ответа роутера/.test(strip(p.T.B['sh.nodata']())),sc+': the real reason on the other pages');p.T.HV.page='home';
    assert(!/VPN-OWN-176|VPN-OWN-147|повреждён/.test(home),sc+': no answer is never «файл режима повреждён»');
    // a12-82 residue (owner 26.11): the mode is UNKNOWN - the band says it with the reason, the switch is disabled without a claim who
    // leads, grey header lamps without extra lines, the channel cards «нет данных» (no advice to choose a pair), no Auto line at all
    assert.equal(S.src,'none',sc+': the source is none');
    const st=p.T.B['sh.state'](),br=p.T.B['sh.bandr'](),pair=p.T.B['sh.pair'](),hl=p.T.B['sh.hlamps']();
    assert(strip(st).includes('Состояние неизвестно — нет ответа роутера')&&st.includes('data-state="no-answer"')&&st.includes('data-lamp-state="n"'),sc+': the band');
    assert(!/Auto|переключает|autoswitch|data-act="auto/i.test(st),sc+': no Auto in the band: '+strip(st));
    assert(/data-ov-mode="unknown"/.test(br)&&(br.match(/data-act="ovmode"[^>]* disabled/g)||[]).length===2,sc+': the mode switch is disabled');
    assert(!/data-lead|data-autoline|ведёт|переключает Auto|Auto/.test(br.replace(/<span class="shl"[\s\S]*$/,'')),sc+': no claim who leads, no Auto line: '+strip(br));
    assert(!/data-autoline/.test(br)&&!/Auto/.test(strip(hl)),sc+': no Auto line, no Auto lamp');
    assert.deepEqual((hl.match(/data-lamp-state="(\w)"/g)||[]),['data-lamp-state="n"','data-lamp-state="n"'],sc+': grey header lamps');
    assert.equal((pair.match(/data-nodata-card/g)||[]).length,2,sc+': two channel cards');
    assert(/нет данных/.test(strip(pair))&&!/выберите пару|не выбран|канал не выбран/.test(strip(pair)),sc+': cards «нет данных», no advice: '+strip(pair));
    assert(!/нет свежих данных/.test(strip(top+st+br+pair+hl)),sc+': never «Auto: нет свежих данных»');
    assert(!/ещё не было|Линий нет/.test(strip(p.T.B['sh.trans']()+p.T.B['sh.lines']())),sc+': no «ещё не было» / «нет» claims');
    continue;
  }
  assert(!S.nodata,sc+': data present');
  assert.equal(S.src,sc==='gl'?'gl':sc==='glhold'?'switching':'own',sc+': the source of the snapshot (the module; switching = mode restoring)');
  assert.equal(S.band.key,w.key,sc+': band key');assert.equal(S.band.lamp,w.lamp,sc+': band lamp');
  if('code' in w)assert.equal(S.band.code,w.code,sc+': band code');
  const st=p.T.B['sh.state']();
  assert(st.includes('class="lamp '+w.lamp+' xl"')&&st.includes('data-lamp-state="'+w.lamp+'"'),sc+': the big lamp');
  if(w.code)assert(new RegExp('data-cfull="'+w.code+'"[\\s\\S]*'+w.code.replace('VPN-OWN-','005-015-')+'[\\s\\S]*class="cdec">[^<]+<').test(st),sc+': the band code with numeric + decoding');
  if(w.p)assert.equal(S.primary.lamp,w.p,sc+': carrier lamp');if(w.r)assert.equal(S.reserve.lamp,w.r,sc+': reserve lamp');
  assert.equal(S.hdr.second.id,w.second,sc+': the second header lamp');
  assert(w.auto.test(S.autoLine.text),sc+': the Auto line: '+S.autoLine.text);
  if(sc!=='gl'&&sc!=='glhold'){
    const pair=p.T.B['sh.pair']();
    assert(/class="card shch act[ "]/.test(pair),sc+': the carrying card is the active one (61.8 %)');
    assert(pair.indexOf('data-card="carrier"')<pair.indexOf('data-card="reserve"'),sc+': carrier first');
  }
  if(sc==='own'){
    assert.equal(S.band.sub,'Германия · WireGuard · de1459.nordvpn.com · 198.51.100.11','own: country · protocol · server · IP (a13-126 owner 05.12)');
    assert.deepEqual(S.primary.rows.map(r=>r[0]),['Провайдер','Протокол','IP-адрес','Страна','Задержка','Потери','Серверов'],'own: the carrier card rows (a12-117: + provider, protocol, IP)');
    assert(S.lines.length===3&&S.lines[0].hold.key==='on'&&S.lines[1].hold.key==='off',sc+': lines with the held country');
    assert(S.trans.rows.length===3&&S.day.tiles.length===4,'own: transitions and 24 h from VPN-OWN-203');
    assert(S.holdGl&&S.holdGl.setting===false&&!S.holdGl.held,'own: hold_gl off, nothing held');
    for(const f of ['all','switch','problem','mine']){p.T.HV.filters.a=f;const h=p.T.B['sh.events']();assert(h.includes('<ul class="shev">')||h.includes('data-noevents')||(f!=='all'&&h.includes('data-ev24-wait')),f);}  // a13-125: the filters read the journal of 24 h (loading at first)
    p.T.HV.filters.a='all';
  }
  if(sc==='holdwait'){const l=S.lines.find(x=>x.id==='c1');assert.equal(l.hold.key,'wait','holdwait: the line waits for its country');assert(p.T.B['sh.lines']().includes('data-hold="wait"'));}
  if(sc==='glhold'){assert(S.holdGl.held,'glhold: held');assert(st.includes('data-holdgl="held"')&&st.includes('data-act="holdrelease"'),'glhold: «Снять блокировку»');}
  if(sc==='bridge')assert(S.primary.label.indexOf('Мост')===0&&S.primary.title==='OpenVPN','bridge: the bridge carries on OpenVPN');
  // every code anywhere on the main page and the journal: code + numeric + decoding, nothing raw
  const all=['sh.state','sh.pair','sh.events','sh.day','sh.trans','sh.lines'].map(b=>p.T.B[b]()).join('')+p.T.B['sh.events.d']();
  const anchors=all.match(/<a class="code"[^>]*data-code="[^"]+"/g)||[];
  const full=all.match(/<span class="cfull" data-cfull="[^"]+">(?:<span class="mono cdb">[^<]+<\/span> \(<span class="mono cnum">\d{3}-\d{3}-\d{3}<\/span>\) <a class="code"[^>]*>[^<]+<\/a>|<a class="code"[^>]*>[^<]+<\/a> \(<span class="mono cnum">\d{3}-\d{3}-\d{3}<\/span>\)) — <span class="cdec">(<b>)?[^<]+/g)||[];
  assert(anchors.length>0||sc==='gl','codes shown');assert.equal(full.length,anchors.length,sc+': every code with numeric + decoding ('+anchors.length+')');
  assert(!/EXPERIMENT-READ-FAILED|OFFLINE-FIXTURE/.test(strip(all)),sc+': no raw technical words');
}
console.log('PASS (b): indications of '+SCN.length+' scenarios - band lamp/words/code, cards, header lamps, Auto line, held country, held GL block, «нет данных» once, every code with numeric + decoding');

// the server list order (decision 26 (7)): working (fastest first), not checked, paused, no answer, switched off
{
  const p=await scene('own');const S=p.T.infoSnap();
  const tiers=S.servers.wg.map(x=>x.state),rank={work:0,unchecked:1,pause:2,dead:3,off:4};
  assert.deepEqual(tiers,tiers.slice().sort((a,b)=>rank[a]-rank[b]),'WG list in tier order: '+tiers.join(','));
  assert.deepEqual(new Set(tiers),new Set(['work','unchecked','pause','dead','off']),'the fixture has every tier');
  const ov=S.servers.ovpn.map(x=>x.state);assert.deepEqual(ov,ov.slice().sort((a,b)=>rank[a]-rank[b]),'OpenVPN list in tier order');
  const mixed=[{id:'a',state:'off',ping:1},{id:'b',state:'work',ping:50},{id:'c',state:'dead',ping:2},{id:'d',state:'work',ping:20},{id:'e',state:'pause'},{id:'f',state:'unchecked'}];
  assert.deepEqual(p.T.srvSort(mixed).map(x=>x.id),['d','b','f','e','c','a'],'working fastest first, then unchecked, paused, no answer, off');
  const html=p.T.B['sh.srv']();assert(html.indexOf('data-tier="work"')<html.indexOf('data-tier="off"'),'drawn in that order');
  console.log('PASS: server lists - working (fastest first), not checked, paused, no answer, switched off');
}
// version and design line, model sentence
{
  for(const lang of ['ru','en'])for(const view of ['f5','f1']){
    const p=await scene('own',{lang,view});const b=p.T.brandHTML(),f=p.T.footerHTML(),d=p.T.UI_DESIGN;
    const name=d[view][lang==='ru'?0:1],rev=(lang==='ru'?'ред. ':'rev. ')+d.rev;
    for(const [w,h] of [['header',b],['footer',f]]){
      assert(h.includes(app.package_version),lang+'/'+view+' '+w+': the full package '+app.package_version);
      assert(strip(h).includes(name+' '+rev),lang+'/'+view+' '+w+': the design and its revision');
      assert(h.includes('ui'+app.ui_module.replace('dashboard','')),lang+'/'+view+' '+w+': the page build');
      assert(!/0\.8\.0-alpha2/.test(h),'never a fixture version');
    }
  }
  assert(/var UI_DESIGN=\{rev:\d+,/.test(fs.readFileSync(path.join(UI,'shell.js'),'utf8')),'the design revision is one constant');
  const n=await scene('noanswer');
  assert(/^Роутер не сообщил свою модель \(нет ответа\)\. Поддерживаются: GL\.iNet GL-MT6000 · Flint 2, GL\.iNet GL-MT3000 · Beryl AX$/.test(n.T.VER().model),'model: «not reported (no answer)» + the supported list: '+n.T.VER().model);
  assert(!/не определена/.test(n.T.footerHTML()),'never «модель не определена роутером» next to a list');
  console.log('PASS: version line (package '+app.package_version+', design + revision, page build) in header and footer of both views; the model sentence');
}
// phone: one column below 900 px, nothing wider than the screen
{
  const css=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+app.ui_stylesheet),'utf8');
  assert(/@media \(max-width:899px\)\{[^@]*grid-template-columns:1fr/.test(css),'one column below 900 px');
  assert(/\.hvx \.shtab\{display:block;overflow-x:auto\}/.test(css),'wide tables scroll inside their card');
  console.log('PASS: phone width - one column, tables scroll inside the card');
}
})().catch(e=>{console.error(e);process.exit(1);});
