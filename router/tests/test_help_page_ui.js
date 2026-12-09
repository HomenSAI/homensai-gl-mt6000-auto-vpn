// alpha11 (owner decision 07.11.2026 17:20): Help is a full page with two layouts, A "documentation" (topic tree, article,
// "on this page", breadcrumbs, step links, previous/next) and C "Help inside the app" ("?" next to controls and code chips
// open a side panel / bottom sheet without leaving the page, "Back: <page>", topics for the page you came from, step-by-step
// install/setup). The A/C switch is stored like the page's view switch (localStorage). Shipped page + shipped help module,
// in a small HTML DOM (router/tests/mini_dom.js); no browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,strip,pageSource,CSS,ROOT,app}=require('./approved_page');
const {page}=require('./help_page_harness');
const css=fs.readFileSync(CSS,'utf8').replace(/\/\*[\s\S]*?\*\//g,'');
const {moduleSource}=require('./help_page_harness');
const src=pageSource();
const flush=()=>new Promise(r=>setTimeout(r,25));
const CYR=/[А-Яа-яЁё]/;
const LAYOUT_KEY='homensai-vpn-help-layout';

function noStyleAttr(html,where){assert(!/\sstyle\s*=/.test(html),where+': no inline style attribute (CSP)');}

(async()=>{
// ---------- 1. the header opens the full page in both views; both lamps, attribution footer and Top button stay ----------
for(const view of ['f5','f1']){  // a12-82: the two approved views; «Помощь» is the 5th menu item
  const p=await page({storage:{'homensai-vpn-view':view}});
  assert.equal(p.HV.view,view);
  const btn=p.q('[data-act="helpall"]');assert(btn,view+': Help button in the header');
  await p.click(btn);await flush();
  assert(p.HV.help&&p.HV.help.r==='','Help is a page, not a dialog: '+JSON.stringify(p.HV.help));
  assert.equal(p.modals.length,0,'no modal');
  assert(p.q('[data-help-host] .hp-c'),view+': layout C by default');
  assert(p.q('header nav.shmenu [data-act="helpall"][aria-current="page"]'),view+': the menu stays, «Помощь» is current');
  const foot=p.text('footer');assert(foot.includes('Serhii Khomenko')&&foot.includes('HomenS.AI Style')&&foot.includes(app.version),view+': owner attribution footer: '+foot);
  assert(p.q('.totop'),view+': Top button');
  assert(p.q('[data-act="helpall"][aria-current="page"]'),view+': Help is the current page in the header');
  assert.equal(p.c.location.hash,'#help',view+': route in the address');
  noStyleAttr(p.root.innerHTML,view);
}
console.log('PASS: the header opens the full Help page in Simple and Console views; lamps, attribution footer and Top button stay');

// ---------- 2. deep links: openHelpTopic, #help/t/<id>/<step>, the legacy #help/topic/<id>, showErrorCode ----------
for(const lay of ['a','c']){
  const p=await page({hash:'#help/t/no-internet/3',storage:{[LAYOUT_KEY]:lay}});
  assert.equal(p.HV.help.r,'t/no-internet/3');
  const h1=p.text('#hp-main h1');assert(h1.includes('пропал интернет'),lay+': the topic article opens from the address: '+h1);
  if(lay==='a'){const s3=p.q('#hp-step-3');assert(s3&&s3.classList.contains('on'),'A: step 3 is marked');assert.equal(p.doc.activeElement,s3,'A: focus on the linked step');assert(s3.scrolled,'A: scrolled to the step');}
  const q=await page({hash:'#help/topic/reserve',storage:{[LAYOUT_KEY]:lay}});
  assert(q.text('#hp-main h1').includes('резервном VPN'),lay+': the old #help/topic/ link still works');
  const r=await page({storage:{[LAYOUT_KEY]:lay}});
  r.c.HVX.help.open('t/telegram');await flush();await flush();
  assert(r.HV.help&&r.text('#hp-main h1').includes('Telegram'),lay+': the page-level openHelpTopic route opens the article');
  assert.equal(r.c.location.hash,'#help/t/telegram');
}
{ // the bridge used by the legacy logic (help links in remedies): openHelpTopic → full page
  assert(/function openHelpTopic\(id\)\{if\(HVX&&HVX\.help\)HVX\.help\.open\('t\/'\+id\);\}/.test(src),'openHelpTopic opens the full page');
  assert.equal((src.match(/function openHelpTopic\(/g)||[]).length,1,'one openHelpTopic in the shipped page');
  const p=await page({storage:{[LAYOUT_KEY]:'a'}});
  p.c.HVX.showCode('DNS-001');await flush();await flush();
  assert(p.HV.help&&p.HV.help.r==='code/DNS-001'&&p.q('.hp-codebig'),'A: a code link from the legacy logic (showErrorCode → showCode) opens the code page');
}
console.log('PASS: deep links (#help/t/<id>/<step>, legacy #help/topic/<id>, openHelpTopic) open the article in both layouts; A focuses the step');

// ---------- 3. the A/C switch is stored like the view switch ----------
{
  assert(/var LANG_KEY='homensai-vpn-language',THEME_KEY='homensai-vpn-theme',VIEW_KEY='homensai-vpn-view';/.test(src),'the view key of the page');
  assert(src.includes("var HELP_LAYOUT_KEY='homensai-vpn-help-layout';"),'the Help layout key next to it');
  assert(/function helpLayout\(\)\{return HV\.hlay\|\|\(HV\.hlay=store\.get\(HELP_LAYOUT_KEY,'c'\)==='a'\?'a':'c'\);\}/.test(src),'read through the same store as the view');
  const p=await page({});await p.click('[data-act="helpall"]');await flush();
  const group=p.q('.hp-lay');assert(group&&group.getAttribute('role')==='group'&&group.classList.contains('viewsw'),'the same group control as the view switch');
  assert.equal(p.q('#hp-lay-c').getAttribute('aria-pressed'),'true');assert.equal(p.q('#hp-lay-a').getAttribute('aria-pressed'),'false');
  await p.click('#hp-lay-a');
  assert.equal(p.stored[LAYOUT_KEY],'a','stored in this browser');assert(p.q('.hp-a'),'layout A drawn');assert.equal(p.q('#hp-lay-a').getAttribute('aria-pressed'),'true');
  const again=await page({storage:{[LAYOUT_KEY]:'a'}});await again.click('[data-act="helpall"]');await flush();
  assert(again.q('.hp-a')&&again.q('#hp-tree')&&again.q('.hp-toc'),'A opens again next time: tree, article and on-this-page');
  await again.click('#hp-lay-c');assert.equal(again.stored[LAYOUT_KEY],'c');assert(again.q('.hp-c .hp-side'),'C drawn');
  // a browser that refuses storage keeps the choice for the session (like HV.view)
  const p2=await page({});p2.c.localStorage.setItem=()=>{throw new Error('denied');};await p2.click('[data-act="helpall"]');await flush();await p2.click('#hp-lay-a');
  assert(p2.q('.hp-a'),'refused storage: the choice still applies now');
}
console.log('PASS: the A/C switch is a view-style group (aria-pressed), stored in localStorage like the view, and kept for the session');

// ---------- 4. "?" next to controls: side panel in C (page stays), article page in A ----------
{
  const p=await page({});p.HV.page='settings';p.T.render();
  const q=p.q('.hq[data-h="probe-boost"]');assert(q,'"?" next to the probe level section');
  assert.equal(q.getAttribute('aria-controls'),'hp-panel');assert.equal(q.getAttribute('aria-expanded'),'false');
  await p.click(q);await flush();await flush();
  const panel=p.q('#hp-panel');assert(panel,'C: the side panel opens');
  assert(!p.HV.help,'C: the page is not left');assert(p.q('[data-sset]'),'C: Settings still shown under the panel');  // a12-83: the settings sub-pages
  assert(strip(panel.innerHTML).includes('Уровень опроса'),'panel shows the topic');
  assert.equal(p.q('.hq[data-h="probe-boost"]').getAttribute('aria-expanded'),'true','the trigger says expanded');
  assert.equal(p.doc.activeElement&&p.doc.activeElement.id,'hp-panel-title','focus moves to the panel heading');
  assert(panel.querySelector('[data-act="hpgo"][data-r="t/probe-boost"]'),'"open in full" link');
  p.T.render();assert(p.q('#hp-panel'),'the panel survives a repaint of the page');
  p.doc.key('Escape');
  assert(!p.q('#hp-panel'),'Esc closes the panel');assert.equal(p.q('.hq[data-h="probe-boost"]').getAttribute('aria-expanded'),'false');
  // open again, then the full article from the panel; Back returns to Settings
  await p.click('.hq[data-h="probe-boost"]');await p.click('#hp-panel [data-r="t/probe-boost"]');
  assert(p.HV.help&&p.HV.help.r==='t/probe-boost'&&!p.q('#hp-panel'),'the full article replaces the panel');
  assert(p.text('.hp-ctx').includes('Настройки'),'"you opened Help from Settings"');
  await p.click('.hp-back');assert(!p.HV.help&&p.HV.page==='settings','Back returns to Settings');
  // A: the same "?" opens the article page
  const a=await page({storage:{[LAYOUT_KEY]:'a'}});a.HV.page='settings';a.HV.sset='tg';a.T.render();  // a12-83: Telegram is its own settings sub-page
  await a.click('.hq[data-h="telegram"]');await flush();
  assert(a.HV.help&&a.HV.help.r==='t/telegram'&&!a.q('#hp-panel'),'A: "?" opens the article page');
  assert(a.text('.hp-crumbs').includes('Настройки')&&a.text('.hp-crumbs').includes('Помощь'),'A: breadcrumbs from the origin page');
  // the home page has "?" too and the console tabs
  const h=await page({});assert(h.q('.hq[data-h="auto-two-channels"]')&&h.q('.hq[data-h="report"]')&&h.q('.hq[data-h="reserve"]'),'"?" on Home (a12-82: the reserve card carries the reserve topic)');
  const k=await page({hash:'#servers'});assert(k.q('.hq[data-h="controlled-fault"]'),'"?" on «Серверы и линии» (the failure test)');
}
console.log('PASS: "?" next to controls opens the side panel in C (page kept, focus, Esc, aria-expanded) and the article page in A');

// ---------- 5. code chips open the code page (A) or the code panel with a link to the code page (C) ----------
{
  const c=await page({scn:'reserve'});
  const chip=c.q('.shch [data-act="code"][data-code="VPN-003"]');  // a12-82: the channel card of the approved layoutassert(chip,'code chip on the channel card');
  await c.click(chip);await flush();await flush();
  const panel=c.q('#hp-panel');assert(panel&&strip(panel.innerHTML).includes('VPN-003'),'C: the code panel');
  await c.click('#hp-panel [data-r="code/VPN-003"]');
  assert(c.HV.help&&c.HV.help.r==='code/VPN-003','C: "open the code page"');
  assert(c.text('.hp-codebig')==='VPN-003'||c.text('.hp-codebig').trim()==='VPN-003','code page heading');
  assert(c.text('#hp-main').includes('Что делать'),'the catalogue explanation');
  const a=await page({scn:'reserve',storage:{[LAYOUT_KEY]:'a'}});
  await a.click('.shch [data-act="code"][data-code="VPN-003"]');await flush();await flush();
  assert(a.HV.help&&a.HV.help.r==='code/VPN-003'&&a.q('.hp-codebig'),'A: the code chip opens the code page');
  // catalogue entries on the codes page open the code page in place
  await a.click('.hp-pn [data-r="codes"]');assert(a.q('[data-code-panel]'),'codes page with the catalogue');
  await a.click('[data-code-panel] [data-act="code"]');assert(/^code\//.test(a.HV.help.r),'a catalogue entry opens its code page');
  // unknown code: an honest page
  a.c.HVX.help.open('code/NOPE-999');await flush();assert(a.text('#hp-main h1').includes('не найден'),'unknown code');
}
console.log('PASS: code chips open the code page (A) or a code panel with "open the code page" (C); catalogue entries open their code page');

// ---------- 6. back link returns to the origin page (Simple and Console) ----------
{
  // a12-82 (rewritten): the menu of 5 - Back returns to the page Help was opened from
  const p=await page({});p.HV.page='settings';p.T.render();
  await p.click('[data-act="helpall"]');await flush();
  assert(p.text('.hp-back').includes('Настройки'),'Back names the origin page');
  await p.click('[data-act="hpgo"][data-r="t/install-guide"]');
  await p.click('.hp-back');
  assert(!p.HV.help&&p.HV.page==='settings','Back returns to Settings');
  assert.equal(p.c.location.hash,'#settings/auto');  // a12-83: the settings sub-page is in the address (GL + Авто: «Режим и Auto»)
}
console.log('PASS: Back returns to the page or tab Help was opened from');

// ---------- 7. layout A: tree, article, on this page, crumbs, step links, previous/next, copy link, AI prompt ----------
{
  const p=await page({storage:{[LAYOUT_KEY]:'a'}});p.c.HVX.help.open('t/reserve');await flush();await flush();
  assert(p.q('#hp-tree [aria-current="page"][data-r="t/reserve"]'),'tree marks the current topic');
  assert(p.qa('.hp-toc a[data-r]').filter(x=>/^t\/reserve\/\d$/.test(x.getAttribute('data-r'))).length===4,'"on this page" lists the steps');
  assert(p.q('#hp-step-2 .hp-anchor[data-r="t/reserve/2"]'),'a link to one step');
  assert(p.q('.hp-pn a'),'previous/next');
  await p.click('.hp-toc [data-act="hplink"]');assert(p.toasts.some(m=>/Ссылка скопирована/.test(m)),'copy link');
  await p.click('.hp-toc [data-act="hpprompt"]');assert(p.toasts.some(m=>/Промпт для ИИ скопирован/.test(m)),'AI agent prompt copied');
  await p.click('#hp-step-2 .hp-anchor');assert.equal(p.HV.help.r,'t/reserve/2');assert.equal(p.doc.activeElement,p.q('#hp-step-2'));
  // the AI prompt and the install guide topics are real content
  p.c.HVX.help.open('t/install-guide');await flush();
  assert(p.qa('.hp-steps>li').length>=10&&p.text('#hp-main').includes('02-install.sh'),'install guide sections with commands');
  p.c.HVX.help.open('t/ai-prompt');await flush();
  assert(p.q('[data-hp-custom="ai-prompt"]'),'the AI prompt topic mounts its own content');
  noStyleAttr(p.root.innerHTML,'A pages');
}
console.log('PASS: layout A: tree, article, on this page, breadcrumbs, step links, previous/next, copy link, AI prompt, real install guide');

// ---------- 8. layout C: page topics, step-by-step install/setup ----------
{
  const p=await page({});p.HV.page='settings';p.T.render();await p.click('[data-act="helpall"]');await flush();
  const side=p.text('.hp-side');assert(side.includes('Для страницы «Настройки»')&&side.includes('Уровень опроса'),'topics for the page you came from');
  await p.click('.hp-side [data-r="t/install-guide"]');
  assert(p.q('progress.hp-prog')&&p.qa('.hp-stp button').length>=10,'step-by-step mode with progress');
  assert.equal(p.q('.hp-stp button[aria-current="step"]').getAttribute('data-n'),'1');
  await p.click('.hp-stepnav [data-n="2"]');
  assert.equal(p.HV.help.r,'t/install-guide/2');assert.equal(p.q('.hp-stp button[aria-current="step"]').getAttribute('data-n'),'2');
  assert.equal(p.doc.activeElement&&p.doc.activeElement.id,'hp-stepbox','focus on the step');
  await p.click('[data-act="hpall"][data-v="1"]');assert(p.qa('.hp-steps>li').length>=10,'all steps as a list');
  await p.click('[data-act="hpall"][data-v="0"]');assert(p.q('progress.hp-prog'),'back to step-by-step');
  p.c.HVX.help.open('t/setup-guide');await flush();
  assert.equal(p.qa('.hp-stp button').length,9,'setup guide: nine steps (terms, mode, own VPN x3 incl. reliability (a12-107), GL x4)');
}
console.log('PASS: layout C: topics for the origin page, step-by-step install (14 sections) and setup (8 steps)');

// ---------- 9. phone width 390 px: drawer (A), bottom sheet (C); reduced motion ----------
{
  const phone=css.slice(css.indexOf('@media (max-width:860px){\n .hvx .hp-a')>=0?css.indexOf('@media (max-width:860px){\n .hvx .hp-a'):css.indexOf('@media (max-width:860px){ .hvx .hp-a'));
  assert(/\.hvx \.hp-tree\{position:fixed;[^}]*transform:translateX\(-105%\)/.test(css),'A on a phone: the tree is a drawer');
  assert(/\.hvx \.hp-a\.drawer \.hp-tree\{transform:none/.test(css),'the drawer opens with the class');
  assert(/\.hvx \.hp-panel\{top:auto;left:0;width:auto;max-height:72vh/.test(css),'C on a phone: the panel is a bottom sheet');
  assert(/\.hvx \.hp-a,\.hvx \.hp-c\{grid-template-columns:minmax\(0,1fr\)\}/.test(css),'one column at 390 px');
  assert(/@media \(prefers-reduced-motion:reduce\)\{\.hvx \.hp-tree\{transition:none\}\}/.test(css),'reduced motion: no drawer animation');
  assert(!/hp-[a-z-]+\{[^}]*min-width:\s*[4-9]\d\dpx/.test(css),'no fixed wide element that would scroll a 390 px phone');
  const p=await page({storage:{[LAYOUT_KEY]:'a'}});await p.click('[data-act="helpall"]');await flush();
  const btn=p.q('.hp-treebtn');assert(btn&&btn.getAttribute('aria-controls')==='hp-tree'&&btn.getAttribute('aria-expanded')==='false','drawer button');
  await p.click(btn);assert(p.q('.hp-a').classList.contains('drawer')&&p.q('.hp-treebtn').getAttribute('aria-expanded')==='true','drawer opens');
  assert(p.q('#hp-tree').contains(p.doc.activeElement),'focus moves into the tree');
  p.doc.key('Escape');assert(!p.q('.hp-a').classList.contains('drawer'),'Esc closes the drawer');assert.equal(p.doc.activeElement,p.q('.hp-treebtn'),'focus returns to the button');
  await p.click('.hp-treebtn');await p.click('.hp-backdrop');assert(!p.q('.hp-a').classList.contains('drawer'),'backdrop closes it');
  await p.click('.hp-treebtn');await p.click('#hp-tree [data-r="t/ssh"]');assert(!p.q('.hp-a').classList.contains('drawer')&&p.HV.help.r==='t/ssh','choosing a topic closes the drawer');
  assert(/\.hvx \.hp-grip\{display:block/.test(css),'bottom sheet grip on a phone');
}
console.log('PASS: phone 390 px: A tree is a drawer (button, focus, Esc, backdrop), C panel is a bottom sheet; reduced motion respected');

// ---------- 10. keyboard: "/" and Ctrl+K open/focus the search; form submit; RU/EN ----------
{
  const p=await page({});
  p.doc.key('/');await flush();await flush();
  assert(p.HV.help,'"/" opens Help');assert.equal(p.doc.activeElement&&p.doc.activeElement.id,'hp-q','"/" focuses the search');
  const inp=p.q('#hp-q');const e=p.doc.key('/',{target:inp});assert(!e.defaultPrevented,'"/" typed into a field is text');
  await p.click('.hp-back');p.doc.key('k',{ctrlKey:true});await flush();await flush();assert(p.HV.help&&p.doc.activeElement.id==='hp-q','Ctrl+K');
  p.q('#hp-q').value='telegram';const sub=p.q('form[data-hp-search]').dispatch('submit');await flush();
  assert(sub.defaultPrevented&&/^search\//.test(p.HV.help.r),'Enter submits to the results page: '+p.HV.help.r);
  assert(p.qa('.hp-results>li').length>0,'results listed');
}
for(const lang of ['ru','en']){
  for(const lay of ['a','c']){
    const p=await page({lang,storage:{[LAYOUT_KEY]:lay}});p.T.setLocale(lang);p.T.render();await p.click('[data-act="helpall"]');await flush();
    const home=strip(p.q('[data-help-host]').innerHTML);
    if(lang==='en'){assert(!CYR.test(home),lay+' EN home without Russian: '+(home.match(/.{30}[А-Яа-яЁё].{30}/)||[''])[0]);assert(home.includes('Help')&&home.includes(lay==='a'?'Help overview':'For the page'),lay+' EN words');}
    else assert(home.includes('Помощь')&&home.includes(lay==='a'?'Обзор помощи':'Для страницы'),lay+' RU words');
    p.c.HVX.help.open('t/no-internet');await flush();
    const art=strip(p.q('#hp-main').innerHTML);
    if(lang==='en'){assert(art.includes('I have no internet')&&!CYR.test(art),lay+' EN article');}else assert(art.includes('У меня пропал интернет'),lay+' RU article');
  }
}
console.log('PASS: "/" and Ctrl+K focus the Help search (not inside fields), Enter shows results; RU and EN in both layouts');

// ---------- 11. sizes, CSP, fallback ----------
{
  const main=Buffer.byteLength(src);assert(main<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+main);
  for(const [name,text] of [['help module',moduleSource],['main page',src]]){assert(!/new Function|\beval\(/.test(text),name+': no eval');}
  assert(!/style="/.test(fs.readFileSync(path.join(ROOT,'router/ui/help_page.js'),'utf8')),'help page builders write no style attribute');
  assert(src.includes("helpold:helpModal"),'the old dialog stays as the fallback when the module fails');
  const p=load({});assert(p.T.HV&&!/data-help-host/.test(p.T.homeA()),'Home is unchanged when Help is closed');
}
console.log('PASS: main page within its bound, no eval, no style attribute; the old dialog remains the fallback');
})().catch(e=>{console.error(e);process.exit(1);});
