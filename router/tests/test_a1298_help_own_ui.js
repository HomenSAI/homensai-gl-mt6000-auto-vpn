// a12-98 (review HELP-WIZ-96 W-02 / W-04 / W-06 / W-07 / W-09 / W-10 / W-13, CRITIC-96 B-09, ERRDB-96 E-31): Help is written for «Свой VPN»
// without Auto (Auto is off in this version, VPN-INST-187). Checked on the sources and on the SHIPPED help module / page:
//  - the setup guide follows the current wizard (terms -> mode -> branch) and says ONE sentence about the defaults (also in the wizard);
//  - Help has the category «Свой VPN» first, the Auto category is marked «not used in this version», the page context lists own VPN topics;
//  - the missing sections exist (first enable, servers and lines, lanes, the bridge with its real cost, hold the country, the walk memory);
//  - the bridge cost is the real one (about 2 minutes per OpenVPN server), no «1.5 minutes», no version numbers in the settings hint;
//  - the stop rule of the unused setting «all dead -> GL» is marked «not used»;
//  - the help search lists the controls of «Свой VPN» first and marks the Auto controls;
//  - the .ovpn upload says a new provider makes a new account (a12-111) and where NordVPN files are;
//  - codes 333-338 have plain texts (no raw journal keys), 335/336 have their own actions; 058 and 162 have different titles;
//  - nothing says «GL + Авто» any more; «Всегда интернет» is not promised.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const ROOT=path.resolve(__dirname,'..','..');
const rd=p=>fs.readFileSync(path.join(ROOT,p),'utf8').replace(/\r\n/g,'\n');   // 28.11: CI source.tar may come from a CRLF (Windows) checkout
const HELP_SRC=rd('router/help_panel.inc.js'),PAGE_SRC=rd('router/ui/help_page.js'),SEARCH_SRC=rd('router/ui/help_search.js');
const menu=JSON.parse(rd('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'));
const MOD=menu['admin/services/homensai-vpn'].action.path.split('/').pop().replace(/^dashboard/,'');
const HELP_BUILT=rd('router/files/www/luci-static/resources/homensai-vpn/help'+MOD+'.js');
const PAGE_BUILT=rd('router/files/www/luci-static/resources/view/homensai-vpn/dashboard'+MOD+'.js');
const OVS_BUILT=rd('router/files/www/luci-static/resources/homensai-vpn/ovservers'+MOD+'.js');

