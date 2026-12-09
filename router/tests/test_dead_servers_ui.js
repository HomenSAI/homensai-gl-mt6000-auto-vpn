// Dead servers on the page (a12-66, owner 21.11.2026 ~22:05 «в статистике … отображать мёртвые серверы, рекомендовать их заменить и
// писать, как мы поняли»; ~22:08 «и коды ошибок»): the srv<N>.js module renders status.server_health (server_health.py / .lua, the
// shared view cases) on «Servers» and in «How Auto performed»; every evidence item and recommendation shows its database code,
// numeric code, product code (a link to its Help row) and the RU/EN decoding; the server list marks a dead server; the setting
// «Consider a server dead after failures in a row» (1..10, default 3) is saved at once through setup_response.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const srvSource=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/srv'+number+'.js'),'utf8');
const cases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/server_health_cases.json'),'utf8'));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,30));
function moduleOf(lang,st){
  const sandbox={baseclass:{extend:o=>o},Date,Number,Math,Array,String,JSON,Object};vm.createContext(sandbox);
  const factory=vm.runInContext('(function(){'+srvSource.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox);
  return factory.create({t:(ru,en)=>lang==='ru'?ru:en,esc,V:()=>({st,now:0}),roleProfile:r=>r==='reserve'?{protocol:'wireguard',interface:'wgclient2'}:null,
    codeOk:c=>/^[A-Z][A-Z0-9-]+$/.test(c),fmtTime:()=>'21.11 22:10',endpointText:()=>'',countryName:()=>''});
}
const stand=cases.view[0],allowed=cases.view[1];
for(const lang of ['ru','en']){
  const ru=lang==='ru';
  const st={server_pick:JSON.parse(JSON.stringify(stand.picked)),server_health:JSON.parse(JSON.stringify(stand.view)),profiles:[{interface:'wgclient2',name:'NordVPN WG'}]};
  const api=moduleOf(lang,st);
  assert.strictEqual(typeof api.dead,'function','the module exports dead()');
  const h=api.dead();
  // every dead item, every evidence item and every recommendation: database code (numeric) + product code link + decoding
  let items=0,evid=0;
  for(const t of stand.view.tunnels)for(const d of t.dead){
    items++;
    for(const x of [d,d.advice].concat(d.evidence)){
      evid++;
      const line='<span class="mono">'+x.vpn+' ('+x.number+')</span> <a class="code" href="#" data-act="code" data-code="'+x.code+'">'+x.code+'</a> — '+esc(ru?x.title_ru:x.title_en);
      assert(h.includes(line),lang+' coded line of '+x.code+' for '+d.profile);
    }
    for(const e of d.evidence)assert(h.includes(esc(ru?e.say_ru:e.say_en)),lang+' plain evidence text '+e.code);
    assert(h.includes(esc(ru?d.advice.say_ru:d.advice.say_en)),lang+' recommendation text');
  }
  assert(items===4&&evid>=12,'all dead servers and their codes rendered '+items+'/'+evid);
  assert((h.match(/class="chip bad">(не проходит проверку|failing checks)</g)||[]).length===4,lang+' a «dead» badge per server');
  assert(h.includes(ru?'Как мы это поняли':'How we know')&&h.includes(ru?'Рекомендация':'Recommendation'),lang+' sections');
  assert(h.includes(ru?'хотя ping отвечает (22 мс)':'although ping answers (22 ms)'),lang+' «ping answers but no handshake» evidence (stand de684)');
  assert(h.includes(ru?'NordVPN WG · туннель GL 4192 (wgclient2)':'NordVPN WG · GL tunnel 4192 (wgclient2)'),lang+' the channel is named');
  assert(h.includes(ru?'работал 21.11 22:10':'worked 21.11 22:10'),lang+' an alternative seen working');
  assert(h.includes(ru?'отвечает на ping 24 мс, рукопожатием не проверен':'answers ping 24 ms, not checked by a handshake'),lang+' a ping-only alternative is marked');
  assert(h.includes(ru?'не предлагаем: другие страны в настройках этого канала не разрешены':'not offered: other countries are not allowed in the settings of this channel'),lang+' other countries hidden without permission');
  assert(h.includes(ru?'Auto ничего не удаляет из GL':'Auto never deletes anything from GL'),lang+' recommend only');
  assert(!/data-act="(?!code")/.test(h),lang+' read only: no action but the code link');
  // the server list of the reserve marks dead servers
  const list=api.servers('reserve');
  assert((list.match(/chip bad/g)||[]).length===2,lang+' two dead servers marked in the list');
  // other countries allowed: the ua server is offered, marked
  st.server_health=JSON.parse(JSON.stringify(allowed.view));
  assert(api.dead().includes(ru?'другая страна':'another country'),lang+' another-country alternative marked when allowed');
  // nothing dead / no data / hostile names
  st.server_health=JSON.parse(JSON.stringify(cases.view[3].view));
  assert(api.dead().includes(ru?'серверов, не проходящих проверку, нет':'no servers failing checks'),lang+' none dead');
  st.server_health=null;
  assert(api.dead().includes(ru?'Данных о здоровье серверов от роутера пока нет.':'No server health data from the router yet.'),lang+' no data');
  const bad=JSON.parse(JSON.stringify(stand.view));bad.tunnels[0].dead[0].profile='<img src=x>';bad.tunnels[0].dead[0].evidence[0].say_ru=bad.tunnels[0].dead[0].evidence[0].say_en='<script>x</script>';
  st.server_health=bad;st.server_pick=null;
  const hostile=api.dead();assert(!/<img|<script/.test(hostile),lang+' escaped');
}
console.log('PASS: dead servers rendered per channel with badges, evidence and recommendation codes (database + numeric + product code + decoding), alternatives, other-country rule, read only, escaped (RU/EN)');

