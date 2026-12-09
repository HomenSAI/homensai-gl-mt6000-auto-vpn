// Lanes, mode 1 step 1: the optional read-only module lanes<N>.js (router/ui/lanes.js) and its hook in the «Пульт» view.
// The sample status is the shared Python/Lua expectation of tests/lanes_cases.json (the same block both monitors publish).
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const ROOT=path.resolve(__dirname,'../..');
const menu=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'),'utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const number=page.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js'),'utf8');
const moduleSource=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/lanes'+number+'.js'),'utf8');
const app=JSON.parse(fs.readFileSync(path.join(ROOT,'VERSION.json'),'utf8')).application;
const cases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/lanes_cases.json'),'utf8'));
const help=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/help'+number+'.js'),'utf8');

// ---------- the hook in the main page ----------
assert(main.includes("LNM={n:'homensai-vpn.lanes"+number+"'")&&main.includes('lazyOpen(LNM,'),'hook names this release\'s module (one object LNM: action + invitation, a12-18)');
assert(main.includes('data-act="lanes"'),'the button in the Servers tab');
assert(Buffer.byteLength(main)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(main));
assert(app.ui_lazy_modules.indexOf('homensai-vpn/lanes'+number+'.js')>=0,'lanes module declared in VERSION.json');
assert(!/new Function|\beval\(/.test(moduleSource)&&!/style="/.test(moduleSource),'module: no eval, no style attribute');
// a12-18: the only write is setup_lanes (the wizard's settings, never a switch); reads: status (Check again), lane_stats
assert(!/rpc\.declare/.test(moduleSource)&&(moduleSource.match(/rpcCall\('([a-z_]+)'/g)||[]).every(x=>/'(setup_lanes|setup_batch|status|lane_stats|setup_response)'$/.test(x)),'module: RPC only setup_lanes / setup_batch / status / lane_stats / setup_response (a12-65: the switch lane_server_repair only)');
assert(!/setup_response/.test(moduleSource)||/rpcCall\('setup_response',\['metric','lane_server_repair'\]\)/.test(moduleSource),'a12-65: setup_response writes only metric + lane_server_repair');
assert((moduleSource.match(/data-act="[a-z]+"/g)||[]).every(a=>a==='data-act="code"'||a==='data-act="lanes"'),'module: no switching action (only code links and its own wizard/statistics buttons)');
assert(help.includes('"lanes"')||help.includes("'lanes'"),'Help topic lanes in the Help module');
console.log('PASS: hook, size bound ('+Buffer.byteLength(main)+' B), module declared and read only, Help topic');

// ---------- the module ----------
function load(lang,extra){
  const modals=[];
  const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const ctx=Object.assign({t:(ru,en)=>lang==='ru'?ru:en,esc,modal:o=>{modals.push(o);return {};}},extra||{});
  const sandbox={baseclass:{extend:o=>o},Date,Number,Math,Array,String};
  vm.createContext(sandbox);
  const factory=vm.runInContext('(function(){'+moduleSource.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox);
  return {api:factory.create(ctx),modals};
}
const multi=cases.view.find(c=>c.name.startsWith('multi lanes')).expect;
for(const lang of ['en','ru']){
  const m=load(lang);
  m.api.open({st:{lanes:multi,server_time:200000}});
  assert.strictEqual(m.modals.length,1);const html=m.modals[0].body;
  assert(m.modals[0].wide===true);
  assert.strictEqual((html.match(/class="card ln-lane"/g)||[]).length,3,'one card per lane');
  assert(/class="lamp g"/.test(html)&&/class="lamp y"/.test(html)&&/class="lamp n"/.test(html),'lamps of the three lanes');
  assert((html.match(/<button[^>]*>/g)||[]).every(b=>/data-act="lanes" data-v="(w|s|rep0|rep1)"/.test(b)),'no switching button: only the wizard and statistics buttons (a12-18) and the setting switch of the dead-server repair (a12-65)');
  assert(html.includes('10004_2002')&&html.includes('de1550.nordvpn.com'),'servers and addresses shown');
  if(lang==='en'){
    assert(m.modals[0].title==='Lanes');
    assert(html.includes('all traffic')&&html.includes('only addresses and domains (1)')&&html.includes('only devices (1)'),'rule in words');
    assert(html.includes('managed by Auto (pair)')&&html.includes('observe only'),'mode tags');
    assert(html.includes('Protocol 1 · WireGuard')&&html.includes('Protocol 2 · OpenVPN'),'the chain protocol 1 -> 2');
    assert(html.includes('Availability: 99.3 %')&&html.includes('switches, 7 days: server 3, protocol 3'),'ladder statistics');
    assert(html.includes('24 h without VPN: 3 min, on the reserve: 16 min'),'minutes without VPN / on the reserve');
    assert(html.includes('rule off in GL'),'a switched-off rule is named');
    assert(html.includes('PROFILE-IDENTITY-CHANGED'),'last event');
  }else{
    assert(m.modals[0].title==='Полосы');
    assert(html.includes('весь трафик')&&html.includes('только адреса и домены (1)')&&html.includes('ведёт Auto (пара)'),'Russian texts');
    assert(html.includes('Доступность: 99.3 %'),'Russian statistics');
  }
}
{ // no data yet, and hostile names from GL are escaped
  const m=load('en');m.api.open({st:{}});
  assert(m.modals[0].body.includes('No lane data yet'),'no data message');
  const bad=JSON.parse(JSON.stringify(multi));bad.lanes[0].protocols[0].servers[0].location='<img src=x onerror=alert(1)>';
  bad.lanes[0].protocols[0].provider='"><script>';
  const h=m.api.html({st:{lanes:bad}});
  assert(!h.includes('<img src=x')&&!h.includes('<script>')&&h.includes('&lt;img src=x'),'names escaped');
}
{ // server display standard (09.11.2026, line form 12.11.2026): "<Protocol> · <Country>, <City> · <IP> (<GL id>)", the GL id small and grey, host after it
  const std=JSON.parse(JSON.stringify(cases.view.find(c=>c.name.startsWith('standard pair only')).expect));
  const s0=std.lanes[0].protocols[0].servers[0];Object.assign(s0,{endpoint_ip:'185.230.12.34',endpoint_more:1,country:'de',city:'fra',place:'host'});
  const he=load('en').api.html({st:{lanes:std}}),hr=load('ru').api.html({st:{lanes:std}});
  assert(he.includes('WireGuard · <b>Germany, Frankfurt</b> · <span class="mono">185.230.12.34 and 1 more</span> <span class="tiny mute mono" title="GL internal id, for diagnostics">(10004_2000)</span> <span class="tiny mute">de1550.nordvpn.com</span>'),'EN server line');
  assert(hr.includes('WireGuard · <b>Германия, Франкфурт</b> · <span class="mono">185.230.12.34 и ещё 1</span>'),'RU server line');
  assert(he.includes('mute mono" title="GL internal id, for diagnostics">(10004_2000)</span>'),'GL id small and grey');
  assert(he.includes('move to server <b>WireGuard · Germany, Frankfurt · 185.230.12.34 and 1 more (10004_2000)</b>'),'advice names the server by the standard line');
}
{ // step 2: the advice of each lane with its plain reason, RU/EN, still no button (shared expectations of lanes_cases.json)
  const pick=n=>cases.view.find(c=>c.name.startsWith(n)).expect;
  const en=load('en'),ru=load('ru');
  let h=en.api.html({st:{lanes:pick('standard pair only')}});
  assert(h.includes('Advice</span> protocol 1 (WireGuard): move to server <b>WireGuard · Frankfurt · IP not resolved (10004_2000)</b>: it is at least 20 % faster — 24 ms against 31 ms of the current one'),'faster advice');
  assert(h.includes('protocol 2 (OpenVPN): move to server <b>OpenVPN · Berlin · 185.1.1.16 (40354_2016)</b>: the current one was not measured'),'unmeasured current advice');
  assert(h.includes('Auto manages this lane itself; the advice is for information only, nothing is done.'),'pair lane: information only');
  assert(h.includes('advice: 2')&&!/<button(?![^>]*data-v="rep[01]")/.test(h),'advice count, no button');
  h=en.api.html({st:{lanes:pick('advice: protocol 1 blocked')}});
  assert(h.includes('protocol 1 (WireGuard) looks blocked: 2 servers did not answer, none answers; protocol 2 (OpenVPN) works — moving to it would help'),'protocol blocked advice');
  h=en.api.html({st:{lanes:pick('advice: protocol 1 failing')}});
  assert(h.includes('protocol 1 (WireGuard) is failing now, protocol 2 (OpenVPN) works'),'protocol failing advice');
  h=en.api.html({st:{lanes:pick('advice: everything down')}});
  assert(h.includes('most likely no internet (WAN): change nothing, wait'),'all-down advice');
  h=en.api.html({st:{lanes:pick('advice: current server dead')}});
  assert(h.includes('does not answer, this one answers (40 ms)')&&h.includes('is not in its GL list'),'dead / missing current');
  assert(en.api.html({st:{lanes:pick('advice: equal servers')}}).includes('No advice: the current servers are fine.'),'no advice');
  const r=ru.api.html({st:{lanes:pick('advice: protocol 1 blocked')}});
  assert(r.includes('Совет</span>')&&r.includes('похоже заблокирован: не ответили 2 сервера')&&r.includes('помог бы переход на него'),'Russian advice');
  const multi2=JSON.parse(JSON.stringify(pick('multi lanes')));multi2.lanes[1].advice=[{level:'server',reason:'faster',position:1,protocol:'wireguard',to:'1_2',to_location:'<img src=x>',to_ms:1,from_ms:9,from:'1_1'}];
  const hb=en.api.html({st:{lanes:multi2}});
  assert(!hb.includes('<img src=x>')&&hb.includes('Advice only: the program does not manage this lane'),'advice escaped; observed lane: advice only');
}
{ // step 3 / 3b: the dispatcher line of the chosen lane (Auto applies it inside its lock), from the shared dispatcher cases
  const dcases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/lane_dispatch_cases.json'),'utf8')).cases;
  const pickd=r=>dcases.find(c=>c.expect.reason===r);
  const en=load('en'),ru=load('ru');
  let c=pickd('server');let h=en.api.html({st:{lanes:Object.assign({},c.view,{dispatch:c.expect})}});
  assert(h.includes('Dispatcher</span> <span class="chip">normal</span> changes the server inside the same tunnel → <span class="mono">'),'server decision');
  const toLine=h.split('same tunnel → <span class="mono">')[1].split('</span>')[0];
  assert(/^(WireGuard|OpenVPN) /.test(toLine)&&toLine.endsWith('('+c.expect.to+')'),'the target server by the standard line: '+toLine);
  assert(h.includes(': Auto applies the decision inside its lock, checked through the tunnel, rolled back on failure; the rule filter never changes.')&&!/<button(?![^>]*data-v="rep[01]")/.test(h),'apply note, no button');
  h=en.api.html({st:{lanes:Object.assign({},c.view,{dispatch:c.expect,apply:{phase:'ROLLED-BACK',kind:'server',lane_id:c.expect.lane_id,time:1,note:'x'}})}});
  assert(h.includes('Last change: failed its check — put back as it was'),'last lane apply shown');
  h=en.api.html({st:{lanes:Object.assign({},c.view,{dispatch:c.expect,apply:{phase:'REFUSED',kind:'protocol',lane_id:c.expect.lane_id,time:1,note:'PAIR-LANE-PROFILE-UNKNOWN',retry_after:Date.now()/1000+600}})}});
  assert(h.includes('the lane tunnel is not in the profile list of Auto')&&h.includes('PAIR-LANE-PROFILE-UNKNOWN')&&h.includes('Next try in no less than 10 min'),'unknown profile and back-off shown');
  h=ru.api.html({st:{lanes:Object.assign({},c.view,{dispatch:c.expect,apply:{phase:'ROLLED-BACK',kind:'server',lane_id:c.expect.lane_id,time:1,note:'PAIR-LANE-ABORTED-BY-OWNER'}})}});
  assert(h.includes('проверку прервала команда владельца'),'owner abort shown RU');
  c=pickd('wan');h=ru.api.html({st:{lanes:Object.assign({},c.view,{dispatch:c.expect})}});
  assert(h.includes('Диспетчер</span> <span class="chip">обычная</span> упали все полосы'),'wan decision RU');
  c=pickd('pair-busy');h=en.api.html({st:{lanes:Object.assign({},c.view,{dispatch:c.expect})}});
  assert(h.includes('waits its turn: the pair is switching now ('),'queued decision');
  // step 4: every chosen lane has its own line with its character; the server line hook of feat/server-display
  const all=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/lane_dispatch_cases.json'),'utf8')).all;
  const two=all.find(x=>x.expect.decisions.length>=2&&x.expect.decisions.some(d=>d.reason==='lane-queued'));
  h=en.api.html({st:{lanes:Object.assign({},two.view,{dispatch:two.expect.primary,dispatches:two.expect.decisions})}});
  assert(h.includes('waits its turn: another lane applies now'),'queued lane line');
  assert(/Dispatcher<\/span> <span class="chip">(stable|normal|fast)<\/span>/.test(h),'character chip');
  // owner standard 12.11.2026: every server of the chain is "<Protocol> · ... (<GL id>)"
  assert(/<span class="n mono">[0-9]+<\/span><span>(WireGuard|OpenVPN) · /.test(h),'standard server line with the protocol first');
  assert(/<span class="tiny mute mono" title="[^"]+">\([0-9]+_[0-9]+\)<\/span>/.test(h),'GL id small and grey in brackets');
  const off=dcases.find(x=>x.name==='option lanes off');h=en.api.html({st:{lanes:Object.assign({},off.view,{dispatch:off.expect})}});
  assert(!h.includes('Dispatcher</span>'),'option off: no dispatcher line');
}
console.log('PASS: lanes module renders cards, lamps, rule in words, chain, statistics, last event (RU/EN), escaped, no buttons');
