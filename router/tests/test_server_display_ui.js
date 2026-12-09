// Server display standard (owner 09.11.2026, line form 12.11.2026, docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md): every VPN
// server on the page is "<Protocol> · <Country>, <City> · <real IP> (<GL id>)", the GL id small and grey, the host name after it. The optional module srv<N>.js (router/ui/servers.js +
// srvline.js + the names of places.json) renders the channel server lists and the channel line; lanes<N>.js uses the same line.
// The plain text of a line is the one the router builds for Telegram and reports (server_place.py text(), shared cases).
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+app.ui_module+'.js'),'utf8');
const srvSource=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/srv'+number+'.js'),'utf8');
const lanesSource=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/lanes'+number+'.js'),'utf8');
const cases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/server_place_cases.json'),'utf8'));
const places=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/places.json'),'utf8'));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,30));

// ---------- the hook in the main page ----------
assert(main.includes("var SRV={n:'homensai-vpn.srv"+number+"'"),'the hook names this release\'s module');
assert(Buffer.byteLength(main)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'the main page does not grow (owner rule 09.11.2026; a12-38: 616903 -> 623574 B; a12-40: -> 625000 B, separate commits): '+Buffer.byteLength(main));
assert(!main.includes('function srvLine(')&&!main.includes('SRV_PLACES'),'the line and the names live in the optional modules only');
assert(app.ui_lazy_modules.indexOf('homensai-vpn/srv'+number+'.js')>=0,'srv module declared in VERSION.json');
for(const [name,src] of [['srv',srvSource],['lanes',lanesSource]]){
  assert(!/new Function|\beval\(/.test(src)&&!/style="/.test(src),name+': no eval, no style attribute');
  // a12-18: the lanes module also carries the wizard (writes only setup_lanes, re-reads status) and the statistics (lane_stats)
  const calls=(src.match(/rpcCall\('([a-z_]+)'/g)||[]).map(x=>x.slice(9,-1)),acts=(src.match(/data-act="[a-z]+"/g)||[]);
  assert(!/rpc\.declare/.test(src)&&calls.every(m=>name==='lanes'&&['setup_lanes','setup_batch','setup_response','status','lane_stats'].includes(m))&&(name==='lanes'||!calls.length),name+': RPC only '+calls);
  assert(acts.every(a=>a==='data-act="code"'||name==='lanes'&&a==='data-act="lanes"'),name+': no action but the code link (lanes: its own wizard/statistics buttons) '+acts);
  assert(src.includes('var SRV_PLACES={"c":{'),name+': names embedded from places.json');
}
console.log('PASS: hook, main page not grown ('+Buffer.byteLength(main)+' B), modules declared, read only, names from places.json');

// ---------- the module ----------
function moduleOf(src,lang,ctx){
  const sandbox={baseclass:{extend:o=>o},Date,Number,Math,Array,String,JSON,Object};vm.createContext(sandbox);
  const factory=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox);
  return factory.create(Object.assign({t:(ru,en)=>lang==='ru'?ru:en,esc},ctx||{}));
}
{ // the embedded names are exactly places.json (one text source)
  const m=/var SRV_PLACES=(\{.*?\});\n/.exec(srvSource);const embedded=JSON.parse(m[1]);
  assert.deepStrictEqual(embedded.c,places.countries);assert.deepStrictEqual(embedded.y,places.cities);
}
for(const lang of ['ru','en']){
  const api=moduleOf(srvSource,lang,{V:()=>({st:{},now:0}),roleProfile:()=>null,codeOk:()=>false,fmtTime:()=>'',endpointText:()=>'',countryName:()=>''});
  for(const c of cases.text)assert.strictEqual(api.line.text(c.c,c.protocol,c.host),c[lang],lang+' '+c.name+' (= server_place.py text)');
  const owner=cases.text.find(c=>c.name==='owner example 12.11.2026');
  assert.strictEqual(api.line.text(owner.c,'openvpn'),lang==='ru'?'OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034)':'OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034)',lang+' owner standard 12.11.2026');
  const html=api.line.html(cases.text[1].c,'openvpn');
  assert(html.startsWith('OpenVPN · '+(lang==='ru'?'<b>Германия, Франкфурт</b>':'<b>Germany, Frankfurt</b>')),lang+' protocol, then country and city: '+html);
  assert(html.includes('<span class="mono">185.230.12.34 '+(lang==='ru'?'и ещё 2':'and 2 more')+'</span> <span class="tiny mute mono"'),lang+' IP, more, then the GL id');
  assert(/<span class="tiny mute mono" title="[^"]+">\(10004_2002\)<\/span> <span class="tiny mute">de-fra\.prod\.surfshark\.com<\/span>$/.test(html),lang+' the GL id small and grey in brackets, the host last');
  const hostile=api.line.html({profile:'<b>x</b>',endpoint:'"><img src=x>',location:'<script>',endpoint_ip:'1.2.3.4'});
  assert(!/<img|<script|<b>x/.test(hostile),lang+' names from GL escaped: '+hostile);
}
console.log('PASS: the line text equals the router text on every shared case (RU/EN); HTML: place bold, IP, host, grey GL id, escaped');

const status=()=>({server_pick:{time:1000,enabled:true,tunnels:[{tunnel_id:5841,protocol:'wireguard',interface:'wgclient1',current:'10004_2002',best:'10004_2000',code:null,
  last_change:{time:990,from:'10004_2003',to:'10004_2002',from_ms:80,to_ms:30,from_location:'Paris',to_location:null},
  candidates:[
    {profile:'10004_2002',location:null,endpoint:'de1234.nordvpn.com',endpoint_ip:'185.107.56.20',endpoint_more:1,country:'de',city:null,place:'host',alive:true,latency_ms:30,endpoint_live:true},
    {profile:'10004_2000',location:null,endpoint:'vpn.example.net',endpoint_ip:'185.230.125.1',endpoint_more:0,country:'ch',city:null,place:'rdap',alive:true,latency_ms:20,endpoint_live:false},
    {profile:'10004_2003',location:'Paris',endpoint:'fr9.example.org',endpoint_ip:null,endpoint_more:null,country:null,city:null,place:null,alive:false,latency_ms:null}]}]}});
for(const lang of ['ru','en']){
  const st=status(),p={protocol:'wireguard',interface:'wgclient1'};
  const api=moduleOf(srvSource,lang,{V:()=>({st,now:1000}),roleProfile:r=>r==='primary'?p:null,codeOk:()=>false,fmtTime:()=>'10:00',endpointText:()=>'Server: 9.9.9.9:1 · UDP',countryName:()=>'X'});
  const h=api.servers('primary');
  assert(h.includes(lang==='ru'?'<b>Германия</b> · <span class="mono">185.107.56.20 и ещё 1</span>':'<b>Germany</b> · <span class="mono">185.107.56.20 and 1 more</span>'),lang+' current server line');
  assert(h.includes(lang==='ru'?'адрес соединения':'connected address'),lang+' the live kernel peer is marked');
  assert(h.includes(lang==='ru'?'<b>Швейцария (по реестру)</b>':'<b>Switzerland (by registry)</b>'),lang+' registry country marked');
  assert(h.includes(lang==='ru'?'«По реестру» — страна, где IP-адрес зарегистрирован':'"By registry" is the country where the IP address is registered'),lang+' one note for registry countries');
  assert(h.includes('<b>Paris</b> · <span class="mono">'+(lang==='ru'?'IP не получен':'IP not resolved')+'</span>'),lang+' unknown country: GL location as written');
  assert(h.includes('<td>WireGuard · '+(lang==='ru'?'<b>Германия</b>':'<b>Germany</b>')),lang+' every list row starts with the protocol');
  assert(h.includes((lang==='ru'?'Последняя смена: WireGuard · Paris · IP не получен (10004_2003) → WireGuard · Германия · 185.107.56.20 и ещё 1 (10004_2002)':'Last change: WireGuard · Paris · IP not resolved (10004_2003) → WireGuard · Germany · 185.107.56.20 and 1 more (10004_2002)')),lang+' last change by the standard lines');
  assert.strictEqual(api.meta('primary'),'WireGuard · '+(lang==='ru'?'Германия · 185.107.56.20 и ещё 1 (10004_2002) · de1234.nordvpn.com':'Germany · 185.107.56.20 and 1 more (10004_2002) · de1234.nordvpn.com'),lang+' channel card line');
  st.server_pick=null;
  assert.strictEqual(api.meta('primary'),'WireGuard · 9.9.9.9:1 · UDP · X',lang+' no server block: the observed endpoint as before');
  assert(api.servers('primary').includes(lang==='ru'?'Данных о серверах от роутера пока нет.':'No server data from the router yet.'));
  assert.strictEqual(api.meta('reserve'),'');
}
console.log('PASS: channel server list and card line in the standard (RU/EN), registry note, live address, last change, fallbacks');

// ---------- the shipped page with the module behind L.require; the settings switch ----------
(async()=>{
  for(const lang of ['ru','en']){
    const p=load({lang});
    const st=status().server_pick;p.status.server_pick=st;
    const requested=[];
    p.c.L.require=name=>{requested.push(name);return Promise.resolve(vm.runInContext('(function(){'+srvSource.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',Object.assign(p.c,{baseclass:{extend:o=>o}})));};
    p.T.snap();
    const before=p.T.B['p.srvs']();assert(before.includes(lang==='ru'?'Загрузка…':'Loading…'),lang+' placeholder while the module loads');
    await flush();p.T.snap();
    assert.strictEqual(JSON.stringify(requested),JSON.stringify(['homensai-vpn.srv'+number]),lang+' one load of this release\'s module');
    const meta=[p.T.B['p.meta'](),p.T.B['r.meta']()].join(' | ');
    assert(meta.includes(lang==='ru'?'WireGuard · Германия · 185.107.56.20 и ещё 1 (10004_2002)':'WireGuard · Germany · 185.107.56.20 and 1 more (10004_2002)'),lang+' card line through the module: '+meta);
    assert(p.T.B['p.srvs']().includes('10004_2002')||p.T.B['r.srvs']().includes('10004_2002'),lang+' server list through the module');
    assert(p.T.tabs.srv().includes('data-b="p.srvs"'),lang+' servers card binds the list');
    const set=p.T.settingsA();
    assert(set.includes('data-set="geo"')&&set.includes(lang==='ru'?'Определять страну серверов через интернет':'Find server countries online'),lang+' settings switch');
    assert(set.includes(lang==='ru'?'Уходит только IP сервера':'Only the server IP is sent'),lang+' the switch says what is sent');
    assert(/data-set="geo" checked/.test(set),lang+' on by default');
  }
  // the switch saves at once through setup_response, like the server pick switch
  const p=load({lang:'en'});p.T.snap();p.T.HV.root={contains:()=>true};
  const el={dataset:{set:'geo'},type:'checkbox',checked:false,matches:()=>false};
  p.T.onInput({target:el,type:'change'});p.T.HV.root=null;  // render() after the save has no DOM in this test
  await flush();
  const call=p.calls.find(c=>c.method==='setup_response');
  assert(call,'setup_response called');assert.strictEqual(JSON.stringify(call.params),JSON.stringify(['metric','server_country_lookup']));assert.strictEqual(call.args[1],false);
  assert.strictEqual(p.settings.server_country_lookup,false,'the inventory copy follows the saved value');
  console.log('PASS: shipped page loads srv<N>.js once, card line and list in the standard, settings switch (default on) saved at once');
})().catch(e=>{console.error(e);process.exitCode=1;});