(async()=>{
  for(const lang of ['ru','en']){
    const p=load({lang});
    p.status.server_pick=JSON.parse(JSON.stringify(stand.picked));p.status.server_health=JSON.parse(JSON.stringify(stand.view));
    p.c.L.require=name=>Promise.resolve(vm.runInContext('(function(){'+srvSource.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',Object.assign(p.c,{baseclass:{extend:o=>o}})));
    p.T.snap();
    assert(p.T.B.deadsrv().includes(lang==='ru'?'Загрузка…':'Loading…'),lang+' placeholder while the module loads');
    await flush();p.T.snap();
    assert(p.T.tabs.srv().includes('data-b="deadsrv"'),lang+' «Servers» has the dead servers card');
    assert(p.T.B.deadsrv().includes('VPN-SRV-070 (005-010-070)'),lang+' the binder renders through the module');
    const set=p.T.settingsA();
    assert(set.includes('data-set="deadK"')&&set.includes(lang==='ru'?'Считать, что сервер не проходит проверку, после неудач подряд':'Mark a server as failing checks after failures in a row'),lang+' setting present');
    assert(/<option value="3" selected>3/.test(set),lang+' default 3');
  }
  const p=load({lang:'en'});p.T.snap();p.T.HV.root={contains:()=>true};
  const el={dataset:{set:'deadK'},type:'select-one',value:'5',matches:()=>false};
  p.T.onInput({target:el,type:'change'});p.T.HV.root=null;
  await flush();
  const call=p.calls.find(c=>c.method==='setup_response');
  assert(call,'setup_response called');assert.strictEqual(JSON.stringify(call.params),JSON.stringify(['metric','dead_server_after']));assert.strictEqual(call.args[1],5);
  assert.strictEqual(p.settings.dead_server_after,5,'the inventory copy follows the saved value');
  console.log('PASS: «Servers» card and binder, the setting (default 3) saved at once as a number through setup_response');
})().catch(e=>{console.error(e);process.exitCode=1;});
