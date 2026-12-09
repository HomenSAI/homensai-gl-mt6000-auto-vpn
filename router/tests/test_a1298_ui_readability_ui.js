// a12-98 (review UI-WALK-96 U-03, U-05, U-06, U-07, U-10, U-11, U-12, U-13 and the «GL + Авто» -> «GL» label), on the SHIPPED page:
//   U-03  a lane / server is shown by a human name («Полоса 1 · Украина»), the technical ids (dst_net676, t2, v1 ...) sit in the collapsed
//         «★ для разработчиков» block, the country is a word
//   U-07  before the first answer of the module the page says «Загрузка…» with VPN-PAIR-163 (005-001-163), never the GL view
//   U-11  no raw «(on)» after the mode words        U-12  plural forms, one noun for the same count     U-13  no «).).»
//   U-05 / U-06 / U-10  the CSS rules exist (checkbox, no-wrap time, hyphens, cards, help panel top)
//   «GL + Авто» / «GL + Auto» is «GL» in the UI sources and in the shipped switch
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
const UI=f=>fs.readFileSync(path.join(ROOT,'router/ui',f),'utf8');
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const strip=h=>String(h).replace(/<[^>]*>/g,'').replace(/\s+/g,' ');
const flush=()=>new Promise(r=>setTimeout(r,30));
const OWN={mode:'on',settings:{},servers:[],tunnels:[],lanes:[],channels:[],events:[]};

