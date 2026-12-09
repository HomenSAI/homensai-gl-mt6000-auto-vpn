// a12-107 (owner 29.11 «Раздел Help надо обновить соответственно со всеми последними новшествами»): Help covers the features of -102..-107.
//  - the Telegram mode line, the power cut in every transition, the read-only flash (388/389, repair = sysupgrade with the settings kept,
//    no factory reset), the return to GL with the hold and a slow GL (460), every LAN-side network and its path (410..412),
//    the lanes card on «Главная» (Таблица / Плитки / Карта), the golden rule, «Свой VPN» changes a server only when it is dead,
//    the OpenVPN AUTH refusal after the hand-off from GL and the 5-minute pause (111);
//  - every code in these topics is written as code + numeric code + plain decoding (VPN-OWN-460 (005-015-460) — ...), RU and EN;
//  - the topic «server-switching» no longer says «dead or worse» for «Свой VPN».
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const ROOT=path.resolve(__dirname,'..','..');
const rd=p=>fs.readFileSync(path.join(ROOT,p),'utf8').replace(/\r\n/g,'\n');
const SRC=rd('router/help_panel.inc.js'),PAGE=rd('router/ui/help_page.js');
const menu=JSON.parse(rd('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'));
const MOD=menu['admin/services/homensai-vpn'].action.path.split('/').pop().replace(/^dashboard/,'');
const BUILT=rd('router/files/www/luci-static/resources/homensai-vpn/help'+MOD+'.js');
const DOC_RU=rd('docs/BUILTIN-HELP.ru.md'),DOC_EN=rd('docs/BUILTIN-HELP.en.md');

const IDS=['own-telegram-mode','own-power-cut','own-flash-ro','own-return-hold','own-networks','own-golden-rule','own-auth-after-gl'];
function block(id){
  const a=SRC.indexOf("HELP_TOPICS.push({id:'"+id+"'");assert(a>=0,id+' exists in the source');
  const b=SRC.indexOf('\n  ]});',a);return SRC.slice(a,b);
}
for(const id of IDS){
  assert(PAGE.includes("'"+id+"':'own'"),id+' is in the category «Свой VPN»');
  assert(BUILT.includes(id),id+' is in the shipped help module');
  assert(DOC_RU.includes('<a id="'+id+'"></a>')&&DOC_EN.includes('<a id="'+id+'"></a>'),id+' is in the generated docs (RU and EN)');
  const body=block(id);
  // the FIRST mention of every code of a topic is the full form «VPN-OWN-460 (005-015-460) — decoding»; later mentions may be short
  const seen=new Set(),bad=[];
  for(const m of body.matchAll(/VPN-OWN-(\d{3})(?!\d)( \(005-015-(\d{3})\))?/g)){
    if(seen.has(m[1]))continue;seen.add(m[1]);
    if(!m[2]||m[3]!==m[1])bad.push('VPN-OWN-'+m[1]);
  }
  assert.deepStrictEqual(bad,[],id+': first mention without the numeric code: '+bad.join(', '));
}
const all=IDS.map(block).join('|');
for(const m of all.matchAll(/VPN-OWN-(\d{3}) \(005-015-(\d{3})\)/g))assert.strictEqual(m[1],m[2],'numeric code of VPN-OWN-'+m[1]);

// content pins
const tg=block('own-telegram-mode');
assert(/Режим: Свой VPN/.test(tg)&&/• Протокол: WireGuard/.test(tg)&&/Mode: transition/.test(tg)&&/Режим: GL/.test(tg)&&/• VPN GL: wgclient2/.test(tg),'Telegram mode line variants');
const pc=block('own-power-cut');
assert(/VPN-OWN-380/.test(pc)&&/VPN-OWN-052/.test(pc)&&/VPN-OWN-387/.test(pc)&&/Журнал переходов/.test(pc)&&/Охранник загрузки/.test(pc),'power cut: the journal and the boot guard');
const fl=block('own-flash-ro');
assert(/VPN-OWN-388/.test(fl)&&/VPN-OWN-389/.test(fl)&&/sysupgrade/.test(fl)&&/НЕ сбрасывайте роутер к заводским/.test(fl)&&/Do NOT reset the router to factory/.test(fl),'flash read-only: sysupgrade with the settings kept, no factory reset');
const rh=block('own-return-hold');
assert(/VPN-OWN-460 \(005-015-460\)/.test(rh)&&/НИКОГДА не откатывается/.test(rh)&&/NEVER rolls back/.test(rh),'slow GL does not roll the return back');
const nw=block('own-networks');
assert(/VPN-OWN-410/.test(nw)&&/VPN-OWN-411/.test(nw)&&/VPN-OWN-412/.test(nw)&&/«через VPN»/.test(nw)&&/«напрямую»/.test(nw)&&/«блокировать»/.test(nw),'networks: 410-412 and the three paths');
const ln=block('own-lanes');
assert(/«Таблица», «Плитки»/.test(ln)&&/«Карта»/.test(ln)&&/«Table», «Tiles»/.test(ln),'lanes card on «Главная»: the three views');
const gr=block('own-golden-rule');
assert(/ТОЛЬКО КОГДА ОН МЁРТВ/.test(gr)&&/ONLY WHEN IT IS DEAD/.test(gr),'golden rule: changes a server only when dead');
assert(/МЁРТВ/.test(block('own-bridge'))&&/DEAD/.test(block('own-bridge')),'bridge: starts only when dead');
const au=block('own-auth-after-gl');
assert(/VPN-OWN-111 \(005-015-111\)/.test(au)&&/300, 600, 1200, 1800/.test(au),'AUTH pause 111');
// the topic «server-switching» is for the mode GL (Auto); «Свой VPN» is named as dead-only
assert(!/Что делает программа: когда у канала мёртвый или худший сервер/.test(SRC),'server-switching: no unqualified «dead or worse»');
assert(/в режиме «GL» с Auto, когда у канала мёртвый или худший сервер/.test(SRC)&&/«Свой VPN» работает иначе: он меняет сервер ТОЛЬКО КОГДА ОН МЁРТВ/.test(SRC),'server-switching RU');
assert(/in the mode «GL» with Auto, when a channel has a dead or a worse server/.test(SRC)&&/«Own VPN» works differently: it changes a server ONLY WHEN IT IS DEAD/.test(SRC),'server-switching EN');
// RU/EN parity: the EN halves have no Cyrillic, the RU halves are Russian
for(const id of IDS){
  const t=block(id);const pairs=[...t.matchAll(/\{t:\[("(?:[^"\\]|\\.)*"),\n\s+("(?:[^"\\]|\\.)*")\]\}/g)];
  assert(pairs.length>=4,id+' has steps');
  for(const p of pairs){const en=JSON.parse(p[1]),ru=JSON.parse(p[2]);assert(!/[А-Яа-яЁё]/.test(en),id+' EN has Cyrillic');assert(/[А-Яа-яЁё]/.test(ru),id+' RU is Russian');}
}
console.log('PASS: a12-107 Help covers Telegram mode line, power cut, read-only flash, slow-GL return, networks, lanes card, golden rule, AUTH pause; codes with numeric code + decoding');