// ---------- the setup guide = the current wizard ----------
const guide=HELP_SRC.slice(HELP_SRC.indexOf('var ONBOARDING_GUIDE_STEPS=['),HELP_SRC.indexOf('function renderOnboardingGuide'));
const c={};vm.runInNewContext(guide,c);
const G=c.ONBOARDING_GUIDE_STEPS;
assert.deepStrictEqual(JSON.parse(JSON.stringify(G.map(r=>r[1]))),['Условия','Режим','Свой VPN: роутер и как это работает','Свой VPN: надёжность (журналы на USB-флешке)','Свой VPN: включение','Надстройка над GL: роутер','Надстройка над GL: каналы','Надстройка над GL: поведение','Надстройка над GL: сводка и сохранение'],'guide: terms -> mode -> own VPN branch -> GL branch (the old GL texts kept as steps: redesign never loses info)');
assert(!/Роутер → Каналы → Поведение/.test(HELP_SRC),'the old Auto wizard order is gone from Help');
assert(!/Accept terms and turn Auto on|Принять условия и включить Auto/.test(HELP_SRC),'no «accept the terms and turn Auto on» button in Help');
const DEF_RU='Значения по умолчанию можно оставить: они проверены тестами и на тестовом роутере MT3000, но не в каждой сети.';
const DEF_EN='You can keep the defaults: they are checked by tests and on the MT3000 test router, but not in every network.';
assert(G[7][3].includes(DEF_RU)&&G[7][2].includes(DEF_EN)&&G.filter(r=>r[3].includes(DEF_RU)).length===1,'the guide says the one defaults sentence once');
assert(/возврат после 2 проверок и 120 с стабильного основного/.test(G[7][3])&&/Fibonacci/.test(G[7][2]),'the GL behaviour step keeps its defaults in detail');
assert(rd('router/ui/views.js').includes(DEF_RU)&&rd('router/ui/views.js').includes(DEF_EN),'the wizard says the same defaults sentence');
assert(!/экспериментальные: подобраны в симуляции|проверены на роутере\.'/.test(HELP_SRC+rd('router/ui/views.js')),'no contradicting defaults sentence left');
for(const r of G){assert(!/[А-Яа-яЁё]/.test(r[0]+r[2]),'EN text has no Cyrillic: '+r[0]);assert(/[А-Яа-я]/.test(r[3]),'RU text is Russian: '+r[1]);}

// ---------- categories, page context, missing sections ----------
const OWN=['own-first-enable','own-vpn','own-servers-lines','own-lanes','own-bridge','own-hold-country','own-walk-memory','own-telegram-mode','own-power-cut','own-flash-ro','own-return-hold','own-networks','own-golden-rule','own-auth-after-gl','own-usb-logs'];  // a12-107: + logs on a USB stick
assert(/var HP_CATS=\[\n  \['own','◉',\['Own VPN','Свой VPN'\]/.test(PAGE_SRC),'Help category «Свой VPN» comes first');
assert(/\['auto','⇄',\['Auto and switching \(not used in this version\)','Auto и переключение \(в этой версии не используется\)'\]/.test(PAGE_SRC),'the Auto category is marked «not used»');
for(const id of OWN){
  assert(PAGE_SRC.includes("'"+id+"':'own'"),id+' belongs to the category «Свой VPN»');
  assert(HELP_SRC.includes("id:'"+id+"'"),id+' topic exists');
  assert(HELP_BUILT.includes(id),id+' is in the shipped help module');
}
assert(/HP_CTX=\{home:\[\['own-first-enable','own-vpn'/.test(PAGE_SRC),'the home page context starts with «Свой VPN»');
assert(/settings:\[\['own-vpn','own-bridge'/.test(PAGE_SRC)&&/servers:\[\['own-servers-lines'/.test(PAGE_SRC),'settings and servers context list own VPN topics');

// ---------- the bridge: the real cost, no version numbers ----------
assert(!/1,5 минуты|1\.5 minutes/.test(HELP_SRC+rd('router/ui/views.js')+rd('router/ui/settings_table.js')),'no «1.5 minutes» bridge cost');
assert(/около 2 минут на сервер OpenVPN/.test(HELP_SRC)&&/около 2 минут на сервер OpenVPN/.test(rd('router/ui/views.js')),'the real OpenVPN cost in Help and the wizard');
// a12-111 (owner 30.11 ~22:15: the OpenVPN timings are the owner's settings): the settings hint names no fixed time - the row shows the router's
// estimate for both positions (status.bridge_est, router/tests/test_a12111_bridge_est_ui.js)
assert(/по промежутку и темпу входов OpenVPN/.test(rd('router/ui/settings_table.js'))&&/режим максимальной защиты \(строгий перебор\)/.test(rd('router/ui/settings_table.js')),'the settings hint points to the estimate at the row');
assert(/about 2 minutes per OpenVPN server/.test(HELP_SRC+rd('router/ui/views.js')),'the real cost in English');
const bridgeRow=rd('router/ui/settings_table.js').split('\n').find((l,i,a)=>a[i-1]&&a[i-1].includes("{id:'bridge',sec:3"));
assert(bridgeRow&&!/-8\d|-9\d/.test(bridgeRow),'the bridge hint names no version numbers');
assert(!/since -79|с версии -79/.test(HELP_SRC),'the bridge help names no version numbers');
assert(/kill switch держит сеть без интернета/.test(HELP_SRC)&&!/Всегда интернет|Always internet/.test(HELP_SRC.replace(/^\/\/.*$/gm,'').replace(/не «всегда интернет»|not «always internet»/g,'')),'«always internet» is not promised');

// ---------- W-07: «all dead -> GL» ----------
assert(!/«всё мертво → GL»|«all dead → GL»/.test(HELP_SRC),'Help does not describe the unused setting «all dead -> GL»');
assert(!/server_bridge/.test(HELP_SRC+HELP_BUILT),'Help does not advise the former product key server_bridge (the bridge is a module setting only)');
const sc={};vm.runInNewContext(rd('router/ui/stops_data.js'),sc);
const ad=sc.OV_STOPS.find(r=>r[0]==='all_dead_gl_after');
assert(ad&&/^Не используется в этой версии/.test(ad[6])&&/^Not used in this version/.test(ad[7])&&!/all_dead=gl/.test(ad[6]+ad[7]),'the stop rule says «not used», no raw key');

// ---------- W-10: help search ----------
const order=[...SEARCH_SRC.matchAll(/^  \['([a-z]+)',\[/gm)].map(m=>m[1]);
assert.deepStrictEqual(order.slice(0,6),['ovmode','ovbridge','ovservers','ovrules','ovstops','ovjournal'],'the controls of «Свой VPN» come first in the search');
assert(/\['auto',\['Auto switch \(Auto is off in this version\)','Переключатель Auto \(в этой версии Auto отключён\)'\]/.test(SEARCH_SRC),'the Auto switch entry is marked off');
assert(/'own-mode':'mode','own-servers':'servers'/.test(rd('router/ui/shell.js')),'the search opens the own VPN sub-pages');

// ---------- W-13: the .ovpn upload hint ----------
// a12-111 (owner 30.11, BACKLOG-110 item 30): a new provider's .ovpn creates a new OpenVPN account (login form) - the hint says so
assert(OVS_BUILT.includes('data-ovpn-hint')&&/создаёт НОВЫЙ аккаунт OpenVPN/.test(OVS_BUILT)&&/nordvpn\.com\/ovpn/.test(OVS_BUILT)&&/creates a NEW OpenVPN account/.test(OVS_BUILT)&&/\+b:0/.test(OVS_BUILT),'the upload says a new provider makes a new account and where NordVPN files are');

// ---------- W-09 / B-09 / E-31: own VPN code texts ----------
const oc={};vm.runInNewContext(rd('router/ui/ownvpn_data.js'),oc);
const C=oc.OV_CODES;
for(const n of ['333','334','335','336','337','338']){
  const r=C['VPN-OWN-'+n];
  assert(r,'VPN-OWN-'+n+' exists');
  const txt=r.slice(2).join(' ');
  assert(!/seconds секунд|seconds seconds|\boff_s\b|\bretry_s\b|ntp_later|episodes_end|clock=unknown|=true/.test(txt),'VPN-OWN-'+n+' card has plain words: '+txt.slice(0,80));
}
const temp=C['VPN-OWN-354'][6];
assert(C['VPN-OWN-335'][6]!==temp&&C['VPN-OWN-336'][6]!==temp&&C['VPN-OWN-335'][6]!==C['VPN-OWN-336'][6],'335 and 336 have their own actions');
assert(/Освободите место/.test(C['VPN-OWN-336'][6])&&/Free some space/.test(C['VPN-OWN-336'][7]),'336 says what to do');
assert(C['VPN-OWN-058'][2]!==C['VPN-OWN-162'][2]&&C['VPN-OWN-058'][3]!==C['VPN-OWN-162'][3],'058 and 162 have distinct titles');

// ---------- no «GL + Авто» anywhere the owner reads ----------
for(const [name,text] of [['help module',HELP_BUILT],['page',PAGE_BUILT],['servers module',OVS_BUILT],['own VPN data',rd('router/ui/ownvpn_data.js')],['docs RU',rd('docs/BUILTIN-HELP.ru.md')],['docs EN',rd('docs/BUILTIN-HELP.en.md')]])
  assert(!/GL \+ Авто|GL \+ Auto/.test(text),name+' has no «GL + Авто»');
console.log('PASS: a12-98 Help for «Свой VPN» without Auto: wizard guide, category, missing sections, bridge cost, search, .ovpn hint, plain codes 333-338');