// ---------- the label «GL» (no «GL + Авто» in the page sources) ----------
for(const f of ['shell.js','restore_hook.js','settings_table.js','ovservers.js','views.js']){
  const s=UI(f);
  assert(!/GL \+ (Авто|Auto)/.test(s),f+' has no «GL + Авто» / «GL + Auto» label');
}
assert(/Надстройка над GL'|Надстройка над GL«|Надстройка над GL',/.test(UI('views.js')),'the wizard card says «Надстройка над GL»');
assert(/On top of GL'/.test(UI('views.js')),'the wizard card says «On top of GL»');

// ---------- the CSS of U-05 / U-06 / U-10 ----------
{
  const css=UI('app.css')+UI('shell.css');
  assert(/input\.tg\[type=checkbox\]\{[^}]*appearance:none/.test(css),'U-05 the product switch drops LuCI\'s checkbox look');
  assert(/label\.ov-switch\{[^}]*display:flex/.test(css)&&/label\.ov-switch>input\[type=checkbox\]\{[^}]*position:static/.test(css),'U-05 the checkbox of the window does not overlap its text');
  assert(/\.shev \.tm\{white-space:nowrap\}/.test(css),'U-06 a time never breaks');
  assert(/\.hvx\{-webkit-hyphens:manual;hyphens:manual\}/.test(css),'U-06 no automatic hyphenation inside a word');
  assert(/\.shtab\.shcards td::before\{content:attr\(data-l\)/.test(css),'U-06 the transitions table is a stack of cards on a phone');
  assert(/\.hp-panel\{top:64px\}/.test(css),'U-10 the help panel starts below the LuCI top bar');
}

(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru',W=(a,b)=>ru?a:b;
    // ---------- U-07: not read yet = «Загрузка…» + code, never the GL view ----------
    {
      const P=load({lang});P.T.ERRDB(ERRDB);
      P.T.OVS.st=null;P.T.OVS.rt=0;P.T.OVS.fail=false;P.T.OVS.last=undefined;
      assert.strictEqual(P.T.ovLoading(),true,lang+' nothing read yet = loading');
      const s=P.T.infoSnap();
      assert.strictEqual(s.src,'none',lang+' not the GL view');
      assert.strictEqual(s.nodata.reason,'loading',lang+' reason loading');
      assert.strictEqual(s.band.title,W('Загрузка…','Loading…'),lang+' the band says Loading');
      assert.strictEqual(s.band.code,'PAIR-WAITING-VENDOR',lang+' the code of «waiting for the router\'s VPN data»');
      assert(/^VPN-PAIR-163 \(005-001-163\) PAIR-WAITING-VENDOR — /.test(P.T.codeText('PAIR-WAITING-VENDOR')),lang+' the code reads «VPN-PAIR-163 (005-001-163) former-code — decoding»');
      assert(strip(s.nodata.text).includes('VPN-PAIR-163 (005-001-163) PAIR-WAITING-VENDOR — '),lang+' the banner carries the code with its decoding');
      const card=P.T.B.ovcard();
      assert(card.includes(W('Загрузка…','Loading…'))&&!card.includes('data-ov-chip="gl"'),lang+' the own VPN card says Loading, not «Выкл»/GL');
      assert(strip(card).includes('VPN-PAIR-163 (005-001-163) PAIR-WAITING-VENDOR — '),lang+' the card carries the code');
      assert(P.T.B['sh.state']().includes('data-state="loading"'),lang+' the state band is neutral');
      // the first answer ends it: the real mode shows
      P.T.ovTake(Object.assign({},OWN,{mode:'off'}));
      assert.strictEqual(P.T.ovLoading(),false,lang+' read = not loading');
      assert.strictEqual(P.T.infoSnap().nodata,null,lang+' the module answered: no banner');
      // a failed first read is «no answer», not «loading»
      P.T.OVS.st=null;P.T.OVS.rt=Date.now();P.T.OVS.fail=true;
      assert.strictEqual(P.T.ovLoading(),false,lang+' a failed read is not loading');
    }
    // ---------- the mode switch says «GL» ----------
    {
      const P=load({lang});P.T.ovTake(Object.assign({},OWN,{mode:'off'}));
      const sw=P.T.B.ovset();
      assert(/data-v="gl"[^>]*>GL<\/button>/.test(sw),lang+' the switch is «Свой VPN» / «GL»');
    }
    // ---------- U-11: the mode in words, no raw «(on)» ----------
    {
      const P=load({lang});P.T.ovTake(Object.assign({},OWN,{mode:'on'}));
      P.T.HV.sset='mode';
      const html=P.T.pages.settingsOne();
      const txt=strip(html);
      assert(txt.includes(W('включён: ведёт модуль','on: the module runs VPN')),lang+' the mode is said in words');
      assert(!/\(on\)/.test(txt),lang+' no raw «(on)»');
      assert(/data-mode-raw[^>]*>mode=on</.test(html)&&/<details class="evdev/.test(html),lang+' the raw value is folded under «★ для разработчиков»');
    }
    // ---------- U-03: the lines of the main page ----------
    {
      const P=load({lang});P.T.ERRDB(ERRDB);
      P.T.ovTake({mode:'on',settings:{},servers:[],events:[],ovpn:{},
        tunnels:[{tunnel:'t2',server:'s15',ok:true,proto:'WireGuard'}],
        channels:[{channel:'ch0',role:'pair'},{channel:'dst_net676_ch',role:'lane'},{channel:'copy83_ch',role:'lane'},{channel:'work_ch',role:'lane'}],
        lanes:[{channel:'dst_net676_ch',set:'dst_net676',tunnel:'t2',country:'ua',name:'dst_net676'},
               {channel:'copy83_ch',set:'copy83',tunnel:'v1',country:'de',name:'copy83'},
               {channel:'work_ch',set:'dst_net7',tunnel:'t3',country:'nl',name:'Банк'}]});
      const S=P.T.infoSnap(),names=S.lines.map(x=>x.name);
      assert(names.includes(W('Полоса 1 · Украина','Lane 1 · Ukraine')),lang+' lane 1 is «Полоса 1 · Украина»: '+names.join('|'));
      assert(names.includes(W('Полоса 2 · Германия','Lane 2 · Germany')),lang+' lane 2 is «Полоса 2 · Германия»');
      assert(names.includes('Банк'),lang+' a lane with a real name keeps it');
      assert(!names.some(n=>/dst_net|copy83/.test(n)),lang+' no technical id as a name');
      const ua=S.lines.find(x=>/1/.test(x.name)&&x.dev&&x.dev.set==='dst_net676');
      assert(ua&&ua.country===W('Украина','Ukraine'),lang+' the country is a word, not «ua»');
      const html=P.T.B['sh.lines']();
      assert(!/<td>dst_net/.test(html)&&html.includes('<details class="evdev')&&/data-dev-raw[^>]*>[^<]*dst_net676/.test(html),lang+' the technical ids are in the collapsed developer block');
      assert(strip(html).includes(W('★ для разработчиков','★ for developers')),lang+' the block is titled');
    }
  }

  // ---------- U-12 / U-13 / U-03 on the server pages (ovservers.js): plural forms, one noun, no «).).», names ----------
  {
    const src=UI('ovservers.js');
    assert(/function nans\(n\)\{return ru\?\(n%10===1&&n%100!==11\?'отвечает':'отвечают'\):\(n===1\?'answers':'answer'\);\}/.test(src),'U-12 the verb agrees with the number');
    assert(!/' отвечают',' answer'/.test(src)&&!/' · отвечают ',' · answer '/.test(src),'U-12 no fixed plural verb is left');
    assert(!/'chosen'/.test(src),'U-12 no English «chosen» next to the Russian «отмечено»: one noun for the same count');
    // the plural function of the page (the same code as ovservers.js: pl / nsrv / nans)
    const pl=(ru,n,a,b,d,e1,e2)=>{if(!ru)return n+' '+(n===1?e1:e2);const m=n%10,h=n%100;return n+' '+(m===1&&h!==11?a:m>=2&&m<=4&&(h<10||h>=20)?b:d);};
    const call=src.match(/function pl\(n,a,b,d,e1,e2\)\{[^\n]*\}/)[0];
    const plp=new Function('ru','return ('+call.replace('function pl','function')+')')(true),ple=new Function('ru','return ('+call.replace('function pl','function')+')')(false);
    assert.deepStrictEqual([1,2,5,11,21,22,25].map(n=>plp(n,'сервер','сервера','серверов','server','servers')),['1 сервер','2 сервера','5 серверов','11 серверов','21 сервер','22 сервера','25 серверов']);
    assert.deepStrictEqual([1,2].map(n=>ple(n,'сервер','сервера','серверов','server','servers')),['1 server','2 servers']);
    // U-13: a code written inside a sentence in parentheses «(VPN-OWN-194).» is shown without the nested «(…).).»
    assert(/return '— '\+codeLn\(k,null,true\);/.test(src)&&/\.replace\(inl\?/.test(src),'U-13 codesIn: no parentheses around a decoding that ends with «).»');
    assert(/' \(<span class="mono">'\+esc\(n\)\+'<\/span>\)'/.test(src),'the own VPN server page shows «VPN-OWN-NNN (005-015-NNN) — decoding»');
    // U-03: technical ids in a collapsed block, the lane name human
    assert(/function hname\(l\)/.test(src)&&/function devBlock\(rows\)/.test(src)&&/function srvTag\(s\)/.test(src),'U-03 human names and the developer block');
    const techName=new Function('return '+src.match(/function techName\(n\)\{[^\n]*\}/)[0].replace('function techName','function'))();
    for(const n of ['dst_net676','copy83','t2','v1','ovo1','s15','h41','lane3'])assert(techName(n),n+' is a technical name');
    for(const n of ['Банк','YouTube','Netflix'])assert(!techName(n),n+' is a real name');
  }
  console.log('PASS: a12-98 readability - GL label, loading state (VPN-PAIR-163), human lane names with the developer block, plurals, no raw (on), no ).)., CSS rules');
})().catch(e=>{console.error(e);process.exit(1);});
