// a12-112 (owner 02.12 13:50): ONE colour rule of the status on the SHIPPED page + the icons of HOW the network goes.
//   «Всё, что работает, — зелёное. Если внутри работы есть переходы — всё равно зелёный. Иконки показывают, что именно: мост, без моста
//   (зачёркнутый мост) и т. д. Красный/жёлтый — только когда НЕ работает.»
//   - the bridge carrying = green band, green «Интернет» and «Свой VPN», the bridge icon on the band / header / card / menu lamp, text kept
//   - the bridge with its budget spent (VPN-OWN-255 in this episode) = amber with that code (internet works, the owner should look)
//   - the strict mode (bridge off) = the struck bridge icon; the reserve provider carrying = green + the shield; all dead = red + the lock
//   - the menu lamp of «Панель состояния» follows the band (red without internet even with calm settings, green on the bridge)
//   - every icon has role=img + aria-label + title (never the colour alone); RU and EN; the legend of «Режимы и настройки» names the rule
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');

function fixture(sc){
  const c={location:{search:'?sc='+(sc||'own')},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,JSON};
  c.window=c;vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
function page(lang,ms){const P=load({lang});const s=JSON.parse(JSON.stringify(F));if(ms)ms(s);P.T.ovTake(s);P.T.HV.page='home';P.T.snap();return P;}
const icons=h=>[...String(h).matchAll(/data-sti="([a-z]+)"/g)].map(m=>m[1]);
const clk=s=>typeof s.clock==='number'?s.clock:1e9;

for(const lang of ['ru','en']){
  const ru=lang==='ru';
  // the bridge carries: green everywhere, the bridge icon, the words and the code VPN-OWN-175 stay
  {const P=page(lang,s=>{s.bridge={from:'wg_a',since:clk(s)-30};s.settings=s.settings||{};s.settings.bridge='on';});const S=P.T.infoSnap();
    assert.equal(S.band.key,'bridge',lang+' bridge band');assert.equal(S.band.lamp,'g',lang+' the bridge with the internet is GREEN');
    assert.equal(S.band.code,'VPN-OWN-175',lang+' the bridge code stays');assert(S.band.icons.includes('bridge'),lang+' the bridge icon');
    assert.equal(S.hdr.net.lamp,'g',lang+' «Интернет» green');assert.equal(S.hdr.second.lamp,'g',lang+' «Свой VPN» green on the bridge');
    const st=P.T.B['sh.state']();assert(st.includes(ru?'Мост: трафик на':'Bridge: traffic on')&&st.includes('data-lamp-state="g"')&&icons(st).includes('bridge'),lang+' the band: words + green + icon');
    const hl=P.T.B['sh.hlamps']();assert(icons(hl).includes('bridge')&&!/data-lamp-state="[yr]"/.test(hl),lang+' header: green lamps with the bridge icon');
    assert(/data-ind-menu="g"/.test(P.T.B['sh.pmenu']())&&icons(P.T.B['sh.pmenu']()).includes('bridge'),lang+' the menu lamp of «Панель состояния»: green + bridge');
    const pair=P.T.B['sh.pair']();assert(icons(pair).includes('bridge')&&pair.includes(ru?'Мост · несёт трафик':'Bridge · carries traffic'),lang+' the carrier card: label + icon');
    for(const m of (st+hl+pair).matchAll(/<span class="sti [^"]*" role="img" aria-label="([^"]+)" title="([^"]+)"/g))assert(m[1]&&m[1]===m[2]&&(ru?/[а-я]/.test(m[1]):!/[А-Яа-я]/.test(m[1])),lang+' icon text: '+m[1]);
  }
  // the bridge budget spent in this episode: amber with VPN-OWN-255 (the internet still works: «Интернет» green)
  {const P=page(lang,s=>{s.bridge={from:'wg_a',since:clk(s)-30};s.events=(s.events||[]).concat([[clk(s)-29,'VPN-OWN-255','used=3 window=600']]);});const S=P.T.infoSnap();
    assert.equal(S.band.lamp,'y',lang+' budget spent = amber');assert.equal(S.band.code,'VPN-OWN-255',lang+' with its code');assert.equal(S.hdr.net.lamp,'g',lang+' the internet works');
    assert(/data-ind-menu="y"/.test(P.T.B['sh.pmenu']()),lang+' the menu lamp amber');}
  // an old 255 of an earlier episode does not colour this bridge
  {const P=page(lang,s=>{s.bridge={from:'wg_a',since:clk(s)-30};s.events=(s.events||[]).concat([[clk(s)-900,'VPN-OWN-255','used=3 window=600']]);});
    assert.equal(P.T.infoSnap().band.lamp,'g',lang+' an older episode stays green');}
  // the strict mode: the struck bridge on the band and the bridge chip
  {const P=page(lang,s=>{delete s.bridge;s.settings=s.settings||{};s.settings.bridge='off';});const S=P.T.infoSnap();
    assert(S.band.icons.includes('nobridge'),lang+' strict: struck bridge');assert(icons(P.T.B['sh.ind']()).includes('nobridge'),lang+' the bridge chip carries the struck bridge');}
  // the reserve provider carries: the band works (green) with the shield; the chip is green
  {const P=page(lang,s=>{delete s.bridge;s.providers={primary:'nordvpn',reserve:'proton',state:'carrying',code:'VPN-OWN-560',list:[{name:'proton',title:'Proton'}]};});const S=P.T.infoSnap();
    assert(S.band.icons.includes('reserve'),lang+' the shield on the band');
    assert(/data-ind="provider" data-ind-st="on"/.test(P.T.B['sh.ind']()),lang+' the reserve carrying = green chip');}
  // the legend names the rule and the icons
  {const h=page(lang).T.B['sh.ind']();assert(h.includes(ru?'жёлтый — интернет есть, но скоро нужно ваше внимание':'amber - the internet works but needs your attention soon'),lang+' the legend');
    for(const k of ['bridge','nobridge','reserve','switch','lane','lock','wg','ovpn'])assert(icons(h.slice(h.indexOf('indnote'))).includes(k),lang+' the legend icon '+k);}
}
// critic B4 U-1: the bridge whose own tunnel does not answer (or only connects) is NOT green - amber (band, «Свой VPN» lamp)
for(const lang of ['ru','en']){
  const P=page(lang,s=>{s.bridge={from:'wg_a',since:clk(s)-30};(s.tunnels||[]).forEach(x=>{if(x)x.fails=3;});
    const ov=s.ovpn&&typeof s.ovpn==='object'?s.ovpn:{};Object.keys(ov).forEach(k=>{if(ov[k]&&typeof ov[k]==='object'&&!Array.isArray(ov[k]))ov[k].verdict='dead';});});
  const S=P.T.infoSnap();
  assert.equal(S.band.key,'bridge',lang+' U-1: still the bridge band');assert.equal(S.band.lamp,'y',lang+' U-1: a silent bridge tunnel is amber, never green');
  assert.notEqual(S.hdr.second.lamp,'g',lang+' U-1: «Свой VPN» is not green on a silent bridge');
  assert.equal(S.hdr.net.lamp,'y',lang+' a12-113 A MED-2: «Интернет» is amber on a silent bridge (the band condition), never green');
}
// the CSS of the icons: tokens of both themes, no fixed colour
const css=fs.readFileSync(path.join(ROOT,'router/ui/indicators.css'),'utf8');
assert(/\.hvx \.sti\{[^}]*var\(--line\)[^}]*var\(--card2\)[^}]*var\(--ink\)/.test(css),'the icon chip uses the theme tokens');
console.log('test_a12112_status_ui OK');
