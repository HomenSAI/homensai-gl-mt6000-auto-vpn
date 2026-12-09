// Style F1 «Золотая сетка» (owner choice 04.11.2026) on the real built page: layout proportions in the stylesheet, the markup of the simple
// view, the console tabs and the wizard, the owner attributes on a phone, 44 px tap areas, blinking lamps with reduced motion, scoping.
'use strict';
const fs=require('fs'),assert=require('assert');
const {load,pageSource,CSS}=require('./approved_page');
const css=fs.readFileSync(CSS,'utf8').replace(/\/\*[\s\S]*?\*\//g,''),src=pageSource();
const has=(re,msg)=>assert(re.test(css),msg||String(re));

// ---------- Stylesheet: golden proportions, Fibonacci scale, phone behaviour ----------
has(/\.hvx \.gold\{display:grid;grid-template-columns:38\.2fr 61\.8fr/,'page columns 38.2 / 61.8');
has(/\.hvx \.hero\{aspect-ratio:1\.618034\/1/,'the status card is a golden rectangle');
has(/\.hvx \.chpair:has\(\.ch\[data-ch="primary"\]\.active\)\{grid-template-columns:1\.618fr 1fr\}/,'the channel carrying traffic gets 61.8 % (primary)');
has(/\.hvx \.chpair:has\(\.ch\[data-ch="reserve"\]\.active\)\{grid-template-columns:1fr 1\.618fr\}/,'... and the reserve');
has(/\.hvx\{--f2:2px;--f3:3px;--f5:5px;--f8:8px;--f13:13px;--f21:21px;--f34:34px;--f55:55px;--f89:89px/,'Fibonacci scale tokens');
has(/\.hvx\.v-console \.strip \.wrap\{display:grid;grid-template-columns:38\.2fr 61\.8fr/,'console status strip splits like the page');
has(/\.hvx\.v-console \.srvpair:has\(\.srv\[data-ch="primary"\]\.active\)\{grid-template-columns:1\.618fr 1fr\}/,'servers 61.8 / 38.2');
has(/\.hvx \.btn::after[^{]*\{content:"";position:absolute;inset:-5px\}/,'34 px buttons keep a 44 px tap area (5 + 34 + 5)');
has(/\.hvx \.aswitch \.trk\{width:55px;height:34px\}/,'Auto switch 55 x 34');
has(/@container \(max-width:520px\)\{\.hvx \.chpair\{grid-template-columns:1fr!important\}\}/,'@container rules are scoped, not mangled');
assert(!/\.hvx @container|\.hvx @media/.test(css),'no at-rule was prefixed by the scoper');
has(/\.hvx\.v-console\{padding-bottom:calc\(55px/,'console: 55 px bottom tab bar on phones keeps the content clear');
has(/\.hvx\.v-console \.tabbar\{position:fixed;left:0;right:0;bottom:0/,'console tab bar is the fixed bottom bar on a phone');
// the mockup-only parts are not in the product
assert(!/#fibui|#fibov|fib-sp|\.mock\b/.test(css),'no mockup banner or overlay rules');
// owner attributes: the router model line under the name is visible on a phone (the F1 header has two rows there), the footer too
has(/@media \(max-width:760px\)\{[^@]*\.hvx \.hdr \.devline\{display:block\}/,'the model line "GL.iNet GL-MT6000 · Flint 2" is shown on a phone');
assert(!/\.hdr \.devline\{display:none\}/.test(css),'nothing hides the model line any more');
// lamps blink, reduced motion stops them
has(/\.hvx \.lamp\.g\{[^}]*animation:hv-blink 2\.4s/);has(/@media \(prefers-reduced-motion:reduce\)\{\.hvx \.lamp,\.hvx \.lamp\.g,\.hvx \.lamp\.y,\.hvx \.lamp\.r\{animation:none!important\}/);
// the stylesheet does not ship the old per-view variant styles
assert(!/\.hvx\.v-simple/.test(css)&&!/\.hvx\.v-wizard [^{]*\{[^}]*(card|hero|gold)/.test(css),'A/C variant stylesheets are gone (only the wizard header placement stays)');
// form fields, lists and links reach 44 px in every view (settings of the simple view, wizard, console)
has(/\.hvx \.f label\{min-height:44px\}/);has(/\.hvx \.inp\{[^}]*min-height:44px/);has(/\.hvx main a\[href\]:not\(\.btn\):not\(\.code\)\{display:inline-flex[^}]*min-height:34px/);
has(/\.hvx \[data-codes\]\{overflow-x:auto\}/,'the code table scrolls inside its box, the page never scrolls sideways');
// a12-82 (owner 26.11.2026 decision 26, rewritten): the approved views Ф-5 «Один экран» (main) and Ф-1 «Золотая сетка 2»; the old A/D markup
// (golden grid of the simple view, 8 console tabs) is gone. Proportions of the new views: ui/shell.css (scoped .hvx).
has(/\.hvx \.shpair\{display:grid;grid-template-columns:1\.618fr 1fr/,'Ф-5/Ф-1: the carrying channel 61.8 %, the reserve 38.2 %');
has(/\.hvx \.shband\{display:grid;grid-template-columns:1\.618fr 1fr/,'Ф-5: the state band 61.8 / 38.2');
has(/\.hvx \.shgrid\{display:grid;grid-template-columns:38\.2fr 61\.8fr/,'Ф-1: columns 38.2 / 61.8');
has(/\.hvx \.shgold\{aspect-ratio:1\.618034\/1/,'Ф-1: the state card is a golden rectangle');
has(/\.hvx\.v-f5 \.wrap\{max-width:1089px\}/,'Ф-5 width 1089 as the mockup');has(/\.hvx\.v-f1 \.wrap\{max-width:1597px\}/,'Ф-1 width 1597');
has(/@media \(max-width:899px\)\{[^@]*\.hvx \.shband,\.hvx \.shpair,\.hvx \.shtwo,\.hvx \.shgrid,\.hvx \.shday\{grid-template-columns:1fr\}/,'below 900 px one column');
has(/font-family:"IBM Plex Sans"/,'IBM Plex as the style');
assert(src.includes('function shellHeader(){'),'one header builder for both views');

// ---------- Markup ----------
for(const lang of ['ru','en']){
  const {T}=load({lang});
  for(const view of ['f5','f1']){
    T.HV.view=view;T.HV.page='home';
    const home=T.pages.home(),hdr=T.shellHeader();
    for(const b of ['sh.nodata','sh.state','sh.pair','sh.events','sh.day','sh.trans','sh.lines'])assert(home.includes('data-b="'+b+'"'),lang+' '+view+' home binding '+b);
    if(view==='f5'){assert(home.includes('class="card shband"')&&home.includes('data-b="sh.bandr"')&&home.includes('class="shtwo"'),lang+' Ф-5: band + two columns');
      assert(/class="hdr sh f5"><div class="wrap shtop">[\s\S]*<nav class="shmenu"/.test(hdr),lang+' Ф-5: the menu in the header row');}
    else{assert(home.includes('class="shgrid"')&&home.includes('class="card shgold"'),lang+' Ф-1: golden grid + golden state card');
      assert(/class="hdr sh f1">[\s\S]*<div class="shnav"><div class="wrap"><nav class="shmenu"/.test(hdr)&&hdr.includes('data-b="sh.mode"')&&hdr.includes('data-b="sh.hlamps"'),lang+' Ф-1: menu row, lamps and mode in the header');}
    const items=(hdr.match(/data-act="(?:page|helpall)" data-p="(\w+)"/g)||[]).map(x=>x.replace(/.*data-p="(\w+)"/,'$1'));
    assert.deepEqual(items,['home','panel','stats','servers','settings','log','help'],lang+' '+view+': the menu of 7 (a12-111 rc2: + «Панель состояния», owner 01.12; a12-112: + «Статистика», owner 02.12)');
    const st=T.pages.settings();
    // a12-83 (owner 26.11 decision 30): the settings are the sub-pages of the mockup - GL + Авто: «Режим и Auto», «Серверы и линии»,
    // «Линии и правила», «Журнал», then «Система», «Уведомления в Telegram» (both views alike, desktop)
    assert.deepEqual((st.match(/<div class="ssetbody" data-sset="(\w+)">/g)||[]).map(x=>x.replace(/.*data-sset="(\w+)".*/,'$1')),['auto','mode','servers','rules','stops','journal','system','stick','tg'],lang+' '+view+': the sub-pages in order (a95 F94-02: + «Режим и мост», «Остановки»)');
    assert(/data-open="fold-expert"[\s\S]*data-open="fold-exp"/.test(st)&&!/class="shfold"[^>]* open/.test(st),lang+' folded blocks, closed');
  }
  const wz=T.wizard();assert(wz.includes('class="wiz" data-g="wizard"')&&wz.includes('class="steps"'),lang+' wizard');
  const brand=T.brandHTML();assert(brand.includes('<a class="brand"')&&brand.includes('data-pkg>')&&brand.includes('GL.iNet GL-MT6000 · Flint 2'),'header: brand, model, package');
}
// the alpha8 expert fields still exist in Settings (Auto blocks of section 2 and the expert block)
{
  const {T}=load({lang:'ru'});
  const all=T.pages.settings();
  for(const key of ['failure_model','server_pick_model','recovery_rescue_stable','data-set="rescue"'])assert(all.includes(key)||src.includes(key),'alpha8 field '+key);
}
console.log('PASS: Ф-5 / Ф-1 markup - state band or golden card, the pair 61.8 / 38.2, the menu of 5, 7 settings sections + 3 folded blocks, wizard, header, RU and EN');

// ---------- Live paint keeps the active-channel classes for pair and servers ----------
{
  const {T}=load({lang:'ru'});
  assert(/B\[k\+'\.srv'\]=function\(\)\{return selectedRole\(\)===r&&!V\.d\.dataUnavailable\?'card srv active':'card srv';\}/.test(src),'server cards follow the traffic channel');
  assert(src.includes("B[k+'.active']"),'channel cards follow the traffic channel');
  assert(T.HV&&true);
}
console.log('PASS: the channel carrying traffic is marked on the channel and server cards by the live bindings');
